import asyncio
from contextlib import asynccontextmanager
from datetime import date, datetime
from io import BytesIO
from threading import Event
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import Mock
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.console import install_console
from app.application.reporting import Reporting
from app.bootstrap import _LocalOnlyMiddleware
from app.config import Settings
from app.domain import DailyNote, build_daily_report_row, calendar_day_hours, summarize_punches
from app.infrastructure.export import export_daily_report_xlsx
from app.infrastructure.repository import Repository


IST = ZoneInfo("Asia/Kolkata")


def _t(hour: int, minute: int, day: int = 16) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=IST)


class DailyReportDomainTests(TestCase):
    def test_sample_bands_and_durations(self):
        # Needs Attention (< 7:45) with Permission & Remarks
        row_needs = build_daily_report_row(
            member_id="d1:1",
            report_date=date(2026, 12, 16),
            code="1",
            employee_name="Aaron Jothi",
            department="Engineering",
            device_id="d1",
            device_name="Main",
            punches=[(_t(10, 41), 0), (_t(13, 0), 1), (_t(13, 51), 0), (_t(18, 55), 1)],
            verified_direction=False,
            note=DailyNote(attendance_status="Permission", remarks="Permission - 1 hour Evening"),
        )
        self.assertEqual(row_needs["date"], "16-12-2026")
        self.assertEqual(row_needs["punch_in"], "10:41")
        self.assertEqual(row_needs["punch_out"], "18:55")
        self.assertEqual(row_needs["gross_duration"], "8:14")
        self.assertEqual(row_needs["break_duration"], "0:51")
        self.assertEqual(row_needs["surplus"], "0:00")
        self.assertEqual(row_needs["shortfall"], "0:22")
        self.assertEqual(row_needs["net_duration"], "7:23")
        self.assertEqual(row_needs["working_hour_status"], "Needs Attention")
        self.assertEqual(row_needs["attendance_status"], "Permission")
        self.assertEqual(row_needs["remarks"], "Permission - 1 hour Evening")
        self.assertEqual(row_needs["punch_status"], "Complete")
        self.assertEqual(row_needs["band"], "needs_attention")

        # Meets Expectations (7:45 - 8:15)
        row_meets = build_daily_report_row(
            member_id="d1:2",
            report_date=date(2026, 12, 16),
            code="2",
            employee_name="Akshaya V",
            department="",
            device_id="d1",
            device_name="Main",
            punches=[(_t(9, 45), 0), (_t(13, 0), 1), (_t(14, 1), 0), (_t(18, 58), 1)],
            verified_direction=True,
        )
        self.assertEqual(row_meets["gross_duration"], "9:13")
        self.assertEqual(row_meets["break_duration"], "1:01")
        self.assertEqual(row_meets["net_duration"], "8:12")
        self.assertEqual(row_meets["surplus"], "0:00")
        self.assertEqual(row_meets["shortfall"], "0:00")
        self.assertEqual(row_meets["working_hour_status"], "Meets Expectations")
        self.assertEqual(row_meets["band"], "meets")
        self.assertEqual(row_meets["punch_status"], "Complete")

        # Exceeds Expectations (> 8:15)
        row_exceeds = build_daily_report_row(
            member_id="d1:3",
            report_date=date(2026, 12, 16),
            code="3",
            employee_name="Aswin",
            department="",
            device_id="d1",
            device_name="Main",
            punches=[(_t(9, 56), 0), (_t(13, 0), 1), (_t(13, 53), 0), (_t(20, 30), 1)],
            verified_direction=False,
        )
        self.assertEqual(row_exceeds["gross_duration"], "10:34")
        self.assertEqual(row_exceeds["break_duration"], "0:53")
        self.assertEqual(row_exceeds["net_duration"], "9:41")
        self.assertEqual(row_exceeds["surplus"], "1:26")
        self.assertEqual(row_exceeds["shortfall"], "0:00")
        self.assertEqual(row_exceeds["working_hour_status"], "Exceeds Expectations")
        self.assertEqual(row_exceeds["band"], "exceeds")

    def test_leave_wfh_and_incomplete_punches(self):
        row_absent = build_daily_report_row(
            member_id="d1:19",
            report_date=date(2026, 12, 16),
            code="19",
            employee_name="Absent Emp",
            department="",
            device_id="d1",
            device_name="Main",
            punches=[],
            verified_direction=False,
        )
        self.assertEqual(row_absent["punch_in"], "-")
        self.assertEqual(row_absent["punch_out"], "-")
        self.assertEqual(row_absent["gross_duration"], "-")
        self.assertEqual(row_absent["break_duration"], "-")
        self.assertEqual(row_absent["surplus"], "-")
        self.assertEqual(row_absent["shortfall"], "-")
        self.assertEqual(row_absent["net_duration"], "-")
        self.assertEqual(row_absent["working_hour_status"], "-")
        self.assertEqual(row_absent["attendance_status"], "Absent")
        self.assertEqual(row_absent["punch_status"], "-")
        self.assertEqual(row_absent["band"], "absent")

        row_leave = build_daily_report_row(
            member_id="d1:18",
            report_date=date(2026, 12, 16),
            code="18",
            employee_name="Pooja Dhandapani",
            department="",
            device_id="d1",
            device_name="Main",
            punches=[],
            verified_direction=False,
            note=DailyNote(attendance_status="Leave"),
        )
        self.assertEqual(row_leave["punch_in"], "-")
        self.assertEqual(row_leave["punch_out"], "-")
        self.assertEqual(row_leave["shortfall"], "-")
        self.assertEqual(row_leave["working_hour_status"], "-")
        self.assertEqual(row_leave["attendance_status"], "Leave")
        self.assertEqual(row_leave["punch_status"], "-")
        self.assertEqual(row_leave["band"], "absent")

        row_wfh = build_daily_report_row(
            member_id="d1:21",
            report_date=date(2026, 12, 16),
            code="21",
            employee_name="Ramakrishna P",
            department="",
            device_id="d1",
            device_name="Main",
            punches=[],
            verified_direction=False,
            note=DailyNote(attendance_status="WFH"),
        )
        self.assertEqual(row_wfh["working_hour_status"], "Redmine")
        self.assertEqual(row_wfh["attendance_status"], "WFH")
        self.assertEqual(row_wfh["punch_status"], "-")
        self.assertEqual(row_wfh["net_duration"], "8:00")
        self.assertEqual(row_wfh["gross_duration"], "8:00")
        self.assertEqual(row_wfh["band"], "absent")

    def test_calendar_day_hours_and_wfh_credit(self):
        self.assertEqual(calendar_day_hours([], verified_direction=False), (None, ""))
        self.assertEqual(
            calendar_day_hours([], verified_direction=False, attendance_status="WFH"),
            (480, "8:00"),
        )
        self.assertEqual(
            calendar_day_hours(
                [(_t(9, 45), 0), (_t(13, 0), 1), (_t(14, 1), 0), (_t(18, 58), 1)],
                verified_direction=True,
            ),
            (8 * 60 + 12, "8:12"),
        )
        self.assertEqual(
            calendar_day_hours(
                [(_t(10, 0), 0), (_t(13, 0), 1)],
                verified_direction=True,
                attendance_status="WFH",
            ),
            (480, "8:00"),
        )
        self.assertEqual(
            calendar_day_hours(
                [(_t(9, 30), 0)],
                verified_direction=True,
                current_time=None,
            ),
            (None, ""),
        )
        self.assertEqual(
            calendar_day_hours(
                [(_t(9, 30), 0)],
                verified_direction=True,
                attendance_status="WFH",
                current_time=None,
            ),
            (480, "8:00"),
        )

        # Odd punch count or unpaired verified direction marks Incomplete
        odd = summarize_punches([(_t(8, 57), 0), (_t(13, 0), 1), (_t(18, 8), 1)], verified_direction=False)
        self.assertEqual(odd.punch_status, "Incomplete")
        self.assertTrue(odd.is_in)
        bad_dir = summarize_punches([(_t(8, 57), 0), (_t(13, 0), 0), (_t(18, 8), 1), (_t(18, 10), 1)], verified_direction=True)
        self.assertEqual(bad_dir.punch_status, "Incomplete")
        self.assertFalse(bad_dir.is_in)

    def test_in_progress_employees_calculate_with_current_time(self):
        now = _t(18, 50)
        # Single punch IN -> uses current_time
        single_in = build_daily_report_row(
            member_id="d1:10",
            report_date=date(2026, 12, 16),
            code="10",
            employee_name="Ayshadir",
            department="",
            device_id="d1",
            device_name="Main",
            punches=[(_t(10, 37), 0)],
            verified_direction=False,
            current_time=now,
        )
        self.assertTrue(single_in["is_in"])
        self.assertEqual(single_in["punch_in"], "10:37")
        self.assertEqual(single_in["punch_out"], "-")
        self.assertEqual(single_in["gross_duration"], "8:13")
        self.assertEqual(single_in["break_duration"], "0:00")
        self.assertEqual(single_in["net_duration"], "8:13")
        self.assertEqual(single_in["working_hour_status"], "Meets Expectations")
        self.assertEqual(single_in["punch_status"], "Incomplete")

        # Odd multiple punches (still IN after break) -> uses current_time
        odd_in = build_daily_report_row(
            member_id="d1:6",
            report_date=date(2026, 12, 16),
            code="6",
            employee_name="Akshayavasudevan",
            department="",
            device_id="d1",
            device_name="Main",
            punches=[(_t(9, 40), 0), (_t(13, 38), 1), (_t(14, 34), 0)],
            verified_direction=False,
            current_time=now,
        )
        self.assertTrue(odd_in["is_in"])
        self.assertEqual(odd_in["punch_in"], "09:40")
        self.assertEqual(odd_in["punch_out"], "-")
        self.assertEqual(odd_in["gross_duration"], "9:10")
        self.assertEqual(odd_in["break_duration"], "0:56")
        self.assertEqual(odd_in["net_duration"], "8:14")
        self.assertEqual(odd_in["working_hour_status"], "Meets Expectations")

        # Verified direction open IN -> uses current_time
        verified_in = summarize_punches(
            [(_t(9, 40), 0), (_t(13, 38), 1), (_t(14, 34), 0)],
            verified_direction=True,
            current_time=now,
        )
        self.assertTrue(verified_in.is_in)
        self.assertEqual(verified_in.punch_out, "-")
        self.assertEqual(verified_in.gross_minutes, 9 * 60 + 10)
        self.assertEqual(verified_in.net_minutes, 8 * 60 + 14)

        # Different date must ignore current_time
        past_single = summarize_punches(
            [(_t(10, 37, day=15), 0)],
            verified_direction=False,
            current_time=now,
        )
        self.assertTrue(past_single.is_in)
        self.assertEqual(past_single.gross_minutes, 0)
        self.assertEqual(past_single.net_minutes, 0)

    def test_past_missing_out_and_leading_out_punches(self):
        # Past date ending in an unclosed IN punch must not treat that IN as punch_out
        past_open_verified = summarize_punches(
            [(_t(10, 41), 0), (_t(13, 11), 1), (_t(14, 16), 0), (_t(16, 45), 1), (_t(17, 7), 0)],
            verified_direction=True,
            current_time=None,
        )
        self.assertTrue(past_open_verified.is_in)
        self.assertEqual(past_open_verified.punch_in, "10:41")
        self.assertEqual(past_open_verified.punch_out, "-")
        self.assertEqual(past_open_verified.gross_minutes, 6 * 60 + 4)
        self.assertEqual(past_open_verified.break_minutes, 65)
        self.assertEqual(past_open_verified.net_minutes, 4 * 60 + 59)
        self.assertEqual(past_open_verified.punch_status, "Incomplete")

        past_open_unverified = summarize_punches(
            [(_t(10, 41), None), (_t(13, 11), None), (_t(14, 16), None), (_t(16, 45), None), (_t(17, 7), None)],
            verified_direction=False,
            current_time=None,
        )
        self.assertTrue(past_open_unverified.is_in)
        self.assertEqual(past_open_unverified.punch_in, "10:41")
        self.assertEqual(past_open_unverified.punch_out, "-")
        self.assertEqual(past_open_unverified.gross_minutes, 6 * 60 + 4)
        self.assertEqual(past_open_unverified.break_minutes, 65)
        self.assertEqual(past_open_unverified.net_minutes, 4 * 60 + 59)
        self.assertEqual(past_open_unverified.punch_status, "Incomplete")

        # Leading OUT punch (e.g. midnight checkout) must not become punch_in or inflate break
        leading_out = summarize_punches(
            [(_t(0, 11), 1), (_t(11, 27), 0), (_t(14, 6), 1), (_t(14, 46), 0), (_t(15, 13), 1), (_t(15, 14), 0)],
            verified_direction=True,
            current_time=_t(20, 0),
        )
        self.assertTrue(leading_out.is_in)
        self.assertEqual(leading_out.punch_in, "11:27")
        self.assertEqual(leading_out.punch_out, "-")
        self.assertEqual(leading_out.gross_minutes, 8 * 60 + 33)
        self.assertEqual(leading_out.break_minutes, 41)
        self.assertEqual(leading_out.net_minutes, 7 * 60 + 52)
        self.assertEqual(leading_out.punch_status, "Incomplete")

        only_out = summarize_punches([(_t(17, 33), 1)], verified_direction=True)
        self.assertFalse(only_out.is_in)
        self.assertEqual(only_out.punch_in, "-")
        self.assertEqual(only_out.punch_out, "17:33")
        self.assertEqual(only_out.gross_minutes, 0)
        self.assertEqual(only_out.net_minutes, 0)
        self.assertEqual(only_out.punch_status, "Incomplete")

    def test_past_missed_punch_out_clears_report_calculations(self):
        # Past date with missed punch-out must show '-' instead of 'In now' or partial shortfall/status
        past_missed = build_daily_report_row(
            member_id="d1:87",
            report_date=date(2026, 12, 16),
            code="87",
            employee_name="Mugesh",
            department="Dev",
            device_id="d1",
            device_name="Main",
            punches=[
                (_t(9, 52), 0), (_t(11, 33), 1),
                (_t(11, 40), 0), (_t(13, 53), 1),
                (_t(14, 55), 0), (_t(16, 31), 1),
                (_t(16, 45), 0),
            ],
            verified_direction=True,
            current_time=None,
        )
        self.assertFalse(past_missed["is_in"])
        self.assertTrue(past_missed["missed_out"])
        self.assertEqual(past_missed["punch_in"], "09:52")
        self.assertEqual(past_missed["punch_out"], "-")
        self.assertEqual(past_missed["gross_duration"], "-")
        self.assertEqual(past_missed["break_duration"], "-")
        self.assertEqual(past_missed["surplus"], "-")
        self.assertEqual(past_missed["shortfall"], "-")
        self.assertEqual(past_missed["net_duration"], "-")
        self.assertEqual(past_missed["working_hour_status"], "-")
        self.assertEqual(past_missed["band"], "missed_out")
        self.assertEqual(past_missed["punch_status"], "Incomplete")

        # Today with current_time keeps live in-progress calculation
        live_today = build_daily_report_row(
            member_id="d1:87",
            report_date=date(2026, 12, 16),
            code="87",
            employee_name="Mugesh",
            department="Dev",
            device_id="d1",
            device_name="Main",
            punches=[(_t(9, 52), 0), (_t(11, 33), 1), (_t(11, 40), 0)],
            verified_direction=True,
            current_time=_t(15, 0),
        )
        self.assertTrue(live_today["is_in"])
        self.assertFalse(live_today["missed_out"])
        self.assertEqual(live_today["gross_duration"], "5:08")
        self.assertEqual(live_today["net_duration"], "5:01")
        self.assertEqual(live_today["band"], "needs_attention")

    def test_totals_activity_and_presence_apply_adjustments_and_full_counts(self):
        class FakeCursor(list):
            def sort(self, field, direction=1):
                reverse = direction == -1
                return FakeCursor(sorted(self, key=lambda d: d.get(field), reverse=reverse))

        class FakeCollection:
            def __init__(self, docs):
                self.docs = docs

            def count_documents(self, query, **_kwargs):
                return len(self.find(query))

            def aggregate(self, stages):
                if len(stages) == 1 and "$group" in stages[0]:
                    field = stages[0]["$group"]["_id"].lstrip("$")
                    counts: dict[str, int] = {}
                    for doc in self.docs:
                        key = doc.get(field)
                        if key:
                            counts[key] = counts.get(key, 0) + 1
                    return [{"_id": k, "n": v} for k, v in counts.items()]
                return []

            def find(self, query=None, _projection=None):
                query = query or {}
                out = []
                for doc in self.docs:
                    if "$gte" in query.get("occurred_at", {}):
                        rng = query["occurred_at"]
                        if not (rng["$gte"] <= doc["occurred_at"] < rng["$lt"]):
                            continue
                    if "$gte" in query.get("corrected_at", {}):
                        rng = query["corrected_at"]
                        if not (rng["$gte"] <= doc["corrected_at"] < rng["$lt"]):
                            continue
                    if "$in" in query.get("_id", {}):
                        if doc["_id"] not in query["_id"]["$in"]:
                            continue
                    if "$in" in query.get("event_id", {}):
                        if doc["event_id"] not in query["event_id"]["$in"]:
                            continue
                    if "device_id" in query and doc.get("device_id") != query["device_id"]:
                        continue
                    out.append(dict(doc))
                return FakeCursor(out)

        # Build 105 punches on Dec 16 (exceeding the old 100-row dashboard history cap)
        # plus 1 punch on Dec 15 moved into Dec 16 via punch_adjustments,
        # and 1 punch on Dec 16 moved out to Dec 15 via punch_adjustments.
        punches = [
            {
                "_id": f"e{i:03d}",
                "device_id": "d1",
                "employee_code": f"{(i % 5) + 1}",
                "occurred_at": _t(9 + (i % 8), i % 60, day=16),
                "raw_punch": i % 2,
            }
            for i in range(105)
        ]
        punches.append({
            "_id": "moved_in",
            "device_id": "d1",
            "employee_code": "99",
            "occurred_at": _t(18, 0, day=15),
            "raw_punch": 0,
        })
        punches.append({
            "_id": "moved_out",
            "device_id": "d1",
            "employee_code": "98",
            "occurred_at": _t(10, 0, day=16),
            "raw_punch": 0,
        })
        adjustments = [
            {"_id": "a1", "event_id": "moved_in", "corrected_at": _t(10, 30, day=16)},
            {"_id": "a2", "event_id": "moved_out", "corrected_at": _t(18, 0, day=15)},
        ]
        employees = [
            {"_id": f"d1:{i}", "device": "d1", "code": str(i), "machine_name": f"Emp {i}"}
            for i in range(1, 7)
        ]
        db = SimpleNamespace(
            punches=FakeCollection(punches),
            punch_adjustments=FakeCollection(adjustments),
            employees=FakeCollection(employees),
            daily_notes=FakeCollection([]),
        )
        repo = Repository(db)
        devices = {"d1": {"id": "d1", "name": "Main", "verified_direction": True}}
        start = datetime(2026, 12, 16, 0, 0, tzinfo=IST)

        totals = repo.totals(start, devices)
        # 105 base punches on Dec 16 + moved_in (from Dec 15) = 106 (moved_out excluded);
        # employees = 6 profiled (1 absent) + unprofiled "99" = 7
        self.assertEqual(totals["punches"], 106)
        self.assertEqual(totals["people"], 6)
        self.assertEqual(totals["employees"], 7)

        activity = repo.dashboard_activity(start, devices)
        self.assertEqual(activity["punches"], 106)
        self.assertEqual(activity["stored_punches"], 107)
        self.assertEqual(activity["corrections"], 1)
        self.assertEqual(activity["directions"]["in"] + activity["directions"]["out"], 106)
        self.assertEqual(activity["by_device"], [{"device": "Main", "count": 106}])
        self.assertEqual(sum(activity["hourly"]), 106)

        self.assertEqual(repo.all_device_record_counts(), {"d1": (6, 107)})

        reporting = Reporting(repo, IST)
        day_counts = reporting.history_counts(
            start=date(2026, 12, 16), end=date(2026, 12, 16), device="", search="",
            department="", punch=None, employee="", order="desc", live=False,
        )
        self.assertEqual(day_counts, {"total": 106, "stored_total": 107})
        all_counts = reporting.history_counts(
            start=None, end=None, device="", search="",
            department="", punch=None, employee="", order="desc", live=False, all_dates=True,
        )
        self.assertEqual(all_counts, {"total": 107, "stored_total": 107})

        presence = repo.daily_presence(start, devices)
        self.assertEqual(presence["summary"]["enrolled"], 7)
        self.assertEqual(presence["summary"]["present"], 6)
        self.assertEqual(presence["summary"]["absent"], 1)
        self.assertEqual(sum(r["punches"] for r in presence["rows"]), 106)

        report = repo.daily_report(start, start + (datetime(2026, 12, 17, tzinfo=IST) - datetime(2026, 12, 16, tzinfo=IST)), date(2026, 12, 16), IST, devices)
        rs = report["summary"]
        self.assertEqual(rs["total"], 7)
        self.assertEqual(rs["punched"], 6)
        self.assertEqual(rs["absent"], 1)
        self.assertEqual(rs["total_punches"], 106)
        self.assertEqual(rs["meets"] + rs["needs_attention"] + rs["exceeds"] + rs["missed_out"], 6)
        self.assertEqual(rs["complete"] + rs["incomplete"], 6)


class DailyReportExcelAndApiTests(IsolatedAsyncioTestCase):
    def test_excel_generation_contains_styled_workbook(self):
        row = build_daily_report_row(
            member_id="d1:1",
            report_date=date(2026, 12, 16),
            code="1",
            employee_name="Aaron Jothi",
            department="Dev",
            device_id="d1",
            device_name="Main",
            punches=[(_t(10, 41), 0), (_t(13, 0), 1), (_t(13, 51), 0), (_t(18, 55), 1)],
            verified_direction=False,
            note=DailyNote(attendance_status="Permission", remarks="Permission - 1 hour Evening"),
        )
        row["sno"] = 1
        report = {
            "date": "2026-12-16",
            "display_date": "16-12-2026",
            "as_of": "18:50",
            "summary": {"total": 1, "punched": 1, "in_now": 0, "absent": 0, "meets": 0, "needs_attention": 1, "exceeds": 0, "complete": 1, "incomplete": 0},
            "rows": [row],
        }
        payload = b"".join(export_daily_report_xlsx(report))
        self.assertTrue(payload.startswith(b"PK"))
        with ZipFile(BytesIO(payload)) as archive:
            workbook_xml = archive.read("xl/workbook.xml").decode("utf-8")
            strings_xml = archive.read("xl/sharedStrings.xml").decode("utf-8")
        self.assertIn("Attendance (daily)", workbook_xml)
        self.assertIn("Aaron Jothi", strings_xml)
        self.assertIn("7:45 - 8:15 Hours", strings_xml)
        self.assertIn("Needs Attention", strings_xml)
        self.assertIn("Permission - 1 hour Evening", strings_xml)

    async def test_daily_report_and_note_endpoints(self):
        repo = Mock(spec=Repository)
        sample_report = {
            "date": "2026-12-16",
            "display_date": "16-12-2026",
            "as_of": None,
            "summary": {"total": 1, "punched": 1, "in_now": 0, "absent": 0, "meets": 1, "needs_attention": 0, "exceeds": 0, "complete": 1, "incomplete": 0},
            "rows": [
                {
                    **build_daily_report_row(
                        member_id="d1:1",
                        report_date=date(2026, 12, 16),
                        code="1",
                        employee_name="Akshaya V",
                        department="",
                        device_id="d1",
                        device_name="Main",
                        punches=[(_t(9, 45), 0), (_t(13, 0), 1), (_t(14, 1), 0), (_t(18, 58), 1)],
                        verified_direction=False,
                    ),
                    "sno": 1,
                }
            ],
        }
        repo.daily_report.return_value = sample_report
        repo.dashboard_activity.return_value = {
            "punches": 120,
            "stored_punches": 397,
            "corrections": 2,
            "directions": {"in": 61, "out": 59, "unknown": 0},
            "by_device": [{"device": "Main", "count": 120}],
            "hourly": [0] * 24,
        }
        repo.rows.return_value = iter([])
        repo.history_counts.return_value = {"total": 120, "stored_total": 397}
        repo.save_daily_note.return_value = 1

        monitor = SimpleNamespace(
            revision=1,
            stop=Event(),
            backup_requested=Event(),
            healthy=True,
            storage="Ready",
            devices=lambda: {},
            backup_state="No backup yet",
            journal=SimpleNamespace(pending=lambda: 0),
            repo=repo,
            notify=Mock(),
        )

        @asynccontextmanager
        async def lifespan(api: FastAPI):
            api.state.monitor = monitor
            api.state.reporting = Reporting(repo, IST)
            api.state.export_daily = lambda report: (
                __import__("fastapi.responses", fromlist=["StreamingResponse"]).StreamingResponse(
                    export_daily_report_xlsx(report),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="attendance-daily-{report["date"]}.xlsx"'},
                )
            )
            yield

        cfg = Settings()
        app = FastAPI(lifespan=lifespan)
        app.state.shutdown_event = asyncio.Event()
        app.add_middleware(_LocalOnlyMiddleware, slow_ms=cfg.slow_ms)
        install_console(app, cfg)

        await self.enterAsyncContext(app.router.lifespan_context(app))
        client = await self.enterAsyncContext(AsyncClient(
            transport=ASGITransport(app=app), base_url="http://127.0.0.1"
        ))

        res_activity = await client.get("/api/dashboard-activity")
        self.assertEqual(res_activity.status_code, 200)
        self.assertEqual(res_activity.json()["punches"], 120)
        self.assertEqual(res_activity.json()["stored_punches"], 397)

        res_history = await client.get("/api/history?all_dates=true")
        self.assertEqual(res_history.status_code, 200)
        self.assertEqual(res_history.json()["total"], 120)
        self.assertEqual(res_history.json()["stored_total"], 397)
        history_criteria = repo.rows.call_args.args[0]
        self.assertIsNone(history_criteria.begin)
        self.assertIsNone(history_criteria.finish)

        res_json = await client.get("/api/daily-report?date=2026-12-16")
        self.assertEqual(res_json.status_code, 200)
        self.assertEqual(res_json.json()["rows"][0]["employee"], "Akshaya V")

        res_xlsx = await client.get("/api/daily-report?date=2026-12-16&export=xlsx")
        self.assertEqual(res_xlsx.status_code, 200)
        self.assertIn("attendance-daily-2026-12-16.xlsx", res_xlsx.headers["content-disposition"])
        self.assertTrue(res_xlsx.content.startswith(b"PK"))

        res_note = await client.post(
            "/api/local/daily-note",
            headers={"x-eezee-local": "1"},
            json={
                "date": "2026-12-16",
                "member": "d1:1",
                "attendance_status": "Permission",
                "working_hour_status": "",
                "remarks": "1 hour evening",
            },
        )
        self.assertEqual(res_note.status_code, 200)
        repo.save_daily_note.assert_called_once_with(
            "2026-12-16", "d1:1", "Permission", "", "1 hour evening"
        )
        monitor.notify.assert_called_once()
