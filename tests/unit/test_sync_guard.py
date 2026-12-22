"""Tests for data protection, safe synchronization, and deletion guarding."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from app.config import Settings
from app.infrastructure import terminal
from app.infrastructure.journal import Journal
from app.infrastructure.monitor import Monitor
from app.infrastructure.repository import Repository
from app.infrastructure.sync_guard import (
    DeletionBlockedError,
    evaluate_sync_safety,
    require_confirmed_deletion,
)


class SyncGuardTests(TestCase):
    def test_blocks_empty_and_wiped_responses_and_logs_warnings(self):
        with self.assertLogs("app.infrastructure.sync_guard", level="WARNING") as captured:
            empty_all = evaluate_sync_safety(
                device_id="dev1",
                info={"records": 0, "users": 0},
                prev_records=98,
                prev_users=81,
                stored_punches=379,
                stored_employees=81,
            )
            empty_users = evaluate_sync_safety(
                device_id="dev1",
                info={"records": 15, "users": 0},
                prev_records=98,
                prev_users=81,
            )
            empty_records = evaluate_sync_safety(
                device_id="dev1",
                info={"records": 0, "users": 81},
                prev_records=98,
                prev_users=81,
            )
            severe_user_drop = evaluate_sync_safety(
                device_id="dev1",
                info={"records": 50, "users": 10},
                prev_records=98,
                prev_users=81,
            )

        self.assertFalse(empty_all.allowed)
        self.assertTrue(empty_all.empty_wipe)
        self.assertFalse(empty_users.allowed)
        self.assertTrue(empty_users.empty_wipe)
        self.assertFalse(empty_records.allowed)
        self.assertTrue(empty_records.empty_wipe)
        self.assertFalse(severe_user_drop.allowed)
        self.assertTrue(severe_user_drop.suspicious_drop)
        self.assertTrue(any("Blocked empty sync" in msg for msg in captured.output))
        self.assertTrue(any("user count dropped sharply" in msg for msg in captured.output))

    def test_allows_initial_sync_and_warns_on_rollover_drop(self):
        initial = evaluate_sync_safety(
            device_id="dev1",
            info={"records": 0, "users": 0},
            prev_records=0,
            prev_users=0,
            stored_punches=0,
            stored_employees=0,
        )
        self.assertTrue(initial.allowed)
        self.assertFalse(initial.suspicious_drop)

        with self.assertLogs("app.infrastructure.sync_guard", level="WARNING") as captured:
            rollover = evaluate_sync_safety(
                device_id="dev1",
                info={"records": 42, "users": 81},
                prev_records=205,
                prev_users=81,
                stored_punches=379,
                stored_employees=81,
            )
        self.assertTrue(rollover.allowed)
        self.assertTrue(rollover.suspicious_drop)
        self.assertEqual(len(rollover.warnings), 1)
        self.assertIn("205 -> 42", captured.output[0])

    def test_confirmed_reset_and_deletion_guard(self):
        confirmed = evaluate_sync_safety(
            device_id="dev1",
            info={"records": 0, "users": 81},
            prev_records=98,
            prev_users=81,
            confirmed_reset=True,
        )
        self.assertTrue(confirmed.allowed)

        with self.assertRaises(DeletionBlockedError):
            require_confirmed_deletion(
                device_id="dev1",
                target="punches",
                validation_ok=False,
                confirmed=True,
            )
        with self.assertRaises(DeletionBlockedError):
            require_confirmed_deletion(
                device_id="dev1",
                target="punches",
                validation_ok=True,
                confirmed=False,
            )
        require_confirmed_deletion(
            device_id="dev1",
            target="punches",
            validation_ok=True,
            confirmed=True,
        )

    def test_journal_checkpoint_and_repository_preserve_existing_data(self):
        with TemporaryDirectory() as tmp:
            journal = Journal(Path(tmp))
            dev_id = journal.save(
                {"name": "Main", "ip": "192.168.1.10", "port": 4370, "timezone": "Asia/Kolkata", "enabled": True},
                serial="SER-1",
                pin=0,
            )
            journal.stage(dev_id, {"records": 0, "users": 1}, {1: ("001", "Alice")}, [])
            seq, _, _, payload = journal.next()
            journal.confirm(seq, dev_id, {"records": 10, "users": 81, "run_id": "r1"})

            # Regressing checkpoint to 0 records must be blocked and prior checkpoint preserved.
            with self.assertLogs("app.infrastructure.journal", level="WARNING"):
                journal.confirm(999, dev_id, {"records": 0, "users": 81, "run_id": "r2"})
            saved = journal.devices(dev_id)[0]["last_sync"]
            self.assertEqual(saved["records"], 10)
            self.assertEqual(saved["users"], 81)
            self.assertEqual(saved["max_records"], 10)

            # High-water mark persists across legitimate rollover.
            journal.confirm(999, dev_id, {"records": 5, "users": 81, "run_id": "r3"})
            saved2 = journal.devices(dev_id)[0]["last_sync"]
            self.assertEqual(saved2["records"], 5)
            self.assertEqual(saved2["max_records"], 10)

            # Incomplete user directory must fail staging.
            with self.assertRaises(ValueError):
                journal.stage(dev_id, {"records": 0, "users": 5}, {}, [])

        db = Mock()
        repo = Repository(db)
        # Empty batches must be no-ops without calling Mongo bulk_write/insert_many.
        repo.persist("dev1", "employees", [])
        repo.persist("dev1", "punches", [])
        db.employees.bulk_write.assert_not_called()
        db.punches.insert_many.assert_not_called()

        # Blank machine name must not overwrite existing machine_name via $set.
        repo.persist("dev1", "employees", [("001", ""), ("002", "Bob")])
        ops = db.employees.bulk_write.call_args.args[0]
        self.assertNotIn("machine_name", ops[0]._doc["$set"])
        self.assertEqual(ops[0]._doc["$setOnInsert"], {"machine_name": ""})
        self.assertEqual(ops[1]._doc["$set"]["machine_name"], "Bob")

    def test_monitor_poll_blocks_wiped_terminal_and_preserves_state_on_failure(self):
        with TemporaryDirectory() as tmp:
            db = SimpleNamespace(
                employees=Mock(),
                punches=Mock(),
                sync_audit=Mock(),
            )
            db.employees.count_documents.return_value = 81
            db.punches.count_documents.return_value = 379

            monitor = Monitor(Path(tmp), db, Settings())
            monitor.prepared = True
            dev_id = monitor.journal.save(
                {"name": "Main", "ip": "192.168.1.10", "port": 4370, "timezone": "Asia/Kolkata", "enabled": True},
                serial="SER-1",
                pin=0,
            )
            monitor.journal.confirm(0, dev_id, {"records": 98, "users": 81, "run_id": "r1"})

            # Simulate machine wipe returning 0 records and 0 users.
            with (
                patch.object(terminal, "snapshot", return_value=({"serial": "SER-1", "records": 0, "users": 0}, ({}, []))),
                self.assertLogs("app.infrastructure.monitor", level="WARNING"),
            ):
                monitor._poll(monitor.devices(dev_id)[dev_id], force=True)

            # Pending queue remains empty, last_sync preserved at 98/81, and audit logged.
            self.assertIsNone(monitor.journal.next())
            self.assertEqual(monitor.devices(dev_id)[dev_id]["last_sync"]["records"], 98)
            self.assertIn("Blocked empty sync", monitor.devices(dev_id)[dev_id]["error"])
            db.sync_audit.insert_one.assert_called_once()
            self.assertEqual(db.sync_audit.insert_one.call_args.args[0]["event_type"], "sync_blocked")

            # Simulate communication failure: existing records and checkpoint remain untouched.
            with (
                patch.object(terminal, "snapshot", side_effect=terminal.ReadError("Terminal closed")),
                self.assertLogs("app.infrastructure.monitor", level="WARNING"),
            ):
                monitor._poll(monitor.devices(dev_id)[dev_id], force=True)

            self.assertEqual(monitor.devices(dev_id)[dev_id]["last_sync"]["records"], 98)
            self.assertEqual(monitor.devices(dev_id)[dev_id]["phase"], "Retrying")
            db.punches.delete_many.assert_not_called()
            db.employees.delete_many.assert_not_called()
