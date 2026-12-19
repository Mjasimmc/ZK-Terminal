"""Coordinates registered device sessions, reconnection, and live monitoring."""

import logging

from pymongo.errors import PyMongoError

from app.infrastructure import terminal
from app.modules.devices.device_repository import DeviceRepository
from app.modules.discovery.application.device_identification import (
    build_hardware_identity,
    normalize_mac,
    normalize_token,
)
from app.modules.discovery.domain.discovered_device import DeviceStatus

logger = logging.getLogger(__name__)


def connection_status_from_monitor(device: dict) -> str:
    if device.get("retired") or not device.get("enabled", True):
        return DeviceStatus.OFFLINE
    if device.get("conflict"):
        return DeviceStatus.ERROR
    phase = (device.get("phase") or "").lower()
    if device.get("online") is True:
        return DeviceStatus.CONNECTED
    if phase == "retrying" or device.get("retry"):
        return DeviceStatus.RECONNECTING
    if device.get("error"):
        return DeviceStatus.ERROR
    return DeviceStatus.OFFLINE


class ConnectionManager:
    """Bridges MongoDB registered devices with the background Monitor collector."""

    def __init__(self, monitor, repository: DeviceRepository):
        self.monitor = monitor
        self.repository = repository

    def active_monitor_ips(self) -> set[str]:
        """IPs currently under active live monitoring (must not be interrupted by discovery)."""
        ips: set[str] = set()
        for dev in self.monitor.devices().values():
            if not dev.get("retired") and dev.get("enabled", True) and dev.get("ip"):
                ips.add(dev["ip"])
        return ips

    def sync_journal_backfill(self) -> None:
        try:
            self.repository.prepare()
            self.repository.sync_legacy_journal_devices(self.monitor.journal.devices())
        except PyMongoError as exc:
            logger.warning("Could not synchronize device registry (%s)", type(exc).__name__)

    def start_monitoring(self, device_id: str) -> None:
        """Immediately schedule live attendance monitoring and historical punch recovery."""
        self.monitor.request(device_id)
        self.monitor.notify()

    def lookup_registered_match(
        self,
        *,
        manufacturer_device_id: str | None = None,
        manufacturer: str | None = None,
        serial_number: str | None = None,
        hardware_id: str | None = None,
        mac_address: str | None = None,
        serial_verified: bool = False,
    ) -> dict | None:
        """Find an existing registered device matching verified hardware identity across all tenants."""
        identity = build_hardware_identity(
            manufacturer_device_id=manufacturer_device_id,
            manufacturer=manufacturer,
            serial_number=serial_number,
            hardware_id=hardware_id,
            mac_address=mac_address,
            serial_verified=serial_verified,
        )
        if identity.all_keys:
            try:
                match = self.repository.find_by_identity(
                    canonical_id=identity.canonical_id,
                    serial_identity=identity.serial_identity,
                    manufacturer_device_id=identity.manufacturer_device_id,
                    primary_mac=identity.mac_address if identity.mac_is_permanent else None,
                    hardware_keys=identity.all_keys,
                )
                if match:
                    return match
            except PyMongoError:
                pass

        norm_serial = normalize_token(serial_number)
        if norm_serial:
            for item in self.monitor.journal.devices():
                if normalize_token(item.get("serial")) == norm_serial:
                    return {
                        "_id": item["id"],
                        "serial_number": item.get("serial"),
                        "ip_address": item.get("ip"),
                        "port": item.get("port"),
                        "status": "RETIRED" if item.get("retired") else "ACTIVE",
                    }
        return None

    def reconcile_discovered_endpoint(
        self,
        registered_doc: dict,
        *,
        ip_address: str,
        port: int | None,
        network_interface: str | None,
        connection_type: str | None,
        mac_address: str | None,
        serial_verified: bool,
    ) -> None:
        """Update endpoint when a registered device changes IP or switches Wi-Fi/Ethernet."""
        device_id = registered_doc["_id"]
        target_port = port or registered_doc.get("port") or getattr(self.monitor.settings, "device_port", 4370)
        journal_items = self.monitor.devices(device_id)
        journal_item = journal_items.get(device_id)
        if not journal_item or journal_item.get("retired"):
            return

        ip_changed = journal_item.get("ip") != ip_address or int(journal_item.get("port", target_port)) != int(target_port)
        verified = serial_verified
        if ip_changed and not verified and registered_doc.get("serial_number"):
            try:
                stored_pin = self.monitor.journal.secret(device_id)
                probe = terminal.identify_for_discovery(
                    ip_address,
                    port=int(target_port),
                    pin=stored_pin,
                    timeout=2.0,
                )
                verified = bool(
                    probe
                    and probe.get("identity_verified")
                    and normalize_token(probe.get("serial")) == normalize_token(registered_doc.get("serial_number"))
                )
            except Exception:
                verified = False

        if ip_changed and verified:
            try:
                self.monitor.journal.update_endpoint(device_id, ip_address, int(target_port))
                self.repository.update_network_endpoint(
                    device_id,
                    ip_address=ip_address,
                    port=int(target_port),
                    network_interface=network_interface,
                    connection_type=connection_type,
                    mac_address=mac_address,
                )
                logger.info("Updated endpoint for registered device %s to %s:%s", device_id, ip_address, target_port)
                self.start_monitoring(device_id)
            except Exception as exc:
                logger.warning("Failed updating endpoint for %s (%s)", device_id, type(exc).__name__)
        elif normalize_mac(mac_address):
            try:
                self.repository.update_network_endpoint(
                    device_id,
                    ip_address=journal_item.get("ip", ip_address),
                    port=int(journal_item.get("port", target_port)),
                    network_interface=network_interface,
                    connection_type=connection_type,
                    mac_address=mac_address,
                )
            except PyMongoError:
                pass

    def runtime_status_by_id(self) -> dict[str, dict]:
        live_map = self.monitor.devices()
        result: dict[str, dict] = {}
        for key, item in live_map.items():
            result[key] = {
                "connection_status": connection_status_from_monitor(item),
                "online": item.get("online"),
                "phase": item.get("phase"),
                "error": item.get("error"),
                "retired": bool(item.get("retired")),
                "enabled": bool(item.get("enabled", True)),
                "ip": item.get("ip"),
                "port": item.get("port"),
                "serial": item.get("serial"),
                "name": item.get("name"),
                "communication": item.get("communication"),
                "last_sync": item.get("last_sync"),
            }
        return result
