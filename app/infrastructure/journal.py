"""Durable local device registry, checkpoints and pending MongoDB batches."""

from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from itertools import batched
import json
import logging
from pathlib import Path
import sqlite3
from threading import Event
from uuid import uuid4

import win32crypt

log = logging.getLogger(__name__)


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class Journal:
    def __init__(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        self.available = Event()
        self.path = folder / "monitor.sqlite"
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS devices(
                    id TEXT PRIMARY KEY, serial TEXT UNIQUE, settings TEXT, secret BLOB,
                    checkpoint TEXT, retired INTEGER DEFAULT 0);
                CREATE TABLE IF NOT EXISTS batches(
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, device TEXT, kind TEXT,
                    payload TEXT, size INTEGER);

                CREATE INDEX IF NOT EXISTS queue_device ON batches(device,seq);
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=15)
        try:
            with db:
                yield db
        finally:
            db.close()

    def devices(self, key: str | None = None):
        with self.connection() as db:
            sql = "SELECT id,serial,settings,checkpoint,retired FROM devices"
            rows = db.execute(sql + " WHERE id=?", (key,)) if key else db.execute(sql)
            return [dict(json.loads(settings), id=key, serial=serial,
                         last_sync=json.loads(checkpoint) if checkpoint else None, retired=bool(retired))
                    for key, serial, settings, checkpoint, retired in rows]

    def secret(self, key):
        with self.connection() as db:
            row = db.execute("SELECT secret FROM devices WHERE id=?", (key,)).fetchone()
            if not row or not row[0]:
                raise ValueError("Enter the terminal key to reconnect this restored device")
            return int(win32crypt.CryptUnprotectData(row[0], None, None, None, 0)[1])

    def save(self, settings, serial, pin, key=None):
        secret = win32crypt.CryptProtectData(str(pin).encode(), "Eezee", None, None, None, 0)
        with self.connection() as db:
            existing = db.execute("SELECT id FROM devices WHERE serial=?", (serial,)).fetchone()
            if existing and existing[0] != key:
                raise ValueError("Serial already registered. Edit its saved connection.")
            if key and not existing:
                raise ValueError("Serial changed. Register this terminal separately.")
            key = key or uuid4().hex
            db.execute("""INSERT INTO devices(id,serial,settings,secret) VALUES(?,?,?,?)
                        ON CONFLICT(id) DO UPDATE SET settings=excluded.settings,
                        secret=excluded.secret,retired=0""", (key, serial, json.dumps(settings), secret))
        return key

    def restore_disabled(self, devices):
        with self.connection() as db:
            for item in devices:
                values = {k: item[k] for k in ("ip", "port", "name", "timezone", "verified_direction")}
                values["enabled"] = False
                db.execute("INSERT INTO devices(id,serial,settings,retired) VALUES(?,?,?,1)",
                           (item["id"], item["serial"], json.dumps(values)))

    def retire(self, key):
        with self.connection() as db:
            db.execute("UPDATE devices SET retired=1 WHERE id=?", (key,))

    def update_endpoint(self, key: str, ip: str, port: int) -> None:
        with self.connection() as db:
            row = db.execute("SELECT settings FROM devices WHERE id=?", (key,)).fetchone()
            if not row:
                return
            settings = json.loads(row[0])
            settings["ip"] = ip
            settings["port"] = int(port)
            db.execute("UPDATE devices SET settings=? WHERE id=?", (json.dumps(settings), key))

    def delete_uncommitted(self, key: str) -> None:
        with self.connection() as db:
            db.execute("DELETE FROM devices WHERE id=?", (key,))

    def pending(self, key=None):
        with self.connection() as db:
            clause = " WHERE device=?" if key else ""
            return db.execute("SELECT COALESCE(SUM(size),0) FROM batches" + clause,
                              (key,) if key else ()).fetchone()[0]

    def saturated(self, key: str, limit: int) -> bool:
        with self.connection() as db:
            return db.execute(
                "SELECT 1 FROM batches WHERE device=? LIMIT 1 OFFSET ?", (key, limit - 1)
            ).fetchone() is not None

    def awaiting_commit(self, key: str) -> bool:
        with self.connection() as db:
            return db.execute(
                "SELECT 1 FROM batches WHERE device=? AND kind='finish' LIMIT 1", (key,)
            ).fetchone() is not None

    def stage(self, key, info, directory, punches):
        started = now()
        if info.get("users", 0) > 0 and not directory:
            raise ValueError("Incomplete user directory snapshot")
        # Commit independent bounded batches. An interrupted run has no completion
        # marker, so it cannot advance the device checkpoint.
        def append(kind, rows, size):
            with self.connection() as db:
                db.execute("INSERT INTO batches(device,kind,payload,size) VALUES(?,?,?,?)",
                           (key, kind, json.dumps(rows, default=datetime.isoformat), size))
            self.available.set()
        for employees in batched(directory.values(), 400):
            append("employees", employees, 0)
        count = 0
        for group in batched(punches, 400):
            docs = [dict(asdict(p), _id=p.event_id) for p in group]
            append("punches", docs, len(docs))
            count += len(docs)
        if count + info.get("skipped", 0) != info["records"]:
            raise ValueError("Incomplete attendance snapshot")
        append("finish", dict(info, started=started, run_id=uuid4().hex), 0)

    def next(self, blocked=()):
        with self.connection() as db:
            clause = ""
            if blocked:
                marks = ",".join("?" for key in blocked)
                clause = f"WHERE device NOT IN ({marks})"
            return db.execute(
                f"SELECT seq,device,kind,payload FROM batches {clause} ORDER BY seq LIMIT 1",
                tuple(blocked),
            ).fetchone()

    def confirm(self, seq, key, checkpoint=None):
        with self.connection() as db:
            if checkpoint:
                row = db.execute("SELECT checkpoint FROM devices WHERE id=?", (key,)).fetchone()
                old = json.loads(row[0]) if row and row[0] else None
                if old and (
                    (checkpoint.get("records", 0) == 0 and old.get("records", 0) > 0)
                    or (checkpoint.get("users", 0) == 0 and old.get("users", 0) > 0)
                ):
                    log.warning(
                        "Preserving prior checkpoint for device %s instead of overwriting with empty counts (%s -> %s)",
                        key,
                        (old.get("records", 0), old.get("users", 0)),
                        (checkpoint.get("records", 0), checkpoint.get("users", 0)),
                    )
                else:
                    merged = dict(checkpoint)
                    if old:
                        merged["max_records"] = max(
                            int(old.get("max_records", old.get("records", 0))),
                            int(checkpoint.get("records", 0)),
                        )
                        merged["max_users"] = max(
                            int(old.get("max_users", old.get("users", 0))),
                            int(checkpoint.get("users", 0)),
                        )
                    else:
                        merged.setdefault("max_records", int(checkpoint.get("records", 0)))
                        merged.setdefault("max_users", int(checkpoint.get("users", 0)))
                    db.execute("UPDATE devices SET checkpoint=? WHERE id=?", (json.dumps(merged), key))
            db.execute("DELETE FROM batches WHERE seq=?", (seq,))
