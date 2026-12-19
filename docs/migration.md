# Incremental migration

## Audit and decisions

The working tree already implements one local monolith. The staged files and subsequent edits belong to the existing project. Keep the import paths enforced by the architecture suite. No circular layer imports were evident. Runtime paths are already rooted at the installation. Pydantic validates JSON, Vite obtains its proxy from run.py, and setup uses Python and pnpm locks. Retain Windows DPAPI, sign-in scheduling, the process lock and single Uvicorn worker. Keep the optional root settings fallback.

FastAPI serves compiled React and SSE. Console endpoints currently build MongoDB selectors and access monitor internals. Polls compare serial and counts, then download bounded snapshots. SQLite holds registry keys protected by Windows and ordered pending batches. MongoDB stores originals, employee overrides, append-only corrections and completed runs. Reads join in batches. Backups hold the writer lock while streaming BSON. No new database or queue service is needed.

The local check passed. No active registry or physical sample is present in this workspace. The simulator repeats identical records. Preserve source fingerprints and occurrence numbers, including the MongoDB primary key. No evidence supports enabling additional terminal commands. Log rollover, ambiguous times, changes to device timezone and large snapshot memory remain rollout risks.

## Sequence and file map

1. Keep app/config.py and bootstrap.py as policy and composition roots. Extend validation, rotating logs, safe errors and readiness. Keep run.bat, run.py and setup.ps1 as entry points.
2. Move console history orchestration to app/application/reporting.py and Mongo selectors to infrastructure/repository.py. Keep the domain free of adapters. Consolidate additive index versions in infrastructure/mongo.py. Avoid materializing all matching employee IDs.
3. Keep monitor.py as supervisor and journal.py as the persistent queue. Limit submitted readers, handle outages with jitter and backpressure, avoid idle journal scans and surface worker state. Preserve failed batches for replay.
4. Move Employees out of History and Devices out of attendance. Extract shared HTTP and event hooks from api.ts and useAttendance.ts. Lazy load management screens. Split main.scss into tokens and rules with unchanged cascade. Preserve the separate unmounted Insights prototype.
5. Verify with existing tests including isolated MongoDB, build, setup verification and manual HTTP checks. Inspect changes without staging. Before deployment retain settings, runtime and verified backups together. Roll back code and build together if needed. Added indexes are compatible with older readers.

## Files after migration

| Original responsibility | Current location |
| --- | --- |
| Console date logic and history selectors | app/application/reporting.py and app/infrastructure/repository.py |
| Scattered index creation | app/infrastructure/mongo.py, INDEX_VERSIONS |
| Attendance api.ts | frontend/src/services/http.ts, shared/contracts.ts and shared/time.ts |
| Attendance useAttendance.ts | frontend/src/services/useEvents.ts and services/useQuery.ts |
| Attendance Devices.tsx | frontend/src/features/devices/Devices.tsx and connections.ts |
| History employee directory | frontend/src/features/employees/Employees.tsx and profiles.ts |
| History local corrections | frontend/src/features/attendance/History.tsx and corrections.ts |
| styles/main.scss rules | styles/_tokens.scss and styles/_dashboard.scss |

The application still has one bounded context for attendance. Device management, employee profiles and corrections share the local console and write lock. The filtered history aggregation performs a server-side employee lookup, which can cost more for a sparse search over a long date range. Compare representative query plans and latency before raising concurrency or extending query deadlines. The SQLite threshold limits admission between snapshots. It does not reserve disk space. Backups can delay acknowledgements.
