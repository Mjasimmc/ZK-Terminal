"""Composition root. Create one storage client for the server lifetime."""

import asyncio
import logging
from time import monotonic
from zoneinfo import ZoneInfo

from contextlib import asynccontextmanager, contextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pymongo.errors import PyMongoError
from app.api.console import install_console
from app.infrastructure.export import export_daily_report_xlsx, export_stream
from app.infrastructure.monitor import Monitor, ownership
from fastapi.staticfiles import StaticFiles

from app.application.attendance import AttendanceQueries
from app.application.reporting import Reporting
from app.application.ports import HistoryReader, StorageUnavailable
from app.config import RUNTIME, DIST, Settings, load_settings
from app.api.routes import register_routes
from app.infrastructure.mongo import MongoHistory, open_database
from app.modules.devices.connection_manager import ConnectionManager
from app.modules.devices.device_repository import DeviceRepository
from app.modules.devices.registration_service import RegistrationService
from app.modules.discovery.api.routes import install_discovery_routes
from app.modules.discovery.application.discovery_service import DiscoveryService
from app.modules.discovery.infrastructure.discovery_cache import DiscoveryCache


@contextmanager
def open_history(settings: Settings):
    with open_database(port=settings.mongo_port, name=settings.database,
                       timeout_ms=settings.timeout_ms, pool_size=settings.pool_size) as db:
        yield MongoHistory(db)


class _LocalOnlyMiddleware:
    """Enforce localhost access, local-origin headers, error masking, and slow-request logging."""

    def __init__(self, app, *, slow_ms: int, allowed_hosts: frozenset[str] = frozenset({"127.0.0.1", "localhost"})) -> None:
        self.app = app
        self.slow_ms = slow_ms
        self.allowed_hosts = allowed_hosts
        self._log = logging.getLogger(__name__)

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        if request.url.hostname not in self.allowed_hosts:
            response = JSONResponse({"detail": "Local access only"}, 403)
            await response(scope, receive, send)
            return
        if request.method not in {"GET", "HEAD"}:
            if request.headers.get("x-eezee-local") != "1" or request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
                response = JSONResponse({"detail": "Use the local application"}, 403)
                await response(scope, receive, send)
                return

        started = monotonic()
        response_started = False

        async def tracked_send(message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start" and not response_started:
                response_started = True
                elapsed = (monotonic() - started) * 1000
                if elapsed >= self.slow_ms:
                    route = scope.get("route")
                    self._log.warning("Slow request %s %.0f ms", getattr(route, "path", "static"), elapsed)
            await send(message)

        try:
            await self.app(scope, receive, tracked_send)
        except Exception as error:
            self._log.error("Request failed (%s)", type(error).__name__)
            if not response_started:
                response = JSONResponse({"detail": "Local operation failed. Check application logs."}, 500)
                await response(scope, receive, send)


def create_app(records: HistoryReader | None = None, *, settings: Settings | None = None, runtime=None) -> FastAPI:
    config = settings or load_settings()

    @asynccontextmanager
    async def lifespan(api: FastAPI):
        if records is not None:
            api.state.queries = AttendanceQueries(records)
            yield
        else:
            folder = runtime or RUNTIME / config.database
            with ownership(folder), open_database(
                port=config.mongo_port, name=config.database, timeout_ms=config.timeout_ms,
                pool_size=config.pool_size,
            ) as db:
                api.state.queries = AttendanceQueries(MongoHistory(db))
                service = Monitor(folder, db, config)
                api.state.monitor = service
                api.state.reporting = Reporting(service.repo, ZoneInfo(config.timezone))
                device_repo = DeviceRepository(db)
                conn_manager = ConnectionManager(service, device_repo)
                disc_cache = DiscoveryCache(ttl_seconds=600)
                discovery = DiscoveryService(
                    monitor=service,
                    cache=disc_cache,
                    connection_manager=conn_manager,
                )
                registration = RegistrationService(
                    monitor=service,
                    cache=disc_cache,
                    repository=device_repo,
                    connection_manager=conn_manager,
                )
                api.state.device_repo = device_repo
                api.state.discovery = discovery
                api.state.registration = registration
                try:
                    service.start()
                    discovery.start()
                    yield
                finally:
                    api.state.shutdown_event.set()
                    discovery.close()
                    service.close()

    api = FastAPI(title="Eezee Attendance", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    api.state.shutdown_event = asyncio.Event()
    register_routes(api, default_limit=config.recent_limit)
    if records is None:
        from fastapi.exceptions import RequestValidationError

        @api.exception_handler(RequestValidationError)
        async def invalid_request(request, exc):
            # Never echo the submitted body, which may include a terminal key.
            return JSONResponse({"detail": [
                {field: issue[field] for field in ("loc", "type", "msg")}
                for issue in exc.errors()
            ]}, 422)

        allowed_hosts = frozenset({"127.0.0.1", "localhost", *([config.lan_ip] if config.lan_ip else [])})
        api.add_middleware(_LocalOnlyMiddleware, slow_ms=config.slow_ms, allowed_hosts=allowed_hosts)

        @api.exception_handler(StorageUnavailable)
        @api.exception_handler(PyMongoError)
        async def database_error(request, exc):
            return JSONResponse({"detail": "Local MongoDB operation unavailable"}, 503)

        def download(rows, kind):
            content = "text/csv" if kind == "csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            return StreamingResponse(export_stream(rows, kind), media_type=content, headers={
                "Content-Disposition": f'attachment; filename="attendance.{kind}"',
            })

        def download_daily(report):
            content = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            filename = f'attendance-daily-{report["date"]}.xlsx'
            return StreamingResponse(export_daily_report_xlsx(report), media_type=content, headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
            })

        api.state.export = download
        api.state.export_daily = download_daily
        install_console(api, config)
        install_discovery_routes(api)
    if (DIST / "index.html").is_file():
        api.mount("/", StaticFiles(directory=DIST, html=True), name="dashboard")
    return api
