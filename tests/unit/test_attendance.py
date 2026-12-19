from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime
from unittest import TestCase
from unittest.mock import Mock, patch

from pymongo.errors import DuplicateKeyError, ServerSelectionTimeoutError

from app.application.attendance import AttendanceQueries, collect, record_adjustment
from app.application.ports import AttendanceSource, StorageUnavailable
from app.domain import IdentityConflict, LocalAdjustment, OriginalPunch
from app.infrastructure.mongo import MongoHistory, MongoRecords, open_database


class AttendanceTests(TestCase):
    def setUp(self):
        self.punch = OriginalPunch(
            device_id="a", source_key="001", employee_code="0007",
            timestamp_raw="2026-12-18 03:00:00",
            occurred_at=datetime(2026, 12, 18, 3, tzinfo=UTC),
        )
        self.db = Mock()
        self.writer = MongoRecords(self.db)

    def test_source_is_read_only(self):
        source = Mock(spec_set=AttendanceSource)
        source.read_punches.return_value = [self.punch]
        self.assertEqual(collect(source, self.writer), 1)
        source.read_punches.assert_called_once_with()
        self.assertEqual(len(source.mock_calls), 1)
        row = self.db.punches.insert_one.call_args.args[0]
        self.assertEqual(row["employee_code"], "0007")
        self.assertEqual(row["timestamp_raw"], self.punch.timestamp_raw)
        self.assertIsNone(row["raw_punch"])
        self.assertNotIn("direction", row)

    def test_invalid_values(self):
        for changes in ({"occurred_at": datetime(2026, 1, 1)}, {"raw_status": False},
                        {"employee_code": 7}, {"source_key": "  "}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(self.punch, **changes)

    def test_duplicate_and_collision(self):
        self.db.punches.insert_one.side_effect = DuplicateKeyError("duplicate")
        self.db.punches.find_one.return_value = {"_id": self.punch.event_id}
        self.assertFalse(self.writer.append_original(self.punch))
        match = self.db.punches.find_one.call_args.args[0]
        self.assertNotIn("received_at", match)
        self.assertEqual(match["_id"], self.punch.event_id)
        self.db.punches.find_one.return_value = None
        with self.assertRaises(IdentityConflict):
            self.writer.append_original(replace(self.punch, raw_status=99))
        for other in (replace(self.punch, device_id="b"), replace(self.punch, source_key="002")):
            self.assertNotEqual(self.punch.event_id, other.event_id)

    def test_adjustments_leave_originals_untouched(self):
        with self.assertRaises(FrozenInstanceError):
            self.punch.employee_code = "55"
        correction = LocalAdjustment(
            event_id=self.punch.event_id, reason="Review", operator="local",
            corrected_at=datetime(2026, 12, 18, 4, tzinfo=UTC),
        )
        record_adjustment(self.writer, correction)
        self.assertEqual([call[0] for call in self.db.punches.mock_calls], ["find_one"])
        self.db.punch_adjustments.insert_one.assert_called_once()
        self.db.punches.find_one.return_value = None
        with self.assertRaises(ValueError):
            record_adjustment(self.writer, correction)
        self.db.punch_adjustments.insert_one.assert_called_once()

    def test_query_boundaries(self):
        reader = MongoHistory(self.db)
        queries = AttendanceQueries(reader)
        for limit in (0, -1, 101):
            with self.assertRaises(ValueError):
                queries.recent(limit)
        self.db.punches.find.assert_not_called()
        self.db.command.side_effect = ServerSelectionTimeoutError("sensitive details")
        with self.assertLogs("app.infrastructure.mongo", level="WARNING") as captured:
            self.assertFalse(queries.reachable())
        self.assertNotIn("sensitive details", str(captured.output))
        self.db.punches.find.side_effect = ServerSelectionTimeoutError("down")
        with self.assertLogs("app.infrastructure.mongo"), self.assertRaises(StorageUnavailable):
            queries.recent(10)

    @patch("app.infrastructure.mongo.MongoClient")
    def test_client_closed_after_failure(self, client):
        with self.assertRaises(RuntimeError):
            with open_database(name="example", port=27019, timeout_ms=2000, pool_size=4):
                raise RuntimeError("Interrupted")
        self.assertEqual(client.call_args.args, ("127.0.0.1", 27019))
        self.assertTrue(client.call_args.kwargs["directConnection"])
        client.return_value.__exit__.assert_called_once()
