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
from app.domain import DailyNote, build_daily_report_row, summarize_punches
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
        self.assertEqual(row_leave["shortfall"], "7:45")
        self.assertEqual(row_leave["working_hour_status"], "-")
        self.assertEqual(row_leave["attendance_status"], "Leave")
        self.assertEqual(row_leave["punch_status"], "Incomplete")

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
        self.assertEqual(row_wfh["punch_status"], "Incomplete")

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
