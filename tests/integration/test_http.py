import asyncio
from contextlib import asynccontextmanager
import socket
from threading import Event
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
import uvicorn

from app.api.console import install_console
from app.application.ports import HistoryReader, RecentPunch, StorageUnavailable
from app.bootstrap import _LocalOnlyMiddleware, create_app
from app.config import Settings


class ReadOnlyApiTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.reader = Mock(spec_set=HistoryReader)
        self.app = create_app(self.reader, settings=Settings(recent_limit=12))
        await self.enterAsyncContext(self.app.router.lifespan_context(self.app))
        self.client = await self.enterAsyncContext(AsyncClient(
            transport=ASGITransport(app=self.app), base_url="http://test"
        ))

    async def test_only_local_gets(self):
        routes = {r.path: r.methods for r in self.app.routes if hasattr(r, "methods")}
        self.assertEqual(routes, {"/api/health": {"GET"}, "/api/punches": {"GET"}})
        for path in ("device/sync-time", "device/restart", "users", "biometrics/restore",
                     "device/unlock", "device/poweroff", "punches"):
            self.assertIn((await self.client.post("/api/" + path)).status_code, (404, 405))
        self.assertEqual(self.reader.mock_calls, [])

    async def test_read_projection_and_settings(self):
        self.reader.recent.return_value = [RecentPunch("004", "entrance", "2026-01-01 09:00:00")]
        result = await self.client.get("/api/punches")
        self.assertEqual(result.json(), [{
            "employee_code": "004", "device_id": "entrance", "timestamp_raw": "2026-01-01 09:00:00",
        }])
        self.reader.recent.assert_called_once_with(12)
        await self.client.get("/api/punches?limit=3")
        self.reader.recent.assert_called_with(3)

    async def test_degraded_database(self):
        self.reader.check.side_effect = self.reader.recent.side_effect = StorageUnavailable("private")
        self.assertEqual((await self.client.get("/api/health")).json(), {
            "database": "unavailable", "collector": "disabled", "device_access": "none",
        })
        result = await self.client.get("/api/punches")
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("private", result.text)
        self.assertEqual((await self.client.get("/api/punches?limit=101")).status_code, 422)


class ConsoleMiddlewareAndSseShutdownTests(IsolatedAsyncioTestCase):
    def _build_console_app(self, *, stream_seconds: float = 5.0, allowed_hosts: frozenset[str] | None = None):
        monitor = SimpleNamespace(
            revision=1,
            stop=Event(),
            backup_requested=Event(),
            healthy=True,
            storage="Ready",
            devices=lambda: {},
            backup_state="No backup yet",
            journal=SimpleNamespace(pending=lambda: 0),
        )
        lifespan_closed = asyncio.Event()

        @asynccontextmanager
        async def lifespan(api: FastAPI):
            api.state.monitor = monitor
            try:
                yield
            finally:
                api.state.shutdown_event.set()
                monitor.stop.set()
                lifespan_closed.set()

        cfg = Settings(stream_seconds=stream_seconds, slow_ms=1000)
        app = FastAPI(lifespan=lifespan)
        app.state.shutdown_event = asyncio.Event()
        kwargs = {"allowed_hosts": allowed_hosts} if allowed_hosts is not None else {}
        app.add_middleware(_LocalOnlyMiddleware, slow_ms=cfg.slow_ms, **kwargs)
        install_console(app, cfg)

        @app.get("/api/boom")
        def boom():
            raise RuntimeError("sensitive internal detail")

        return app, monitor, lifespan_closed

    async def test_local_only_middleware_enforces_origin_headers_and_error_masking(self):
        app, _, _ = self._build_console_app()
        await self.enterAsyncContext(app.router.lifespan_context(app))

        remote_client = await self.enterAsyncContext(AsyncClient(
            transport=ASGITransport(app=app), base_url="http://192.168.1.50"
        ))
        denied_host = await remote_client.get("/api/ready")
        self.assertEqual(denied_host.status_code, 403)
        self.assertEqual(denied_host.json(), {"detail": "Local access only"})

        local_client = await self.enterAsyncContext(AsyncClient(
            transport=ASGITransport(app=app), base_url="http://127.0.0.1"
        ))
        self.assertEqual((await local_client.get("/api/ready")).json(), {"ready": True})

        denied_post = await local_client.post("/api/local/backup")
        self.assertEqual(denied_post.status_code, 403)
        self.assertEqual(denied_post.json(), {"detail": "Use the local application"})

        denied_cross_site = await local_client.post(
            "/api/local/backup",
            headers={"x-eezee-local": "1", "sec-fetch-site": "cross-site"},
        )
        self.assertEqual(denied_cross_site.status_code, 403)

        boom_res = await local_client.get("/api/boom")
        self.assertEqual(boom_res.status_code, 500)
        self.assertEqual(boom_res.json(), {"detail": "Local operation failed. Check application logs."})
        self.assertNotIn("sensitive", boom_res.text)

    async def test_local_only_middleware_allows_configured_lan_ip(self):
        app, _, _ = self._build_console_app(
            allowed_hosts=frozenset({"127.0.0.1", "localhost", "192.168.1.224"}),
        )
        await self.enterAsyncContext(app.router.lifespan_context(app))

        lan_client = await self.enterAsyncContext(AsyncClient(
            transport=ASGITransport(app=app), base_url="http://192.168.1.224"
        ))
        self.assertEqual((await lan_client.get("/api/ready")).json(), {"ready": True})
        self.assertEqual(
            (await lan_client.post("/api/local/backup", headers={"x-eezee-local": "1"})).status_code,
            200,
        )

        other_client = await self.enterAsyncContext(AsyncClient(
            transport=ASGITransport(app=app), base_url="http://192.168.1.50"
        ))
        self.assertEqual((await other_client.get("/api/ready")).status_code, 403)

    async def test_sse_stream_exits_immediately_on_uvicorn_shutdown(self):
        app, monitor, lifespan_closed = self._build_console_app(stream_seconds=5.0)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        sock.listen(16)
        sock.setblocking(False)
        port = sock.getsockname()[1]

        class ManagedServer(uvicorn.Server):
            async def shutdown(self, sockets=None) -> None:
                app.state.shutdown_event.set()
                await super().shutdown(sockets=sockets)

        server = ManagedServer(uvicorn.Config(
            app, host="127.0.0.1", port=port, workers=1,
            timeout_graceful_shutdown=5, log_config=None, access_log=False,
        ))
        serve_task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started:
                await asyncio.sleep(0.02)

            async with AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=5.0) as client:
                async with client.stream("GET", "/api/events") as response:
                    self.assertEqual(response.status_code, 200)
                    lines = response.aiter_lines()
                    first_event = await asyncio.wait_for(anext(lines), timeout=1.0)
                    self.assertEqual(first_event, "data: 1")

                    server.should_exit = True
                    remaining = [line async for line in lines]
                    self.assertEqual(remaining, [""])

            await asyncio.wait_for(serve_task, timeout=1.5)
            self.assertTrue(lifespan_closed.is_set())
            self.assertTrue(monitor.stop.is_set())
        finally:
            if not serve_task.done():
                server.force_exit = True
                serve_task.cancel()
                await asyncio.gather(serve_task, return_exceptions=True)
            sock.close()
