"""Pydantic schemas for network detection, discovery, and device registration."""

from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _StrictForm(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class VerifyDeviceRequest(_StrictForm):
    discovery_id: str = Field(min_length=1, max_length=120)
    pin: int | None = Field(default=None, ge=0, le=4294967295)


class CreateTenantRequest(_StrictForm):
    name: str = Field(min_length=1, max_length=80)
    code: str | None = Field(default=None, max_length=32)


class RegisterDiscoveredDeviceRequest(_StrictForm):
    discovery_id: str = Field(min_length=1, max_length=120)
    display_name: str = Field(min_length=1, max_length=60)
    location: str = Field(default="", max_length=100)
    tenant_id: str | None = Field(default=None, max_length=64)
    new_tenant_name: str | None = Field(default=None, max_length=80)
    new_tenant_code: str | None = Field(default=None, max_length=32)
    pin: int | None = Field(default=None, ge=0, le=4294967295)
    timezone: str | None = Field(default=None, max_length=64)
    verified_direction: bool = False

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        try:
            ZoneInfo(value)
        except (KeyError, ValueError):
            raise ValueError("Unknown IANA timezone") from None
        return value


class ReassignDeviceRequest(_StrictForm):
    tenant_id: str = Field(min_length=1, max_length=64)
    operator: str = Field(min_length=1, max_length=80)
    reason: str = Field(min_length=1, max_length=300)
