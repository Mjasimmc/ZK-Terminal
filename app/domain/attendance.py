"""Attendance values and invariants. No database, HTTP or settings imports."""

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import json


def _check_text(**values: str) -> None:
    for name, value in values.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} must be non-empty text")


def _check_time(value: datetime) -> None:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Timestamp requires a UTC offset")


@dataclass(frozen=True, slots=True, kw_only=True)
class OriginalPunch:
    """Source keys must identify individual occurrences within a device."""

    device_id: str
    source_key: str
    employee_code: str
    timestamp_raw: str
    occurred_at: datetime
    raw_punch: int | None = None
    raw_status: int | None = None

    def __post_init__(self) -> None:
        _check_text(device_id=self.device_id, source_key=self.source_key,
                    employee_code=self.employee_code, timestamp_raw=self.timestamp_raw)
        _check_time(self.occurred_at)
        for code in (self.raw_punch, self.raw_status):
            if code is not None and type(code) is not int:
                raise ValueError("Raw hardware codes must be integers or absent")

    @property
    def event_id(self) -> str:
        # Retain the original key encoding so an upgrade cannot duplicate imports.
        key = json.dumps([self.device_id, self.source_key], ensure_ascii=False)
        return sha256(key.encode()).hexdigest()


@dataclass(frozen=True, slots=True, kw_only=True)
class LocalAdjustment:
    event_id: str
    corrected_at: datetime
    reason: str
    operator: str

    def __post_init__(self) -> None:
        _check_text(event_id=self.event_id, reason=self.reason, operator=self.operator)
        _check_time(self.corrected_at)


class IdentityConflict(ValueError):
    """An existing source key was reused for a different event."""
