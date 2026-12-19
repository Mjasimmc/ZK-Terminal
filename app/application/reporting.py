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
    def daily_presence(self, start: datetime, devices: dict) -> dict: ...


@dataclass(frozen=True, slots=True)
class Reporting:
    records: Reports
    timezone: ZoneInfo

    def today(self, devices: dict) -> dict:
        day = datetime.now(self.timezone).date()
        return self.records.totals(datetime.combine(day, time.min, self.timezone), devices)

    def presence(self, devices: dict) -> dict:
        day = datetime.now(self.timezone).date()
        return self.records.daily_presence(datetime.combine(day, time.min, self.timezone), devices)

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
