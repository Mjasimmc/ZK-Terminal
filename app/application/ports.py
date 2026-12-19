from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from app.domain import LocalAdjustment, OriginalPunch


class StorageUnavailable(Exception):
    """Local records cannot be accessed."""


@dataclass(frozen=True, slots=True)
class RecentPunch:
    employee_code: str
    device_id: str
    timestamp_raw: str


class AttendanceSource(Protocol):
    def read_punches(self) -> Iterable[OriginalPunch]: ...


class OriginalWriter(Protocol):
    def append_original(self, punch: OriginalPunch) -> bool: ...


class AdjustmentWriter(Protocol):
    def append_adjustment(self, adjustment: LocalAdjustment) -> None: ...


class HistoryReader(Protocol):
    def check(self) -> None: ...
    def recent(self, limit: int) -> list[RecentPunch]: ...
