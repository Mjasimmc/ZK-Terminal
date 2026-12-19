from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock

from httpx import ASGITransport, AsyncClient

from app.application.ports import HistoryReader, RecentPunch, StorageUnavailable
from app.bootstrap import create_app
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
