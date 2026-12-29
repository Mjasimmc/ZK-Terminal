"""Local dashboard and configuration. There is no command passthrough."""

import asyncio
from datetime import date, datetime
from ipaddress import IPv4Address, IPv4Network
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.application.attendance import correct_time


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Device(Form):
    name: str = Field(min_length=1, max_length=60)
    ip: str
    port: int = Field(default=4370, ge=1, le=65535)
    pin: int | None = Field(default=None, ge=0, le=4294967295)
    timezone: str
    verified_direction: bool = False
    enabled: bool = True
    id: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")

    @field_validator("ip")
    @classmethod
    def local_network(cls, ip):
        address = IPv4Address(ip)
        if not any(address in IPv4Network(block) for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
            raise ValueError("Use the terminal's private LAN IPv4 address")
        return ip

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (KeyError, ValueError):
            raise ValueError("Unknown IANA timezone") from None
        return value


class Profile(Form):
    id: str = Field(min_length=1, max_length=100)
    name: str = Field(max_length=80)
    department: str = Field(max_length=80)


class BulkDepartment(Form):
    ids: list[str] = Field(min_length=1, max_length=200)
    department: str = Field(max_length=80)


class Correction(Form):
    event_id: str = Field(pattern="^[a-f0-9]{64}$")
    corrected_at: AwareDatetime
    reason: str = Field(min_length=1, max_length=300)
    operator: str = Field(min_length=1, max_length=80)


class DailyNoteForm(Form):
    date: date
    member: str = Field(min_length=1, max_length=160)
    attendance_status: Literal["Present", "Permission", "Half Present", "Leave", "WFH", "Absent", "Holiday"]
    working_hour_status: str = Field(default="", max_length=60)
    remarks: str = Field(default="", max_length=300)
    permission_start: str = Field(default="", pattern=r"^(?:([01]\d|2[0-3]):[0-5]\d)?$")
    permission_end: str = Field(default="", pattern=r"^(?:([01]\d|2[0-3]):[0-5]\d)?$")

    @model_validator(mode="after")
    def validate_permission(self):
        if self.attendance_status == "Permission":
            if not self.permission_start or self.permission_end <= self.permission_start:
                raise ValueError("Enter a start time and a later end time for permission.")
        elif self.permission_start or self.permission_end:
            raise ValueError("Only a permission can have a time range.")
        return self


def install_console(api: FastAPI, config):
    tz = ZoneInfo(config.timezone)

    def monitor():
        return api.state.monitor

    @api.get("/api/events")
    async def events(request: Request):
        shutdown_event = getattr(request.app.state, "shutdown_event", None)

        async def stream():
            revision = -1
            ticks = 0
            try:
                while (
                    not await request.is_disconnected()
                    and not monitor().stop.is_set()
                    and not (shutdown_event is not None and shutdown_event.is_set())
                ):
                    value = monitor().revision
                    if revision != value:
                        revision = value
                        yield f"data: {value}\n\n"
                    elif ticks % 20 == 0:
                        yield ": keepalive\n\n"
                    ticks += 1
                    if shutdown_event is not None:
                        try:
                            await asyncio.wait_for(shutdown_event.wait(), timeout=config.stream_seconds)
                            break
                        except TimeoutError:
                            pass
                    else:
                        await asyncio.sleep(config.stream_seconds)
            except asyncio.CancelledError:
                return

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    @api.get("/api/ready")
    def readiness():
        service = monitor()
        if not service.healthy or service.storage != "Ready":
            raise HTTPException(503, "Storage or background workers unavailable")
        return {"ready": True}

    @api.get("/api/system")
    def system():
        service = monitor()
        devices = service.devices()
        return dict(storage=service.storage, pending=service.journal.pending(),
                    workers=service.healthy, device_port=Device.model_fields["port"].default,
                    devices=list(devices.values()), timezone=config.timezone,
                    today=datetime.now(tz).date(), backup=service.backup_state)

    @api.get("/api/dashboard")
    def dashboard():
        return api.state.reporting.today(monitor().devices())

    @api.get("/api/dashboard-activity")
    def dashboard_activity():
        return api.state.reporting.today_activity(monitor().devices())

    @api.get("/api/today-presence")
    def today_presence():
        return api.state.reporting.presence(monitor().devices())

    @api.get("/api/attendance-calendar")
    def attendance_calendar(month: date, employee: str = Query(min_length=1, max_length=160)):
        try:
            return api.state.reporting.attendance_calendar(monitor().devices(), month, employee)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @api.get("/api/daily-report")
    def daily_report(
        report_date: date | None = Query(None, alias="date"),
        department: str = Query("", max_length=80),
        search: str = Query("", max_length=80),
        device: str = "",
        export: Literal["xlsx"] | None = None,
    ):
        try:
            report = api.state.reporting.daily_report(
                monitor().devices(),
                report_date=report_date,
                department=department,
                search=search,
                device=device,
            )
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        if export == "xlsx":
            return api.state.export_daily(report)
        return report

    @api.post("/api/local/daily-note")
    def save_daily_note(form: DailyNoteForm):
        matched = monitor().repo.save_daily_note(
            form.date.isoformat(),
            form.member,
            form.attendance_status,
            form.working_hour_status,
            form.remarks,
            form.permission_start,
            form.permission_end,
        )
        if not matched:
            raise HTTPException(404, "Employee not found")
        monitor().notify()
        return {"ok": True}

    @api.get("/api/departments")
    def departments():
        return monitor().repo.departments()

    @api.get("/api/sync-history/{device}")
    def sync_history(device: str):
        return monitor().repo.sync_runs(device)

    @api.get("/api/directory")
    def directory(
        search: str = Query("", max_length=80),
        page: int = Query(0, ge=0, le=100000),
        device: str = "",
        department: str = Query("", max_length=80),
    ):
        return monitor().repo.directory(search.strip(), page, device, department.strip())

    @api.post("/api/local/profile")
    def save_profile(profile: Profile):
        if not monitor().repo.profile(profile.id, profile.name, profile.department):
            raise HTTPException(404, "Employee not found")
        monitor().notify()
        return {"ok": True}

    @api.post("/api/local/profiles/department")
    def save_bulk_department(form: BulkDepartment):
        matched = monitor().repo.bulk_department(form.ids, form.department)
        if not matched:
            raise HTTPException(404, "No matching employees found")
        monitor().notify()
        return {"ok": True, "updated": matched}

    @api.post("/api/local/corrections")
    def correction(form: Correction):
        try:
            correct_time(monitor().repo, **form.model_dump())
        except ValueError:
            raise HTTPException(404, "Original record not found") from None
        monitor().notify()
        return {"ok": True}

    @api.get("/api/history")
    def history(start: date | None = None, end: date | None = None, device: str = "",
                search: str = Query("", max_length=80), department: str = Query("", max_length=80),
                employee: str = Query("", max_length=160), punch: int | None = None,
                order: Literal["asc", "desc"] = "desc", live: bool = False, all_dates: bool = False,
                after: AwareDatetime | None = None, key: str = Query("", pattern="^([a-f0-9]{64})?$"),
                limit: int = Query(50, ge=1, le=100), export: Literal["csv", "xlsx"] | None = None):
        try:
            rows = api.state.reporting.history(
                monitor().devices(), start=start, end=end, device=device, search=search,
                department=department, punch=punch, employee=employee, order=order,
                live=live, after=after, key=key, limit=limit, export=bool(export),
                all_dates=all_dates,
            )
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        if export:
            return api.state.export(rows, export)
        items = list(rows)
        counts = api.state.reporting.history_counts(
            start=start, end=end, device=device, search=search,
            department=department, punch=punch, employee=employee, order=order,
            live=live, all_dates=all_dates,
        )
        return {
            "rows": items[:limit],
            "more": len(items) > limit,
            "total": counts["total"],
            "stored_total": counts["stored_total"],
        }

    @api.post("/api/local/connections/{action}")
    def connection(action: Literal["test", "save"], form: Device):
        try:
            result = monitor().configure(form.model_dump(), action == "save")
            if action == "save" and result.get("id"):
                repo = getattr(api.state, "device_repo", None)
                if repo is not None:
                    repo.sync_device_settings(result["id"], form.model_dump(exclude={"id", "pin"}))
            return result
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None

    @api.post("/api/local/monitor/{key}/{action}")
    def manage(key: str, action: Literal["sync", "retire"]):
        try:
            monitor().manage(key, action)
            if action == "retire":
                repo = getattr(api.state, "device_repo", None)
                if repo is not None:
                    repo.set_status(key, "RETIRED")
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        return {"ok": True}

    @api.post("/api/local/backup")
    def request_backup():
        monitor().backup_requested.set()
        return {"ok": True}
