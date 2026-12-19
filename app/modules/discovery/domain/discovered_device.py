"""Discovery domain models and status definitions."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal


class DeviceStatus(StrEnum):
    DISCOVERING = "DISCOVERING"
    DISCOVERED = "DISCOVERED"
    COMPATIBLE = "COMPATIBLE"
    UNSUPPORTED = "UNSUPPORTED"
    AVAILABLE_TO_REGISTER = "AVAILABLE_TO_REGISTER"
    VERIFYING = "VERIFYING"
    REGISTERING = "REGISTERING"
    REGISTERED = "REGISTERED"
    CONNECTED = "CONNECTED"
    OFFLINE = "OFFLINE"
    RECONNECTING = "RECONNECTING"
    ERROR = "ERROR"


@dataclass(frozen=True, slots=True)
class NetworkInterfaceInfo:
    id: str
    name: str
    description: str
    kind: Literal["ethernet", "wifi", "other"]
    status: Literal["up", "down"]
    ipv4: str | None = None
    prefix_len: int | None = None
    subnet: str | None = None
    gateway: str | None = None
    mac_address: str | None = None
    ssid: str | None = None
    is_physical: bool = True
    if_index: int | None = None


@dataclass(frozen=True, slots=True)
class HardwareIdentity:
    manufacturer_device_id: str | None
    manufacturer: str | None
    serial_number: str | None
    hardware_id: str | None
    mac_address: str | None
    mac_is_permanent: bool
    canonical_id: str | None
    serial_identity: str | None
    identity_source: str | None
    all_keys: tuple[str, ...]
    reliable: bool


@dataclass(slots=True)
class DiscoveredDevice:
    discovery_id: str
    device_name: str
    device_type: str
    ip_address: str
    port: int | None = None
    manufacturer: str | None = None
    model: str | None = None
    mac_address: str | None = None
    serial_number: str | None = None
    manufacturer_device_id: str | None = None
    hardware_id: str | None = None
    network_interface: str = ""
    network_interfaces: list[str] = field(default_factory=list)
    connection_type: Literal["ethernet", "wifi", "unknown"] = "unknown"
    discovery_sources: list[str] = field(default_factory=list)
    auth_required: bool = False
    identity_verified: bool = False
    compatible: bool = False
    compatibility_reason: str | None = None
    discovery_status: str = DeviceStatus.DISCOVERED
    compatibility_status: str = DeviceStatus.UNSUPPORTED
    registration_status: str = DeviceStatus.UNSUPPORTED
    connection_status: str = DeviceStatus.CONNECTED
    registered_device_id: str | None = None
    first_seen: str = ""
    last_seen: str = ""
    error: str | None = None
