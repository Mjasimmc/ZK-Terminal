"""Opt-in system verification. Only starts an isolated mongod with a temporary data directory."""

import asyncio
from datetime import datetime
from pathlib import Path
import os
import socket
import subprocess
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, skipUnless
from unittest.mock import patch
from zoneinfo import ZoneInfo

import httpx
from pymongo import MongoClient

from app.bootstrap import create_app
from app.config import Settings
from app.infrastructure import backup, terminal
from app.infrastructure.monitor import ownership
from tests.unit.test_terminal import Terminal


@skipUnless(os.environ.get("EEZEE_TEST_MONGOD"), "Requires isolated MongoDB executable")
class SystemTest(IsolatedAsyncioTestCase):
    def start_db(self):
        self.proc = subprocess.Popen([
            os.environ["EEZEE_TEST_MONGOD"], "--bind_ip", "127.0.0.1", "--port", str(self.port),
            "--dbpath", str(self.folder), "--logpath", str(self.folder / "mongod.log"),
            "--logappend", "--wiredTigerCacheSizeGB", "0.25",
        ], creationflags=subprocess.CREATE_NO_WINDOW)
        self.addCleanup(self.stop_db)
        with MongoClient("127.0.0.1", self.port, serverSelectionTimeoutMS=12000) as client:
            options = client.admin.command("getCmdLineOpts")
            self.assertEqual(Path(options["parsed"]["storage"]["dbPath"]), self.folder)

    def stop_db(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=10)

    async def test_local_end_to_end(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.start_db()
        cfg = Settings(database="eezee_simulation", mongo_port=self.port, daily_backup=False, poll_seconds=3)
        app = create_app(settings=cfg, runtime=self.folder / "runtime")
        fake = Terminal()
        now = datetime.now(ZoneInfo("Asia/Kolkata"))
        fake.add(now)
        fake.add(now)
        self.enterContext(patch.object(terminal, "create_connection", return_value=fake))
        await self.enterAsyncContext(app.router.lifespan_context(app))
        service = app.state.monitor
        with self.assertRaises(RuntimeError):
            with ownership(service.folder):
                pass
        client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1",
        ))

        async def post(path, body):
            r = await client.post("/api/local/" + path, json=body, headers={"x-eezee-local": "1"})
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()

        async def until(condition):
            for _ in range(180):
                if condition():
                    return
                await asyncio.sleep(.15)
            self.fail(str(service.devices()) + str(service.storage))

        denied = await client.post("/api/local/connections/save", json={})
        self.assertEqual(denied.status_code, 403)
        for action in ("test", "save"):
            result = await post("connections/" + action, {
                "ip": "192.168.0.7", "name": "Reception", "timezone": cfg.timezone, "pin": 8137,
            })
        key = result["id"]
        await until(lambda: service.devices()[key]["last_sync"])
        self.assertNotIn("pin", (await client.get("/api/system")).json()["devices"][0])
        self.assertEqual((await client.get("/api/dashboard")).json(),
                         dict(employees=1, people=1, punches=2, inside=None, outside=None))
        history = (await client.get("/api/history?limit=1")).json()
        self.assertTrue(history["more"])
        row = history["rows"][0]
        self.assertEqual(row["name"], "Avery Lane")
        self.assertIsNone(row["direction"])
        self.assertTrue((await client.get("/api/sync-history/" + key)).json())
        self.assertFalse(any("pin" in d for d in service.devices().values()))
        next_page = (await client.get("/api/history", params={"after":row["at"], "key":row["id"]})).json()
        self.assertNotEqual(next_page["rows"][0]["id"], row["id"])
        await post("profile", {"id": row["member"], "name": "Taylor", "department":"Design"})
        await post("corrections", {"event_id":row["id"], "corrected_at":now.isoformat(),
                                   "operator":"Local", "reason":"Review"})
        self.assertEqual(len((await client.get("/api/history?search=Taylor&department=Design")).json()["rows"]), 2)
        csv = (await client.get("/api/history?export=csv")).content
        self.assertIn(b"Taylor", csv)
        self.assertTrue((await client.get("/api/history?export=xlsx")).content.startswith(b"PK"))
        await post("monitor/" + key + "/sync", {})
        await until(lambda: service.repo.db.sync_runs.count_documents({}) >= 2)
        self.assertEqual(service.repo.db.punches.count_documents({}), 2)
        self.stop_db()
        fake.add(now, 1)
        await post("monitor/" + key + "/sync", {})
        await until(lambda: service.journal.pending() >= 1)
        self.start_db()
        await until(lambda: service.journal.pending() == 0 and service.devices()[key]["last_sync"]["records"] == 3)
        self.assertEqual(service.repo.db.punches.count_documents({}), 3)
        await post("backup", {})
        await until(lambda: service.backup_state.endswith(".zip"))
        target = service.repo.db.client["restore_test"]
        registry = backup.restore(service.folder / "backups" / service.backup_state, target)
        from app.infrastructure.journal import Journal
        restored = Journal(self.folder / "restored")
        restored.restore_disabled(registry)
        self.assertEqual(restored.devices()[0]["id"], key)
        self.assertTrue(restored.devices()[0]["retired"])
        with self.assertRaises(ValueError):
            restored.secret(key)
        self.assertEqual(target.punches.count_documents({}), 3)
        with self.assertRaises(ValueError):
            backup.restore(service.folder / "backups" / service.backup_state, target)
        await post("monitor/" + key + "/retire", {})
        self.assertEqual((await client.get("/api/history")).json()["rows"][0]["name"], "Taylor")
