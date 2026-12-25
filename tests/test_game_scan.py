"""Tests the frame rate limit scan on small executables built here, which hold no game code.

    python -m unittest discover tests
"""

import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import game_scan

TEXT, RDATA, DATA, IL2CPP = 0x1000, 0x3000, 0x4000, 0x5000
SIZE = 0x1000
LIMIT, OTHER = DATA + 0x40, DATA + 0x80
SETTER, GETTER, READER, REPORT, THUNK = TEXT + 0x100, TEXT + 0x120, TEXT + 0x200, TEXT + 0x400, TEXT + 0x600
OTHER_SETTER, OTHER_READER = TEXT + 0x140, TEXT + 0x300
NAME = RDATA + 0x18


class Builder:
    """An executable with one method per thing the scan looks for."""

    def __init__(self):
        self.memory = bytearray(b"\xCC" * SIZE + bytes(0x5000))
        self.memory[TEXT:RDATA] = b"\xCC" * (RDATA - TEXT)
        self.memory[IL2CPP:IL2CPP + SIZE] = b"\xCC" * SIZE

    def put(self, rva, raw):
        self.memory[rva:rva + len(raw)] = raw

    def relative(self, rva, opcode, target, tail=b""):
        end = rva + len(opcode) + 4
        self.put(rva, opcode + struct.pack("<i", target - end) + tail)

    def limit(self, address=LIMIT, setter=SETTER, value=-1):
        self.put(address, struct.pack("<i", value))
        self.relative(setter, b"\x89\x0D", address, b"\xC3")

    def set_to_60(self, at=IL2CPP + 0x20, target=THUNK):
        self.put(at, b"\xB9\x3C\x00\x00\x00")
        self.relative(at + 5, b"\xE8", target)

    def report(self, reader=READER, address=LIMIT, load=b"\x66\x0F\x6E\x0D"):
        self.relative(reader, load, address, b"\xC3")
        self.relative(REPORT, b"\xE8", reader)
        self.relative(REPORT + 0x40, b"\x0F\x10\x05", NAME)

    def scan(self):
        sections = ((".text", TEXT, 0x2000, 0x60000020), (".rdata", RDATA, SIZE, 0x40000040),
                    (".data", DATA, SIZE, 0xC0000040), ("il2cpp", IL2CPP, SIZE, 0x60000020))
        header = bytearray(SIZE)
        header[:2] = b"MZ"
        struct.pack_into("<I", header, 0x3C, 0x80)
        header[0x80:0x84] = b"PE\0\0"
        struct.pack_into("<H", header, 0x86, len(sections))
        for i, (name, rva, size, flags) in enumerate(sections):
            struct.pack_into("<8s4I12xI", header, 0x98 + i * 40, name.encode(), size, rva, size, rva, flags)
        return game_scan.scan(game_scan.Image(bytes(header) + bytes(self.memory[SIZE:])))


def supported() -> Builder:
    b = Builder()
    b.limit()
    b.relative(GETTER, b"\x8B\x05", LIMIT, b"\xC3")
    b.relative(THUNK, b"\xE9", SETTER)
    b.set_to_60()
    b.put(NAME, b"target_frame_rate\0")
    b.report()
    return b


class ScanTest(unittest.TestCase):
    def test_both_routes_agree(self):
        r = supported().scan()
        self.assertTrue(r.confirmed)
        self.assertEqual((r.address, r.setter, r.getters[LIMIT], r.initial), (LIMIT, SETTER, GETTER, -1))

    def test_pattern_in_unrelated_code_is_skipped(self):
        b = supported()
        b.set_to_60(at=TEXT + 0x20, target=TEXT + 0x700)
        b.put(TEXT + 0x700, b"\x48\x83\xEC\x28\x48\x8B\x05\x75\x00\x00\x00")
        b.set_to_60(at=TEXT + 0x40, target=TEXT + 0x720)
        b.relative(TEXT + 0x720, b"\xE9", TEXT + 0x700)
        r = b.scan()
        self.assertTrue(r.confirmed)
        self.assertEqual(r.pattern_uses, 1)

    def test_call_without_a_jump_reaches_the_setter(self):
        b = supported()
        b.set_to_60(target=SETTER)
        self.assertTrue(b.scan().confirmed)

    def test_setter_outside_the_engine_code(self):
        b = supported()
        b.put(SETTER, b"\xCC" * 7)
        b.limit(setter=IL2CPP + 0x200)
        b.set_to_60(target=IL2CPP + 0x200)
        r = b.scan()
        self.assertEqual((r.address, r.setter), (LIMIT, IL2CPP + 0x200))

    def test_name_with_a_prefix(self):
        b = supported()
        b.put(NAME - 8, b"changed_target_frame_rate\0")
        self.assertTrue(b.scan().confirmed)

    def test_name_loaded_by_another_instruction(self):
        for opcode in (b"\x48\x8D\x15", b"\x0F\x28\x0D", b"\x48\x8B\x05"):
            b = supported()
            b.relative(REPORT + 0x40, opcode, NAME)
            self.assertTrue(b.scan().confirmed, opcode.hex())

    def test_limit_loaded_by_another_instruction(self):
        for opcode in (b"\x8B\x05", b"\xF3\x0F\x2A\x0D", b"\x66\x0F\x6E\x05"):
            b = supported()
            b.report(load=opcode)
            self.assertTrue(b.scan().confirmed, opcode.hex())

    def test_name_alone(self):
        b = supported()
        b.put(IL2CPP + 0x20, b"\xCC" * 10)
        r = b.scan()
        self.assertFalse(r.confirmed)
        self.assertEqual((r.by_pattern, r.address), (set(), LIMIT))

    def test_pattern_alone(self):
        b = supported()
        b.put(NAME, bytes(18))
        r = b.scan()
        self.assertFalse(r.confirmed)
        self.assertEqual((r.by_name, r.address), (set(), LIMIT))

    def test_one_route_alone_needs_the_unset_value(self):
        b = supported()
        b.put(NAME, bytes(18))
        b.limit(value=7)
        self.assertIsNone(b.scan().address)

    def test_disagreement_gives_no_address(self):
        b = supported()
        b.limit(address=OTHER, setter=OTHER_SETTER)
        b.report(reader=OTHER_READER, address=OTHER)
        r = b.scan()
        self.assertEqual((r.by_pattern, r.by_name), ({LIMIT}, {OTHER}))
        self.assertIsNone(r.address)

    def test_two_pattern_answers_give_no_address(self):
        b = supported()
        b.limit(address=OTHER, setter=OTHER_SETTER)
        b.set_to_60(at=IL2CPP + 0x60, target=OTHER_SETTER)
        self.assertIsNone(b.scan().address)

    def test_limit_outside_writable_data_is_rejected(self):
        b = supported()
        b.limit(address=RDATA + 0x100)
        self.assertIsNone(b.scan().address)

    def test_nothing_found(self):
        self.assertIsNone(Builder().scan().address)

    def test_jump_loop_ends(self):
        b = supported()
        b.relative(THUNK, b"\xE9", THUNK)
        self.assertEqual(b.scan().by_pattern, set())

    def test_other_files_are_refused(self):
        with self.assertRaises(ValueError):
            game_scan.Image(bytes(0x200))


if __name__ == "__main__":
    unittest.main()
