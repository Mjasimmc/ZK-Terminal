"""Exercise the TCP adapter with synthetic, fragmented replies and no real socket."""

from datetime import datetime
from struct import pack, unpack_from
from unittest import TestCase
from unittest.mock import patch

from app.infrastructure import terminal as reader


class Terminal:
    def __init__(self):
        self.pending = bytearray()
        self.sent = []
        self.log = []
        self.online = True
        self.serial = b"TEST-001"
        self.count = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def recv(self, length):
        block = self.pending[:min(length, 7)]
        del self.pending[:len(block)]
        return bytes(block)

    def reply(self, code, data=b""):
        self.pending.extend(reader.HEADER + pack("<I4H", len(data)+8, code, 0, 345, 4) + data)

    def sendall(self, frame):
        if not self.online:
            raise ConnectionError()
        op = unpack_from("<H", frame, 8)[0]
        payload = frame[16:]
        self.sent.append(op)
        if op == 1000:
            self.reply(2005)
        elif op == 1102 and len(payload) == 4:
            self.reply(2000)
        elif op == 11 and payload == b"~SerialNumber\0":
            self.reply(2000, b"~SerialNumber=" + self.serial + b"\0")
        elif op == 50:
            counts = [0]*20
            counts[4], counts[8], counts[16] = 1, len(self.log), 100000
            self.reply(2000, pack("<20i", *counts))
        elif op == 1503 and payload == pack("<bhii", 1, 9, 5, 0):
            self.reply(1501, pack("<IH9x24s13x24s", 72, 5, b"Avery Lane", b"001"))
        elif op == 1503 and payload == pack("<bhii", 1, 13, 0, 0):
            self.reply(2000, pack("<BI", 0, 4+40*len(self.log)))
        elif op == 1504:
            start, size = unpack_from("<II", payload)
            log = pack("<I", 40*len(self.log)) + b"".join(self.log)
            self.reply(1500, pack("<I", size))
            self.reply(1501, log[start:start+size])
            self.reply(2000)
        elif op == 1001:
            self.reply(2000)
        else:
            raise AssertionError(f"Unexpected opcode {op}")

    def add(self, when, punch=0):
        days = ((when.year-2000)*12 + when.month-1)*31 + when.day-1
        stamp = days*86400 + when.hour*3600 + when.minute*60 + when.second
        self.log.append(pack("<H24sBIB8x", 5, b"001", 1, stamp, punch))


class TerminalTests(TestCase):
    def test_block_commands_before_socket_send(self):
        fake = Terminal()
        for op in (8, 10, 12, 14, 15, 32, 50_000, 1002, 1003, 1004, 1005, 1502, 500, 1503, 1504):
            with self.assertRaises(reader.ReadError):
                reader._Session(fake)._request(op, b"")
        for payload in (pack("<bhii", 1, 15, 0, 0), pack("<bhii", 1, 9, 2, 0)):
            self.assertFalse(reader.permitted(1503, payload))
        self.assertEqual(fake.sent, [])

    def test_complete_incremental_and_rollover(self):
        fake = Terminal()
        when = datetime(2026, 12, 18, 15, 11, 52)
        fake.add(when)
        fake.add(when)
        device = dict(id="lab", serial="TEST-001", timezone="Asia/Kolkata", ip="192.168.0.7", port=4370)
        with patch.object(reader, "create_connection", return_value=fake):
            info, (directory, results) = reader.snapshot(device, 1)
            first = list(results)
            self.assertEqual(directory, {5: ("001", "Avery Lane")})
            self.assertEqual(first[0].timestamp_raw, str(when))
            self.assertNotEqual(first[0].event_id, first[1].event_id)
            device["prefix"] = info["prefix"]
            fake.sent.clear()
            self.assertIsNone(reader.snapshot(device, 1, (2, 1))[1])
            self.assertEqual(fake.sent, [1000, 1102, 11, 50, 1001])
            fake.add(when, 1)
            info, (_, results) = reader.snapshot(device, 1, (2, 1))
            self.assertEqual([r.raw_punch for r in results], [1])
            fake.log = fake.log[2:]
            info, (_, results) = reader.snapshot(device, 1, (3, 1))
            self.assertEqual(len(list(results)), 1)
            fake.serial = b"CHANGED"
            with self.assertRaises(reader.ReadError):
                reader.snapshot(device, 1)
