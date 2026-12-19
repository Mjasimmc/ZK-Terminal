# ZK-Terminal (Eezee Attendance) — Complete Source Documentation

## 1. Project Overview

**ZK-Terminal (Eezee Attendance)** is a Windows-first, local-only attendance collection and HR monitoring monolith for ZKTeco-compatible TCP biometric attendance terminals. It pairs a **FastAPI** backend, a **SQLite** durability journal (with **Windows DPAPI** credential protection), a local **MongoDB** datastore, and a **React + TypeScript** single-page dashboard.

### Core Design Principles

1. **Read-only terminal access:** The backend enforces a strict outbound protocol allowlist in [terminal.py](file:///c:/Users/Admin/Desktop/app-001/app/infrastructure/terminal.py). It can connect, authenticate, read device identity/counts, and download user/attendance buffers—it never clears logs, modifies users, sets device clocks, unlocks relays, or exposes a passthrough command endpoint.
2. **Immutable original attendance records:** Every punch is hashed (`sha256` of `[device_id, source_key]`) into an immutable `event_id` ([attendance.py](file:///c:/Users/Admin/Desktop/app-001/app/domain/attendance.py)). Time corrections (`LocalAdjustment`) and employee name/department overrides are stored separately in MongoDB and joined at read time without mutating original punches or device memory.
3. **Offline-resilient staging:** Device polling writes bounded batches into a local SQLite queue ([journal.py](file:///c:/Users/Admin/Desktop/app-001/app/infrastructure/journal.py)) before draining asynchronously into MongoDB. If MongoDB goes offline, collection continues up to `pending_batches` and automatically replays in order once storage recovers.
4. **Local-trusted execution model:** There is no user login. MongoDB binds strictly to `127.0.0.1`. HTTP access is restricted to `127.0.0.1`, `localhost`, and an optional validated private `lan_ip` via `_LocalOnlyMiddleware` ([bootstrap.py](file:///c:/Users/Admin/Desktop/app-001/app/bootstrap.py)), with state-changing requests guarded by `X-Eezee-Local: 1` and `Sec-Fetch-Site`.

---

## 2. Architecture & Data Flow

### Layered Boundaries

The backend enforces strict import boundaries validated statically by [test_boundaries.py](file:///c:/Users/Admin/Desktop/app-001/tests/architecture/test_boundaries.py):

| Layer | Package | Allowed Non-Stdlib Dependencies |
| --- | --- | --- |
| **Domain** | `app/domain` | None (pure Python dataclasses & invariants) |
| **Application** | `app/application` | `app.domain`, `app.application` |
| **API** | `app/api` | `app.application`, `app.api`, `fastapi`, `pydantic` |
| **Infrastructure** | `app/infrastructure` | `app.application`, `app.domain`, `app.config`, `app.infrastructure`, `pymongo`, `win32crypt`, `win32api`, `win32com`, `xlsxwriter`, `bson` |
| **Feature Modules** | `app/modules/devices`, `app/modules/discovery` | Vertical slices bridging discovery, registration, and runtime management |
| **Composition Root** | `app/bootstrap.py`, `app/main.py` | Wires settings, lifespan, DB, supervisor, discovery, middleware, routes, and static SPA |

> [!NOTE]
> `test_boundaries.py` also verifies that third-party `zk` / `pyzk` packages are never installed or imported anywhere in `app/`.

### End-to-End Runtime Flow

```mermaid
flowchart LR
    T["ZKTeco Terminal (ZK TCP :4370)"] -->|"Read-only binary frames"| TERM["terminal.py"]
    TERM -->|"Snapshot batches"| MON["Monitor._poll (monitor.py)"]
    MON -->|"400-row batches + DPAPI PIN"| JRN["Journal (monitor.sqlite)"]
    JRN -->|"Ordered replay"| PER["Monitor._persist"]
    PER -->|"write_lock + BulkWrite"| MDB["MongoDB (127.0.0.1)"]
    MDB -->|"Queries & Aggregations"| REP["Repository / Reporting"]
    REP -->|"JSON / CSV / XLSX"| API["FastAPI + _LocalOnlyMiddleware"]
    MON -->|"revision counter"| SSE["GET /api/events (SSE)"]
    API --> UI["React SPA (frontend/dist)"]
    SSE --> UI
```

### Discovery & Registration Flow

```mermaid
flowchart TD
    NW["network_interfaces.py (iphlpapi + netsh)"] -->|"Active physical LAN/Wi-Fi"| DS["DiscoveryService"]
    DS -->|"Parallel scan"| PR["ARP / SSDP / mDNS / ZK UDP / ZK TCP"]
    PR -->|"Merge & classify"| DC["DiscoveryCache (in-memory TTL)"]
    DC -->|"Snapshot"| UI["DeviceDiscoveryPage"]
    UI -->|"Verify (optional PIN)"| RS["RegistrationService.verify_device"]
    RS -->|"Build HardwareIdentity"| ID["device_identification.py"]
    UI -->|"Register to Tenant"| REG["RegistrationService.register_device"]
    REG -->|"1. Encrypt PIN & save"| JRN["Journal (monitor.sqlite)"]
    REG -->|"2. Atomic unique insert"| DR["DeviceRepository (MongoDB)"]
    REG -->|"3. Trigger live poll"| CM["ConnectionManager -> Monitor"]
```

---

## 3. Repository File Map

### Root & Tooling

| File | Purpose |
| --- | --- |
| [run.bat](file:///c:/Users/Admin/Desktop/app-001/run.bat) | Windows double-click launcher; verifies `.venv` and `frontend/dist/index.html`, then runs `.venv\Scripts\python.exe -B run.py`. |
| [run.py](file:///c:/Users/Admin/Desktop/app-001/run.py) | CLI entry point supporting `--check`, `--api-origin`, `--startup on/off`, `--restore ARCHIVE --target DB`, and launching Uvicorn via `_ManagedServer`. |
| [setup.ps1](file:///c:/Users/Admin/Desktop/app-001/setup.ps1) | Idempotent Windows setup script (supports `-Offline` and `-VerifyOnly`): creates `.venv` (Python 3.12+), installs `requirements.lock`, installs `frontend` packages via `pnpm`, builds the UI, runs `pip check`, runs `unittest`, and executes `run.py --check`. |
| [tools/project_files.py](file:///c:/Users/Admin/Desktop/app-001/tools/project_files.py) | Safe UTF-8 file read/write/replace CLI (`read`, `write`, `replace`) excluding `.git`, `.venv`, `runtime`, `node_modules`, and `dist`. |
| [config/settings.example.json](file:///c:/Users/Admin/Desktop/app-001/config/settings.example.json) | Reference settings matching `Settings` defaults. |
| [requirements/base.txt](file:///c:/Users/Admin/Desktop/app-001/requirements/base.txt) | Direct runtime dependencies (`fastapi`, `uvicorn`, `pydantic`, `pymongo`, `tzdata`, `XlsxWriter`, `pywin32`). |
| [requirements/dev.txt](file:///c:/Users/Admin/Desktop/app-001/requirements/dev.txt) | Development/test dependencies (`httpx` + `base.txt`). |

### Backend (`app/`)

| File | Responsibility |
| --- | --- |
| [app/main.py](file:///c:/Users/Admin/Desktop/app-001/app/main.py) | ASGI entry point exporting `app = create_app()`. |
| [app/config.py](file:///c:/Users/Admin/Desktop/app-001/app/config.py) | Strict Pydantic `Settings` model, duplicate-JSON-key rejection, `config/settings.local.json` (or legacy root `settings.local.json`) loader, and `lan_ip` private-IPv4 validator. |
| [app/bootstrap.py](file:///c:/Users/Admin/Desktop/app-001/app/bootstrap.py) | Composition root (`create_app`, `open_history`): wires `lifespan` (process lock, MongoDB, `Monitor`, `Reporting`, `DeviceRepository`, `ConnectionManager`, `DiscoveryCache`, `DiscoveryService`, `RegistrationService`), `_LocalOnlyMiddleware`, error handlers, export helper, API routes, and compiled `StaticFiles` SPA mount. |
| [app/domain/attendance.py](file:///c:/Users/Admin/Desktop/app-001/app/domain/attendance.py) | Immutable `OriginalPunch` (with SHA-256 `event_id`), `LocalAdjustment`, and `IdentityConflict`. |
| [app/application/ports.py](file:///c:/Users/Admin/Desktop/app-001/app/application/ports.py) | Protocols (`AttendanceSource`, `OriginalWriter`, `AdjustmentWriter`, `HistoryReader`), `RecentPunch`, and `StorageUnavailable`. |
| [app/application/attendance.py](file:///c:/Users/Admin/Desktop/app-001/app/application/attendance.py) | `AttendanceQueries` (`reachable`, `recent`), `collect`, `record_adjustment`, and `correct_time`. |
| [app/application/reporting.py](file:///c:/Users/Admin/Desktop/app-001/app/application/reporting.py) | `HistoryFilter`, `Reports` protocol, and `Reporting` (`today`, `presence`, `history` date-range & cursor orchestration). |
| [app/api/routes.py](file:///c:/Users/Admin/Desktop/app-001/app/api/routes.py) | Core read-only endpoints: `GET /api/health` and `GET /api/punches`. |
| [app/api/console.py](file:///c:/Users/Admin/Desktop/app-001/app/api/console.py) | Dashboard, SSE (`/api/events`), readiness, history/export, profiles, bulk departments, corrections, connection test/save, monitor sync/retire, and backup endpoints. |
| [app/infrastructure/terminal.py](file:///c:/Users/Admin/Desktop/app-001/app/infrastructure/terminal.py) | Custom restricted ZK TCP protocol implementation (`_Session`, `permitted`, `probe`, `identify_for_discovery`, `snapshot`). |
| [app/infrastructure/journal.py](file:///c:/Users/Admin/Desktop/app-001/app/infrastructure/journal.py) | SQLite device registry & batch queue (`monitor.sqlite`) with Windows DPAPI encryption for device PINs. |
| [app/infrastructure/monitor.py](file:///c:/Users/Admin/Desktop/app-001/app/infrastructure/monitor.py) | `ownership` file lock (`monitor.lock`) and `Monitor` background thread supervisor (`_persist`, `_schedule`, `_backup_loop`). |
| [app/infrastructure/mongo.py](file:///c:/Users/Admin/Desktop/app-001/app/infrastructure/mongo.py) | MongoDB client factory (`open_database`), `MongoHistory`, `MongoRecords`, and additive `INDEX_VERSIONS` (`prepare_indexes`). |
| [app/infrastructure/repository.py](file:///c:/Users/Admin/Desktop/app-001/app/infrastructure/repository.py) | `Repository`: thread-safe MongoDB writer (`persist`, `profile`, `bulk_department`, `append_adjustment`) and query/aggregation engine (`_cursor`, `rows`, `totals`, `daily_presence`, `directory`, `sync_runs`). |
| [app/infrastructure/backup.py](file:///c:/Users/Admin/Desktop/app-001/app/infrastructure/backup.py) | Streaming BSON ZIP archive creator (`create`), integrity verifier (`verify`), and clean-target importer (`restore`). |
| [app/infrastructure/export.py](file:///c:/Users/Admin/Desktop/app-001/app/infrastructure/export.py) | Streaming CSV (with spreadsheet formula-injection neutralization) and constant-memory multi-sheet XLSX export via `xlsxwriter`. |
| [app/infrastructure/logging_config.py](file:///c:/Users/Admin/Desktop/app-001/app/infrastructure/logging_config.py) | Rotating JSON-Lines file handler (`runtime/logs/app.log`) plus console stream handler. |
| [app/infrastructure/windows.py](file:///c:/Users/Admin/Desktop/app-001/app/infrastructure/windows.py) | Windows Task Scheduler registration (`startup(enabled)`) running `pythonw.exe -B run.py` at user logon. |
| [app/modules/devices/device_repository.py](file:///c:/Users/Admin/Desktop/app-001/app/modules/devices/device_repository.py) | Multi-tenant MongoDB `tenants` and `registered_devices` repositories with hardware uniqueness indexes and audit history (`registration_history`). |
| [app/modules/devices/connection_manager.py](file:///c:/Users/Admin/Desktop/app-001/app/modules/devices/connection_manager.py) | Bridges `DeviceRepository` and `Monitor`: active IP tracking, journal backfill, identity lookup, endpoint IP reconciliation, and runtime status projection. |
| [app/modules/devices/registration_service.py](file:///c:/Users/Admin/Desktop/app-001/app/modules/devices/registration_service.py) | Click-to-verify and click-to-register workflows (`verify_device`, `register_device`) with rollback on failure. |
| [app/modules/discovery/domain/discovered_device.py](file:///c:/Users/Admin/Desktop/app-001/app/modules/discovery/domain/discovered_device.py) | `DeviceStatus` enum, `NetworkInterfaceInfo`, `HardwareIdentity`, and `DiscoveredDevice`. |
| [app/modules/discovery/application/device_identification.py](file:///c:/Users/Admin/Desktop/app-001/app/modules/discovery/application/device_identification.py) | Token/MAC normalization, locally-administered MAC filtering, IEEE OUI vendor lookup, and `build_hardware_identity`. |
| [app/modules/discovery/application/discovery_service.py](file:///c:/Users/Admin/Desktop/app-001/app/modules/discovery/application/discovery_service.py) | Background network watcher (`discovery-netwatch`) and non-blocking scan orchestrator (`discovery-scan`). |
| [app/modules/discovery/infrastructure/network_interfaces.py](file:///c:/Users/Admin/Desktop/app-001/app/modules/discovery/infrastructure/network_interfaces.py) | Windows `iphlpapi` adapter enumeration, `netsh` Wi-Fi SSID matching, virtual adapter filtering, and subnet visibility warnings. |
| [app/modules/discovery/infrastructure/discovery_providers.py](file:///c:/Users/Admin/Desktop/app-001/app/modules/discovery/infrastructure/discovery_providers.py) | ARP neighbor table reader, SSDP/UPnP multicast + XML probe, mDNS PTR/SRV/TXT/A probe, ZK UDP broadcast, bounded ZK TCP `/24` probe, reverse DNS, and device classifier. |
| [app/modules/discovery/infrastructure/discovery_cache.py](file:///c:/Users/Admin/Desktop/app-001/app/modules/discovery/infrastructure/discovery_cache.py) | Thread-safe TTL-expiring in-memory cache deduplicating multi-interface scan results. |
| [app/modules/discovery/api/routes.py](file:///c:/Users/Admin/Desktop/app-001/app/modules/discovery/api/routes.py) | Discovery, tenant, registered device listing, verification, registration, and reassignment HTTP endpoints. |
| [app/modules/discovery/api/schemas.py](file:///c:/Users/Admin/Desktop/app-001/app/modules/discovery/api/schemas.py) | Strict Pydantic request schemas (`VerifyDeviceRequest`, `CreateTenantRequest`, `RegisterDiscoveredDeviceRequest`, `ReassignDeviceRequest`). |

### Frontend (`frontend/src/`)

| File / Directory | Responsibility |
| --- | --- |
| [main.tsx](file:///c:/Users/Admin/Desktop/app-001/frontend/src/main.tsx) | React 19 entry point mounting `<AttendanceOverview />` and loading `main.scss` + `hr.scss`. |
| [services/http.ts](file:///c:/Users/Admin/Desktop/app-001/frontend/src/services/http.ts) | Fetch wrapper injecting `X-Eezee-Local: 1`, 30s timeout (`AbortSignal.any`), and relative `/api/` paths. |
| [services/useEvents.ts](file:///c:/Users/Admin/Desktop/app-001/frontend/src/services/useEvents.ts) | `EventSource('/api/events')` hook debouncing revision ticks (450 ms) with a 60s fallback poll. |
| [services/useQuery.ts](file:///c:/Users/Admin/Desktop/app-001/frontend/src/services/useQuery.ts) | Abort-safe query hook (`useQuery`) keyed by `(path, revision)` and 300 ms debounced `useSearch`. |
| [shared/contracts.ts](file:///c:/Users/Admin/Desktop/app-001/frontend/src/shared/contracts.ts) | TypeScript contracts (`Device`, `System`, `Punch`, `Employee`, `Totals`, `PresenceRow`, `RegisteredDevice`). |
| [shared/time.ts](file:///c:/Users/Admin/Desktop/app-001/frontend/src/shared/time.ts) | Timestamp and timezone display helpers. |
| [features/attendance/AttendanceOverview.tsx](file:///c:/Users/Admin/Desktop/app-001/frontend/src/features/attendance/AttendanceOverview.tsx) | Top-level SPA router (`Home`, `Overview`, `Live`, `History`, `Employees`, `Discover`, `Devices`) with `lazy()` code splitting for management screens. |
| [features/attendance/Dashboard.tsx](file:///c:/Users/Admin/Desktop/app-001/frontend/src/features/attendance/Dashboard.tsx) | Shell layout (bottom navigation dock, live-monitoring pill, header search, right-hand wings) and `Home` metrics/charts. |
| [features/attendance/DailyPresencePage.tsx](file:///c:/Users/Admin/Desktop/app-001/frontend/src/features/attendance/DailyPresencePage.tsx) | `Overview` screen: today's enrolled summary (`INSIDE`, `OUT`, `PUNCHED`, `ABSENT`) with status, department, and text filters. |
| [features/attendance/LiveMonitorPage.tsx](file:///c:/Users/Admin/Desktop/app-001/frontend/src/features/attendance/LiveMonitorPage.tsx) | `Live` screen: deduplicated real-time arrivals feed (3s refresh + SSE) with pause/resume and arrival highlights. |
| [features/attendance/History.tsx](file:///c:/Users/Admin/Desktop/app-001/frontend/src/features/attendance/History.tsx) & `corrections.ts` | `History` screen: date/device/employee/department/punch filters, keyset pagination, CSV/XLSX downloads, and inline `Review` local time corrections. |
| [features/attendance/Insights.tsx](file:///c:/Users/Admin/Desktop/app-001/frontend/src/features/attendance/Insights.tsx) | Hourly `ActivityChart` and donut `Ring` visualization components. |
| [features/employees/Employees.tsx](file:///c:/Users/Admin/Desktop/app-001/frontend/src/features/employees/Employees.tsx) & `profiles.ts` | `Employees` screen: paginated directory search, local display name/department editing, and bulk department assignment. |
| [features/devices/Devices.tsx](file:///c:/Users/Admin/Desktop/app-001/frontend/src/features/devices/Devices.tsx) & `connections.ts` | `Devices` screen: registered device cards, test-then-save connection editor, manual sync, retire, tenant reassignment, import history, and MongoDB backup trigger. |
| [features/discovery/](file:///c:/Users/Admin/Desktop/app-001/frontend/src/features/discovery/pages/DeviceDiscoveryPage.tsx) | `Discover` screen: network interface status (`NetworkStatus`), summary counts (`DiscoverySummary`), device list (`DeviceList`, `DeviceStatusBadge`), and `RegistrationModal` (`useDiscovery`, `discoveryApi`). |
| [styles/](file:///c:/Users/Admin/Desktop/app-001/frontend/src/styles/main.scss) | Design tokens (`_tokens.scss`), dashboard layout (`_dashboard.scss`), page styles (`_pages.scss`), HR/shell styling (`hr.scss`), and discovery styles (`discovery.scss`). |

---

## 4. Deep Dive into Core Subsystems

### 4.1 Restricted ZK TCP Protocol (`terminal.py`)

Every packet sent by `_Session._request(op, data)` passes `permitted(op, data)`:
- **Allowed commands:**
  - `CONNECT (1000)`, `EXIT (1001)`, `COUNTS (50)` with empty payload.
  - `AUTH (1102)` with 4-byte key payload derived by `_key(pin, session)` (bit-reversed 32-bit PIN + session ID XORed with `b"ZKSO"` and masked).
  - `SERIAL (11)` restricted strictly to `INFO_FIELDS` (`~SerialNumber`, `~DeviceName`, `~Platform`, `~OEMVendor`, `MAC`).
  - `REQUEST (1503)` restricted strictly to `READ_USERS` or `READ_LOG`.
  - `CHUNK (1504)` restricted to 8-byte `(start, size)` pairs with `0 < size <= 0xFFC0` and `start + size <= 128 MiB`.
- **Wire format & safety:** Frames start with `HEADER = b"PP\x82}"` + 4-byte length, followed by `<4H` (`op`, ones-complement checksum, `session`, `reply`) + payload. Any session mismatch, invalid length, or unknown record width raises `ReadError` and closes the socket via `EXIT`.
- **Supported record formats:**
  - Users: `72`-byte and `28`-byte records.
  - Attendance logs: `40`-byte, `16`-byte, and `8`-byte records.
  - Timestamps use ZKTeco's packed integer encoding (`2000 + year`, zero-based month/day) localized into the device's configured `ZoneInfo`.
- **Deduplication & prefix skipping:** `snapshot()` stores `prefix = [width, byte_length, sha256(data)]` on the device checkpoint. On subsequent polls, if `(records, users)` counts match `previous`, no log download occurs; if counts changed and the previously staged byte prefix still matches its SHA-256 digest, `punches()` skips `offset` bytes while still counting identical-row occurrences (`source_key = "{row_sha256}.{occurrence}"`) from index 0 so `event_id` remains deterministic.

### 4.2 Background Supervision & SQLite Journal (`monitor.py`, `journal.py`)

- **Single-instance lock:** `ownership(folder)` acquires a non-blocking exclusive byte lock on `runtime/<database>/monitor.lock` via `msvcrt.locking(..., LK_NBLCK, 1)`.
- **Three daemon/worker threads** started by `Monitor.start()`:
  1. `_schedule`: Uses a `ThreadPoolExecutor(max_workers=reader_limit)` to poll enabled, non-retired, non-conflicted devices sorted by `due[key]`. Respects `poll_seconds` normally and randomized exponential backoff (`_backoff`, capped at `retry_max_seconds`) on failure.
  2. `_persist`: Drains `monitor.sqlite`'s `batches` table sequentially (`ORDER BY seq LIMIT 1`), skipping any device IDs in `blocked` (set when `IdentityConflict` occurs). Periodically pings MongoDB (`health_seconds`) and updates `Monitor.storage` / `revision`.
  3. `_backup_loop`: Triggers `backup.create(...)` on manual request (`backup_requested`) or once every 24 hours when `daily_backup` is enabled and `punches` is non-empty.
- **SQLite tables in `monitor.sqlite`:**
  - `devices(id PRIMARY KEY, serial UNIQUE, settings JSON, secret DPAPI BLOB, checkpoint JSON, retired INTEGER)`
  - `batches(seq INTEGER PRIMARY KEY AUTOINCREMENT, device, kind, payload JSON, size INTEGER)` indexed by `queue_device(device, seq)`.
  - `stage()` writes `employees` (size `0`) and `punches` (400-row batches) followed by a `finish` marker (size `0`). Backpressure (`saturated` / `awaiting_commit`) defers new snapshots if pending batch count reaches `pending_batches` or a `finish` marker is still uncommitted.

### 4.3 MongoDB Schema, Indexes & Query Engine (`mongo.py`, `repository.py`, `device_repository.py`)

#### Collections & Indexes

| Collection | Key Fields | Indexes |
| --- | --- | --- |
| `punches` | `_id` (`event_id`), `device_id`, `employee_code`, `member` (`"{device}:{code}"`), `timestamp_raw`, `occurred_at`, `received_at`, `raw_punch`, `raw_status` | `RECENT_ORDER` (`occurred_at: -1, _id: -1`); compound `(field, 1) + RECENT_ORDER` for `device_id`, `member`, `raw_punch`; `(received_at: -1, _id: -1)`; `(received_at: -1, occurred_at: -1, _id: -1)` |
| `punch_adjustments` | `event_id`, `corrected_at`, `reason`, `operator`, `recorded_at` | `(event_id: 1)` |
| `employees` | `_id` (`"{device}:{code}"`), `device`, `code`, `machine_name`, `local_name`, `department` | `(department: 1)`; `(device: 1, _id: 1)` |
| `sync_runs` | `_id` (`run_id`), `device`, `started`, `finished`, `records`, `users`, `skipped`, `prefix` | `(device: 1, finished: -1)` |
| `tenants` | `_id`, `name`, `name_lower`, `code`, `created_at` | Unique `uniq_tenant_name_lower` on `name_lower` |
| `registered_devices` | `_id` (journal `device_id`), `tenant_id`, `canonical_id`, `serial_identity`, `manufacturer_device_id`, `primary_mac`, `hardware_keys`, `ip_address`, `port`, `status`, `registration_history` | Unique `canonical_id`; partial unique `serial_identity`, `manufacturer_device_id`, `primary_mac`; non-unique `hardware_keys`, `tenant_id` |

- **Duplicate safety on `punches`:** `Repository.persist()` inserts batches with `insert_many(..., ordered=False)`. On `BulkWriteError` with code `11000`, it fetches the existing documents and verifies every non-metadata field matches; any mismatch raises `IdentityConflict` and pauses that device's queue without blocking other devices.
- **Query & aggregation:** `Repository._cursor()` uses direct `.find()` queries when no live deduplication or employee/department lookup is needed, and switches to an aggregation pipeline (`$group` by `[device_id, employee_code]` for live deduplication, `$lookup` against `employees` for text/department filters) otherwise. `rows()` enriches cursors in 200-row batches with employee names/departments and the latest `punch_adjustments` document.

### 4.4 Network Discovery, Identification & Multi-Tenant Registration

- **Adapter detection (`network_interfaces.py`):** Calls Windows `iphlpapi.GetAdaptersAddresses` (`AF_INET`) for physical Ethernet (`IfType=6`) and Wi-Fi (`IfType=71`) interfaces, filtering virtual/VPN/loopback keywords (`_VIRTUAL_KEYWORDS`) and reading connected SSIDs via `netsh wlan show interfaces`.
- **Multi-source scanning (`discovery_providers.py`):**
  1. `read_arp_neighbors`: Reads IPv4 ARP table via `iphlpapi.GetIpNetTable`.
  2. `discover_ssdp`: Sends M-SEARCH to `239.255.255.250:1900` and fetches private-LAN UPnP XML descriptions (`64 KiB` cap).
  3. `discover_mdns`: Queries `224.0.0.251:5353` for `_services._dns-sd._udp.local`, `_zk._tcp.local`, `_http._tcp.local`, etc.
  4. `discover_zk_udp`: Broadcasts ZK `CONNECT` packets on each active private subnet's broadcast address.
  5. `discover_zk_tcp_devices`: Skips actively monitored IPs (`ConnectionManager.active_monitor_ips()`), probes candidate IPs + local `/24` neighborhood on port `4370` (24-worker pool), and calls `terminal.identify_for_discovery()`.
  6. `resolve_hostnames`: Optional time-bounded (3s) reverse DNS lookup for unnamed hosts.
- **Hardware identity (`device_identification.py`):** `build_hardware_identity()` constructs `HardwareIdentity` using strict precedence:
  1. `manufacturer_device_id`
  2. Verified `manufacturer` + `serial_number`
  3. `hardware_id`
  4. Verified permanent MAC (`(first_byte & 0x02) == 0`, rejecting locally-administered/randomized MACs)
  IP address, hostname, and display name are never used as identity keys.
- **Atomic registration (`registration_service.py`):** Re-probes the terminal live, verifies serial reliability, checks across all tenants for an existing physical match, saves to the encrypted SQLite `Journal` first, inserts into MongoDB `registered_devices` (rolling back the SQLite entry on DB failure), and immediately schedules live polling.

### 4.5 HTTP Middleware, SSE & Graceful Shutdown

- **`_LocalOnlyMiddleware` (`bootstrap.py`):**
  - Pure ASGI middleware (avoids `BaseHTTPMiddleware` stream buffering).
  - Allows `scope["type"] != "http"` straight through.
  - Enforces `request.url.hostname in allowed_hosts` (`127.0.0.1`, `localhost`, and configured `lan_ip`).
  - For non-`GET`/`HEAD`, requires `x-eezee-local == "1"` and `sec-fetch-site` absent or `"same-origin"`.
  - Measures response-start latency (`http.response.start`) against `slow_ms` and masks unhandled `Exception`s as HTTP `500`.
- **Clean SSE shutdown (`run.py`, `console.py`, `bootstrap.py`):**
  - `_ManagedServer` in `run.py` sets `app.state.shutdown_event` at the start of `Server.shutdown()` before Uvicorn waits for active connections to drain.
  - `/api/events` awaits `shutdown_event.wait()` with `timeout=config.stream_seconds`, allowing open `EventSource` responses to terminate immediately rather than stalling until `timeout_graceful_shutdown=5` expires.

---

## 5. HTTP API Reference

### Core Health & Read Adapter ([app/api/routes.py](file:///c:/Users/Admin/Desktop/app-001/app/api/routes.py))

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Direct MongoDB reachability ping + collector/device access mode (`Health`). |
| `GET` | `/api/punches` | Recent punches (`limit` 1–100, default `recent_limit`). Returns `503` if storage is unavailable. |

### Console, Reporting & Operations ([app/api/console.py](file:///c:/Users/Admin/Desktop/app-001/app/api/console.py))

| Method | Path | Query / Body | Description |
| --- | --- | --- | --- |
| `GET` | `/api/events` | — | SSE stream (`text/event-stream`) emitting `data: <revision>` on state changes and `: keepalive` comments. |
| `GET` | `/api/ready` | — | Returns `{"ready": true}` or `503` if monitor workers stopped or storage is not `"Ready"`. |
| `GET` | `/api/system` | — | System state: `storage`, `pending`, `workers`, `device_port`, `devices`, `timezone`, `today`, `backup`. |
| `GET` | `/api/dashboard` | — | Today's summary counts (`employees`, `people`, `punches`, `inside`, `outside`). |
| `GET` | `/api/today-presence` | — | Today's presence breakdown (`summary` + sorted `rows` with `INSIDE`/`OUT`/`PUNCHED`/`ABSENT`). |
| `GET` | `/api/departments` | — | Sorted distinct non-empty department names. |
| `GET` | `/api/sync-history/{device}` | — | Last 12 completed sync runs for a device. |
| `GET` | `/api/directory` | `search`, `page`, `device`, `department` | Paginated employee directory (50 per page, returns up to 51 for next-page detection). |
| `GET` | `/api/history` | `start`, `end`, `device`, `search`, `department`, `employee`, `punch`, `order`, `live`, `after`, `key`, `limit`, `export` | Keyset-paginated punch history (`{"rows", "more"}`) or streaming `csv` / `xlsx` attachment when `export` is set. |
| `POST` | `/api/local/profile` | `Profile` (`id`, `name`, `department`) | Saves local employee display name and department override. |
| `POST` | `/api/local/profiles/department` | `BulkDepartment` (`ids`, `department`) | Bulk-assigns a department to up to 200 employee IDs. |
| `POST` | `/api/local/corrections` | `Correction` (`event_id`, `corrected_at`, `reason`, `operator`) | Appends an immutable local timestamp correction. |
| `POST` | `/api/local/connections/{action}` | `action`: `test` \| `save`; body: `Device` | Probes a ZK TCP terminal (`test`) or saves connection + DPAPI PIN (`save`) and syncs `device_repo`. |
| `POST` | `/api/local/monitor/{key}/{action}` | `action`: `sync` \| `retire` | Triggers an immediate device poll (`sync`) or retires the device (`retire`). |
| `POST` | `/api/local/backup` | — | Signals the background backup loop to create a verified ZIP archive. |

### Discovery, Tenants & Device Registration ([app/modules/discovery/api/routes.py](file:///c:/Users/Admin/Desktop/app-001/app/modules/discovery/api/routes.py))

| Method | Path | Body | Description |
| --- | --- | --- | --- |
| `GET` | `/api/local/discovery` | — | Returns current discovery status, progress, warnings, OS network adapters, devices, and summary. |
| `POST` | `/api/local/discovery/refresh` | — | Forces an immediate background discovery scan (`{"started": bool}`). |
| `POST` | `/api/local/discovery/cancel` | — | Cancels an in-progress discovery scan (`{"cancelled": bool}`). |
| `POST` | `/api/local/discovery/verify` | `VerifyDeviceRequest` | Probes discovered device (`discovery_id`, optional `pin`) to verify serial identity and check duplicate registration. |
| `GET` | `/api/local/tenants` | — | Lists all configured tenants/organizations. |
| `POST` | `/api/local/tenants` | `CreateTenantRequest` | Creates (or returns existing case-insensitive) tenant. |
| `GET` | `/api/local/devices` | — | Lists registered devices enriched with tenant names, hardware metadata, and live monitor status. |
| `POST` | `/api/local/devices/register` | `RegisterDiscoveredDeviceRequest` | Verifies identity, prevents duplicates, creates tenant if requested, stores encrypted journal + MongoDB record, and starts monitoring. |
| `POST` | `/api/local/devices/{device_id}/reassign` | `ReassignDeviceRequest` | Reassigns a registered device to another tenant with an audited `registration_history` entry. |

---

## 6. Configuration Reference (`app/config.py`)

Settings are loaded from `config/settings.local.json` (with fallback to legacy root `settings.local.json`; having both raises `ConfigurationError`). Extra/unknown or duplicate JSON keys are rejected.

| Key | Type | Default | Constraints & Purpose |
| --- | --- | --- | --- |
| `server_port` | `int` | `8010` | `1024..65535`, must differ from `mongo_port`. |
| `mongo_port` | `int` | `27017` | `1..65535` on `127.0.0.1`. |
| `database` | `str` | `"eezee_attendance"` | Pattern `^[a-zA-Z][a-zA-Z0-9_-]{0,62}$`; cannot be reserved or `admin`/`config`/`local`. |
| `timeout_ms` | `int` | `1500` | MongoDB operation/selection deadline (`250..15000`). |
| `pool_size` | `int` | `8` | MongoDB `maxPoolSize` (`1..50`). |
| `recent_limit` | `int` | `20` | Default `/api/punches` limit (`1..100`). |
| `log_level` | `str` | `"info"` | `"info"`, `"warning"`, or `"error"`. |
| `timezone` | `str` | `"Asia/Kolkata"` | Valid IANA timezone used for reporting day boundaries. |
| `poll_seconds` | `int` | `5` | Device count-check interval (`3..120`). |
| `reconcile_minutes` | `int` | `60` | Full snapshot reconciliation interval (`5..1440`). |
| `backup_days` | `int` | `30` | ZIP backup retention window (`1..3650`). |
| `pending_batches` | `int` | `1000` | Max queued SQLite batches per device before deferring new snapshots (`1..100000`). |
| `reader_limit` | `int` | `4` | Max concurrent terminal polling threads (`1..16`). |
| `retry_max_seconds` | `int` | `120` | Exponential backoff ceiling (`5..1800`). |
| `health_seconds` | `int` | `15` | MongoDB background ping interval (`2..300`). |
| `device_timeout` | `int` | `5` | Terminal socket connect/read timeout in seconds (`1..30`). |
| `stream_seconds` | `float` | `0.75` | SSE revision check interval (`0.25..5`). |
| `log_bytes` | `int` | `2000000` | Rotating log file max size (`100000..100000000`). |
| `log_files` | `int` | `5` | Retained rotated log files (`1..50`). |
| `slow_ms` | `int` | `1000` | Slow HTTP response-start warning threshold (`100..60000`). |
| `daily_backup` | `bool` | `true` | Enable daily automatic MongoDB ZIP backups. |
| `lan_ip` | `str \| null` | `null` | Optional private non-loopback IPv4 address (e.g. `"192.168.1.224"`) to also bind the HTTP server and allow in `_LocalOnlyMiddleware`. |

---

## 7. Operations, CLI & Test Suite

### CLI Commands (`run.py`)

```powershell
# Start dashboard and background collectors
.\.venv\Scripts\python.exe -B run.py

# Check settings, frontend build, and MongoDB read access without polling devices
.\.venv\Scripts\python.exe -B run.py --check

# Print validated loopback origin for Vite proxy
.\.venv\Scripts\python.exe -B run.py --api-origin

# Register or remove Windows logon Task Scheduler job
.\.venv\Scripts\python.exe run.py --startup on
.\.venv\Scripts\python.exe run.py --startup off

# Verify and restore a backup archive into a fresh database
.\.venv\Scripts\python.exe run.py --restore "runtime\eezee_attendance\backups\ARCHIVE.zip" --target eezee_recovery
```

### Test Suite (`tests/`)

| Suite | File | Scope |
| --- | --- | --- |
| **Architecture** | [tests/architecture/test_boundaries.py](file:///c:/Users/Admin/Desktop/app-001/tests/architecture/test_boundaries.py) | Layer import rules and exclusion of `zk`/`pyzk`. |
| **Unit** | [tests/unit/test_attendance.py](file:///c:/Users/Admin/Desktop/app-001/tests/unit/test_attendance.py) | `OriginalPunch`, `LocalAdjustment`, repository cursor/dedup/history/presence behavior. |
| **Unit** | [tests/unit/test_terminal.py](file:///c:/Users/Admin/Desktop/app-001/tests/unit/test_terminal.py) | `Terminal` simulator, `permitted()` gate, snapshot & prefix rollover. |
| **Unit** | [tests/unit/test_settings.py](file:///c:/Users/Admin/Desktop/app-001/tests/unit/test_settings.py) | `Settings` defaults, overrides, `lan_ip` validation, legacy vs `config/` path precedence. |
| **Unit** | [tests/unit/test_files.py](file:///c:/Users/Admin/Desktop/app-001/tests/unit/test_files.py) | `tools/project_files.py` path sandboxing and atomic UTF-8 writes. |
| **Integration** | [tests/integration/test_http.py](file:///c:/Users/Admin/Desktop/app-001/tests/integration/test_http.py) | Read-only routes, degraded DB handling, `_LocalOnlyMiddleware` (including `lan_ip`), and Uvicorn SSE shutdown. |
| **Integration (opt-in)** | [tests/integration/test_monitor.py](file:///c:/Users/Admin/Desktop/app-001/tests/integration/test_monitor.py) | Full end-to-end test against an isolated `mongod` (`EEZEE_TEST_MONGOD`) covering device sync, outage/replay, adjustments, CSV/XLSX export, backup/restore, and retire. |

Run all isolated tests:

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

Run frontend type-check & production build:

```powershell
pnpm --dir frontend run build
```
