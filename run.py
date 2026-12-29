"""Run the dashboard, or check local prerequisites without starting a server."""

import argparse

from app.application.ports import StorageUnavailable
from app.config import ConfigurationError, DIST, HOST, Settings, load_settings
from app.infrastructure.logging_config import configure_logging


def check(settings: Settings) -> int:
    from app.bootstrap import open_history

    print(f"Settings OK. Dashboard address {settings.origin}")
    ready = (DIST / "index.html").is_file()
    print("Dashboard build present" if ready else "Dashboard missing. Run setup.ps1")
    with open_history(settings) as history:
        try:
            history.check()
            history.recent(1)
        except StorageUnavailable:
            print("MongoDB read failed. Check the local port, database and permissions.")
            return 1
    print("MongoDB ping and local history query succeeded. Machine access disabled.")
    return 0 if ready else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Eezee local attendance")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Read-only environment check")
    mode.add_argument("--api-origin", action="store_true", help="Print the validated Vite proxy target")
    mode.add_argument("--startup", choices=("on", "off"), help="Manage the current user's sign-in task")
    mode.add_argument("--restore", metavar="ARCHIVE", help="Verify and restore into an empty database")
    parser.add_argument("--target", help="New database name for --restore")
    args = parser.parse_args()
    if bool(args.restore) != bool(args.target):
        parser.error("--restore and --target must be used together")
    try:
        settings = load_settings()
    except ConfigurationError as error:
        parser.error(str(error))
    if args.startup:
        from app.infrastructure.windows import startup
        startup(args.startup == "on")
        print(f"Windows sign-in task {args.startup}")
        return 0
    if args.restore:
        from pathlib import Path
        from app.infrastructure.backup import restore
        from app.infrastructure.journal import Journal
        from app.config import RUNTIME
        from app.infrastructure.mongo import open_database
        from app.infrastructure.repository import Repository
        target = Settings(database=args.target).database
        if target.lower() == settings.database.lower():
            parser.error("Choose a fresh database separate from the active one")
        folder = RUNTIME / target
        if (folder / "monitor.sqlite").exists():
            parser.error("Target already has a device registry. Choose a new database name.")
        with open_database(port=settings.mongo_port, name=target,
                           timeout_ms=30000, pool_size=2) as database:
            devices = restore(Path(args.restore), database)
            Journal(folder).restore_disabled(devices)
            Repository(database).prepare()
        print(f"Verified database restored to {target}. Active database unchanged.")
        return 0
    if args.api_origin:
        print(settings.origin)
        return 0
    if args.check:
        return check(settings)

    import errno
    import logging
    import socket
    import uvicorn
    from uvicorn.main import STARTUP_FAILURE
    from app.bootstrap import create_app

    configure_logging(settings)
    print(f"Eezee Attendance Monitoring System {settings.origin}", flush=True)
    app = create_app(settings=settings)
    uvicorn_log = logging.getLogger("uvicorn.error")

    sockets: list[socket.socket] | None = None
    if settings.lan_ip and settings.lan_ip != HOST:
        bound: list[socket.socket] = []
        for bind_host in (HOST, settings.lan_ip):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind((bind_host, settings.server_port))
                sock.set_inheritable(True)
                bound.append(sock)
            except OSError as exc:
                sock.close()
                if bind_host == HOST or exc.errno in {errno.EADDRINUSE, 10048}:
                    for existing in bound:
                        existing.close()
                    uvicorn_log.error(exc)
                    return STARTUP_FAILURE
                uvicorn_log.warning("LAN address %s unavailable (%s); serving on %s only", bind_host, exc, HOST)
        sockets = bound
        for sock in sockets:
            host_addr, port_num = sock.getsockname()[:2]
            if host_addr != HOST:
                print(f"Eezee Attendance Monitoring System (LAN) http://{host_addr}:{port_num}", flush=True)
            uvicorn_log.info("Uvicorn running on http://%s:%d (Press CTRL+C to quit)", host_addr, port_num)

    class _ManagedServer(uvicorn.Server):
        """Notify streaming endpoints before Uvicorn waits for active tasks to drain."""

        async def shutdown(self, sockets=None) -> None:
            app.state.shutdown_event.set()
            await super().shutdown(sockets=sockets)

    uvicorn_config = uvicorn.Config(
        app,
        host=HOST,
        port=settings.server_port,
        workers=1,
        timeout_graceful_shutdown=5,
        log_config=None,
        access_log=False,
        log_level=settings.log_level,
        proxy_headers=False,
    )
    server = _ManagedServer(uvicorn_config)
    try:
        server.run(sockets=sockets)
    except KeyboardInterrupt:
        pass
    finally:
        if sockets and not server.started:
            for sock in sockets:
                sock.close()
    return 0 if server.started else STARTUP_FAILURE


if __name__ == "__main__":
    import logging
    try:
        raise SystemExit(main())
    finally:
        logging.shutdown()
