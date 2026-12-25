"""Finds the frame rate limit in the game's executable, and checks that the unlocker's rules still hold.

    python game_scan.py [path to GenshinImpact.exe]

Reads the file on disk only. Without a path, uses GamePath from fps_config.json. Exits with 0 when both routes agree,
1 when only one route found the limit, and 2 when the unlocker can't use this version of the game.

The limit is an int in writable data. Two independent routes lead to it:
- pattern: game code that sets the limit to 60, followed through its call to the setter.
- name: engine code that writes the limit into a performance report under the name "target_frame_rate".
docs/frame-rate-limit.md describes the code behind both.
"""

import json
import re
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

PATTERN = b"\xB9\x3C\x00\x00\x00\xE8"  # mov ecx, 60; call
NAME = b"target_frame_rate\0"
UNSET = -1  # Unity's value for "no limit set"
CALL, JUMP = 0xE8, 0xE9
MAX_JUMPS = 10
# How far before the use of the name the limit is read, and how much of the function that reads it is searched.
CALL_WINDOW = 0x200
READER_SIZE = 0x100

# RIP-relative operands: the ModRM bytes with mod 0 and rm 5, for each register.
RIP = rb"[\x05\x0D\x15\x1D\x25\x2D\x35\x3D]"
SETTER = re.compile(rb"\x89\x0D(....)\xC3", re.S)  # mov [address], ecx; ret
GETTER = re.compile(rb"\x8B\x05(....)\xC3", re.S)  # mov eax, [address]; ret
# movups, movaps, movdqu/movdqa, lea and mov, any of which can fetch the name.
NAME_USE = re.compile(rb"(?:\x0F[\x10\x28\x6F]|[\x48\x4C][\x8D\x8B])" + RIP + rb"(?=(....))", re.S)
# movd, cvtsi2ss and mov, any of which can load the limit.
LIMIT_READ = re.compile(rb"(?:\x66\x0F\x6E|\xF3\x0F\x2A|\x8B)" + RIP + rb"(?=(....))", re.S)


@dataclass
class Section:
    name: str
    rva: int
    size: int
    offset: int
    raw_size: int
    writable: bool
    executable: bool


class Image:
    """An executable's bytes, addressed by RVA."""

    def __init__(self, data: bytes):
        self.data = data
        header = struct.unpack_from("<I", data, 0x3C)[0]
        if data[:2] != b"MZ" or data[header:header + 4] != b"PE\0\0":
            raise ValueError("not a Windows executable")
        count = struct.unpack_from("<H", data, header + 6)[0]
        table = header + 24 + struct.unpack_from("<H", data, header + 20)[0]
        self.sections = []
        for entry in range(table, table + count * 40, 40):
            size, rva, raw_size, offset = struct.unpack_from("<4I", data, entry + 8)
            flags = struct.unpack_from("<I", data, entry + 36)[0]
            name = data[entry:entry + 8].rstrip(b"\0").decode("latin-1")
            self.sections.append(Section(name, rva, max(size, raw_size), offset, raw_size,
                                         bool(flags & 0x80000000), bool(flags & 0x20000000)))

    def section(self, rva: int) -> Section | None:
        return next((s for s in self.sections if s.rva <= rva < s.rva + s.size), None)

    def read(self, rva: int, length: int) -> bytes:
        """The bytes at rva, short or empty where the file holds none."""
        s = self.section(rva)
        if s is None or rva - s.rva >= s.raw_size:
            return b""
        start = s.offset + rva - s.rva
        return self.data[start:min(start + length, s.offset + s.raw_size)]

    def read_int(self, rva: int) -> int | None:
        raw = self.read(rva, 4)
        return struct.unpack("<i", raw)[0] if len(raw) == 4 else None

    def matches(self, pattern: re.Pattern, section: Section):
        """(rva, match) for each match in a section."""
        for m in pattern.finditer(self.data, section.offset, section.offset + section.raw_size):
            yield m.start() - section.offset + section.rva, m

    def is_limit_address(self, rva: int) -> bool:
        s = self.section(rva)
        return s is not None and s.writable and rva % 4 == 0

    @property
    def code(self) -> list[Section]:
        return [s for s in self.sections if s.executable]

    @property
    def engine(self) -> list[Section]:
        return [s for s in self.code if s.name == ".text"]


@dataclass
class Result:
    by_pattern: set[int] = field(default_factory=set)
    by_name: set[int] = field(default_factory=set)
    pattern_uses: int = 0
    setters: dict[int, int] = field(default_factory=dict)
    getters: dict[int, int] = field(default_factory=dict)
    initial: int | None = None

    @property
    def confirmed(self) -> bool:
        return len(self.by_pattern) == 1 and self.by_pattern == self.by_name

    @property
    def address(self) -> int | None:
        """The limit's RVA, or None when the routes find nothing, disagree or are ambiguous. One route alone has to
        point at an int that starts at Unity's unset value."""
        found = self.by_pattern | self.by_name
        if len(found) != 1:
            return None
        return next(iter(found)) if self.confirmed or self.initial == UNSET else None

    @property
    def setter(self) -> int | None:
        return self.setters.get(self.address)


def operand(rva: int, raw: bytes) -> int:
    """The address a 32-bit RIP-relative displacement at rva refers to, when it ends its instruction."""
    return rva + 4 + struct.unpack("<i", raw)[0]


def accessors(image: Image, pattern: re.Pattern) -> dict[int, int]:
    """The functions that only store or only return an int, as {int's RVA: function's RVA}."""
    found = {}
    for section in image.engine:
        for rva, m in image.matches(pattern, section):
            address = operand(rva + 2, m[1])
            if image.is_limit_address(address):
                found.setdefault(address, rva)
    return found


def follow_call(image: Image, rva: int) -> int | None:
    """Where the call at rva ends up, through any jumps."""
    for hop in range(MAX_JUMPS):
        raw = image.read(rva, 5)
        if len(raw) < 5 or raw[0] != (CALL if hop == 0 else JUMP):
            return rva if hop and raw else None
        rva = operand(rva + 1, raw[1:])
    return None


def find_by_pattern(image: Image) -> list[tuple[int, int]]:
    """(limit's address, setter) from every place that calls the setter with 60. The same bytes also occur in
    unrelated code, whose calls don't end at a setter."""
    found = []
    for section in image.code:
        for rva, _ in image.matches(re.compile(re.escape(PATTERN)), section):
            setter = follow_call(image, rva + 5)
            m = SETTER.match(image.read(setter, 7)) if setter is not None else None
            if m and image.is_limit_address(address := operand(setter + 2, m[1])):
                found.append((address, setter))
    return found


def find_by_name(image: Image, setters: dict[int, int]) -> set[int]:
    """The ints with a setter that are read by a function called just before the report uses the name."""
    names = set()
    for section in image.sections:
        if not section.executable:
            names.update(rva for rva, _ in image.matches(re.compile(re.escape(NAME)), section))
    if not names:
        return set()
    found = set()
    for section in image.engine:
        for rva, m in image.matches(NAME_USE, section):
            if operand(rva + len(m[0]), m[1]) not in names:
                continue
            start = max(section.rva, rva - CALL_WINDOW)
            window = image.read(start, rva - start)
            for at in range(len(window) - 4):
                if window[at] == CALL:
                    reader = operand(start + at + 1, window[at + 1:at + 5])
                    if section.rva <= reader < section.rva + section.raw_size:
                        found |= limits_read(image, reader, setters)
    return found


def limits_read(image: Image, function: int, setters: dict[int, int]) -> set[int]:
    body = image.read(function, READER_SIZE)
    body = body.split(b"\xCC\xCC", 1)[0]  # int3 padding ends the function
    return {address for m in LIMIT_READ.finditer(body)
            if (address := operand(function + m.end(), m[1])) in setters}


def scan(image: Image) -> Result:
    result = Result(setters=accessors(image, SETTER), getters=accessors(image, GETTER))
    uses = find_by_pattern(image)
    result.by_pattern, result.pattern_uses = {address for address, _ in uses}, len(uses)
    result.setters.update(uses)
    result.by_name = find_by_name(image, result.setters)
    found = result.by_pattern | result.by_name
    if len(found) == 1:
        result.initial = image.read_int(next(iter(found)))
    return result


def scan_file(path) -> Result:
    return scan(Image(Path(path).read_bytes()))


def summary(result: Result) -> str:
    def show(addresses):
        return ", ".join(hex(a) for a in sorted(addresses)) or "not found"

    if result.confirmed:
        verdict = "confirmed by both routes"
    elif result.address is not None:
        verdict = "found by one route only"
    elif result.by_pattern and result.by_name:
        verdict = "the routes disagree"
    else:
        verdict = "no usable result"
    return f"{verdict} (pattern: {show(result.by_pattern)}; name: {show(result.by_name)})"


def game_version(path) -> str:
    try:
        text = (Path(path).parent / "config.ini").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "unknown"
    m = re.search(r"^game_version=(\S+)", text, re.M)
    return m[1] if m else "unknown"


def configured_game() -> str:
    config = Path(__file__).with_name("fps_config.json")
    return json.loads(config.read_text(encoding="utf-8"))["GamePath"]


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else configured_game()
    result = scan_file(path)
    address = result.address
    print(f"Game version {game_version(path)}: {path}")
    print(f"Frame rate limit: {summary(result)}")
    print(f"  calls that set it to 60: {result.pattern_uses}")
    if address is None:
        print("The unlocker can't use this version. See docs/frame-rate-limit.md.")
        return 2
    print(f"  address {address:#x}, starts at {result.initial}")
    for label, table in (("setter", result.setters), ("getter", result.getters)):
        print(f"  {label}: {table[address]:#x}" if address in table else f"  {label}: not found")
    if not result.confirmed:
        print("The unlocker works, but one route needs repair. See docs/frame-rate-limit.md.")
        return 1
    print("The unlocker supports this version.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
