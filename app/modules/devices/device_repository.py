"""MongoDB persistence for tenants and permanently registered attendance devices."""

from datetime import UTC, datetime
import logging
from threading import RLock
from uuid import uuid4

from pymongo import ASCENDING, IndexModel
from pymongo.errors import DuplicateKeyError

from app.modules.discovery.application.device_identification import (
    build_hardware_identity,
    normalize_mac,
    normalize_token,
)

logger = logging.getLogger(__name__)


class DuplicateDeviceError(ValueError):
    """Raised when a physical device is already registered."""


class TenantNotFoundError(ValueError):
    """Raised when a referenced tenant does not exist."""


class DeviceRepository:
    """Atomic MongoDB repository enforcing hardware-based uniqueness across all tenants."""

    def __init__(self, db):
        self.db = db
        self._lock = RLock()

    def prepare(self) -> None:
        self.db.tenants.create_indexes([
            IndexModel([("name_lower", ASCENDING)], unique=True, name="uniq_tenant_name_lower"),
        ])
        self.db.registered_devices.create_indexes([
            IndexModel([("canonical_id", ASCENDING)], unique=True, name="uniq_device_canonical_id"),
            IndexModel(
                [("serial_identity", ASCENDING)],
                unique=True,
                partialFilterExpression={"serial_identity": {"$type": "string"}},
                name="uniq_device_serial_identity",
            ),
            IndexModel(
                [("manufacturer_device_id", ASCENDING)],
                unique=True,
                partialFilterExpression={"manufacturer_device_id": {"$type": "string"}},
                name="uniq_device_mfg_id",
            ),
            IndexModel(
                [("primary_mac", ASCENDING)],
                unique=True,
                partialFilterExpression={"primary_mac": {"$type": "string"}},
                name="uniq_device_primary_mac",
            ),
            IndexModel([("hardware_keys", ASCENDING)], name="idx_device_hardware_keys"),
            IndexModel([("tenant_id", ASCENDING)], name="idx_device_tenant_id"),
        ])

    def list_tenants(self) -> list[dict]:
        rows = self.db.tenants.find(
            {},
            {"_id": 1, "name": 1, "code": 1, "created_at": 1},
        ).sort("name_lower", ASCENDING)
        return [
            {
                "id": row["_id"],
                "name": row["name"],
                "code": row.get("code"),
                "created_at": row["created_at"].isoformat() if isinstance(row.get("created_at"), datetime) else row.get("created_at"),
            }
            for row in rows
        ]

    def get_tenant(self, tenant_id: str) -> dict | None:
        row = self.db.tenants.find_one({"_id": tenant_id}, {"_id": 1, "name": 1, "code": 1, "created_at": 1})
        if not row:
            return None
        return {
            "id": row["_id"],
            "name": row["name"],
            "code": row.get("code"),
            "created_at": row["created_at"].isoformat() if isinstance(row.get("created_at"), datetime) else row.get("created_at"),
        }

    def create_tenant(self, name: str, code: str | None = None) -> dict:
        cleaned = normalize_token(name)
        if not cleaned:
            raise ValueError("Tenant name is required")
        cleaned_code = normalize_token(code)
        now = datetime.now(UTC)
        with self._lock:
            existing = self.db.tenants.find_one({"name_lower": cleaned.lower()})
            if existing:
                return {
                    "id": existing["_id"],
                    "name": existing["name"],
                    "code": existing.get("code"),
                    "created_at": existing["created_at"].isoformat() if isinstance(existing.get("created_at"), datetime) else existing.get("created_at"),
                }
            tenant_id = uuid4().hex
            doc = {
                "_id": tenant_id,
                "name": cleaned,
                "name_lower": cleaned.lower(),
                "code": cleaned_code,
                "created_at": now,
            }
            try:
                self.db.tenants.insert_one(doc)
            except DuplicateKeyError:
                existing = self.db.tenants.find_one({"name_lower": cleaned.lower()})
                if existing:
                    return {
                        "id": existing["_id"],
                        "name": existing["name"],
                        "code": existing.get("code"),
                        "created_at": existing["created_at"].isoformat() if isinstance(existing.get("created_at"), datetime) else existing.get("created_at"),
                    }
                raise ValueError("Tenant already exists") from None
            return {
                "id": tenant_id,
                "name": cleaned,
                "code": cleaned_code,
                "created_at": now.isoformat(),
            }

    def ensure_default_tenant(self) -> dict:
        return self.create_tenant("Default Organization", code="DEFAULT")

    def find_by_hardware_keys(self, keys: tuple[str, ...] | list[str]) -> dict | None:
        clean_keys = [k for k in keys if k]
        if not clean_keys:
            return None
        return self.db.registered_devices.find_one({"hardware_keys": {"$in": clean_keys}})

    def find_by_identity(
        self,
        *,
        canonical_id: str | None = None,
        serial_identity: str | None = None,
        manufacturer_device_id: str | None = None,
        primary_mac: str | None = None,
        hardware_keys: tuple[str, ...] | list[str] = (),
    ) -> dict | None:
        clauses: list[dict] = []
        if canonical_id:
            clauses.append({"canonical_id": canonical_id})
        if serial_identity:
            clauses.append({"serial_identity": serial_identity})
        if manufacturer_device_id:
            clauses.append({"manufacturer_device_id": manufacturer_device_id})
        if primary_mac:
            clauses.append({"primary_mac": primary_mac})
        if hardware_keys:
            clauses.append({"hardware_keys": {"$in": list(hardware_keys)}})
        if not clauses:
            return None
        return self.db.registered_devices.find_one({"$or": clauses})

    def find_by_id(self, device_id: str) -> dict | None:
        return self.db.registered_devices.find_one({"_id": device_id})

    def list_registered_devices(self, tenant_id: str | None = None) -> list[dict]:
        query = {"tenant_id": tenant_id} if tenant_id else {}
        return list(self.db.registered_devices.find(query).sort("registered_at", ASCENDING))

    def register_device(self, doc: dict) -> dict:
        """Atomically persist a newly registered physical device."""
        with self._lock:
            try:
                self.db.registered_devices.insert_one(doc)
            except DuplicateKeyError:
                raise DuplicateDeviceError(
                    "This physical device is already registered and cannot be registered more than once."
                ) from None
        return doc

    def update_network_endpoint(
        self,
        device_id: str,
        *,
        ip_address: str,
        port: int,
        network_interface: str | None = None,
        connection_type: str | None = None,
        mac_address: str | None = None,
    ) -> None:
        now = datetime.now(UTC)
        updates: dict = {
            "ip_address": ip_address,
            "port": port,
            "updated_at": now,
        }
        if network_interface:
            updates["network_interface"] = network_interface
        if connection_type:
            updates["connection_type"] = connection_type
        norm_mac = normalize_mac(mac_address)
        update_doc: dict = {"$set": updates}
        if norm_mac:
            update_doc["$addToSet"] = {
                "mac_addresses": norm_mac,
                "hardware_keys": f"mac:{norm_mac}",
            }
        with self._lock:
            self.db.registered_devices.update_one({"_id": device_id}, update_doc)

    def set_status(self, device_id: str, status: str) -> None:
        with self._lock:
            self.db.registered_devices.update_one(
                {"_id": device_id},
                {"$set": {"status": status, "updated_at": datetime.now(UTC)}},
            )

    def sync_device_settings(self, device_id: str, form: dict) -> None:
        """Keep MongoDB registered device metadata aligned with local edits."""
        updates = {
            "display_name": form.get("name"),
            "ip_address": form.get("ip"),
            "port": int(form["port"]) if form.get("port") else None,
            "timezone": form.get("timezone"),
            "verified_direction": bool(form.get("verified_direction")),
            "enabled": bool(form.get("enabled", True)),
            "status": "ACTIVE",
            "updated_at": datetime.now(UTC),
        }
        cleaned = {k: v for k, v in updates.items() if v is not None}
        with self._lock:
            self.db.registered_devices.update_one({"_id": device_id}, {"$set": cleaned})

    def reassign_device(self, device_id: str, new_tenant_id: str, operator: str, reason: str) -> dict:
        """Authorized workflow to reassign an existing device to another tenant while preserving history."""
        tenant = self.get_tenant(new_tenant_id)
        if not tenant:
            raise TenantNotFoundError("Target tenant not found")
        now = datetime.now(UTC)
        with self._lock:
            existing = self.db.registered_devices.find_one({"_id": device_id})
            if not existing:
                raise ValueError("Registered device not found")
            if existing.get("tenant_id") == new_tenant_id and existing.get("status") == "ACTIVE":
                raise ValueError("Device is already assigned to this tenant")
            history_entry = {
                "action": "REASSIGNED",
                "from_tenant_id": existing.get("tenant_id"),
                "to_tenant_id": new_tenant_id,
                "operator": operator,
                "reason": reason,
                "at": now.isoformat(),
            }
            self.db.registered_devices.update_one(
                {"_id": device_id},
                {
                    "$set": {"tenant_id": new_tenant_id, "status": "ACTIVE", "updated_at": now},
                    "$push": {"registration_history": history_entry},
                },
            )
            return self.db.registered_devices.find_one({"_id": device_id})

    def sync_legacy_journal_devices(self, journal_devices: list[dict]) -> None:
        """Ensure devices saved in the local SQLite journal are represented in MongoDB."""
        if not journal_devices:
            return
        default_tenant = None
        now = datetime.now(UTC)
        for item in journal_devices:
            serial = normalize_token(item.get("serial"))
            if not serial:
                continue
            identity = build_hardware_identity(
                manufacturer="ZKTeco",
                serial_number=serial,
                serial_verified=True,
            )
            if not identity.canonical_id:
                continue
            existing = self.find_by_identity(
                canonical_id=identity.canonical_id,
                serial_identity=identity.serial_identity,
                hardware_keys=identity.all_keys,
            )
            if existing or self.find_by_id(item["id"]):
                continue
            if default_tenant is None:
                default_tenant = self.ensure_default_tenant()
            doc = {
                "_id": item["id"],
                "tenant_id": default_tenant["id"],
                "display_name": item.get("name") or serial,
                "location": item.get("location") or "",
                "device_name": item.get("name") or f"ZK Terminal ({serial})",
                "device_type": "Biometric Attendance",
                "manufacturer": "ZKTeco",
                "model": None,
                "serial_number": serial,
                "manufacturer_device_id": None,
                "hardware_id": None,
                "primary_mac": None,
                "mac_addresses": [],
                "canonical_id": identity.canonical_id,
                "serial_identity": identity.serial_identity,
                "identity_source": identity.identity_source,
                "hardware_keys": list(identity.all_keys),
                "ip_address": item["ip"],
                "port": int(item.get("port", 4370)),
                "network_interface": None,
                "connection_type": "unknown",
                "timezone": item.get("timezone", "Asia/Kolkata"),
                "verified_direction": bool(item.get("verified_direction")),
                "enabled": bool(item.get("enabled", True)),
                "status": "RETIRED" if item.get("retired") else "ACTIVE",
                "registered_at": now,
                "updated_at": now,
                "registration_history": [
                    {
                        "action": "MIGRATED_LOCAL",
                        "tenant_id": default_tenant["id"],
                        "at": now.isoformat(),
                    }
                ],
            }
            try:
                self.register_device(doc)
            except DuplicateDeviceError:
                continue
