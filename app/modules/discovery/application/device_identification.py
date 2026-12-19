"""Persistent hardware-based device identification and vendor enrichment."""

from hashlib import sha256
import re

from app.modules.discovery.domain.discovered_device import HardwareIdentity

_INVALID_TOKENS = frozenset({
    "", "n/a", "na", "none", "null", "unknown", "undefined", "default", "0", "00000000", "000000000000",
})
_MAC_HEX_RE = re.compile(r"^[0-9a-f]{12}$")

# Common IEEE OUI prefixes (first 3 bytes, lowercase hex) for informational vendor enrichment only.
_OUI_VENDORS = {
    "001761": "ZKTeco",
    "70b3d5": "ZKTeco / IEEE Registered",
    "00155d": "Microsoft Hyper-V",
    "005056": "VMware",
    "000c29": "VMware",
    "080027": "Oracle VirtualBox",
    "b827eb": "Raspberry Pi",
    "dca632": "Raspberry Pi",
    "e45f01": "Raspberry Pi",
    "28cdc1": "Raspberry Pi",
    "38d547": "ASUSTek",
    "00e04c": "Realtek",
    "525400": "QEMU / KVM",
    "bc5ff4": "ASRock",
    "001b63": "Apple",
    "f01898": "Apple",
    "3c0630": "Apple",
    "a45046": "Xiaomi",
    "18fe34": "Espressif",
    "240ac4": "Espressif",
    "30aea4": "Espressif",
    "ecfabc": "Espressif",
    "c025e9": "TP-Link",
    "50c7bf": "TP-Link",
    "98dac4": "TP-Link",
    "b0be76": "TP-Link",
    "f4f26d": "TP-Link",
    "14cc20": "TP-Link",
    "74da38": "Edimax",
    "fc3497": "ASUSTek",
    "04d9f5": "ASUSTek",
    "001132": "Synology",
    "00089b": "QNAP",
    "00188b": "Dell",
    "d4bed9": "Dell",
    "f8b156": "Dell",
    "3c5282": "HP",
    "9457a5": "HP",
    "001e68": "Quanta / Lenovo",
    "28d244": "Lenovo",
    "8cec4b": "Dell",
    "74867a": "Dell",
    "448a5b": "Micro-Star",
    "001517": "Intel",
    "001b21": "Intel",
    "8086f2": "Intel",
    "a0369f": "Intel",
    "e89eb4": "Intel",
    "002590": "Super Micro",
    "4c5e0c": "MikroTik",
    "cc2de0": "MikroTik",
    "7483c2": "Ubiquiti",
    "f09fc2": "Ubiquiti",
    "24a43c": "Ubiquiti",
    "802aa8": "Ubiquiti",
    "c40415": "Netgear",
    "20e52a": "Netgear",
    "a42b8c": "Netgear",
    "c05627": "Belkin",
    "54271e": "AzureWave",
    "0024d7": "Intel",
    "b42e99": "Giga-Byte",
    "1c1b0d": "Giga-Byte",
    "408d5c": "Giga-Byte",
    "e0d55e": "Giga-Byte",
    "d850e6": "ASUSTek",
    "10c37b": "ASUSTek",
    "48a472": "Intel",
    "6805ca": "Intel",
    "00e06f": "Hangzhou Hikvision",
    "2857be": "Hikvision",
    "4419b6": "Hikvision",
    "c056e3": "Hikvision",
    "bcad28": "Hikvision",
    "3cef8c": "Dahua",
    "e0508b": "Dahua",
    "9002a9": "Dahua",
    "001c7b": "Suprema",
}


def normalize_token(value: str | None) -> str | None:
    if not value or not isinstance(value, str):
        return None
    cleaned = re.sub(r"\s+", " ", value.strip())
    if cleaned.lower() in _INVALID_TOKENS:
        return None
    return cleaned


def normalize_mac(mac: str | None) -> str | None:
    if not mac or not isinstance(mac, str):
        return None
    hex_only = re.sub(r"[^0-9a-fA-F]", "", mac).lower()
    if not _MAC_HEX_RE.match(hex_only):
        return None
    if hex_only in ("000000000000", "ffffffffffff"):
        return None
    first_byte = int(hex_only[:2], 16)
    if first_byte & 0x01:
        # Multicast / group MAC cannot identify a single physical interface.
        return None
    return ":".join(hex_only[i:i + 2] for i in range(0, 12, 2))


def is_permanent_mac(mac: str | None) -> bool:
    normalized = normalize_mac(mac)
    if not normalized:
        return False
    first_byte = int(normalized[:2], 16)
    # Bit 1 (0x02) set means locally administered / potentially randomized MAC.
    return (first_byte & 0x02) == 0


def lookup_oui_vendor(mac: str | None) -> str | None:
    normalized = normalize_mac(mac)
    if not normalized:
        return None
    prefix = normalized.replace(":", "")[:6]
    return _OUI_VENDORS.get(prefix)


def _canon_key(raw: str) -> str:
    return sha256(raw.encode("utf-8")).hexdigest()


def build_hardware_identity(
    *,
    manufacturer_device_id: str | None = None,
    manufacturer: str | None = None,
    serial_number: str | None = None,
    hardware_id: str | None = None,
    mac_address: str | None = None,
    serial_verified: bool = False,
) -> HardwareIdentity:
    """Resolve persistent hardware identity using the strict priority order:

    1. Manufacturer-provided unique device ID
    2. Verified manufacturer and serial number
    3. Stable hardware identifier
    4. Verified permanent MAC address where reliable

    Never uses IP address, device name, network name, display name, or location.
    """
    mfg_dev_id = normalize_token(manufacturer_device_id)
    mfg = normalize_token(manufacturer)
    serial = normalize_token(serial_number) if serial_verified or normalize_token(serial_number) else None
    hw_id = normalize_token(hardware_id)
    mac = normalize_mac(mac_address)
    permanent_mac = is_permanent_mac(mac)

    serial_key = None
    if serial and (serial_verified or mfg):
        effective_mfg = (mfg or "unknown").lower()
        serial_key = f"mfg_serial:{effective_mfg}:{serial.lower()}"

    keys: list[str] = []
    if mfg_dev_id:
        keys.append(f"mfg_id:{mfg_dev_id.lower()}")
    if serial_key:
        keys.append(serial_key)
    if serial:
        keys.append(f"serial:{serial.lower()}")
    if hw_id:
        keys.append(f"hw_id:{hw_id.lower()}")
    if mac and permanent_mac:
        keys.append(f"mac:{mac}")

    canonical_raw: str | None = None
    source: str | None = None
    if mfg_dev_id:
        canonical_raw = f"mfg_id:{mfg_dev_id.lower()}"
        source = "manufacturer_device_id"
    elif serial_key and serial_verified:
        canonical_raw = serial_key
        source = "manufacturer_serial"
    elif hw_id:
        canonical_raw = f"hw_id:{hw_id.lower()}"
        source = "hardware_id"
    elif serial_key:
        canonical_raw = serial_key
        source = "manufacturer_serial"
    elif mac and permanent_mac:
        canonical_raw = f"mac:{mac}"
        source = "mac_address"

    canonical_id = _canon_key(canonical_raw) if canonical_raw else None
    return HardwareIdentity(
        manufacturer_device_id=mfg_dev_id,
        manufacturer=mfg,
        serial_number=serial,
        hardware_id=hw_id,
        mac_address=mac,
        mac_is_permanent=permanent_mac,
        canonical_id=canonical_id,
        serial_identity=serial_key if serial_verified else None,
        identity_source=source,
        all_keys=tuple(dict.fromkeys(keys)),
        reliable=canonical_id is not None,
    )
