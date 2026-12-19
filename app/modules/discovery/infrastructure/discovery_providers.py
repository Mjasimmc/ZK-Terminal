"""Authorized local network discovery providers (OS ARP, SSDP, mDNS, and ZK biometric probe)."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
import ctypes
from ctypes import wintypes
import http.client
from ipaddress import IPv4Address, IPv4Network
import logging
import os
import re
import socket
import struct
from threading import Event
from time import monotonic
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

from app.infrastructure import terminal
from app.modules.discovery.application.device_identification import (
    lookup_oui_vendor,
    normalize_mac,
    normalize_token,
)
from app.modules.discovery.domain.discovered_device import NetworkInterfaceInfo
from app.modules.discovery.infrastructure.network_interfaces import is_private_lan_ipv4

logger = logging.getLogger(__name__)

_SSDP_ADDR = ("239.255.255.250", 1900)
_MDNS_ADDR = ("224.0.0.251", 5353)
_ZK_CMD_CONNECT = 1000
_ZK_REPLY_OK = 2000
_ZK_REPLY_UNAUTH = 2005


if os.name == "nt":
    class _MIB_IPNETROW(ctypes.Structure):
        _fields_ = [
            ("dwIndex", wintypes.DWORD),
            ("dwPhysAddrLen", wintypes.DWORD),
            ("bPhysAddr", ctypes.c_ubyte * 8),
            ("dwAddr", wintypes.DWORD),
            ("dwType", wintypes.DWORD),
        ]


def _interface_for_ip(ip: str, interfaces: list[NetworkInterfaceInfo]) -> NetworkInterfaceInfo | None:
    try:
        addr = IPv4Address(ip)
    except ValueError:
        return None
    for iface in interfaces:
        if iface.subnet:
            try:
                if addr in IPv4Network(iface.subnet, strict=False):
                    return iface
            except ValueError:
                continue
    return interfaces[0] if interfaces else None


def read_arp_neighbors(
    interfaces: list[NetworkInterfaceInfo],
    cancel_event: Event,
) -> tuple[list[dict], list[str]]:
    """Read OS IPv4 ARP/neighbor table entries mapped to active physical interfaces."""
    if os.name != "nt" or cancel_event.is_set():
        return [], []

    active = [i for i in interfaces if i.status == "up" and i.ipv4]
    if not active:
        return [], []

    by_index = {i.if_index: i for i in active if i.if_index is not None}
    own_ips = {i.ipv4 for i in active if i.ipv4}

    iphlpapi = ctypes.WinDLL("iphlpapi")
    size = wintypes.ULONG(0)
    iphlpapi.GetIpNetTable(None, ctypes.byref(size), False)
    if size.value < 4:
        return [], []
    buf = ctypes.create_string_buffer(size.value)
    ret = iphlpapi.GetIpNetTable(buf, ctypes.byref(size), False)
    if ret != 0:
        return [], ["OS neighbor table unavailable under current network permissions."]

    raw = buf.raw
    count = struct.unpack_from("<I", raw, 0)[0]
    row_size = ctypes.sizeof(_MIB_IPNETROW)
    entries: list[dict] = []

    for idx in range(count):
        if cancel_event.is_set():
            break
        offset = 4 + idx * row_size
        if offset + row_size > len(raw):
            break
        row = _MIB_IPNETROW.from_buffer_copy(raw, offset)
        if row.dwType not in (3, 4):
            continue
        ip = socket.inet_ntoa(struct.pack("<I", row.dwAddr))
        if ip in own_ips:
            continue
        try:
            addr = IPv4Address(ip)
        except ValueError:
            continue
        if addr.is_multicast or addr.is_loopback or addr.is_link_local or addr.is_unspecified:
            continue
        if ip.endswith(".255") or ip.endswith(".0"):
            continue
        iface = by_index.get(int(row.dwIndex)) or _interface_for_ip(ip, active)
        if not iface:
            continue
        if iface.subnet:
            try:
                net = IPv4Network(iface.subnet, strict=False)
                if addr == net.broadcast_address or addr == net.network_address:
                    continue
            except ValueError:
                pass
        raw_mac = ":".join(f"{b:02x}" for b in row.bPhysAddr[:row.dwPhysAddrLen])
        mac = normalize_mac(raw_mac)
        if not mac:
            continue
        entries.append({
            "ip_address": ip,
            "mac_address": mac,
            "manufacturer": lookup_oui_vendor(mac),
            "network_interface": iface.name,
            "connection_type": iface.kind if iface.kind in ("ethernet", "wifi") else "unknown",
            "is_gateway": ip == iface.gateway,
            "source": "os_arp",
        })
    return entries, []


def _fetch_ssdp_description(location: str) -> dict:
    parsed = urlparse(location)
    if parsed.scheme != "http" or not parsed.hostname or not is_private_lan_ipv4(parsed.hostname):
        return {}
    port = parsed.port or 80
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    conn = None
    try:
        conn = http.client.HTTPConnection(parsed.hostname, port, timeout=0.9)
        conn.request("GET", path, headers={"User-Agent": "EezeeDiscovery/1.0"})
        resp = conn.getresponse()
        if resp.status != 200:
            return {}
        body = resp.read(65536)
    except (OSError, http.client.HTTPException, ValueError):
        return {}
    finally:
        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return {}

    def find_text(tag_name: str) -> str | None:
        for elem in root.iter():
            local = elem.tag.rsplit("}", 1)[-1]
            if local == tag_name and elem.text:
                val = normalize_token(elem.text)
                if val:
                    return val
        return None

    return {
        "device_name": find_text("friendlyName"),
        "manufacturer": find_text("manufacturer"),
        "model": find_text("modelName") or find_text("modelNumber"),
        "serial_number": find_text("serialNumber"),
        "udn": find_text("UDN"),
        "upnp_type": find_text("deviceType"),
    }


def discover_ssdp(
    interfaces: list[NetworkInterfaceInfo],
    cancel_event: Event,
) -> tuple[list[dict], list[str]]:
    """Discover local devices advertising UPnP / SSDP services."""
    active = [i for i in interfaces if i.status == "up" and is_private_lan_ipv4(i.ipv4)]
    if not active or cancel_event.is_set():
        return [], []

    payload = (
        "M-SEARCH * HTTP/1.1\r\n"
        "HOST: 239.255.255.250:1900\r\n"
        'MAN: "ssdp:discover"\r\n'
        "MX: 1\r\n"
        "ST: ssdp:all\r\n\r\n"
    ).encode("ascii")

    seen: dict[str, dict] = {}
    warnings: list[str] = []

    for iface in active:
        if cancel_event.is_set() or not iface.ipv4:
            break
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        try:
            sock.settimeout(0.25)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(iface.ipv4))
            sock.bind((iface.ipv4, 0))
            sock.sendto(payload, _SSDP_ADDR)
            deadline = monotonic() + 1.25
            while monotonic() < deadline and not cancel_event.is_set():
                try:
                    data, addr = sock.recvfrom(4096)
                except TimeoutError:
                    continue
                ip = addr[0]
                if ip == iface.ipv4 or not is_private_lan_ipv4(ip):
                    continue
                headers = {}
                for line in data.decode("utf-8", errors="ignore").splitlines()[1:]:
                    if ":" in line:
                        k, _, v = line.partition(":")
                        headers[k.strip().lower()] = v.strip()
                entry = seen.setdefault(ip, {
                    "ip_address": ip,
                    "network_interface": iface.name,
                    "connection_type": iface.kind if iface.kind in ("ethernet", "wifi") else "unknown",
                    "source": "ssdp",
                    "locations": set(),
                    "servers": [],
                    "usns": [],
                })
                if headers.get("location"):
                    entry["locations"].add(headers["location"])
                if headers.get("server"):
                    entry["servers"].append(headers["server"])
                if headers.get("usn"):
                    entry["usns"].append(headers["usn"])
        except OSError as exc:
            logger.debug("SSDP unavailable on %s (%s)", iface.name, type(exc).__name__)
            warnings.append(f"SSDP multicast discovery restricted on {iface.name}.")
        finally:
            sock.close()

    results: list[dict] = []
    locations_to_fetch = [(ip, next(iter(item["locations"]))) for ip, item in seen.items() if item["locations"]]
    descriptions: dict[str, dict] = {}
    if locations_to_fetch and not cancel_event.is_set():
        with ThreadPoolExecutor(max_workers=8, thread_name_prefix="ssdp-xml") as pool:
            futures = {pool.submit(_fetch_ssdp_description, url): ip for ip, url in locations_to_fetch}
            for fut in as_completed(futures):
                if cancel_event.is_set():
                    break
                ip = futures[fut]
                try:
                    descriptions[ip] = fut.result()
                except Exception:
                    descriptions[ip] = {}

    for ip, item in seen.items():
        desc = descriptions.get(ip, {})
        usn_uuid = None
        for usn in item["usns"]:
            match = re.search(r"uuid:([0-9a-fA-F-]{8,64})", usn)
            if match:
                usn_uuid = match.group(1)
                break
        if not usn_uuid and desc.get("udn"):
            match = re.search(r"uuid:([0-9a-fA-F-]{8,64})", desc["udn"])
            if match:
                usn_uuid = match.group(1)

        results.append({
            "ip_address": ip,
            "device_name": desc.get("device_name"),
            "manufacturer": desc.get("manufacturer"),
            "model": desc.get("model"),
            "serial_number": desc.get("serial_number"),
            "manufacturer_device_id": usn_uuid,
            "upnp_type": desc.get("upnp_type"),
            "server": item["servers"][0] if item["servers"] else None,
            "network_interface": item["network_interface"],
            "connection_type": item["connection_type"],
            "source": "ssdp",
        })
    return results, warnings


def _encode_dns_name(name: str) -> bytes:
    parts = [part.encode("utf-8") for part in name.strip(".").split(".") if part]
    return b"".join(bytes([len(part)]) + part for part in parts) + b"\x00"


def _read_dns_name(packet: bytes, offset: int) -> tuple[str, int]:
    labels: list[str] = []
    jumped = False
    original_next = offset
    visited: set[int] = set()
    while offset < len(packet):
        if offset in visited:
            break
        visited.add(offset)
        length = packet[offset]
        if length == 0:
            if not jumped:
                original_next = offset + 1
            break
        if (length & 0xC0) == 0xC0:
            if offset + 1 >= len(packet):
                break
            pointer = ((length & 0x3F) << 8) | packet[offset + 1]
            if not jumped:
                original_next = offset + 2
            offset = pointer
            jumped = True
            continue
        offset += 1
        labels.append(packet[offset:offset + length].decode("utf-8", errors="ignore"))
        offset += length
    return ".".join(labels), original_next


def _build_mdns_query(services: tuple[str, ...]) -> bytes:
    header = struct.pack(">HHHHHH", 0, 0, len(services), 0, 0, 0)
    questions = b"".join(_encode_dns_name(svc) + struct.pack(">HH", 12, 1) for svc in services)
    return header + questions


def discover_mdns(
    interfaces: list[NetworkInterfaceInfo],
    cancel_event: Event,
) -> tuple[list[dict], list[str]]:
    """Discover local devices advertising mDNS / DNS-SD services."""
    active = [i for i in interfaces if i.status == "up" and is_private_lan_ipv4(i.ipv4)]
    if not active or cancel_event.is_set():
        return [], []

    query = _build_mdns_query((
        "_services._dns-sd._udp.local",
        "_http._tcp.local",
        "_device-info._tcp.local",
        "_workstation._tcp.local",
    ))
    seen: dict[str, dict] = {}
    warnings: list[str] = []

    for iface in active:
        if cancel_event.is_set() or not iface.ipv4:
            break
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        try:
            sock.settimeout(0.25)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(iface.ipv4))
            sock.bind((iface.ipv4, 0))
            sock.sendto(query, _MDNS_ADDR)
            deadline = monotonic() + 1.15
            while monotonic() < deadline and not cancel_event.is_set():
                try:
                    packet, addr = sock.recvfrom(4096)
                except TimeoutError:
                    continue
                ip = addr[0]
                if ip == iface.ipv4 or not is_private_lan_ipv4(ip) or len(packet) < 12:
                    continue
                _, flags, qdcount, ancount, nscount, arcount = struct.unpack_from(">6H", packet, 0)
                if not (flags & 0x8000):
                    continue
                pos = 12
                for _ in range(qdcount):
                    _, pos = _read_dns_name(packet, pos)
                    pos += 4
                entry = seen.setdefault(ip, {
                    "ip_address": ip,
                    "network_interface": iface.name,
                    "connection_type": iface.kind if iface.kind in ("ethernet", "wifi") else "unknown",
                    "source": "mdns",
                    "names": [],
                    "services": [],
                    "txt": {},
                })
                total_rrs = min(ancount + nscount + arcount, 64)
                for _ in range(total_rrs):
                    if pos >= len(packet):
                        break
                    rr_name, pos = _read_dns_name(packet, pos)
                    if pos + 10 > len(packet):
                        break
                    rtype, _, _, rdlen = struct.unpack_from(">HHIH", packet, pos)
                    pos += 10
                    rdata_end = min(pos + rdlen, len(packet))
                    if rtype == 1 and rdlen == 4:
                        host_label = rr_name.split(".")[0]
                        if host_label:
                            entry["names"].append(host_label)
                    elif rtype == 12:
                        ptr_target, _ = _read_dns_name(packet, pos)
                        if ptr_target:
                            entry["services"].append(ptr_target)
                    elif rtype == 33 and pos + 6 <= rdata_end:
                        target, _ = _read_dns_name(packet, pos + 6)
                        if target:
                            entry["names"].append(target.split(".")[0])
                    elif rtype == 16:
                        idx = pos
                        while idx < rdata_end:
                            seg_len = packet[idx]
                            idx += 1
                            raw_kv = packet[idx:min(idx + seg_len, rdata_end)].decode("utf-8", errors="ignore")
                            idx += seg_len
                            if "=" in raw_kv:
                                k, _, v = raw_kv.partition("=")
                                entry["txt"][k.lower()] = v
                    pos = rdata_end
        except OSError as exc:
            logger.debug("mDNS unavailable on %s (%s)", iface.name, type(exc).__name__)
            warnings.append(f"mDNS service discovery restricted on {iface.name}.")
        finally:
            sock.close()

    results: list[dict] = []
    for ip, item in seen.items():
        txt = item["txt"]
        friendly = next((n for n in item["names"] if n and not n.startswith("_")), None)
        if not friendly and item["services"]:
            friendly = item["services"][0].split(".")[0]
        results.append({
            "ip_address": ip,
            "device_name": normalize_token(friendly),
            "model": normalize_token(txt.get("model") or txt.get("ty")),
            "manufacturer": normalize_token(txt.get("mfg") or txt.get("manufacturer")),
            "serial_number": normalize_token(txt.get("sn") or txt.get("serial")),
            "mdns_services": item["services"],
            "network_interface": item["network_interface"],
            "connection_type": item["connection_type"],
            "source": "mdns",
        })
    return results, warnings


def _zk_udp_checksum(raw: bytes) -> int:
    words = raw + bytes(len(raw) % 2)
    total = sum(struct.unpack(f"<{len(words) // 2}H", words))
    while total > 0xFFFF:
        total = (total & 0xFFFF) + (total >> 16)
    return (~total) & 0xFFFF


def discover_zk_udp(
    interfaces: list[NetworkInterfaceInfo],
    port: int,
    cancel_event: Event,
) -> list[dict]:
    """Send manufacturer-supported ZK UDP broadcast discovery on private LAN subnets."""
    active = [i for i in interfaces if i.status == "up" and is_private_lan_ipv4(i.ipv4) and i.subnet]
    if not active or cancel_event.is_set():
        return []

    raw = struct.pack("<4H", _ZK_CMD_CONNECT, 0, 0, 0)
    packet = struct.pack("<4H", _ZK_CMD_CONNECT, _zk_udp_checksum(raw), 0, 0)
    results: dict[str, dict] = {}

    for iface in active:
        if cancel_event.is_set() or not iface.ipv4 or not iface.subnet:
            break
        try:
            broadcast = str(IPv4Network(iface.subnet, strict=False).broadcast_address)
        except ValueError:
            continue
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        try:
            sock.settimeout(0.25)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind((iface.ipv4, 0))
            sock.sendto(packet, (broadcast, port))
            deadline = monotonic() + 0.8
            while monotonic() < deadline and not cancel_event.is_set():
                try:
                    data, addr = sock.recvfrom(1024)
                except TimeoutError:
                    continue
                ip = addr[0]
                if ip == iface.ipv4 or len(data) < 8 or not is_private_lan_ipv4(ip):
                    continue
                code = struct.unpack_from("<H", data, 0)[0]
                if code in (_ZK_REPLY_OK, _ZK_REPLY_UNAUTH):
                    results[ip] = {
                        "ip_address": ip,
                        "port": port,
                        "compatible": True,
                        "auth_required": code == _ZK_REPLY_UNAUTH,
                        "network_interface": iface.name,
                        "connection_type": iface.kind if iface.kind in ("ethernet", "wifi") else "unknown",
                        "source": "zk_udp",
                    }
        except OSError:
            continue
        finally:
            sock.close()

    return list(results.values())


def _probe_single_zk_host(ip: str, port: int, cancel_event: Event) -> dict | None:
    if cancel_event.is_set():
        return None
    try:
        sock = socket.create_connection((ip, port), timeout=0.35)
        sock.close()
    except OSError:
        return None
    if cancel_event.is_set():
        return None
    return terminal.identify_for_discovery(ip, port=port, pin=None, timeout=1.2)


def discover_zk_tcp_devices(
    interfaces: list[NetworkInterfaceInfo],
    candidate_ips: set[str],
    skip_ips: set[str],
    port: int,
    cancel_event: Event,
    on_progress: Callable[[int, int], None] | None = None,
) -> list[dict]:
    """Bounded, cancellable ZK TCP device identification on local private subnets."""
    active = [i for i in interfaces if i.status == "up" and is_private_lan_ipv4(i.ipv4)]
    targets: dict[str, NetworkInterfaceInfo] = {}

    for ip in candidate_ips:
        if ip in skip_ips or not is_private_lan_ipv4(ip):
            continue
        iface = _interface_for_ip(ip, active)
        if iface:
            targets[ip] = iface

    for iface in active:
        if not iface.ipv4:
            continue
        try:
            net = IPv4Network(iface.subnet, strict=False) if iface.subnet else IPv4Network(f"{iface.ipv4}/24", strict=False)
            if net.prefixlen < 24:
                net = IPv4Network(f"{iface.ipv4}/24", strict=False)
        except ValueError:
            continue
        for host in net.hosts():
            ip = str(host)
            if ip == iface.ipv4 or ip in skip_ips:
                continue
            targets.setdefault(ip, iface)

    if not targets or cancel_event.is_set():
        return []

    found: list[dict] = []
    total = len(targets)
    done = 0
    with ThreadPoolExecutor(max_workers=24, thread_name_prefix="zk-probe") as pool:
        futures = {
            pool.submit(_probe_single_zk_host, ip, port, cancel_event): (ip, iface)
            for ip, iface in targets.items()
        }
        for fut in as_completed(futures):
            done += 1
            if on_progress and (done % 16 == 0 or done == total):
                on_progress(done, total)
            if cancel_event.is_set():
                continue
            ip, iface = futures[fut]
            try:
                info = fut.result()
            except Exception:
                info = None
            if info and info.get("compatible"):
                found.append({
                    "ip_address": ip,
                    "port": port,
                    "device_name": info.get("device_name"),
                    "manufacturer": info.get("manufacturer") or "ZKTeco",
                    "model": info.get("model"),
                    "serial_number": info.get("serial"),
                    "mac_address": normalize_mac(info.get("mac_address")),
                    "compatible": True,
                    "auth_required": bool(info.get("auth_required")),
                    "identity_verified": bool(info.get("identity_verified")),
                    "network_interface": iface.name,
                    "connection_type": iface.kind if iface.kind in ("ethernet", "wifi") else "unknown",
                    "source": "zk_tcp",
                })
    return found


def resolve_hostnames(ips: list[str], cancel_event: Event, max_seconds: float = 3.0) -> dict[str, str]:
    """Best-effort, time-bounded reverse DNS hostname lookup for discovered LAN devices."""
    if not ips or cancel_event.is_set():
        return {}
    names: dict[str, str] = {}

    def lookup(ip: str) -> tuple[str, str | None]:
        if cancel_event.is_set():
            return ip, None
        try:
            host, _, _ = socket.gethostbyaddr(ip)
            cleaned = host.split(".")[0].strip() if host else None
            if cleaned and cleaned != ip:
                return ip, cleaned
        except OSError:
            pass
        return ip, None

    pool = ThreadPoolExecutor(max_workers=24, thread_name_prefix="rdns")
    try:
        futures = [pool.submit(lookup, ip) for ip in ips[:48]]
        try:
            for fut in as_completed(futures, timeout=max_seconds):
                if cancel_event.is_set():
                    break
                try:
                    ip, host = fut.result()
                    if host:
                        names[ip] = host
                except Exception:
                    pass
        except TimeoutError:
            pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return names


def classify_device(record: dict) -> tuple[str, bool, str | None]:
    """Determine device type and attendance compatibility."""
    if record.get("compatible"):
        reason = (
            "ZK TCP biometric attendance terminal detected (communication key required to verify serial)"
            if record.get("auth_required") and not record.get("identity_verified")
            else "Compatible ZK biometric attendance terminal verified"
        )
        return "Biometric Attendance", True, reason

    upnp_type = (record.get("upnp_type") or "").lower()
    server = (record.get("server") or "").lower()
    services = " ".join(record.get("mdns_services") or []).lower()
    name = (record.get("device_name") or "").lower()
    mfg = (record.get("manufacturer") or "").lower()

    if "zkteco" in mfg or "essl" in mfg or "suprema" in mfg:
        return "Biometric Attendance", False, "Attendance hardware vendor detected, but ZK TCP service port did not respond"
    if record.get("is_gateway") or "internetgateway" in upnp_type or "wanconnection" in upnp_type or "router" in name:
        return "Router / Gateway", False, "Network gateway device (not an attendance terminal)"
    if "printer" in upnp_type or "ipp" in services or "printer" in name:
        return "Printer", False, "Network printer (not an attendance terminal)"
    if "mediarenderer" in upnp_type or "mediaserver" in upnp_type:
        return "Media / Smart Device", False, "Media or smart device (not an attendance terminal)"
    if "workstation" in services or "smb" in services or "windows" in server:
        return "Workstation / Server", False, "Computer or server (not an attendance terminal)"
    if "synology" in mfg or "qnap" in mfg:
        return "Network Storage (NAS)", False, "NAS appliance (not an attendance terminal)"
    return "Network Device", False, "No compatible biometric attendance service detected"
