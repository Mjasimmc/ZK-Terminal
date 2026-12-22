"""Restricted ZK TCP reader. No generic device client or remote command API."""

from collections import Counter
from contextlib import contextmanager
from datetime import datetime
from hashlib import sha256
from socket import create_connection
from struct import pack, unpack, unpack_from
from time import monotonic
from zoneinfo import ZoneInfo

from app.domain import OriginalPunch

CONNECT, EXIT, AUTH, SERIAL, COUNTS = 1000, 1001, 1102, 11, 50
REQUEST, CHUNK = 1503, 1504
OK, UNAUTHORIZED, PREPARE, DATA = 2000, 2005, 1500, 1501
READ_USERS = pack("<bhii", 1, 9, 5, 0)
READ_LOG = pack("<bhii", 1, 13, 0, 0)
SERIAL_FIELD = b"~SerialNumber\x00"
INFO_FIELDS = (
    SERIAL_FIELD,
    b"~DeviceName\x00",
    b"~Platform\x00",
    b"~OEMVendor\x00",
    b"MAC\x00",
)
MAX_BYTES = 128 * 1024 * 1024
HEADER = b"PP\x82}"


class ReadError(Exception):
    pass


def permitted(op, data):
    if op == REQUEST:
        return data in (READ_USERS, READ_LOG)
    if op == CHUNK and len(data) == 8:
        start, size = unpack("<II", data)
        return 0 < size <= 0xFFC0 and start + size <= MAX_BYTES
    if op == AUTH:
        return len(data) == 4
    if op == SERIAL:
        return data in INFO_FIELDS
    return op in (CONNECT, EXIT, COUNTS) and data == b""


def _key(pin, session):
    value = (int(f"{pin:032b}"[::-1], 2) + session) & 0xFFFFFFFF
    a, b, c, d = (x ^ y for x, y in zip(pack("<I", value), b"ZKSO"))
    return bytes((c ^ 50, d ^ 50, 50, b ^ 50))


class _Session:
    def __init__(self, stream):
        self.stream = stream
        self.session = 0
        self.reply = 65534
        self.deadline = monotonic() + 90

    def _exact(self, length):
        result = bytearray()
        while len(result) < length:
            if monotonic() > self.deadline:
                raise ReadError("Terminal transfer timed out")
            part = self.stream.recv(length - len(result))
            if not part:
                raise ReadError("Terminal closed the connection")
            result.extend(part)
        return bytes(result)

    def _receive(self):
        head = self._exact(8)
        length = unpack_from("<I", head, 4)[0]
        if head[:4] != HEADER or not 8 <= length <= 1024 * 1024:
            raise ReadError("Invalid ZK TCP frame")
        frame = self._exact(length)
        code, _, session, self.reply = unpack_from("<4H", frame)
        if self.session and session != self.session and not (code == DATA and session == 0):
            raise ReadError("Terminal session changed")
        if not self.session:
            self.session = session
        return code, frame[8:]

    def _request(self, op, data=b""):
        # Every outgoing frame passes this gate, including nested buffer requests.
        if not permitted(op, data):
            raise ReadError("Unsupported terminal operation")
        next_reply = (self.reply + 1) & 0xFFFF
        raw = pack("<4H", op, 0, self.session, next_reply) + data
        words = raw + bytes(len(raw) % 2)
        total = sum(unpack(f"<{len(words)//2}H", words))
        while total > 0xFFFF:
            total = (total & 0xFFFF) + (total >> 16)
        checksum = (~total) & 0xFFFF
        packet = pack("<4H", op, checksum, self.session, next_reply) + data
        self.stream.sendall(HEADER + pack("<I", len(packet)) + packet)
        return self._receive()

    def open(self, pin):
        code, _ = self._request(CONNECT)
        if code == UNAUTHORIZED:
            code, _ = self._request(AUTH, _key(pin, self.session))
        if code != OK:
            raise ReadError("Connection refused. Check the communication key.")

    def identify(self):
        code, data = self._request(SERIAL, SERIAL_FIELD)
        serial = data.partition(b"=")[2].split(b"\0")[0].strip().decode("ascii")
        if code != OK or not serial or serial in ("N/A", "0"):
            raise ReadError("Terminal did not provide a serial number")
        code, data = self._request(COUNTS)
        if code != OK or len(data) < 80:
            raise ReadError("Terminal counts unavailable")
        sizes = unpack_from("<20i", data)
        if min(sizes[4], sizes[8]) < 0:
            raise ReadError("Invalid terminal counts")
        return dict(serial=serial, users=sizes[4], records=sizes[8], capacity=sizes[16])

    def _chunk(self, start, size):
        code, data = self._request(CHUNK, pack("<II", start, size))
        if code == DATA and len(data) == size:
            return data
        if code != PREPARE:
            raise ReadError("Unsupported transfer format")
        block = bytearray()
        while len(block) < size:
            code, part = self._receive()
            if code != DATA or not part:
                raise ReadError("Partial transfer")
            block.extend(part)
        if len(block) != size or self._receive()[0] != OK:
            raise ReadError("Incomplete transfer")
        return block

    def read(self, kind, count, formats):
        if not count:
            return b"", 0
        code, payload = self._request(REQUEST, kind)
        if code == DATA:
            data = payload
        elif code == OK and len(payload) >= 5:
            size = unpack_from("<I", payload, 1)[0]
            if not 4 <= size <= MAX_BYTES:
                raise ReadError("Transfer size outside supported range")
            data = bytearray()
            while len(data) < size:
                data.extend(self._chunk(len(data), min(0xFFC0, size - len(data))))
        else:
            raise ReadError("Terminal does not support buffered reads")
        if len(data) < 4 or unpack_from("<I", data)[0] != len(data) - 4:
            raise ReadError("Truncated terminal response")
        width, rem = divmod(len(data) - 4, count)
        if rem or width not in formats:
            raise ReadError("Unknown record format or counts changed during transfer")
        return memoryview(data)[4:], width


@contextmanager
def connect(device, pin):
    with create_connection((device["ip"], device["port"]), timeout=device.get("timeout", 5)) as stream:
        session = _Session(stream)
        session.open(pin)
        try:
            yield session
        finally:
            try:
                session._request(EXIT)
            except (OSError, ReadError):
                pass


def text(field):
    return bytes(field).split(b"\0")[0].decode("utf-8").strip()


def users(data, width):
    directory = {}
    if width:
        for n in range(0, len(data), width):
            row = data[n:n + width]
            uid = unpack_from("<H", row)[0]
            if width == 72:
                name, code = text(row[11:35]), text(row[48:72])
            else:
                name, code = text(row[8:16]), str(unpack_from("<I", row, 24)[0])
            directory[uid] = (code or str(uid), name)
    return directory


def punches(device, directory, data, width, skip=0):
    if not width:
        return
    tz = ZoneInfo(device["timezone"])
    seen = Counter()
    for n in range(0, len(data), width):
        row = data[n:n + width]
        fingerprint = sha256(row).hexdigest()
        seen[fingerprint] += 1
        if n < skip:
            continue
        if width == 40:
            code = text(row[2:26])
            status, stamp, punch = unpack_from("<BIB", row, 26)
        elif width == 16:
            number, stamp, status, punch = unpack_from("<IIBB", row)
            code = str(number)
        else:
            uid, status, stamp, punch = unpack_from("<HBIB", row)
            code = directory.get(uid, (str(uid), ""))[0]
        days, secs = divmod(stamp, 86400)
        months, day = divmod(days, 31)
        year, month = divmod(months, 12)
        date = datetime(2000 + year, month + 1, day + 1, secs // 3600,
                        secs // 60 % 60, secs % 60, tzinfo=tz)
        # Count identical occurrences within a complete snapshot. Never use row order
        # across distinct records, ingestion time, or a user ID as a unique event ID.
        yield OriginalPunch(device_id=device["id"], source_key=f"{fingerprint}.{seen[fingerprint]}",
                            employee_code=code, timestamp_raw=date.strftime("%Y-%m-%d %H:%M:%S"),
                            occurred_at=date, raw_punch=punch, raw_status=status)


def probe(device, pin):
    with connect(device, pin) as session:
        return session.identify()


def _read_option(session, field: bytes) -> str | None:
    try:
        code, data = session._request(SERIAL, field)
    except (OSError, ReadError):
        return None
    if code != OK:
        return None
    raw = data.partition(b"=")[2].split(b"\0")[0].strip()
    if not raw:
        return None
    text_val = raw.decode("ascii", errors="ignore").strip()
    if not text_val or text_val.upper() in ("N/A", "NONE", "NULL") or text_val == "0":
        return None
    return text_val


def identify_for_discovery(ip: str, port: int = 4370, pin: int | None = None, timeout: float = 1.2) -> dict | None:
    """Read-only ZK TCP identification for discovery and registration verification.

    Never reads user directories or attendance punch logs.
    """
    try:
        stream_ctx = create_connection((ip, port), timeout=timeout)
    except OSError:
        return None
    with stream_ctx as stream:
        session = _Session(stream)
        session.deadline = monotonic() + max(timeout * 3, 5.0)
        try:
            code, _ = session._request(CONNECT)
            if code == UNAUTHORIZED:
                attempt_pin = 0 if pin is None else pin
                code, _ = session._request(AUTH, _key(attempt_pin, session.session))
                if code != OK:
                    try:
                        session._request(EXIT)
                    except (OSError, ReadError):
                        pass
                    return {
                        "reachable": True,
                        "compatible": True,
                        "auth_required": True,
                        "auth_failed": pin is not None,
                        "identity_verified": False,
                        "ip": ip,
                        "port": port,
                    }
            elif code != OK:
                return None

            serial = _read_option(session, SERIAL_FIELD)
            device_name = _read_option(session, b"~DeviceName\x00")
            platform = _read_option(session, b"~Platform\x00")
            vendor = _read_option(session, b"~OEMVendor\x00")
            mac = _read_option(session, b"MAC\x00")
            try:
                session._request(EXIT)
            except (OSError, ReadError):
                pass
            return {
                "reachable": True,
                "compatible": True,
                "auth_required": False,
                "auth_failed": False,
                "identity_verified": bool(serial),
                "ip": ip,
                "port": port,
                "serial": serial,
                "device_name": device_name,
                "model": platform,
                "manufacturer": vendor or "ZKTeco",
                "mac_address": mac,
            }
        except (OSError, ReadError):
            return None


def snapshot(device, pin, previous=None):
    with connect(device, pin) as session:
        info = session.identify()
        if info["serial"] != device["serial"]:
            raise ReadError("Serial number changed. Register the replacement separately.")
        if previous == (info["records"], info["users"]):
            return info, None
        directory = users(*session.read(READ_USERS, info["users"], (28, 72)))
        if info["users"] > 0 and not directory:
            raise ReadError("Terminal returned empty user directory despite non-zero user count")
        data, width = session.read(READ_LOG, info["records"], (8, 16, 40))
    # Only skip a previously staged prefix when every byte still matches.
    baseline = device.get("prefix") if previous is not None else None
    offset = 0
    if baseline and baseline[0] == width and baseline[1] <= len(data):
        if sha256(memoryview(data)[:baseline[1]]).hexdigest() == baseline[2]:
            offset = baseline[1]
    info["prefix"] = [width, len(data), sha256(data).hexdigest()]
    info["skipped"] = offset // width if width else 0
    return info, (directory, punches(device, directory, data, width, offset))
