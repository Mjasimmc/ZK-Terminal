from dataclasses import dataclass

from app.application.ports import (
    AdjustmentWriter, AttendanceSource, HistoryReader, OriginalWriter,
    RecentPunch, StorageUnavailable,
)
from app.domain import LocalAdjustment

MAX_RECENT = 100


@dataclass(frozen=True, slots=True)
class AttendanceQueries:
    history: HistoryReader

    def reachable(self) -> bool:
        try:
            self.history.check()
        except StorageUnavailable:
            return False
        return True

    def recent(self, limit: int) -> list[RecentPunch]:
        if not 1 <= limit <= MAX_RECENT:
            raise ValueError("Invalid history limit")
        return self.history.recent(limit)


def collect(source: AttendanceSource, records: OriginalWriter) -> int:
    """Only read the source. Only append to local storage."""
    return sum(records.append_original(punch) for punch in source.read_punches())


def record_adjustment(records: AdjustmentWriter, adjustment: LocalAdjustment) -> None:
    records.append_adjustment(adjustment)


def correct_time(records: AdjustmentWriter, **values) -> None:
    record_adjustment(records, LocalAdjustment(**values))
