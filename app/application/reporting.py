"""Reporting calendar and page selection shared by HTTP and exports."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo


@dataclass(frozen=True, slots=True)
class HistoryFilter:
    begin: datetime | None
    finish: datetime | None
    device: str
    search: str
    department: str
    punch: int | None
    employee: str
    ascending: bool
    live: bool
    after: datetime | None
    key: str


class Reports(Protocol):
    def rows(self, criteria: HistoryFilter, devices: dict, limit: int) -> Iterator[dict]: ...
    def totals(self, start: datetime, devices: dict) -> dict: ...
    def dashboard_activity(self, start: datetime, devices: dict) -> dict: ...
    def daily_presence(self, start: datetime, devices: dict) -> dict: ...
    def daily_report(
        self,
        start: datetime,
        end: datetime,
        report_date: date,
        timezone: ZoneInfo,
        devices: dict,
        *,
        department: str = "",
        search: str = "",
        device: str = "",
        current_time: datetime | None = None,
    ) -> dict: ...


@dataclass(frozen=True, slots=True)
class Reporting:
    records: Reports
    timezone: ZoneInfo

    def today(self, devices: dict) -> dict:
        day = datetime.now(self.timezone).date()
        return self.records.totals(datetime.combine(day, time.min, self.timezone), devices)

    def today_activity(self, devices: dict) -> dict:
        day = datetime.now(self.timezone).date()
        return self.records.dashboard_activity(datetime.combine(day, time.min, self.timezone), devices)

    def presence(self, devices: dict) -> dict:
        day = datetime.now(self.timezone).date()
        return self.records.daily_presence(datetime.combine(day, time.min, self.timezone), devices)

    def daily_report(
        self,
        devices: dict,
        *,
        report_date: date | None = None,
        department: str = "",
        search: str = "",
        device: str = "",
    ) -> dict:
        now = datetime.now(self.timezone)
        day = report_date or now.date()
        if day == date.max or day.year < 1900:
            raise ValueError("Invalid report date")
        start = datetime.combine(day, time.min, self.timezone)
        end = datetime.combine(day + timedelta(days=1), time.min, self.timezone)
        current_time = now if day == now.date() else None
        return self.records.daily_report(
            start,
            end,
            day,
            self.timezone,
            devices,
            department=department.strip(),
            search=search.strip(),
            device=device,
            current_time=current_time,
        )

    def history(self, devices: dict, *, start: date | None, end: date | None,
                device: str, search: str, department: str, punch: int | None, employee: str,
                order: str, live: bool, after: datetime | None, key: str,
                limit: int, export: bool) -> Iterator[dict]:
        first = start or datetime.now(self.timezone).date()
        last = end or first
        if first > last or last == date.max or first.year < 1900:
            raise ValueError("Invalid date range")
        apply_dates = (not live) or (start is not None) or (end is not None)
        criteria = HistoryFilter(
            datetime.combine(first, time.min, self.timezone) if apply_dates else None,
            datetime.combine(last + timedelta(days=1), time.min, self.timezone) if apply_dates else None,
            device, search.strip(), department, punch, employee, order == "asc",
            live, None if export else after, key,
        )
        return self.records.rows(criteria, devices, 0 if export else limit + 1)
