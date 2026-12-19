"""Ephemeral, TTL-expiring in-memory discovery cache with multi-interface deduplication."""

from datetime import UTC, datetime, timedelta
from threading import RLock

from app.modules.discovery.application.device_identification import (
    build_hardware_identity,
    lookup_oui_vendor,
    normalize_mac,
    normalize_token,
)
from app.modules.discovery.domain.discovered_device import DeviceStatus, DiscoveredDevice


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class DiscoveryCache:
    """Short-lived temporary store for discovered network devices.

    Never stores non-registered devices permanently in MongoDB and expires
    stale entries automatically.
    """

    def __init__(self, ttl_seconds: int = 180):
        self.ttl_seconds = ttl_seconds
        self._lock = RLock()
        self._devices: dict[str, DiscoveredDevice] = {}
        self._status: str = DeviceStatus.DISCOVERING
        self._progress: int = 0
        self._stage: str = "Initializing network detection"
        self._warnings: list[str] = []
        self._error: str | None = None
        self._last_updated: str | None = None

    def set_progress(
        self,
        *,
        status: str | None = None,
        progress: int | None = None,
        stage: str | None = None,
        warnings: list[str] | None = None,
        error: str | None = None,
    ) -> None:
        with self._lock:
            if status is not None:
                self._status = status
            if progress is not None:
                self._progress = max(0, min(100, progress))
            if stage is not None:
                self._stage = stage
            if warnings is not None:
                self._warnings = list(dict.fromkeys(warnings))
            if error is not None:
                self._error = error or None
            self._last_updated = _now_iso()

    def mark_all_offline(self, reason: str | None = None) -> None:
        with self._lock:
            for dev in self._devices.values():
                dev.connection_status = DeviceStatus.OFFLINE
                if reason:
                    dev.error = reason
            self._last_updated = _now_iso()

    def purge_stale(self) -> int:
        cutoff = datetime.now(UTC) - timedelta(seconds=self.ttl_seconds)
        removed = 0
        with self._lock:
            stale_keys = []
            for key, dev in self._devices.items():
                try:
                    seen = datetime.fromisoformat(dev.last_seen)
                except ValueError:
                    stale_keys.append(key)
                    continue
                if seen < cutoff:
                    stale_keys.append(key)
            for key in stale_keys:
                del self._devices[key]
                removed += 1
        return removed

    def _find_merge_key(self, raw: dict, identity) -> str:
        if identity.canonical_id:
            for key, existing in self._devices.items():
                existing_id = build_hardware_identity(
                    manufacturer_device_id=existing.manufacturer_device_id,
                    manufacturer=existing.manufacturer,
                    serial_number=existing.serial_number,
                    hardware_id=existing.hardware_id,
                    mac_address=existing.mac_address,
                    serial_verified=existing.identity_verified,
                )
                if existing_id.canonical_id == identity.canonical_id:
                    return key
                if set(existing_id.all_keys) & set(identity.all_keys):
                    return key

        mac = normalize_mac(raw.get("mac_address"))
        if mac:
            for key, existing in self._devices.items():
                if existing.mac_address == mac:
                    return key

        ip = raw["ip_address"]
        for key, existing in self._devices.items():
            if existing.ip_address == ip:
                return key

        if identity.canonical_id:
            return f"hw:{identity.canonical_id[:24]}"
        if mac:
            return f"mac:{mac.replace(':', '')}"
        return f"ip:{ip}"

    def apply_scan_results(self, records: list[dict], *, mark_missing_offline: bool = True) -> None:
        now = _now_iso()
        with self._lock:
            seen_keys: set[str] = set()
            for raw in records:
                ip = raw["ip_address"]
                mac = normalize_mac(raw.get("mac_address"))
                mfg = normalize_token(raw.get("manufacturer")) or lookup_oui_vendor(mac)
                serial = normalize_token(raw.get("serial_number"))
                mfg_dev_id = normalize_token(raw.get("manufacturer_device_id"))
                hw_id = normalize_token(raw.get("hardware_id"))
                serial_verified = bool(raw.get("identity_verified") and serial)

                identity = build_hardware_identity(
                    manufacturer_device_id=mfg_dev_id,
                    manufacturer=mfg,
                    serial_number=serial,
                    hardware_id=hw_id,
                    mac_address=mac,
                    serial_verified=serial_verified,
                )

                key = self._find_merge_key(raw, identity)
                seen_keys.add(key)
                existing = self._devices.get(key)

                iface = raw.get("network_interface") or ""
                src = raw.get("source") or ""
                conn_type = raw.get("connection_type") or "unknown"
                compatible = bool(raw.get("compatible"))
                device_type = raw.get("device_type") or ("Biometric Attendance" if compatible else "Network Device")
                device_name = (
                    normalize_token(raw.get("device_name"))
                    or (existing.device_name if existing and existing.device_name != existing.ip_address else None)
                    or (f"ZK Terminal ({ip})" if compatible else ip)
                )

                if existing:
                    existing.ip_address = ip
                    if raw.get("port"):
                        existing.port = raw["port"]
                    if device_name and (existing.device_name == existing.ip_address or compatible):
                        existing.device_name = device_name
                    if compatible:
                        existing.device_type = "Biometric Attendance"
                        existing.compatible = True
                        existing.compatibility_status = DeviceStatus.COMPATIBLE
                    elif not existing.compatible and device_type != "Network Device":
                        existing.device_type = device_type
                    existing.manufacturer = mfg or existing.manufacturer
                    existing.model = normalize_token(raw.get("model")) or existing.model
                    existing.mac_address = mac or existing.mac_address
                    existing.serial_number = serial or existing.serial_number
                    existing.manufacturer_device_id = mfg_dev_id or existing.manufacturer_device_id
                    existing.hardware_id = hw_id or existing.hardware_id
                    existing.auth_required = bool(raw.get("auth_required", existing.auth_required))
                    existing.identity_verified = bool(raw.get("identity_verified") or existing.identity_verified)
                    if raw.get("compatibility_reason"):
                        existing.compatibility_reason = raw["compatibility_reason"]
                    if iface and iface not in existing.network_interfaces:
                        existing.network_interfaces.append(iface)
                    if iface:
                        existing.network_interface = ", ".join(existing.network_interfaces)
                    if conn_type != "unknown" and existing.connection_type == "unknown":
                        existing.connection_type = conn_type
                    if src and src not in existing.discovery_sources:
                        existing.discovery_sources.append(src)
                    existing.discovery_status = DeviceStatus.DISCOVERED
                    existing.connection_status = DeviceStatus.CONNECTED
                    existing.error = None
                    existing.last_seen = now
                    if existing.compatible and existing.registration_status == DeviceStatus.UNSUPPORTED:
                        existing.registration_status = DeviceStatus.AVAILABLE_TO_REGISTER
                else:
                    ifaces = [iface] if iface else []
                    sources = [src] if src else []
                    self._devices[key] = DiscoveredDevice(
                        discovery_id=key,
                        device_name=device_name,
                        device_type=device_type,
                        ip_address=ip,
                        port=raw.get("port"),
                        manufacturer=mfg,
                        model=normalize_token(raw.get("model")),
                        mac_address=mac,
                        serial_number=serial,
                        manufacturer_device_id=mfg_dev_id,
                        hardware_id=hw_id,
                        network_interface=", ".join(ifaces),
                        network_interfaces=ifaces,
                        connection_type=conn_type,
                        discovery_sources=sources,
                        auth_required=bool(raw.get("auth_required")),
                        identity_verified=bool(raw.get("identity_verified")),
                        compatible=compatible,
                        compatibility_reason=raw.get("compatibility_reason"),
                        discovery_status=DeviceStatus.DISCOVERED,
                        compatibility_status=DeviceStatus.COMPATIBLE if compatible else DeviceStatus.UNSUPPORTED,
                        registration_status=DeviceStatus.AVAILABLE_TO_REGISTER if compatible else DeviceStatus.UNSUPPORTED,
                        connection_status=DeviceStatus.CONNECTED,
                        first_seen=now,
                        last_seen=now,
                    )

            if mark_missing_offline:
                for key, dev in self._devices.items():
                    if key not in seen_keys:
                        dev.connection_status = DeviceStatus.OFFLINE
            self._last_updated = now

        self.purge_stale()

    def get(self, discovery_id: str) -> DiscoveredDevice | None:
        with self._lock:
            return self._devices.get(discovery_id)

    def update_device(self, discovery_id: str, **fields) -> None:
        with self._lock:
            dev = self._devices.get(discovery_id)
            if not dev:
                return
            for k, v in fields.items():
                if hasattr(dev, k):
                    setattr(dev, k, v)
            self._last_updated = _now_iso()

    def snapshot_state(self) -> tuple[dict, list[DiscoveredDevice]]:
        self.purge_stale()
        with self._lock:
            meta = {
                "status": self._status,
                "progress_percent": self._progress,
                "stage": self._stage,
                "warnings": list(self._warnings),
                "error": self._error,
                "last_updated": self._last_updated,
            }
            items = [
                DiscoveredDevice(
                    discovery_id=d.discovery_id,
                    device_name=d.device_name,
                    device_type=d.device_type,
                    ip_address=d.ip_address,
                    port=d.port,
                    manufacturer=d.manufacturer,
                    model=d.model,
                    mac_address=d.mac_address,
                    serial_number=d.serial_number,
                    manufacturer_device_id=d.manufacturer_device_id,
                    hardware_id=d.hardware_id,
                    network_interface=d.network_interface,
                    network_interfaces=list(d.network_interfaces),
                    connection_type=d.connection_type,
                    discovery_sources=list(d.discovery_sources),
                    auth_required=d.auth_required,
                    identity_verified=d.identity_verified,
                    compatible=d.compatible,
                    compatibility_reason=d.compatibility_reason,
                    discovery_status=d.discovery_status,
                    compatibility_status=d.compatibility_status,
                    registration_status=d.registration_status,
                    connection_status=d.connection_status,
                    registered_device_id=d.registered_device_id,
                    first_seen=d.first_seen,
                    last_seen=d.last_seen,
                    error=d.error,
                )
                for d in self._devices.values()
            ]
            return meta, items
