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
    def history_counts(self, criteria: HistoryFilter) -> dict[str, int]: ...
    def totals(self, start: datetime, devices: dict) -> dict: ...
    def dashboard_activity(self, start: datetime, devices: dict) -> dict: ...
    def daily_presence(self, start: datetime, devices: dict) -> dict: ...
    def attendance_calendar(self, start: datetime, end: datetime, employee: str, devices: dict) -> dict: ...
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

    def attendance_calendar(self, devices: dict, month: date, employee: str) -> dict:
        if month.year < 1900 or month.year >= 9999:
            raise ValueError("Invalid calendar month")
        first = month.replace(day=1)
        following = (first + timedelta(days=31)).replace(day=1)
        return self.records.attendance_calendar(
            datetime.combine(first, time.min, self.timezone),
            datetime.combine(following, time.min, self.timezone),
            employee,
            devices,
        )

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

    def _history_criteria(
        self,
        *,
        start: date | None,
        end: date | None,
        device: str,
        search: str,
        department: str,
        punch: int | None,
        employee: str,
        order: str,
        live: bool,
        after: datetime | None,
        key: str,
        export: bool,
        all_dates: bool = False,
    ) -> HistoryFilter:
        if all_dates and start is None and end is None:
            begin = finish = None
        else:
            first = start or datetime.now(self.timezone).date()
            last = end or first
            if first > last or last == date.max or first.year < 1900:
                raise ValueError("Invalid date range")
            apply_dates = (not live) or (start is not None) or (end is not None)
            begin = datetime.combine(first, time.min, self.timezone) if apply_dates else None
            finish = datetime.combine(last + timedelta(days=1), time.min, self.timezone) if apply_dates else None
        return HistoryFilter(
            begin,
            finish,
            device,
            search.strip(),
            department,
            punch,
            employee,
            order == "asc",
            live,
            None if export else after,
            key,
        )

    def history(self, devices: dict, *, start: date | None, end: date | None,
                device: str, search: str, department: str, punch: int | None, employee: str,
                order: str, live: bool, after: datetime | None, key: str,
                limit: int, export: bool, all_dates: bool = False) -> Iterator[dict]:
        criteria = self._history_criteria(
            start=start, end=end, device=device, search=search, department=department,
            punch=punch, employee=employee, order=order, live=live, after=after,
            key=key, export=export, all_dates=all_dates,
        )
        return self.records.rows(criteria, devices, 0 if export else limit + 1)

    def history_counts(self, *, start: date | None, end: date | None,
                       device: str, search: str, department: str, punch: int | None, employee: str,
                       order: str, live: bool, all_dates: bool = False) -> dict[str, int]:
        criteria = self._history_criteria(
            start=start, end=end, device=device, search=search, department=department,
            punch=punch, employee=employee, order=order, live=live, after=None,
            key="", export=True, all_dates=all_dates,
        )
        return self.records.history_counts(criteria)
