# Project architecture

[Setup and configuration](../README.md) · [Complete source documentation](source-documentation.md)

```text
app/
  domain/                 Immutable attendance values and event identity
  application/            Workflows and interfaces for external operations
  api/                    HTTP routes and response models
  infrastructure/         Terminal, journal, supervision, MongoDB, backup, export, logging and Windows
  config.py               Settings validation and local path resolution
  bootstrap.py            Dependency wiring and resource lifetime
  main.py                 ASGI entry point
frontend/src/
  main.tsx                React entry point
  features/attendance/    Overview, punch history and corrections
  features/devices/       Connection management and sync history
  features/employees/     Directory, profiles and timeline navigation
  services/               HTTP transport, query cancellation, SSE
  shared/                 Response contracts and timestamp formatting
  styles/                 Shared SCSS entry point
tests/
  unit/                   Isolated validation and storage adapter checks
  integration/            HTTP application with an injected history reader
  architecture/           Layer dependencies and device driver exclusion
```

Keep a screen, its data hook and its API client together under `frontend/src/features/`. Move code into a shared module when multiple features use it. Keep generated frontend assets under `frontend/dist/`.

Run a single group by replacing `tests` with `tests/unit`, `tests/integration` or `tests/architecture` after `-s` in the test discovery command. The suite runs without MongoDB. The separate `run.py --check` command probes local MongoDB.

## Data flow

```text
Private LAN terminal → restricted TCP reader → SQLite journal → MongoDB
                                                             ↓
React UI ← refresh signal (SSE) + local HTTP queries ← FastAPI
```

- Domain and application rules are independent of FastAPI and MongoDB. The composition root creates a shared MongoDB client and starts the supervisor. The CLI and ASGI entry points share the same application factory.
- `terminal.py` uses a single outbound command gate. Only session setup, authentication, disconnect, the serial option, counts and bounded user-directory and attendance reads are supported. It never sends enable, disable, clear, clock, relay, biometric, configuration or event registration commands. There is no generic command endpoint. A failed protocol check closes the session. The reader supports ZK TCP only. The simulator exercises 72-byte directory entries and 40-byte attendance records with fragmented frames. Other record widths and real devices require further validation.
- `monitor.py` schedules a configurable number of concurrent readers (default four) with per-device exclusion, retry delays and a process lock. Reconnection and manual requests force full reconciliation. `journal.py` stores device configuration and pending batches in SQLite. Windows DPAPI protects communication keys. Only trusted local users should have access to the runtime directory.
- Hardware downloads can still be full snapshots. When a complete previously staged prefix is byte-identical, only the new tail is staged. Original IDs combine device identity, a fingerprint of the row and its occurrence within the snapshot. This preserves identical same-second events within a log. A device that clears or rolls its log and reuses indistinguishable records can make exact identity impossible. Never clear the terminal. Missed data already overwritten before collection cannot be recovered by software.
- `application/reporting.py` owns date ranges, export selection and the reporting port. The repository implements ordering and cursor filtering. `mongo.py` verifies additive index versions on startup and storage recovery. `repository.py` submits bounded unordered batches and checks duplicate identities against original values. Identity conflicts block that device's queue while others continue. A checkpoint advances only after all earlier batches have been acknowledged. Originals are insert-only through this application. Separate local profiles and adjustment documents support display changes. Provision database permissions separately.
- `api/console.py` provides local queries, filtered keyset history, CSV/XLSX export, updates and local management requests. The API binds to loopback. Local changes require a custom header and same-origin browser requests. There is no application login or verified operator identity. Operator names on adjustments are self-reported.
- `backup.py` pauses application MongoDB writers while reading the collections. Collection into the journal continues. Backups cover application-owned data only. Other writers would invalidate consistency assumptions.

## Deployment boundaries

No live client terminal was used for development. Confirm terminal support, serial identity, response formats, original time and non-disruptive operation in a controlled environment before production use. Device attendance times are interpreted using the selected IANA timezone. Set this correctly before the first import. Ambiguous local times around a daylight-saving transition need manual review.

Large-scale throughput and multi-day operation require deployment benchmarks. The legacy outbound webhook, manual punch creation, biometric operations and HR workflows are not part of this workspace. No legacy configuration or production attendance was imported automatically.
