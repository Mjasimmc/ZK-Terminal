# Eezee attendance

Windows attendance monitor with local MongoDB, background polling and a browser dashboard. It runs separately from the original project. No terminal is preconfigured. Hardware communication uses a restricted ZK TCP reader. Only the local application stores changes.

## Start

Double-click **run.bat**. Open the address printed in the console, normally [127.0.0.1 on port 8010](http://127.0.0.1:8010). Press Ctrl+C to stop. The launcher uses the project Python environment and compiled assets. Node and pnpm are only needed for building or developing the frontend.

The app binds to IPv4 loopback. It has no login and is intended for a trusted local computer. The dashboard shows storage errors separately from empty attendance. A health ping only measures reachability. The check command also tries a bounded query with no record output.

## First use

1. Ensure local MongoDB is available. Use a dedicated application database. Normal startup automatically creates indexes in that database.
2. Open Devices, choose Add device and supply the actual private IPv4 address, port, communication key and timezone. Use the same Windows account for setup and later launches. Test connection reads the terminal serial and counts. Save performs a fresh test.
3. Confirm compatibility on a non-production device with the same firmware before client deployment. Only enable direction interpretation after independently confirming what codes 0 and 1 mean. Unknown directions stay unknown.
4. Check the device serial, last contact and last successful import. The default poll interval is five seconds. A full snapshot runs at startup, after a failure, by manual request and at the configured reconciliation interval. A count change also triggers a read. Some devices require a full log transfer for each change.
5. Keep the Python process running. Closing the browser or pausing the live display leaves collection running. Live shows the most recent 100 arrivals. Use History for all matching records. Select an employee for a timeline and use Review to append a local correction. Original timestamps remain visible and unchanged. Exports include the latest correction separately.

The system uses server-sent events. The Live updates indicator describes the connection between browser and service. Device status and database status are independent. Enrolment counts are device-specific. A person enrolled on two machines can be counted twice.

See the [complete source documentation](docs/source-documentation.md) for a full explanation of modules, subsystems, database schemas, and HTTP endpoints, and the [audit and migration map](docs/migration.md) for rollout constraints.

## Project map

| Location | Contents |
| --- | --- |
| [app](app/) | Python backend with domain, application, API and infrastructure packages |
| [frontend/src](frontend/src/) | React entry point, feature folders and shared styles |
| [config](config/) | Settings example and optional local overrides |
| [requirements](requirements/) | Python runtime dependencies, development dependencies and lockfile |
| [tests](tests/) | Unit, integration and architecture checks |
| [docs](docs/architecture.md) | Dependency rules, project layout and data ownership |
| `runtime/` | Device registry, pending events, backups, logs and optional offline wheels, excluded from version control |

The root commands `run.bat`, `run.py` and `setup.ps1` remain the entry points.

## Setup and verification

The working environment uses Python 3.13, Node 22 and pnpm 12. Run commands from the project directory in PowerShell.

| Command | Purpose |
| --- | --- |
| `.\setup.ps1` | Create the isolated environment if missing, install pinned packages, rebuild the UI and verify the project |
| `.\setup.ps1 -VerifyOnly` | Check installed dependencies, run tests and check the local dashboard build and database |
| `.\setup.ps1 -Offline` | Repeat setup using installed packages or local caches |
| `.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v` | Run isolated tests without MongoDB or hardware |
| `.\.venv\Scripts\python.exe -B run.py --check` | Check settings, build presence, MongoDB ping and read access |
| `.\.venv\Scripts\python.exe -B run.py` | Run the API and serve the built dashboard |
| `pnpm --dir frontend run dev` | Run Vite alongside the API for development |
| `pnpm --dir frontend run build` | Type-check and rebuild the dashboard |

A fresh offline installation requires matching Python wheels in `runtime/wheels` and the pnpm store populated for the target machine. Prepare wheels on a matching connected installation with `.\.venv\Scripts\python.exe -m pip download -r requirements/requirements.lock -d runtime/wheels`. Setup never installs, starts or reconfigures MongoDB. If MongoDB is unavailable the check exits unsuccessfully, but the dashboard can still run in degraded mode.

The Python lock records the tested Windows environment including test dependencies. After changing direct requirements, rebuild the lock from a clean isolated environment and check it with the suite. Keep the frontend lockfile with package changes.

## Local project files

Use [the Python helper](tools/project_files.py) for UTF-8 files under this workspace. Write replaces the destination atomically, creating parent directories as needed. Replace requires exactly one match. The tool excludes runtime data, installed dependencies, Git metadata and compiled assets. It has no hardware or database interface.

```powershell
python tools/project_files.py read config/settings.example.json
python tools/project_files.py write docs/example.txt --text "Example"
python tools/project_files.py replace docs/example.txt "Example" "Updated"
```

## Configuration

No configuration file is required. Create `config/settings.local.json` to override only the settings you need. The full [example](config/settings.example.json) tracks the [validated defaults](app/config.py).

```json
{
  "server_port": 8111,
  "recent_limit": 30
}
```

Older installations can keep their root-level `settings.local.json`. If both copies exist, startup stops and identifies the conflict. Keep one file after reconciling your settings.

Restart the API and any running Vite dev server after editing settings. Vite reads the same validated origin via `run.py --api-origin`. Compiled assets use relative HTTP paths. Unknown or duplicate keys, malformed JSON, invalid ranges, reserved database names and port conflicts stop startup. Configuration cannot enable hardware access or change the bind address.

| Key | Purpose |
| --- | --- |
| server_port | Local HTTP port, 1024 to 65535 |
| mongo_port | Direct connection to MongoDB on 127.0.0.1 |
| database | Dedicated database, default `eezee_attendance` |
| timeout_ms | MongoDB operation deadline, 250 to 15000 ms |
| pool_size | Maximum pooled connections, 1 to 50 |
| recent_limit | Default number of displayed punches, 1 to 100 |
| timezone | Reporting timezone, Asia/Kolkata by default |
| poll_seconds | Count polling interval from 3 to 120 seconds |
| reconcile_minutes | Full recheck interval from 5 minutes to one day |
| daily_backup | Automatic local backups when there is attendance data |
| backup_days | Backup retention from 1 to 3650 days, default 30. Original punches have no automatic expiry |
| log_level | info, warning or error |
| reader_limit | Concurrent terminal reads, default 4 |
| pending_batches | Pause new snapshots per device at this many queued batches, default 1000. An in-progress snapshot can finish |
| retry_max_seconds | Upper bound for randomized recovery delays, default 120 |
| device_timeout | Terminal socket timeout in seconds, default 5 |
| health_seconds | MongoDB background ping interval, default 15 |
| stream_seconds | SSE revision check interval, default 0.75 |
| slow_ms | Log slow HTTP response setup above this threshold, default 1000 |
| log_bytes, log_files | Rotation size and retained file count, defaults 2000000 and 5 |
| lan_ip | Optional private non-loopback IPv4 address to expose the HTTP dashboard/API on LAN alongside 127.0.0.1 |

Use GET /api/health for a direct ping and GET /api/ready for last known storage and worker readiness. Readiness returns HTTP 503 during storage failure. A disconnected device is reported separately in /api/system. Monitor pending counts and disk space during outages. A waiting device resumes polling after the journal drains below the threshold. Device capacity determines how long missed records remain available.

The normal launcher writes rotating JSON Lines application logs under `runtime/logs` with five 2 MB backups. HTTP access logs are off. The current local MongoDB adapter expects an accessible local database without application-supplied credentials. Keep secrets and employee data out of settings and source control.

## Windows startup

To opt in, run `.\.venv\Scripts\python.exe run.py --startup on`. This registers a Task Scheduler job for the current user's sign-in with restart on failure. It uses pythonw and writes logs under runtime. Use `--startup off` to unregister. Registration does not start the process immediately. A second monitor for the same workspace and database cannot acquire the process lock. The MongoDB server must be available separately.

## Backups and restore

Use Devices → Back up MongoDB for an immediate request. Verified ZIP archives live under `runtime/<database>/backups`. They include stored original records, employee profiles, corrections, completed runs and a device list without credentials. Archives contain sensitive data and are not encrypted. Restrict filesystem access and copy verified backups to separate protected storage. Pending events and keys remain in the local runtime directory. Preserve that directory and the settings file during upgrades.

Restore only a trusted archive into a new database. From the project root run

```powershell
.\.venv\Scripts\python.exe run.py --restore "runtime\eezee_attendance\backups\ARCHIVE.zip" --target eezee_recovery
```

The restore refuses the active database and populated targets. It verifies archive digests and compares restored counts. An interrupted restore can leave a partial staging database. Choose a fresh target for another attempt. Verify the restored records before switching the local database setting and restarting. Restored device entries are disabled and must be reconnected with fresh credentials. Restoration never sends records to a terminal.

## Validation

The default suite uses in-memory fixtures. To include the database outage, replay, duplicate and backup tests, point `EEZEE_TEST_MONGOD` to a local mongod executable before test discovery. The test uses its own temporary directory and loopback port and interrupts only the process it creates. It uses a simulated terminal. No test needs real device credentials.
