"""Background network detection and non-blocking device discovery orchestration."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
import logging
from threading import Event, Lock, Thread
from time import monotonic

from app.modules.devices.connection_manager import ConnectionManager
from app.modules.discovery.application.device_identification import (
    lookup_oui_vendor,
    normalize_mac,
    normalize_token,
)
from app.modules.discovery.domain.discovered_device import (
    DeviceStatus,
    DiscoveredDevice,
    NetworkInterfaceInfo,
)
from app.modules.discovery.infrastructure.discovery_cache import DiscoveryCache
from app.modules.discovery.infrastructure.discovery_providers import (
    classify_device,
    discover_mdns,
    discover_ssdp,
    discover_zk_tcp_devices,
    discover_zk_udp,
    read_arp_neighbors,
    resolve_hostnames,
)
from app.modules.discovery.infrastructure.network_interfaces import (
    detect_interfaces,
    evaluate_visibility_warnings,
    is_private_lan_ipv4,
    network_signature,
)

logger = logging.getLogger(__name__)


class DiscoveryService:
    """Coordinates automatic network detection and background device discovery."""

    def __init__(
        self,
        *,
        monitor,
        cache: DiscoveryCache,
        connection_manager: ConnectionManager,
        cooldown_seconds: float = 10.0,
    ):
        self.monitor = monitor
        self.cache = cache
        self.connection_manager = connection_manager
        self.cooldown_seconds = cooldown_seconds
        self._stop = Event()
        self._wake = Event()
        self._lock = Lock()
        self._scan_lock = Lock()
        self._cancel_scan = Event()
        self._scan_thread: Thread | None = None
        self._watch_thread: Thread | None = None
        self._interfaces: list[NetworkInterfaceInfo] = []
        self._last_signature: tuple = ()
        self._last_completed_at: float = 0.0
        self._backfilled = False

    def start(self) -> None:
        if self._watch_thread is not None:
            return
        self._interfaces = detect_interfaces(include_down=True)
        self._last_signature = network_signature(self._interfaces)
        self._watch_thread = Thread(target=self._watch_network_loop, name="discovery-netwatch", daemon=True)
        self._watch_thread.start()
        self.trigger_refresh(force=True)

    def close(self) -> None:
        self._stop.set()
        self._cancel_scan.set()
        self._wake.set()
        if self._watch_thread and self._watch_thread.is_alive():
            self._watch_thread.join(timeout=4)
        scan = self._scan_thread
        if scan and scan.is_alive():
            scan.join(timeout=4)

    def _ensure_backfill(self) -> None:
        if self._backfilled:
            return
        if getattr(self.monitor, "prepared", False):
            self.connection_manager.sync_journal_backfill()
            self._backfilled = True

    def _watch_network_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._ensure_backfill()
                current = detect_interfaces(include_down=True)
                sig = network_signature(current)
                if sig != self._last_signature:
                    prev_active = any(i.status == "up" and i.ipv4 for i in self._interfaces)
                    now_active = any(i.status == "up" and i.ipv4 for i in current)
                    self._interfaces = current
                    self._last_signature = sig
                    warnings = evaluate_visibility_warnings(current)
                    if not now_active:
                        self._cancel_scan.set()
                        self.cache.mark_all_offline("Network connection unavailable")
                        self.cache.set_progress(
                            status=DeviceStatus.OFFLINE,
                            progress=0,
                            stage="Network disconnected. Waiting for LAN or Wi-Fi connection.",
                            warnings=warnings,
                            error="No active LAN or Wi-Fi interface",
                        )
                        self.monitor.notify()
                    else:
                        if not prev_active:
                            logger.info("Network reconnected; refreshing discovery")
                        else:
                            logger.info("Network configuration changed; refreshing discovery")
                        self.monitor.notify()
                        self.trigger_refresh(force=True)
            except Exception as exc:
                logger.warning("Network monitor tick error (%s)", type(exc).__name__)
            self._wake.wait(3.0)
            self._wake.clear()

    def trigger_refresh(self, *, force: bool = False) -> bool:
        """Start background discovery without blocking the caller."""
        with self._lock:
            if self._stop.is_set():
                return False
            running = self._scan_thread is not None and self._scan_thread.is_alive()
            if running:
                if not force:
                    return False
                self._cancel_scan.set()
                old_thread = self._scan_thread
            else:
                old_thread = None

            if not force and (monotonic() - self._last_completed_at) < self.cooldown_seconds:
                return False

        if old_thread is not None:
            old_thread.join(timeout=2.5)

        with self._lock:
            if self._stop.is_set():
                return False
            if self._scan_thread is not None and self._scan_thread.is_alive():
                return False
            self._cancel_scan = Event()
            cancel_event = self._cancel_scan
            self.cache.set_progress(
                status=DeviceStatus.DISCOVERING,
                progress=5,
                stage="Detecting active network interfaces",
                error="",
            )
            self._scan_thread = Thread(
                target=self._run_discovery,
                args=(cancel_event,),
                name="discovery-scan",
                daemon=True,
            )
            self._scan_thread.start()
        self.monitor.notify()
        return True

    def cancel(self) -> bool:
        with self._lock:
            running = self._scan_thread is not None and self._scan_thread.is_alive()
            if not running:
                return False
            self._cancel_scan.set()
        self.cache.set_progress(
            status=DeviceStatus.DISCOVERED,
            progress=100,
            stage="Discovery cancelled",
        )
        self.monitor.notify()
        return True

    def _run_discovery(self, cancel_event: Event) -> None:
        if not self._scan_lock.acquire(timeout=2.0):
            return
        try:
            interfaces = detect_interfaces(include_down=True)
            self._interfaces = interfaces
            self._last_signature = network_signature(interfaces)
            warnings = evaluate_visibility_warnings(interfaces)

            active = [i for i in interfaces if i.status == "up" and i.ipv4]
            if not active:
                self.cache.mark_all_offline("No active LAN or Wi-Fi connection")
                self.cache.set_progress(
                    status=DeviceStatus.OFFLINE,
                    progress=0,
                    stage="No active LAN or Wi-Fi connection",
                    warnings=warnings,
                    error="Connect to Ethernet or Wi-Fi to discover local devices.",
                )
                self.monitor.notify()
                return

            self.cache.set_progress(
                status=DeviceStatus.DISCOVERING,
                progress=15,
                stage="Reading OS neighbor table and service advertisements",
                warnings=warnings,
                error="",
            )
            self.monitor.notify()

            arp_entries: list[dict] = []
            ssdp_entries: list[dict] = []
            mdns_entries: list[dict] = []
            zk_udp_entries: list[dict] = []
            port = getattr(self.monitor.settings, "device_port", 4370)

            with ThreadPoolExecutor(max_workers=4, thread_name_prefix="disc-src") as pool:
                fut_arp = pool.submit(read_arp_neighbors, active, cancel_event)
                fut_ssdp = pool.submit(discover_ssdp, active, cancel_event)
                fut_mdns = pool.submit(discover_mdns, active, cancel_event)
                fut_udp = pool.submit(discover_zk_udp, active, port, cancel_event)

                arp_entries, arp_warn = fut_arp.result()
                ssdp_entries, ssdp_warn = fut_ssdp.result()
                mdns_entries, mdns_warn = fut_mdns.result()
                zk_udp_entries = fut_udp.result()
                warnings.extend(arp_warn)
                warnings.extend(ssdp_warn)
                warnings.extend(mdns_warn)

            if cancel_event.is_set() or self._stop.is_set():
                return

            candidate_ips = {
                item["ip_address"]
                for item in (*arp_entries, *ssdp_entries, *mdns_entries, *zk_udp_entries)
                if item.get("ip_address") and is_private_lan_ipv4(item["ip_address"])
            }

            self.cache.set_progress(
                status=DeviceStatus.DISCOVERING,
                progress=45,
                stage="Identifying compatible biometric attendance terminals",
                warnings=warnings,
            )
            self.monitor.notify()

            # Never interrupt active live monitoring sessions for already-monitored devices.
            skip_ips = self.connection_manager.active_monitor_ips()

            def on_probe_progress(done: int, total: int) -> None:
                if cancel_event.is_set():
                    return
                pct = 45 + int((done / max(1, total)) * 40)
                self.cache.set_progress(
                    status=DeviceStatus.DISCOVERING,
                    progress=pct,
                    stage=f"Scanning local interfaces for attendance terminals ({done}/{total})",
                )
                self.monitor.notify()

            zk_tcp_entries = discover_zk_tcp_devices(
                active,
                candidate_ips,
                skip_ips,
                port,
                cancel_event,
                on_progress=on_probe_progress,
            )

            if cancel_event.is_set() or self._stop.is_set():
                return

            self.cache.set_progress(
                status=DeviceStatus.DISCOVERING,
                progress=90,
                stage="Resolving hostnames and merging multi-interface results",
            )

            merged_by_ip: dict[str, dict] = {}

            def merge_raw(item: dict) -> None:
                ip = item["ip_address"]
                existing = merged_by_ip.setdefault(ip, {"ip_address": ip, "sources": []})
                for k, v in item.items():
                    if v is None or k == "source":
                        continue
                    if k == "mdns_services":
                        existing.setdefault("mdns_services", []).extend(v)
                    elif k not in existing or not existing[k] or item.get("source") in ("zk_tcp", "ssdp"):
                        existing[k] = v
                if item.get("source") and item["source"] not in existing["sources"]:
                    existing["sources"].append(item["source"])

            for group in (arp_entries, mdns_entries, ssdp_entries, zk_udp_entries, zk_tcp_entries):
                for entry in group:
                    merge_raw(entry)

            # Re-read OS ARP table once after subnet probing so newly responsive hosts have MACs.
            fresh_arp, _ = read_arp_neighbors(active, cancel_event)
            for entry in fresh_arp:
                merge_raw(entry)

            # Also include actively monitored registered devices cleanly without interrupting them.
            runtime_map = self.connection_manager.runtime_status_by_id()
            for dev_id, rt in runtime_map.items():
                ip = rt.get("ip")
                if not ip or rt.get("retired"):
                    continue
                if ip in skip_ips:
                    rec = merged_by_ip.setdefault(ip, {"ip_address": ip, "sources": ["active_monitor"]})
                    rec.setdefault("port", rt.get("port") or port)
                    rec.setdefault("serial_number", rt.get("serial"))
                    rec.setdefault("device_name", rt.get("name"))
                    rec.setdefault("manufacturer", "ZKTeco")
                    rec["compatible"] = True
                    rec["identity_verified"] = bool(rt.get("serial"))
                    iface_match = next(
                        (i for i in active if i.subnet and is_private_lan_ipv4(ip) and i.name),
                        active[0] if active else None,
                    )
                    if iface_match and not rec.get("network_interface"):
                        rec["network_interface"] = iface_match.name
                        rec["connection_type"] = iface_match.kind if iface_match.kind in ("ethernet", "wifi") else "unknown"

            def build_cache_records() -> list[dict]:
                records: list[dict] = []
                for ip, rec in merged_by_ip.items():
                    mac = normalize_mac(rec.get("mac_address"))
                    if mac and not rec.get("manufacturer"):
                        rec["manufacturer"] = lookup_oui_vendor(mac)
                    dev_type, compatible, reason = classify_device(rec)
                    rec["device_type"] = dev_type
                    rec["compatible"] = compatible
                    rec["compatibility_reason"] = reason
                    for src in rec.get("sources") or ["network"]:
                        records.append(dict(rec, source=src))
                return records

            # Publish discovered devices immediately before optional reverse-DNS enrichment.
            self.cache.apply_scan_results(build_cache_records(), mark_missing_offline=True)
            self.cache.set_progress(
                status=DeviceStatus.DISCOVERING,
                progress=90,
                stage="Resolving hostnames and merging multi-interface results",
            )
            self.monitor.notify()

            unnamed_ips = [
                ip for ip, rec in merged_by_ip.items()
                if not rec.get("device_name")
            ]
            hostnames = resolve_hostnames(unnamed_ips, cancel_event, max_seconds=3.0)
            if hostnames and not cancel_event.is_set():
                for ip, host in hostnames.items():
                    if ip in merged_by_ip and not merged_by_ip[ip].get("device_name"):
                        merged_by_ip[ip]["device_name"] = host
                self.cache.apply_scan_results(build_cache_records(), mark_missing_offline=True)

            self._last_completed_at = monotonic()
            self.cache.set_progress(
                status=DeviceStatus.DISCOVERED,
                progress=100,
                stage="Discovery complete",
                warnings=warnings,
                error="",
            )
            self.monitor.notify()
        except Exception as exc:
            logger.error("Discovery scan failed (%s)", type(exc).__name__)
            self.cache.set_progress(
                status=DeviceStatus.ERROR,
                progress=0,
                stage="Discovery failed",
                error="Local network discovery failed. Check permissions and network connectivity.",
            )
            self.monitor.notify()
        finally:
            self._scan_lock.release()

    def get_snapshot(self) -> dict:
        self._ensure_backfill()
        interfaces = self._interfaces or detect_interfaces(include_down=True)
        meta, cached_devices = self.cache.snapshot_state()
        runtime_map = self.connection_manager.runtime_status_by_id()

        # Load all registered devices once so matching is fast and avoids N+1 DB queries.
        try:
            registered_docs = self.connection_manager.repository.list_registered_devices()
        except Exception:
            registered_docs = []

        reg_by_id = {doc["_id"]: doc for doc in registered_docs}
        key_index: dict[str, dict] = {}
        for doc in registered_docs:
            for k in doc.get("hardware_keys") or []:
                key_index[k] = doc
            norm_ser = normalize_token(doc.get("serial_number"))
            if norm_ser:
                key_index[f"serial:{norm_ser.lower()}"] = doc

        matched_registered_ids: set[str] = set()
        output_devices: list[dict] = []

        for dev in cached_devices:
            reg_doc = None
            if dev.registered_device_id and dev.registered_device_id in reg_by_id:
                reg_doc = reg_by_id[dev.registered_device_id]
            else:
                from app.modules.discovery.application.device_identification import build_hardware_identity
                identity = build_hardware_identity(
                    manufacturer_device_id=dev.manufacturer_device_id,
                    manufacturer=dev.manufacturer,
                    serial_number=dev.serial_number,
                    hardware_id=dev.hardware_id,
                    mac_address=dev.mac_address,
                    serial_verified=dev.identity_verified,
                )
                for key in identity.all_keys:
                    if key in key_index:
                        reg_doc = key_index[key]
                        break

            if reg_doc:
                reg_id = reg_doc["_id"]
                matched_registered_ids.add(reg_id)
                rt = runtime_map.get(reg_id, {})
                is_retired = reg_doc.get("status") == "RETIRED" or rt.get("retired")
                conn_status = (
                    DeviceStatus.OFFLINE
                    if is_retired
                    else (rt.get("connection_status") or dev.connection_status)
                )
                if not is_retired and dev.connection_status == DeviceStatus.CONNECTED and dev.identity_verified:
                    self.connection_manager.reconcile_discovered_endpoint(
                        reg_doc,
                        ip_address=dev.ip_address,
                        port=dev.port,
                        network_interface=dev.network_interface,
                        connection_type=dev.connection_type,
                        mac_address=dev.mac_address,
                        serial_verified=dev.identity_verified,
                    )
                reg_status = DeviceStatus.REGISTERED
                compat_status = DeviceStatus.COMPATIBLE
                compatible = True
                dev_type = "Biometric Attendance"
                serial_display = reg_doc.get("serial_number") or dev.serial_number
                display_name = rt.get("name") or reg_doc.get("display_name") or dev.device_name
            else:
                reg_id = None
                rt = {}
                conn_status = dev.connection_status
                compatible = dev.compatible
                compat_status = DeviceStatus.COMPATIBLE if compatible else DeviceStatus.UNSUPPORTED
                reg_status = (
                    dev.registration_status
                    if dev.registration_status in (DeviceStatus.VERIFYING, DeviceStatus.REGISTERING)
                    else (DeviceStatus.AVAILABLE_TO_REGISTER if compatible else DeviceStatus.UNSUPPORTED)
                )
                dev_type = dev.device_type
                serial_display = dev.serial_number
                display_name = dev.device_name

            output_devices.append({
                "discovery_id": dev.discovery_id,
                "device_name": display_name,
                "device_type": dev_type,
                "manufacturer": (dev.manufacturer or reg_doc.get("manufacturer")) if reg_doc else dev.manufacturer,
                "model": dev.model or (reg_doc.get("model") if reg_doc else None),
                "ip_address": dev.ip_address,
                "port": dev.port,
                "mac_address": dev.mac_address or (reg_doc.get("primary_mac") if reg_doc else None),
                "serial_number": serial_display,
                "network_interface": dev.network_interface,
                "network_interfaces": dev.network_interfaces,
                "connection_type": dev.connection_type,
                "discovery_sources": dev.discovery_sources,
                "auth_required": dev.auth_required,
                "identity_verified": bool(dev.identity_verified or reg_doc),
                "compatible": compatible,
                "compatibility_reason": dev.compatibility_reason,
                "discovery_status": meta["status"] if meta["status"] == DeviceStatus.DISCOVERING else dev.discovery_status,
                "compatibility_status": compat_status,
                "registration_status": reg_status,
                "connection_status": conn_status,
                "registered_device_id": reg_id,
                "first_seen": dev.first_seen,
                "last_seen": dev.last_seen,
                "error": rt.get("error") or dev.error,
            })

        # Ensure already-registered active devices that are currently offline still appear as REGISTERED + OFFLINE.
        for reg_id, doc in reg_by_id.items():
            if reg_id in matched_registered_ids or doc.get("status") == "RETIRED":
                continue
            rt = runtime_map.get(reg_id, {})
            if rt.get("retired"):
                continue
            conn_status = rt.get("connection_status") or DeviceStatus.OFFLINE
            last_seen = rt.get("communication") or (
                doc["updated_at"].isoformat() if isinstance(doc.get("updated_at"), datetime) else doc.get("updated_at")
            ) or datetime.now(UTC).isoformat()
            output_devices.append({
                "discovery_id": f"reg:{reg_id}",
                "device_name": rt.get("name") or doc.get("display_name") or doc.get("device_name") or doc.get("serial_number"),
                "device_type": "Biometric Attendance",
                "manufacturer": doc.get("manufacturer") or "ZKTeco",
                "model": doc.get("model"),
                "ip_address": rt.get("ip") or doc.get("ip_address") or "",
                "port": rt.get("port") or doc.get("port"),
                "mac_address": doc.get("primary_mac"),
                "serial_number": doc.get("serial_number"),
                "network_interface": doc.get("network_interface") or "Saved configuration",
                "network_interfaces": [doc["network_interface"]] if doc.get("network_interface") else [],
                "connection_type": doc.get("connection_type") or "unknown",
                "discovery_sources": ["registered_inventory"],
                "auth_required": False,
                "identity_verified": True,
                "compatible": True,
                "compatibility_reason": "Previously registered biometric attendance device",
                "discovery_status": DeviceStatus.DISCOVERED,
                "compatibility_status": DeviceStatus.COMPATIBLE,
                "registration_status": DeviceStatus.REGISTERED,
                "connection_status": conn_status,
                "registered_device_id": reg_id,
                "first_seen": doc["registered_at"].isoformat() if isinstance(doc.get("registered_at"), datetime) else "",
                "last_seen": last_seen,
                "error": rt.get("error"),
            })

        # Prioritize compatible and unregistered attendance machines first, then registered, then online, then offline.
        def sort_key(item: dict) -> tuple:
            is_unreg_compat = item["compatible"] and item["registration_status"] != DeviceStatus.REGISTERED
            is_reg = item["registration_status"] == DeviceStatus.REGISTERED
            is_online = item["connection_status"] in (DeviceStatus.CONNECTED, DeviceStatus.RECONNECTING)
            return (
                0 if is_unreg_compat else (1 if is_reg else 2),
                0 if is_online else 1,
                (item["device_name"] or "").lower(),
                item["ip_address"],
            )

        output_devices.sort(key=sort_key)

        summary = {
            "total_found": len(output_devices),
            "compatible_attendance": sum(1 for d in output_devices if d["compatible"]),
            "registered": sum(1 for d in output_devices if d["registration_status"] == DeviceStatus.REGISTERED),
            "available_to_register": sum(
                1 for d in output_devices
                if d["compatible"] and d["registration_status"] != DeviceStatus.REGISTERED
            ),
            "online": sum(1 for d in output_devices if d["connection_status"] == DeviceStatus.CONNECTED),
        }

        return {
            "status": meta["status"],
            "progress_percent": meta["progress_percent"],
            "stage": meta["stage"],
            "warnings": meta["warnings"],
            "error": meta["error"],
            "last_updated": meta["last_updated"],
            "networks": [
                {
                    "id": iface.id,
                    "name": iface.name,
                    "description": iface.description,
                    "kind": iface.kind,
                    "status": iface.status,
                    "ipv4": iface.ipv4,
                    "prefix_len": iface.prefix_len,
                    "subnet": iface.subnet,
                    "gateway": iface.gateway,
                    "mac_address": iface.mac_address,
                    "ssid": iface.ssid,
                }
                for iface in interfaces
            ],
            "devices": output_devices,
            "summary": summary,
        }
