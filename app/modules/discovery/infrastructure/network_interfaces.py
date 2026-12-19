"""Automatic OS network interface detection for LAN and Wi-Fi connections."""

import ctypes
from ctypes import wintypes
from ipaddress import IPv4Address, IPv4Network
import logging
import os
import re
import socket
import subprocess

from app.modules.discovery.application.device_identification import normalize_mac
from app.modules.discovery.domain.discovered_device import NetworkInterfaceInfo

logger = logging.getLogger(__name__)

_IF_TYPE_ETHERNET = 6
_IF_TYPE_WIFI = 71
_IF_TYPE_LOOPBACK = 24
_OPER_STATUS_UP = 1
_AF_INET = 2
_GAA_FLAG_INCLUDE_PREFIX = 0x0010
_GAA_FLAG_INCLUDE_GATEWAYS = 0x0080

_VIRTUAL_KEYWORDS = (
    "virtual",
    "vmware",
    "virtualbox",
    "hyper-v",
    "vethernet",
    "loopback",
    "tap-windows",
    "tun",
    "wireguard",
    "zerotier",
    "tailscale",
    "npcap",
    "bluetooth",
    "teredo",
    "isatap",
    "6to4",
    "wsl",
)


if os.name == "nt":
    class _SOCKADDR(ctypes.Structure):
        _fields_ = [("sa_family", ctypes.c_ushort), ("sa_data", ctypes.c_ubyte * 14)]

    class _SOCKET_ADDRESS(ctypes.Structure):
        _fields_ = [("lpSockaddr", ctypes.POINTER(_SOCKADDR)), ("iSockaddrLength", ctypes.c_int)]

    class _IP_ADAPTER_UNICAST_ADDRESS(ctypes.Structure):
        pass

    _IP_ADAPTER_UNICAST_ADDRESS._fields_ = [
        ("Length", wintypes.ULONG),
        ("Flags", wintypes.DWORD),
        ("Next", ctypes.POINTER(_IP_ADAPTER_UNICAST_ADDRESS)),
        ("Address", _SOCKET_ADDRESS),
        ("PrefixOrigin", ctypes.c_int),
        ("SuffixOrigin", ctypes.c_int),
        ("DadState", ctypes.c_int),
        ("ValidLifetime", wintypes.ULONG),
        ("PreferredLifetime", wintypes.ULONG),
        ("LeaseLifetime", wintypes.ULONG),
        ("OnLinkPrefixLength", ctypes.c_ubyte),
    ]

    class _IP_ADAPTER_GATEWAY_ADDRESS(ctypes.Structure):
        pass

    _IP_ADAPTER_GATEWAY_ADDRESS._fields_ = [
        ("Length", wintypes.ULONG),
        ("Reserved", wintypes.DWORD),
        ("Next", ctypes.POINTER(_IP_ADAPTER_GATEWAY_ADDRESS)),
        ("Address", _SOCKET_ADDRESS),
    ]

    class _IP_ADAPTER_ADDRESSES(ctypes.Structure):
        pass

    _IP_ADAPTER_ADDRESSES._fields_ = [
        ("Length", wintypes.ULONG),
        ("IfIndex", wintypes.DWORD),
        ("Next", ctypes.POINTER(_IP_ADAPTER_ADDRESSES)),
        ("AdapterName", ctypes.c_char_p),
        ("FirstUnicastAddress", ctypes.POINTER(_IP_ADAPTER_UNICAST_ADDRESS)),
        ("FirstAnycastAddress", ctypes.c_void_p),
        ("FirstMulticastAddress", ctypes.c_void_p),
        ("FirstDnsServerAddress", ctypes.c_void_p),
        ("DnsSuffix", ctypes.c_wchar_p),
        ("Description", ctypes.c_wchar_p),
        ("FriendlyName", ctypes.c_wchar_p),
        ("PhysicalAddress", ctypes.c_ubyte * 8),
        ("PhysicalAddressLength", wintypes.DWORD),
        ("Flags", wintypes.DWORD),
        ("Mtu", wintypes.DWORD),
        ("IfType", wintypes.DWORD),
        ("OperStatus", ctypes.c_int),
        ("Ipv6IfIndex", wintypes.DWORD),
        ("ZoneIndices", wintypes.DWORD * 16),
        ("FirstPrefix", ctypes.c_void_p),
        ("TransmitLinkSpeed", ctypes.c_uint64),
        ("ReceiveLinkSpeed", ctypes.c_uint64),
        ("FirstWinsServerAddress", ctypes.c_void_p),
        ("FirstGatewayAddress", ctypes.POINTER(_IP_ADAPTER_GATEWAY_ADDRESS)),
    ]


def _is_virtual_adapter(name: str, description: str) -> bool:
    combined = f"{name} {description}".lower()
    return any(keyword in combined for keyword in _VIRTUAL_KEYWORDS)


def _read_wifi_ssids() -> dict[str, str]:
    """Best-effort lookup of connected Wi-Fi SSIDs keyed by adapter name or MAC."""
    if os.name != "nt":
        return {}
    try:
        output = subprocess.check_output(
            ["netsh", "wlan", "show", "interfaces"],
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=2,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return {}

    ssids: dict[str, str] = {}
    current_name: str | None = None
    current_mac: str | None = None
    current_state: str | None = None
    current_ssid: str | None = None

    def flush():
        if current_state == "connected" and current_ssid:
            if current_name:
                ssids[current_name.lower()] = current_ssid
            if current_mac:
                ssids[current_mac] = current_ssid

    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            flush()
            current_name = current_mac = current_state = current_ssid = None
            continue
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip().lower()
        val = val.strip()
        if key == "name":
            flush()
            current_name = val
            current_mac = current_state = current_ssid = None
        elif key == "physical address":
            current_mac = normalize_mac(val)
        elif key == "state":
            current_state = val.lower()
        elif key == "ssid":
            current_ssid = val
    flush()
    return ssids


def _sockaddr_ipv4(ptr) -> str | None:
    if not ptr:
        return None
    sa = ptr.contents
    if sa.sa_family != _AF_INET:
        return None
    return socket.inet_ntoa(bytes(sa.sa_data[2:6]))


def detect_interfaces(include_down: bool = True) -> list[NetworkInterfaceInfo]:
    """Detect physical LAN and Wi-Fi network interfaces using OS network state."""
    if os.name != "nt":
        return []

    iphlpapi = ctypes.WinDLL("iphlpapi")
    size = wintypes.ULONG(32768)
    buf = ctypes.create_string_buffer(size.value)
    flags = _GAA_FLAG_INCLUDE_PREFIX | _GAA_FLAG_INCLUDE_GATEWAYS
    ret = iphlpapi.GetAdaptersAddresses(_AF_INET, flags, None, buf, ctypes.byref(size))
    if ret == 111:  # ERROR_BUFFER_OVERFLOW
        buf = ctypes.create_string_buffer(size.value)
        ret = iphlpapi.GetAdaptersAddresses(_AF_INET, flags, None, buf, ctypes.byref(size))
    if ret != 0:
        logger.warning("GetAdaptersAddresses failed with code=%s", ret)
        return []

    wifi_ssids: dict[str, str] | None = None
    interfaces: list[NetworkInterfaceInfo] = []
    ptr = ctypes.cast(buf, ctypes.POINTER(_IP_ADAPTER_ADDRESSES))
    while ptr:
        adapter = ptr.contents
        if adapter.IfType in (_IF_TYPE_ETHERNET, _IF_TYPE_WIFI) and adapter.IfType != _IF_TYPE_LOOPBACK:
            name = adapter.FriendlyName or f"Adapter {adapter.IfIndex}"
            description = adapter.Description or ""
            if not _is_virtual_adapter(name, description):
                kind = "wifi" if adapter.IfType == _IF_TYPE_WIFI else "ethernet"
                status = "up" if adapter.OperStatus == _OPER_STATUS_UP else "down"
                if include_down or status == "up":
                    raw_mac = ":".join(
                        f"{b:02x}" for b in adapter.PhysicalAddress[:adapter.PhysicalAddressLength]
                    )
                    mac = normalize_mac(raw_mac)

                    ipv4: str | None = None
                    prefix_len: int | None = None
                    subnet: str | None = None
                    unicast = adapter.FirstUnicastAddress
                    while unicast:
                        candidate_ip = _sockaddr_ipv4(unicast.contents.Address.lpSockaddr)
                        if candidate_ip and not candidate_ip.startswith("169.254.") and not candidate_ip.startswith("127."):
                            ipv4 = candidate_ip
                            prefix_len = int(unicast.contents.OnLinkPrefixLength or 24)
                            try:
                                subnet = str(IPv4Network(f"{ipv4}/{prefix_len}", strict=False))
                            except ValueError:
                                subnet = None
                            break
                        unicast = unicast.contents.Next

                    gateway: str | None = None
                    gw = adapter.FirstGatewayAddress
                    while gw:
                        gw_ip = _sockaddr_ipv4(gw.contents.Address.lpSockaddr)
                        if gw_ip:
                            gateway = gw_ip
                            break
                        gw = gw.contents.Next

                    ssid = None
                    if kind == "wifi" and status == "up":
                        if wifi_ssids is None:
                            wifi_ssids = _read_wifi_ssids()
                        ssid = (mac and wifi_ssids.get(mac)) or wifi_ssids.get(name.lower())

                    adapter_guid = (adapter.AdapterName or b"").decode("ascii", errors="ignore")
                    interfaces.append(NetworkInterfaceInfo(
                        id=adapter_guid or str(adapter.IfIndex),
                        name=name,
                        description=description,
                        kind=kind,
                        status=status,
                        ipv4=ipv4,
                        prefix_len=prefix_len,
                        subnet=subnet,
                        gateway=gateway,
                        mac_address=mac,
                        ssid=ssid,
                        is_physical=True,
                        if_index=int(adapter.IfIndex),
                    ))
        ptr = adapter.Next

    interfaces.sort(key=lambda item: (0 if item.status == "up" else 1, item.kind, item.name.lower()))
    return interfaces


def is_private_lan_ipv4(ip: str | None) -> bool:
    if not ip:
        return False
    try:
        addr = IPv4Address(ip)
    except ValueError:
        return False
    return addr.is_private and not addr.is_loopback and not addr.is_link_local and not addr.is_multicast


def network_signature(interfaces: list[NetworkInterfaceInfo]) -> tuple:
    """Stable comparable signature for detecting network changes."""
    return tuple(
        (iface.id, iface.status, iface.ipv4, iface.subnet, iface.gateway, iface.ssid)
        for iface in interfaces
    )


def evaluate_visibility_warnings(interfaces: list[NetworkInterfaceInfo]) -> list[str]:
    """Identify network restrictions or capability limits affecting complete visibility."""
    warnings: list[str] = []
    active = [i for i in interfaces if i.status == "up" and i.ipv4]
    if not interfaces:
        warnings.append("No physical LAN or Wi-Fi network adapters detected.")
        return warnings
    if not active:
        warnings.append("No active LAN or Wi-Fi connection detected. Waiting for network reconnection.")
        return warnings
    for iface in active:
        if iface.ipv4 and not is_private_lan_ipv4(iface.ipv4):
            warnings.append(
                f"Interface {iface.name} ({iface.ipv4}) is not on a private LAN subnet; active device probing is restricted."
            )
        elif iface.prefix_len is not None and iface.prefix_len < 24:
            warnings.append(
                f"Interface {iface.name} uses a large /{iface.prefix_len} subnet; active terminal probing is bounded to the local /24 neighborhood plus OS neighbor and multicast discovery."
            )
    return warnings
