"""HTTP endpoints for automatic network detection, discovery, and click-to-register."""

from fastapi import FastAPI, HTTPException, Request

from app.modules.devices.device_repository import (
    DeviceRepository,
    DuplicateDeviceError,
    TenantNotFoundError,
)
from app.modules.devices.registration_service import RegistrationService, VerificationError
from app.modules.discovery.api.schemas import (
    CreateTenantRequest,
    ReassignDeviceRequest,
    RegisterDiscoveredDeviceRequest,
    VerifyDeviceRequest,
)
from app.modules.discovery.application.discovery_service import DiscoveryService


def install_discovery_routes(api: FastAPI) -> None:
    def discovery_service(request: Request) -> DiscoveryService:
        return request.app.state.discovery

    def registration_service(request: Request) -> RegistrationService:
        return request.app.state.registration

    def device_repository(request: Request) -> DeviceRepository:
        return request.app.state.device_repo

    @api.get("/api/local/discovery")
    def get_discovery(request: Request):
        return discovery_service(request).get_snapshot()

    @api.post("/api/local/discovery/refresh")
    def refresh_discovery(request: Request):
        started = discovery_service(request).trigger_refresh(force=True)
        return {"started": started}

    @api.post("/api/local/discovery/cancel")
    def cancel_discovery(request: Request):
        cancelled = discovery_service(request).cancel()
        return {"cancelled": cancelled}

    @api.post("/api/local/discovery/verify")
    def verify_device(request: Request, body: VerifyDeviceRequest):
        try:
            return registration_service(request).verify_device(body.discovery_id, pin=body.pin)
        except VerificationError as exc:
            raise HTTPException(409, str(exc)) from None

    @api.get("/api/local/tenants")
    def list_tenants(request: Request):
        repo = device_repository(request)
        repo.prepare()
        return repo.list_tenants()

    @api.post("/api/local/tenants")
    def create_tenant(request: Request, body: CreateTenantRequest):
        repo = device_repository(request)
        repo.prepare()
        try:
            return repo.create_tenant(body.name, code=body.code)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @api.get("/api/local/devices")
    def list_registered_devices(request: Request):
        repo = device_repository(request)
        repo.prepare()
        tenants = {t["id"]: t["name"] for t in repo.list_tenants()}
        docs = {d["_id"]: d for d in repo.list_registered_devices()}
        monitor = request.app.state.monitor
        live = monitor.devices()
        stored_counts = monitor.repo.all_device_record_counts()
        result = []
        for dev_id, rt in live.items():
            doc = docs.get(dev_id, {})
            tenant_id = doc.get("tenant_id") or rt.get("tenant_id")
            stored_employees, stored_punches = stored_counts.get(dev_id, (0, 0))
            result.append({
                "id": dev_id,
                "name": rt.get("name") or doc.get("display_name") or rt.get("serial"),
                "serial": rt.get("serial") or doc.get("serial_number"),
                "ip": rt.get("ip") or doc.get("ip_address"),
                "port": rt.get("port") or doc.get("port") or 4370,
                "timezone": rt.get("timezone") or doc.get("timezone"),
                "verified_direction": bool(rt.get("verified_direction")),
                "enabled": bool(rt.get("enabled", True)),
                "retired": bool(rt.get("retired")),
                "online": rt.get("online"),
                "conflict": rt.get("conflict"),
                "error": rt.get("error"),
                "phase": rt.get("phase"),
                "communication": rt.get("communication"),
                "last_sync": rt.get("last_sync"),
                "info": rt.get("info"),
                "stored_employees": stored_employees,
                "stored_punches": stored_punches,
                "tenant_id": tenant_id,
                "tenant_name": tenants.get(tenant_id, "Local Organization") if tenant_id else "Local Organization",
                "location": doc.get("location") or rt.get("location") or "",
                "manufacturer": doc.get("manufacturer") or "ZKTeco",
                "model": doc.get("model"),
                "mac_address": doc.get("primary_mac"),
                "network_interface": doc.get("network_interface"),
                "connection_type": doc.get("connection_type") or "unknown",
                "registered_at": doc["registered_at"].isoformat() if hasattr(doc.get("registered_at"), "isoformat") else doc.get("registered_at"),
                "registration_history": doc.get("registration_history") or [],
            })
        return result

    @api.post("/api/local/devices/register")
    def register_device(request: Request, body: RegisterDiscoveredDeviceRequest):
        try:
            return registration_service(request).register_device(
                discovery_id=body.discovery_id,
                display_name=body.display_name,
                location=body.location,
                tenant_id=body.tenant_id,
                new_tenant_name=body.new_tenant_name,
                new_tenant_code=body.new_tenant_code,
                pin=body.pin,
                timezone=body.timezone,
                verified_direction=body.verified_direction,
            )
        except DuplicateDeviceError as exc:
            raise HTTPException(409, str(exc)) from None
        except TenantNotFoundError as exc:
            raise HTTPException(422, str(exc)) from None
        except VerificationError as exc:
            raise HTTPException(409, str(exc)) from None

    @api.post("/api/local/devices/{device_id}/reassign")
    def reassign_device(request: Request, device_id: str, body: ReassignDeviceRequest):
        repo = device_repository(request)
        try:
            updated = repo.reassign_device(device_id, body.tenant_id, body.operator, body.reason)
        except TenantNotFoundError as exc:
            raise HTTPException(404, str(exc)) from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        request.app.state.monitor.notify()
        return {
            "id": updated["_id"],
            "tenant_id": updated["tenant_id"],
            "status": updated["status"],
        }
