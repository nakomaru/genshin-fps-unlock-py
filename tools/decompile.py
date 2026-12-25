"""Decompiles the game's frame rate limit code with Ghidra.

    python tools/decompile.py [--game GenshinImpact.exe] [--address 0xRVA] [0xRVA ...]

Writes the C of the limit's setter, getter, readers and the readers' callers, plus the function around each RVA given,
to build/decompile/<game version>/fps.c in the unlocker's data folder. --address names the limit when game_scan.py
can't find it.

Only the sections before the game's own IL2CPP code are loaded, as a flat memory image, and Ghidra skips its analysis of
the whole program. The image and the Ghidra project hold game code and are deleted afterward.

Needs a JDK on PATH and Ghidra, from GHIDRA_HOME or the newest ghidra_* folder that ba-companion downloaded.
"""

import argparse
import ctypes
import os
import re
import shutil
import struct
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import game_scan
from paths import BUILD_DIR, DATA_DIR

GHIDRA_DIR = DATA_DIR.parent / "ba-companion" / "downloads" / "tools" / "ghidra"
SCRIPTS = Path(__file__).resolve().parent / "ghidra"
IMAGE_BASE = 0x140000000
MAX_CPU = 16
MAX_FUNCTION = 0x4000
MAX_CALLERS = 6


def end_children_with_this_process():
    """Puts this process in a job object that ends every child, Ghidra's Java included, when it exits."""
    class Limits(ctypes.Structure):
        _fields_ = [("times", ctypes.c_int64 * 2), ("flags", wintypes.DWORD), ("working_set", ctypes.c_size_t * 2),
                    ("processes", wintypes.DWORD), ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD * 2),
                    ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel32.CreateJobObjectW(None, None)
    limits = Limits(flags=0x2000)  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not (job and kernel32.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            and kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess())):
        raise ctypes.WinError(ctypes.get_last_error())


def ghidra() -> Path:
    home = os.environ.get("GHIDRA_HOME")
    installs = [Path(home)] if home else sorted(GHIDRA_DIR.glob("ghidra_*"))
    if not installs:
        raise SystemExit(f"GHIDRA_HOME is not set and {GHIDRA_DIR} holds no ghidra_* folder")
    return installs[-1] / "support" / "analyzeHeadless.bat"


def flat_image(image: game_scan.Image) -> bytes:
    """The headers and every section before the IL2CPP code, laid out by RVA."""
    il2cpp = next((s.rva for s in image.sections if s.name == "il2cpp"), None)
    sections = [s for s in image.sections if il2cpp is None or s.rva < il2cpp]
    flat = bytearray(max(s.rva + s.size for s in sections))
    flat[:0x400] = image.data[:0x400]
    for s in sections:
        flat[s.rva:s.rva + s.raw_size] = image.data[s.offset:s.offset + s.raw_size]
    return bytes(flat)


def function_start(flat: bytes, rva: int) -> int | None:
    """The 16-byte boundary after the nearest int3 padding before rva."""
    for at in range(rva & ~15, max(rva - MAX_FUNCTION, 16), -16):
        if flat[at - 1] == 0xCC and flat[at] != 0xCC:
            return at
    return None


def targets(image: game_scan.Image, flat: bytes, result: game_scan.Result, address: int, extra: list[int]) -> dict[int, str]:
    """The functions to decompile, as {RVA: name}."""
    found = {}
    for name, table in (("setter", result.setters), ("getter", result.getters)):
        if address in table:
            found[table[address]] = name
    readers = []
    for section in image.engine:
        for rva, m in image.matches(game_scan.LIMIT_READ, section):
            if game_scan.operand(rva + len(m[0]), m[1]) == address and (start := function_start(flat, rva)):
                if start not in found:
                    found[start] = f"reader_{start:x}"
                    readers.append(start)
    for section in image.engine:
        code = flat[section.rva:section.rva + section.raw_size]
        callers = {reader: 0 for reader in readers}
        for m in re.finditer(rb"\xE8(?=(....))", code, re.S):
            reader = section.rva + m.end() + 4 + struct.unpack("<i", m[1])[0]
            if reader in callers and callers[reader] < MAX_CALLERS:
                start = function_start(flat, section.rva + m.start())
                if start and start not in found:
                    found[start] = f"caller_of_{reader:x}_{start:x}"
                    callers[reader] += 1
    for rva in extra:
        if (start := function_start(flat, rva)) is None:
            raise SystemExit(f"no function start found before {rva:#x}")
        found.setdefault(start, f"requested_{start:x}")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="Decompile the game's frame rate limit code with Ghidra.")
    number = lambda text: int(text, 16)
    parser.add_argument("--game", type=Path)
    parser.add_argument("--address", type=number, help="the limit's RVA, when game_scan.py can't find it")
    parser.add_argument("functions", type=number, nargs="*", help="RVAs inside more functions to decompile")
    args = parser.parse_args()
    game = args.game or Path(game_scan.configured_game())
    headless = ghidra()

    image = game_scan.Image(game.read_bytes())
    result = game_scan.scan(image)
    address = args.address or result.address
    if address is None and not args.functions:
        raise SystemExit("game_scan.py finds no limit; pass --address or the RVAs of functions to decompile")
    flat = flat_image(image)
    wanted = targets(image, flat, result, address, args.functions)

    out = BUILD_DIR / "decompile" / game_scan.game_version(game)
    work = out / "work"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    end_children_with_this_process()
    try:
        (work / "engine.bin").write_bytes(flat)
        lines = [f"{rva:x} {name}" for rva, name in sorted(wanted.items())]
        (work / "targets.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        with open(out / "ghidra.log", "w", encoding="utf-8", newline="\n") as log:
            code = subprocess.call(
                [str(headless), str(work), "fps", "-import", str(work / "engine.bin"), "-loader", "BinaryLoader",
                 "-loader-baseAddr", hex(IMAGE_BASE), "-processor", "x86:LE:64:default", "-cspec", "windows",
                 "-noanalysis", "-scriptPath", str(SCRIPTS), "-postScript", "DecompileFlat.java", str(out / "fps.c"),
                 str(work / "targets.txt"), f"{address or 0:x}", "-max-cpu", str(MAX_CPU)],
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
    finally:
        shutil.rmtree(work)
    if code or not (out / "fps.c").exists():
        print(f"Ghidra failed with exit code {code}. See {out / 'ghidra.log'}")
        return 1
    print(f"Decompiled {len(wanted)} functions to {out / 'fps.c'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
