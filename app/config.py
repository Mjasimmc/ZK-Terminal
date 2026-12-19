"""Single configuration source. Neither network binds nor device access are configurable."""

from ipaddress import IPv4Address
import json
import os
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.application.attendance import MAX_RECENT

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "frontend" / "dist"
SETTINGS_FILE = "settings.local.json"
RUNTIME = ROOT / "runtime"
HOST = "127.0.0.1"


class ConfigurationError(ValueError):
    pass


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, validate_default=True)

    server_port: int = Field(default=8010, ge=1024, le=65535)
    mongo_port: int = Field(default=27017, ge=1, le=65535)
    database: str = Field(default="eezee_attendance", pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,62}$")
    timeout_ms: int = Field(default=1500, ge=250, le=15000)
    pool_size: int = Field(default=8, ge=1, le=50)
    recent_limit: int = Field(default=20, ge=1, le=MAX_RECENT)
    log_level: Literal["info", "warning", "error"] = "info"

    timezone: str = "Asia/Kolkata"
    poll_seconds: int = Field(default=5, ge=3, le=120)
    reconcile_minutes: int = Field(default=60, ge=5, le=1440)
    backup_days: int = Field(default=30, ge=1, le=3650)
    pending_batches: int = Field(default=1000, ge=1, le=100000)
    reader_limit: int = Field(default=4, ge=1, le=16)
    retry_max_seconds: int = Field(default=120, ge=5, le=1800)
    health_seconds: int = Field(default=15, ge=2, le=300)
    device_timeout: int = Field(default=5, ge=1, le=30)
    stream_seconds: float = Field(default=0.75, ge=0.25, le=5)
    log_bytes: int = Field(default=2_000_000, ge=100000, le=100000000)
    log_files: int = Field(default=5, ge=1, le=50)
    slow_ms: int = Field(default=1000, ge=100, le=60000)
    daily_backup: bool = True
    lan_ip: str | None = None

    @model_validator(mode="after")
    def validate_local_target(self):
        try:
            ZoneInfo(self.timezone)
        except (ValueError, KeyError):
            raise ValueError("Unknown reporting timezone") from None
        if self.lan_ip is not None:
            try:
                address = IPv4Address(self.lan_ip)
            except ValueError:
                raise ValueError("LAN IP must be a valid IPv4 address") from None
            if not address.is_private or address.is_loopback or address.is_unspecified or address.is_multicast:
                raise ValueError("LAN IP must be a private LAN IPv4 address")
        if self.server_port == self.mongo_port:
            raise ValueError("The API and MongoDB need different ports")
        reserved = os.path.isreserved(self.database) if hasattr(os.path, "isreserved") else Path(self.database).is_reserved()
        if reserved or self.database.lower() in {"admin", "config", "local"}:
            raise ValueError("Choose a dedicated attendance database")
        return self

    @property
    def origin(self) -> str:
        return f"http://{HOST}:{self.server_port}"


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ConfigurationError(f"Duplicate setting {key!r}")
        result[key] = value
    return result


def local_settings_path(root: Path = ROOT) -> Path:
    current = root / "config" / SETTINGS_FILE
    legacy = root / SETTINGS_FILE
    if legacy.exists():
        if current.exists():
            raise ConfigurationError("Two settings files found. Keep only config/settings.local.json.")
        return legacy
    return current


def load_settings(path: Path | None = None) -> Settings:
    if path is None:
        path = local_settings_path()
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return Settings()
    except (OSError, UnicodeError) as error:
        raise ConfigurationError(f"Cannot read {path.name} as UTF-8") from error
    try:
        return Settings.model_validate(json.loads(raw, object_pairs_hook=_unique_keys))
    except json.JSONDecodeError as error:
        raise ConfigurationError(f"{path.name} has invalid JSON at line {error.lineno}") from None
    except ValidationError as error:
        problems = [
            f"{'.'.join(map(str, issue['loc'])) or 'settings'} - {issue['msg']}"
            for issue in error.errors(include_input=False)
        ]
        raise ConfigurationError(f"{path.name} - " + ", ".join(problems)) from None
