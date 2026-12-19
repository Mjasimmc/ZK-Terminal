"""HTTP adapter for local read operations."""

from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel

from app.application.attendance import MAX_RECENT, AttendanceQueries
from app.application.ports import RecentPunch, StorageUnavailable


class Health(BaseModel):
    database: Literal["reachable", "unavailable"]
    collector: Literal["disabled", "monitoring"] = "disabled"
    device_access: Literal["none", "read-only"] = "none"


def register_routes(api: FastAPI, *, default_limit: int) -> None:
    @api.get("/api/health")
    def health(request: Request) -> Health:
        queries: AttendanceQueries = request.app.state.queries
        service = getattr(request.app.state, "monitor", None)
        active = service and any(d["enabled"] and not d["retired"] for d in service.devices().values())
        return Health(database="reachable" if queries.reachable() else "unavailable",
                      collector="monitoring" if active else "disabled",
                      device_access="read-only" if active else "none")

    @api.get("/api/punches")
    def punches(request: Request, limit: int = Query(default_limit, ge=1, le=MAX_RECENT)) -> list[RecentPunch]:
        queries: AttendanceQueries = request.app.state.queries
        try:
            return queries.recent(limit)
        except StorageUnavailable:
            raise HTTPException(503, "Local attendance records unavailable") from None
