#!/usr/bin/env python3
"""Write tiny synthetic ROMs (no game data) that the players can run: a valid header and an endless loop.

    synth_rom.py sfc|gba OUT

Used by CI and the release workflow to start the interpreter-only players headless, and by the tests.
SFC: HiROM header at 0xffc0 (valid checksum), reset vector 0x8000, code `BRA -2`.
GBA: ARM `b .` at 0 and a header (logo area zero, fixed byte 0x96, valid complement check).
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path


def sfc_rom() -> bytes:
    rom = bytearray(0x10000)
    rom[0x8000:0x8002] = b"\x80\xfe"  # BRA -2
    rom[0xFFC0:0xFFC0 + 21] = b"SYNTHETIC TEST ROM".ljust(21)
    rom[0xFFD5], rom[0xFFD6], rom[0xFFD7], rom[0xFFD8] = 0x21, 0x00, 0x06, 0x00  # HiROM, ROM only, 64 KiB, no SRAM
    struct.pack_into("<H", rom, 0xFFFC, 0x8000)
    rom[0xFFDC:0xFFE0] = b"\0\0\0\0"
    csum = sum(rom) & 0xFFFF
    struct.pack_into("<HH", rom, 0xFFDC, csum ^ 0xFFFF, csum)
    return bytes(rom)


def gba_rom() -> bytes:
    rom = bytearray(0x400)
    struct.pack_into("<I", rom, 0, 0xEAFFFFFE)  # b .
    rom[0xA0:0xAC] = b"SYNTHETIC".ljust(12, b"\0")
    rom[0xAC:0xB0], rom[0xB0:0xB2], rom[0xB2] = b"TEST", b"00", 0x96
    rom[0xBD] = (-sum(rom[0xA0:0xBD]) - 0x19) & 0xFF
    return bytes(rom)


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] not in ("sfc", "gba"):
        print(__doc__, file=sys.stderr)
        return 2
    Path(argv[2]).write_bytes(sfc_rom() if argv[1] == "sfc" else gba_rom())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
