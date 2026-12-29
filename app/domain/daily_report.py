"""Pure daily attendance report calculations. No database, HTTP or settings imports."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

MIN_EXPECTED_MINUTES = 7 * 60 + 45  # 7:45
MAX_EXPECTED_MINUTES = 8 * 60 + 15  # 8:15
WFH_DEFAULT_MINUTES = 8 * 60  # 8:00

Band = Literal["meets", "needs_attention", "exceeds", "missed_out", "absent"]
PunchStatus = Literal["Complete", "Incomplete", "-"]

ALLOWED_ATTENDANCE_STATUSES = (
    "Present",
    "Permission",
    "Half Present",
    "Leave",
    "Holiday",
    "WFH",
    "Absent",
)


def format_duration(minutes: int) -> str:
    """Format non-negative minutes as H:MM (e.g. 0:00, 7:45, 10:34)."""
    safe = max(0, minutes)
    return f"{safe // 60}:{safe % 60:02d}"


def format_clock(moment: datetime) -> str:
    """Format a localized timestamp as HH:MM."""
    return f"{moment.hour:02d}:{moment.minute:02d}"


@dataclass(frozen=True, slots=True)
class DailyNote:
    attendance_status: str = ""
    working_hour_status: str = ""
    remarks: str = ""
    permission_start: str = ""
    permission_end: str = ""


@dataclass(frozen=True, slots=True)
class PunchMetrics:
    punch_in: str
    punch_out: str
    gross_minutes: int
    break_minutes: int
    net_minutes: int
    punch_status: PunchStatus
    is_in: bool = False


def summarize_punches(
    punches: Sequence[tuple[datetime, int | None]],
    *,
    verified_direction: bool,
    current_time: datetime | None = None,
) -> PunchMetrics:
    """Compute in/out times, gross/break/net durations, and completeness for one day's sorted punches."""
    if not punches:
        return PunchMetrics(
            punch_in="-",
            punch_out="-",
            gross_minutes=0,
            break_minutes=0,
            net_minutes=0,
            punch_status="-",
            is_in=False,
        )

    minutes = [dt.hour * 60 + dt.minute for dt, _ in punches]
    first_dt, _ = punches[0]
    last_dt, last_code = punches[-1]
    now_minute: int | None = None
    if current_time is not None and current_time.date() == first_dt.date():
        now_minute = max(minutes[-1], current_time.hour * 60 + current_time.minute)

    if verified_direction:
        codes = [code for _, code in punches]
        clean_pairs = (
            len(punches) >= 2
            and len(punches) % 2 == 0
            and all(code == (idx % 2) for idx, code in enumerate(codes))
        )
        first_in_idx = next((idx for idx, code in enumerate(codes) if code == 0), None)
        is_in = last_code == 0

        if first_in_idx is None:
            punch_in = "-"
            punch_out = format_clock(last_dt) if last_code == 1 else "-"
            gross_minutes = 0
            break_minutes = 0
        else:
            punch_in = format_clock(punches[first_in_idx][0])
            last_out_idx = next(
                (idx for idx in range(len(codes) - 1, first_in_idx, -1) if codes[idx] == 1),
                None,
            )

            if is_in and now_minute is not None:
                punch_out = "-"
                end_idx = len(punches) - 1
                end_minute = now_minute
            elif last_out_idx is not None:
                punch_out = "-" if is_in else format_clock(punches[last_out_idx][0])
                end_idx = last_out_idx
                end_minute = minutes[last_out_idx]
            else:
                punch_out = "-"
                end_idx = first_in_idx
                end_minute = minutes[first_in_idx]

            break_minutes = 0
            last_out_minute: int | None = None
            for minute, code in zip(
                minutes[first_in_idx : end_idx + 1],
                codes[first_in_idx : end_idx + 1],
            ):
                if code == 1:
                    if last_out_minute is None:
                        last_out_minute = minute
                elif code == 0:
                    if last_out_minute is not None:
                        break_minutes += max(0, minute - last_out_minute)
                        last_out_minute = None
                else:
                    last_out_minute = None

            gross_minutes = max(0, end_minute - minutes[first_in_idx])

        punch_status: PunchStatus = "Complete" if clean_pairs else "Incomplete"
    else:
        is_in = len(punches) % 2 == 1
        punch_in = format_clock(first_dt)

        if is_in and now_minute is not None:
            punch_out = "-"
            end_idx = len(punches) - 1
            gross_minutes = max(0, now_minute - minutes[0])
        elif is_in:
            punch_out = "-"
            if len(punches) == 1:
                end_idx = 0
                gross_minutes = 0
            else:
                end_idx = len(punches) - 2
                gross_minutes = max(0, minutes[end_idx] - minutes[0])
        else:
            punch_out = format_clock(last_dt)
            end_idx = len(punches) - 1
            gross_minutes = max(0, minutes[end_idx] - minutes[0])

        break_minutes = sum(
            max(0, minutes[idx + 1] - minutes[idx])
            for idx in range(1, end_idx, 2)
        )

        punch_status = "Complete" if len(punches) % 2 == 0 else "Incomplete"

    net_minutes = max(0, gross_minutes - break_minutes)
    return PunchMetrics(
        punch_in=punch_in,
        punch_out=punch_out,
        gross_minutes=gross_minutes,
        break_minutes=break_minutes,
        net_minutes=net_minutes,
        punch_status=punch_status,
        is_in=is_in,
    )


def build_daily_report_row(
    *,
    member_id: str,
    report_date: date,
    code: str,
    employee_name: str,
    department: str,
    device_id: str,
    device_name: str,
    punches: Sequence[tuple[datetime, int | None]],
    verified_direction: bool,
    note: DailyNote | None = None,
    current_time: datetime | None = None,
) -> dict:
    """Build one daily report row dictionary (without S.No, assigned after sorting)."""
    metrics = summarize_punches(
        punches,
        verified_direction=verified_direction,
        current_time=current_time,
    )
    is_live_today = current_time is not None and current_time.date() == report_date
    missed_out = bool(punches) and metrics.is_in and not is_live_today
    effective_is_in = metrics.is_in and is_live_today
    net = metrics.net_minutes

    if not punches:
        band: Band = "absent"
        default_wh_status = "-"
        if note and note.attendance_status.strip() == "WFH":
            gross_text = format_duration(WFH_DEFAULT_MINUTES)
            break_text = format_duration(0)
            surplus_text = format_duration(0)
            shortfall_text = format_duration(0)
            net_text = format_duration(WFH_DEFAULT_MINUTES)
        else:
            gross_text = "-"
            break_text = "-"
            surplus_text = "-"
            shortfall_text = "-"
            net_text = "-"
    elif missed_out:
        band = "missed_out"
        default_wh_status = "-"
        gross_text = "-"
        break_text = "-"
        surplus_text = "-"
        shortfall_text = "-"
        net_text = "-"
    else:
        if net > MAX_EXPECTED_MINUTES:
            surplus = net - MAX_EXPECTED_MINUTES
            shortfall = 0
            band = "exceeds"
            default_wh_status = "Exceeds Expectations"
        elif net >= MIN_EXPECTED_MINUTES:
            surplus = 0
            shortfall = 0
            band = "meets"
            default_wh_status = "Meets Expectations"
        else:
            surplus = 0
            shortfall = MIN_EXPECTED_MINUTES - net
            band = "needs_attention"
            default_wh_status = "Needs Attention"
        gross_text = format_duration(metrics.gross_minutes)
        break_text = format_duration(metrics.break_minutes)
        surplus_text = format_duration(surplus)
        shortfall_text = format_duration(shortfall)
        net_text = format_duration(net)

    default_att_status = "Present" if punches else "Absent"
    att_status = (note.attendance_status.strip() if note and note.attendance_status.strip() else default_att_status)

    if note and note.working_hour_status.strip():
        wh_status = note.working_hour_status.strip()
    elif missed_out:
        wh_status = "-"
    elif not punches and att_status == "Leave":
        wh_status = "-"
    elif not punches and att_status == "WFH":
        wh_status = "Redmine"
    else:
        wh_status = default_wh_status

    remarks = note.remarks.strip() if note and note.remarks.strip() else ""
    wh_override = note.working_hour_status.strip() if note and note.working_hour_status.strip() else ""

    return {
        "id": member_id,
        "sno": 0,
        "date": report_date.strftime("%d-%m-%Y"),
        "iso_date": report_date.isoformat(),
        "code": code,
        "employee": employee_name or code,
        "department": department,
        "device_id": device_id,
        "device": device_name,
        "punch_in": metrics.punch_in,
        "punch_out": metrics.punch_out,
        "gross_duration": gross_text,
        "break_duration": break_text,
        "surplus": surplus_text,
        "shortfall": shortfall_text,
        "net_duration": net_text,
        "working_hour_status": wh_status,
        "attendance_status": att_status,
        "remarks": remarks,
        "permission_start": note.permission_start if note else "",
        "permission_end": note.permission_end if note else "",
        "punch_status": metrics.punch_status,
        "is_in": effective_is_in,
        "missed_out": missed_out,
        "band": band,
        "punch_count": len(punches),
        "working_hour_override": wh_override,
    }


def calendar_day_hours(
    punches: Sequence[tuple[datetime, int | None]],
    *,
    verified_direction: bool,
    attendance_status: str = "",
    current_time: datetime | None = None,
) -> tuple[int | None, str]:
    """Return (net_minutes, H:MM) for a calendar day, crediting 8:00 for WFH."""
    status = attendance_status.strip()
    if not punches:
        if status == "WFH":
            return WFH_DEFAULT_MINUTES, format_duration(WFH_DEFAULT_MINUTES)
        return None, ""

    metrics = summarize_punches(
        punches,
        verified_direction=verified_direction,
        current_time=current_time,
    )
    is_live_today = current_time is not None and current_time.date() == punches[0][0].date()
    missed_out = metrics.is_in and not is_live_today
    if missed_out:
        if status == "WFH":
            return WFH_DEFAULT_MINUTES, format_duration(WFH_DEFAULT_MINUTES)
        return None, ""

    total_minutes = max(metrics.net_minutes, WFH_DEFAULT_MINUTES) if status == "WFH" else metrics.net_minutes
    return total_minutes, format_duration(total_minutes)
