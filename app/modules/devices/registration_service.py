"""Click-to-register orchestration with strict hardware identity verification and duplicate prevention."""

from datetime import UTC, datetime
import logging
from threading import Lock

from pymongo.errors import PyMongoError

from app.infrastructure import terminal
from app.modules.devices.connection_manager import ConnectionManager
from app.modules.devices.device_repository import (
    DeviceRepository,
    DuplicateDeviceError,
    TenantNotFoundError,
)
from app.modules.discovery.application.device_identification import (
    build_hardware_identity,
    normalize_mac,
    normalize_token,
)
from app.modules.discovery.domain.discovered_device import DeviceStatus
from app.modules.discovery.infrastructure.discovery_cache import DiscoveryCache

logger = logging.getLogger(__name__)


class VerificationError(ValueError):
    """Raised when physical device identity cannot be verified."""


class RegistrationService:
    """Enforces click-to-register from discovered devices with multi-level duplicate prevention."""

    def __init__(
        self,
        *,
        monitor,
        cache: DiscoveryCache,
        repository: DeviceRepository,
        connection_manager: ConnectionManager,
    ):
        self.monitor = monitor
        self.cache = cache
        self.repository = repository
        self.connection_manager = connection_manager
        self._lock = Lock()

    def verify_device(self, discovery_id: str, pin: int | None = None) -> dict:
        device = self.cache.get(discovery_id)
        if not device:
            raise VerificationError("Discovered device expired or not found. Refresh discovery and try again.")
        if not device.compatible:
            raise VerificationError("Selected device is not a compatible biometric attendance terminal.")

        existing = self.connection_manager.lookup_registered_match(
            manufacturer_device_id=device.manufacturer_device_id,
            manufacturer=device.manufacturer,
            serial_number=device.serial_number,
            hardware_id=device.hardware_id,
            mac_address=device.mac_address,
            serial_verified=device.identity_verified,
        )
        if existing:
            self.cache.update_device(
                discovery_id,
                registration_status=DeviceStatus.REGISTERED,
                registered_device_id=existing["_id"],
            )
            return {
                "discovery_id": discovery_id,
                "verification_status": "ALREADY_REGISTERED",
                "auth_required": False,
                "identity_verified": True,
                "already_registered": True,
                "serial_number": existing.get("serial_number") or device.serial_number,
                "manufacturer": existing.get("manufacturer") or device.manufacturer,
                "model": existing.get("model") or device.model,
                "mac_address": existing.get("primary_mac") or device.mac_address,
                "device_name": device.device_name,
                "message": "This physical attendance device is already registered.",
            }

        prev_reg_status = device.registration_status
        self.cache.update_device(discovery_id, registration_status=DeviceStatus.VERIFYING)
        try:
            port = device.port or getattr(self.monitor.settings, "device_port", 4370)
            probe = terminal.identify_for_discovery(
                device.ip_address,
                port=port,
                pin=pin,
                timeout=min(float(self.monitor.settings.device_timeout), 3.0),
            )
            if not probe:
                raise VerificationError(
                    "Unable to reach the terminal for identity verification. Confirm the device is powered on and connected."
                )

            if probe.get("auth_required"):
                self.cache.update_device(
                    discovery_id,
                    auth_required=True,
                    registration_status=prev_reg_status,
                )
                return {
                    "discovery_id": discovery_id,
                    "verification_status": "AUTH_FAILED" if probe.get("auth_failed") else "AUTH_REQUIRED",
                    "auth_required": True,
                    "identity_verified": False,
                    "already_registered": False,
                    "serial_number": device.serial_number,
                    "manufacturer": device.manufacturer,
                    "model": device.model,
                    "mac_address": device.mac_address,
                    "device_name": device.device_name,
                    "message": (
                        "Invalid communication key. Enter the exact device communication key."
                        if probe.get("auth_failed")
                        else "Communication key required to verify physical device serial number."
                    ),
                }

            serial = normalize_token(probe.get("serial"))
            mfg = normalize_token(probe.get("manufacturer")) or device.manufacturer or "ZKTeco"
            model = normalize_token(probe.get("model")) or device.model
            mac = normalize_mac(probe.get("mac_address")) or device.mac_address
            dev_name = normalize_token(probe.get("device_name")) or device.device_name

            identity = build_hardware_identity(
                manufacturer_device_id=device.manufacturer_device_id,
                manufacturer=mfg,
                serial_number=serial,
                hardware_id=device.hardware_id,
                mac_address=mac,
                serial_verified=bool(serial),
            )
            if not identity.reliable or not serial:
                raise VerificationError(
                    "Device identity could not be verified (missing manufacturer serial number). Registration blocked."
                )

            self.cache.update_device(
                discovery_id,
                device_name=dev_name,
                manufacturer=mfg,
                model=model,
                serial_number=serial,
                mac_address=mac,
                auth_required=pin is not None,
                identity_verified=True,
                registration_status=DeviceStatus.AVAILABLE_TO_REGISTER,
            )

            existing = self.connection_manager.lookup_registered_match(
                manufacturer_device_id=identity.manufacturer_device_id,
                manufacturer=mfg,
                serial_number=serial,
                hardware_id=identity.hardware_id,
                mac_address=mac,
                serial_verified=True,
            )
            if existing:
                self.cache.update_device(
                    discovery_id,
                    registration_status=DeviceStatus.REGISTERED,
                    registered_device_id=existing["_id"],
                )
                return {
                    "discovery_id": discovery_id,
                    "verification_status": "ALREADY_REGISTERED",
                    "auth_required": False,
                    "identity_verified": True,
                    "already_registered": True,
                    "serial_number": serial,
                    "manufacturer": mfg,
                    "model": model,
                    "mac_address": mac,
                    "device_name": dev_name,
                    "message": "This physical attendance device is already registered.",
                }

            return {
                "discovery_id": discovery_id,
                "verification_status": "VERIFIED",
                "auth_required": False,
                "identity_verified": True,
                "already_registered": False,
                "serial_number": serial,
                "manufacturer": mfg,
                "model": model,
                "mac_address": mac,
                "device_name": dev_name,
                "canonical_preview": identity.canonical_id[:16] if identity.canonical_id else None,
                "message": f"Physical identity verified (Serial {serial}). Ready to register.",
            }
        except VerificationError:
            self.cache.update_device(discovery_id, registration_status=prev_reg_status)
            raise

    def register_device(
        self,
        *,
        discovery_id: str,
        display_name: str,
        location: str,
        tenant_id: str | None = None,
        new_tenant_name: str | None = None,
        new_tenant_code: str | None = None,
        pin: int | None = None,
        timezone: str | None = None,
        verified_direction: bool = False,
    ) -> dict:
        with self._lock:
            discovered = self.cache.get(discovery_id)
            if not discovered:
                raise VerificationError("Discovered device expired or not found. Refresh discovery first.")
            if not discovered.compatible:
                raise VerificationError("Only compatible biometric attendance machines can be registered.")

            self.cache.update_device(discovery_id, registration_status=DeviceStatus.REGISTERING)
            try:
                # Validate tenant choice before probing, but defer creating a new tenant
                # until physical verification and duplicate checks pass so failed attempts
                # never leave orphan tenants behind.
                existing_tenant = None
                if new_tenant_name and new_tenant_name.strip():
                    if not normalize_token(new_tenant_name):
                        raise TenantNotFoundError("Enter a valid tenant name.")
                elif tenant_id:
                    existing_tenant = self.repository.get_tenant(tenant_id)
                    if not existing_tenant:
                        raise TenantNotFoundError("Selected tenant does not exist.")
                else:
                    raise TenantNotFoundError("Select an existing tenant or create a new tenant.")

                port = discovered.port or getattr(self.monitor.settings, "device_port", 4370)
                effective_pin = 0 if pin is None else pin
                probe = terminal.identify_for_discovery(
                    discovered.ip_address,
                    port=port,
                    pin=pin,
                    timeout=min(float(self.monitor.settings.device_timeout), 3.0),
                )
                if not probe:
                    raise VerificationError("Device did not respond during registration verification.")
                if probe.get("auth_required"):
                    if probe.get("auth_failed"):
                        raise VerificationError("Invalid communication key. Registration rejected.")
                    raise VerificationError("Communication key is required to verify device identity.")

                serial = normalize_token(probe.get("serial"))
                mfg = normalize_token(probe.get("manufacturer")) or discovered.manufacturer or "ZKTeco"
                model = normalize_token(probe.get("model")) or discovered.model
                mac = normalize_mac(probe.get("mac_address")) or discovered.mac_address
                device_name = normalize_token(probe.get("device_name")) or discovered.device_name

                identity = build_hardware_identity(
                    manufacturer_device_id=discovered.manufacturer_device_id,
                    manufacturer=mfg,
                    serial_number=serial,
                    hardware_id=discovered.hardware_id,
                    mac_address=mac,
                    serial_verified=bool(serial),
                )
                if not identity.reliable or not serial:
                    raise VerificationError(
                        "Reliable hardware identity (serial number) could not be established. Registration blocked."
                    )

                existing = self.connection_manager.lookup_registered_match(
                    manufacturer_device_id=identity.manufacturer_device_id,
                    manufacturer=mfg,
                    serial_number=serial,
                    hardware_id=identity.hardware_id,
                    mac_address=mac,
                    serial_verified=True,
                )
                if existing:
                    self.cache.update_device(
                        discovery_id,
                        registration_status=DeviceStatus.REGISTERED,
                        registered_device_id=existing["_id"],
                        serial_number=serial,
                        identity_verified=True,
                    )
                    raise DuplicateDeviceError(
                        "This physical device is already registered and cannot be registered again."
                    )

                if new_tenant_name and new_tenant_name.strip():
                    tenant = self.repository.create_tenant(new_tenant_name, code=new_tenant_code)
                else:
                    tenant = existing_tenant

                tz_name = timezone or self.monitor.settings.timezone
                now = datetime.now(UTC)

                journal_settings = {
                    "name": display_name.strip(),
                    "ip": discovered.ip_address,
                    "port": int(port),
                    "timezone": tz_name,
                    "verified_direction": bool(verified_direction),
                    "enabled": True,
                    "location": location.strip(),
                    "tenant_id": tenant["id"],
                }

                # Save to local encrypted journal first (generates immutable device_id and checks
                # serial uniqueness in SQLite), then commit atomically to MongoDB with unique indexes.
                try:
                    device_id = self.monitor.journal.save(journal_settings, serial, effective_pin, None)
                except ValueError as exc:
                    raise DuplicateDeviceError(str(exc)) from None

                device_doc = {
                    "_id": device_id,
                    "tenant_id": tenant["id"],
                    "display_name": display_name.strip(),
                    "location": location.strip(),
                    "device_name": device_name,
                    "device_type": "Biometric Attendance",
                    "manufacturer": mfg,
                    "model": model,
                    "serial_number": serial,
                    "manufacturer_device_id": identity.manufacturer_device_id,
                    "hardware_id": identity.hardware_id,
                    "primary_mac": identity.mac_address if identity.mac_is_permanent else None,
                    "mac_addresses": [mac] if mac else [],
                    "canonical_id": identity.canonical_id,
                    "serial_identity": identity.serial_identity,
                    "identity_source": identity.identity_source,
                    "hardware_keys": list(identity.all_keys),
                    "ip_address": discovered.ip_address,
                    "port": int(port),
                    "network_interface": discovered.network_interface,
                    "connection_type": discovered.connection_type,
                    "timezone": tz_name,
                    "verified_direction": bool(verified_direction),
                    "enabled": True,
                    "status": "ACTIVE",
                    "registered_at": now,
                    "updated_at": now,
                    "registration_history": [
                        {
                            "action": "REGISTERED",
                            "tenant_id": tenant["id"],
                            "ip_address": discovered.ip_address,
                            "network_interface": discovered.network_interface,
                            "at": now.isoformat(),
                        }
                    ],
                }

                try:
                    self.repository.register_device(device_doc)
                except (DuplicateDeviceError, PyMongoError):
                    self.monitor.journal.delete_uncommitted(device_id)
                    raise

                self.cache.update_device(
                    discovery_id,
                    device_name=device_name,
                    manufacturer=mfg,
                    model=model,
                    serial_number=serial,
                    mac_address=mac,
                    identity_verified=True,
                    registration_status=DeviceStatus.REGISTERED,
                    registered_device_id=device_id,
                    connection_status=DeviceStatus.CONNECTED,
                )
                self.connection_manager.start_monitoring(device_id)
                self.monitor.notify()

                return {
                    "id": device_id,
                    "tenant_id": tenant["id"],
                    "tenant_name": tenant["name"],
                    "display_name": display_name.strip(),
                    "location": location.strip(),
                    "serial_number": serial,
                    "manufacturer": mfg,
                    "model": model,
                    "ip_address": discovered.ip_address,
                    "port": int(port),
                    "status": DeviceStatus.REGISTERED,
                    "monitoring_started": True,
                }
            except Exception:
                current = self.cache.get(discovery_id)
                if current and current.registration_status == DeviceStatus.REGISTERING:
                    self.cache.update_device(
                        discovery_id,
                        registration_status=(
                            DeviceStatus.AVAILABLE_TO_REGISTER
                            if current.compatible
                            else DeviceStatus.UNSUPPORTED
                        ),
                    )
                raise
