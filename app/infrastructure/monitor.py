"""Supervise polling independently of browser sessions and drain the disk journal."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import logging
import msvcrt
from random import uniform
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic

from pymongo.errors import PyMongoError

from app.application.ports import StorageUnavailable
from app.config import Settings
from app.domain import IdentityConflict
from app.infrastructure import backup, terminal
from app.infrastructure.journal import Journal, now
from app.infrastructure.repository import Repository
from app.infrastructure.sync_guard import evaluate_sync_safety

log = logging.getLogger(__name__)


@contextmanager
def ownership(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "monitor.lock").open("a+b") as handle:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError("Eezee monitoring is already running") from None
        yield


class Monitor:
    def __init__(self, folder: Path, database, settings: Settings):
        self.folder = folder
        self.settings = settings
        self.repo = Repository(database)
        self.journal = Journal(folder)
        self.state = {}
        self.due = {}
        self.force = set()
        self.active = set()
        self.lock = Lock()
        self.stop = Event()
        self.wake = Event()
        self.revision = 0
        self.storage = "Starting"
        self.prepared = False
        self.threads = []
        self.setup_lock = Lock()
        self.backup_state = "No backup yet"
        self.backup_requested = Event()

    def _backup_loop(self):
        from time import time
        folder = self.folder / "backups"
        last = max(folder.glob("attendance-*.zip"), default=None)
        if last:
            self.backup_state = last.name
        attempt = 0
        while not self.stop.is_set():
            due = self.settings.daily_backup and (not last or not last.exists() or time() - last.stat().st_mtime >= 86400)
            manual = self.backup_requested.is_set()
            if self.storage == "Ready" and (manual or due and monotonic() >= attempt):
                self.backup_requested.clear()
                try:
                    if manual or self.repo.db.punches.find_one({}, {"_id": 1}):
                        self.backup_state = "Backing up"
                        self.notify()
                        name = backup.create(self.repo, folder, self.settings.backup_days, self.journal.devices())
                        last = folder / name
                        self.backup_state = name
                except Exception as exc:
                    log.error("Backup failed (%s)", type(exc).__name__)
                    self.backup_state = "Backup failed. Check storage."
                self.notify()
                attempt = monotonic() + 300
            self.stop.wait(2)

    def configure(self, form, save):
        with self.setup_lock:
            key = form.pop("id")
            pin = form.pop("pin")
            devices = self.devices()
            if key and key not in devices:
                raise ValueError("Device not found")
            if any((d["ip"], d["port"]) == (form["ip"], form["port"]) and k != key
                   and not d["retired"] for k, d in devices.items()):
                raise ValueError("Connection already registered")
            with self.lock:
                if key in self.active:
                    raise ValueError("Device busy. Retry when the current read finishes.")
                self.active.add(key)
            try:
                if pin is None:
                    if not key:
                        raise ValueError("Provide the exact terminal key, including zero if applicable")
                    if (devices[key]["ip"], devices[key]["port"]) != (form["ip"], form["port"]):
                        raise ValueError("Enter the communication key for the new address")
                    pin = self.journal.secret(key)
                try:
                    info = terminal.probe(dict(form, timeout=self.settings.device_timeout), pin)
                except terminal.ReadError as exc:
                    raise ValueError(str(exc)) from None
                except Exception:
                    raise ValueError("Terminal did not respond with valid ZK TCP data") from None
                if save:
                    device_id = self.journal.save(form, info["serial"], pin, key)
                    with self.lock:
                        self.state.pop(device_id, None)
                    self.request(device_id)
                    self.notify()
                    info["id"] = device_id
                return info
            finally:
                with self.lock:
                    self.active.discard(key)

    def manage(self, key, action):
        with self.setup_lock:
            item = self.devices().get(key)
            if not item or item["retired"]:
                raise ValueError("Connection unavailable")
            if action == "retire":
                with self.lock:
                    if key in self.active:
                        raise ValueError("Wait for the current read to finish")
                    self.journal.retire(key)
                    self.state.pop(key, None)
            elif item["enabled"]:
                self.request(key)
            else:
                raise ValueError("Enable this connection first")
            self.notify()

    @property
    def healthy(self) -> bool:
        return bool(self.threads) and not self.stop.is_set() and all(t.is_alive() for t in self.threads)

    def _backoff(self, failures: int) -> float:
        ceiling = min(self.settings.retry_max_seconds, 2 ** min(11, failures))
        return uniform(ceiling * 0.6, ceiling)

    def _prepare(self) -> None:
        self.repo.db.command("ping")
        self.repo.prepare()
        self.prepared = True
        log.info("MongoDB and indexes ready")

    def start(self) -> None:
        if self.threads or self.stop.is_set():
            raise RuntimeError("Monitor cannot be started twice")
        log.info("Starting attendance workers")
        try:
            self._prepare()
            self.storage = "Ready"
        except (StorageUnavailable, PyMongoError):
            self.storage = "MongoDB unavailable. Pending batches retained."
            log.warning("Starting with offline storage. Will retry.")
        for fn in (self._persist, self._schedule, self._backup_loop):
            thread = Thread(target=fn, name=fn.__name__)
            thread.start()
            self.threads.append(thread)

    def close(self) -> None:
        self.stop.set()
        self.wake.set()
        self.journal.available.set()
        for worker in self.threads:
            worker.join()
        log.info("Attendance workers stopped")

    def notify(self):
        with self.lock:
            self.revision += 1

    def _status(self, key, **values):
        with self.lock:
            state = self.state.setdefault(key, {})
            changed = any(k != "communication" and state.get(k) != v for k, v in values.items())
            state.update(values)
            if changed:
                self.revision += 1

    def devices(self, key: str | None = None) -> dict:
        rows = self.journal.devices(key)
        with self.lock:
            return {r["id"]: dict(r, **self.state.get(r["id"], {})) for r in rows}

    def request(self, key):
        with self.lock:
            self.force.add(key)
            self.due[key] = 0
        self.wake.set()

    def _schedule(self):
        with ThreadPoolExecutor(max_workers=self.settings.reader_limit, thread_name_prefix="terminal") as pool:
            failures = 0
            while not self.stop.is_set():
                try:
                    for item in sorted(self.journal.devices(), key=lambda d: self.due.get(d["id"], 0)):
                        key = item["id"]
                        if item["retired"] or not item["enabled"]:
                            continue
                        with self.lock:
                            if self.stop.is_set() or len(self.active) >= self.settings.reader_limit:
                                break
                            if self.state.get(key, {}).get("conflict"):
                                continue
                            if key in self.active or self.due.get(key, 0) > monotonic():
                                continue
                            self.active.add(key)
                            force = key in self.force
                            self.force.discard(key)
                        pool.submit(self._poll, item, force)
                    failures = 0
                except Exception as exc:
                    failures += 1
                    if failures & (failures - 1) == 0:
                        log.error("Scheduler failure (%s)", type(exc).__name__)
                self.wake.wait(self._backoff(failures) if failures else 1)
                self.wake.clear()

    def _poll(self, device, force):
        key = device["id"]
        delay = self.settings.poll_seconds
        deferred = False
        try:
            if self.stop.is_set():
                return
            device = self.devices(key)[key]
            if not device["enabled"] or device["retired"]:
                return
            old = self.state.get(key, {})
            previous = None if force or old.get("retry") or monotonic() >= old.get("reconcile", 0) else old.get("counts")
            # Defer repeated full replays during a storage outage.
            if (self.journal.saturated(key, self.settings.pending_batches)
                    or previous is None and self.journal.awaiting_commit(key)):
                deferred = True
                if force:
                    with self.lock:
                        self.force.add(key)
                self._status(key, phase="Waiting for storage", online=None)
                return
            device["timeout"] = self.settings.device_timeout
            info, records = terminal.snapshot(device, self.journal.secret(key), previous)
            if not old.get("online"):
                log.info("Connected device %s", key)
            status = dict(online=True, error="", retry=0, communication=now(), info=info)
            if records is not None:
                last_sync = device.get("last_sync") or {}
                old_counts = old.get("counts") or (0, 0)
                prev_records = max(
                    int(last_sync.get("max_records", last_sync.get("records", 0))),
                    int(last_sync.get("records", 0)),
                    int(old_counts[0]),
                )
                prev_users = max(
                    int(last_sync.get("max_users", last_sync.get("users", 0))),
                    int(last_sync.get("users", 0)),
                    int(old_counts[1]),
                )
                stored_employees, stored_punches = (
                    self.repo.device_record_counts(key) if self.prepared else (0, 0)
                )
                decision = evaluate_sync_safety(
                    device_id=key,
                    info=info,
                    prev_records=prev_records,
                    prev_users=prev_users,
                    stored_punches=stored_punches,
                    stored_employees=stored_employees,
                )
                if not decision.allowed:
                    log.warning(
                        "Blocked unsafe sync device=%s reason=%s",
                        key,
                        decision.block_reason,
                    )
                    if self.prepared:
                        self.repo.record_sync_audit(
                            key,
                            "sync_blocked",
                            decision.block_reason or "Blocked suspicious sync",
                            {
                                "incoming_records": info.get("records", 0),
                                "incoming_users": info.get("users", 0),
                                "prev_records": prev_records,
                                "prev_users": prev_users,
                                "stored_punches": stored_punches,
                                "stored_employees": stored_employees,
                            },
                        )
                    status["error"] = decision.block_reason or "Terminal returned incomplete data; existing records preserved."
                    self._status(key, phase="Monitoring", **status)
                    return
                if decision.warnings and self.prepared:
                    self.repo.record_sync_audit(
                        key,
                        "sync_warning",
                        "; ".join(decision.warnings),
                        {
                            "incoming_records": info.get("records", 0),
                            "incoming_users": info.get("users", 0),
                            "prev_records": prev_records,
                            "prev_users": prev_users,
                            "stored_punches": stored_punches,
                            "stored_employees": stored_employees,
                        },
                    )
                self._status(key, phase="Importing", **status)
                self.journal.stage(key, info, *records)
                status.update(prefix=info.get("prefix"), counts=(info["records"], info["users"]),
                              reconcile=monotonic() + self.settings.reconcile_minutes * 60)
            self._status(key, phase="Monitoring", **status)
        except Exception as exc:
            retry = self.state.get(key, {}).get("retry", 0) + 1
            delay = self._backoff(retry)
            error = str(exc) if isinstance(exc, terminal.ReadError) else (
                "Terminal unreachable or local disk unavailable" if isinstance(exc, OSError)
                else "Cannot read the terminal or stage records. Check logs.")
            if retry & (retry - 1) == 0:
                log.warning("Read failure device=%s attempt=%d error=%s", key, retry, type(exc).__name__)
            self._status(key, phase="Retrying", online=False, retry=retry, error=error, retry_seconds=delay)
        finally:
            with self.lock:
                self.active.discard(key)
                self.due[key] = 0 if key in self.force and not deferred else monotonic() + delay

    def _persist(self):
        failures = 0
        next_check = monotonic() + self.settings.health_seconds
        last_event = 0
        blocked = set()
        while not self.stop.is_set():
            try:
                if not self.prepared:
                    self._prepare()
                    next_check = monotonic() + self.settings.health_seconds
                if monotonic() >= next_check:
                    self.repo.db.command("ping")
                    next_check = monotonic() + self.settings.health_seconds
                self.journal.available.clear()
                row = self.journal.next(blocked)
                if row:
                    seq, key, kind, payload = row
                    try:
                        checkpoint = self.repo.persist(key, kind, json.loads(payload))
                    except IdentityConflict:
                        log.error("Conflicting identity on device %s at journal row %d", key, seq)
                        blocked.add(key)
                        self._status(key, conflict=True)
                        continue
                    self.journal.confirm(seq, key, checkpoint)
                    if checkpoint:
                        log.info("Committed device=%s records=%d skipped=%d", key, checkpoint["records"], checkpoint.get("skipped", 0))
                    if checkpoint or monotonic() - last_event > 1:
                        self.notify()
                        last_event = monotonic()
                failures = 0
                if self.storage != "Ready":
                    log.info("Storage recovered")
                    self.storage = "Ready"
                    self.notify()
                if not row:
                    self.journal.available.wait(min(2, self.settings.health_seconds))
            except Exception as error:
                if isinstance(error, (PyMongoError, StorageUnavailable)):
                    self.prepared = False
                    message = "MongoDB unavailable. Pending batches retained."
                else:
                    message = "Local journal error. Check disk and logs."
                if message != self.storage:
                    log.error("Persistence failure (%s)", type(error).__name__)
                    self.storage = message
                    self.notify()
                failures += 1
                self.stop.wait(self._backoff(failures))
