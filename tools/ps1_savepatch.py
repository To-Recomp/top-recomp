#!/usr/bin/env python3
"""Patches the current map of a Tales of Phantasia (PS1, SLPS-01770) save on a scratch memory card image, so a headless session can start
on another map (the world map is maps 1, 2, 3 and 5; 13-18 are forest areas) without playing there. A cheat: it is not a save the game made.

    ps1_savepatch.py SRC.mcd DST.mcd MAP_ID [--block N]

The save is the 8 KiB block of the file `BISLPSP01770.TOP.A`: the last three bytes before the end of the block hold the byte sum of the
block, which the game checks on Continue ("the data is corrupt" otherwise); the map number is a little-endian 16-bit value at +0x11d8 and +0x1748 of the block
(ids 0..625 are maps; 626 and above load garbage, so the tool refuses them; the world map is 1, 2, 3 and 5).
Never run it on a card that is not a scratch copy.
"""
from __future__ import annotations

import sys
from pathlib import Path

BLOCK = 0x2000
MAP_OFFSETS = (0x11D8, 0x1748)
SUM_AT = 0x1FFC
MAX_MAP = 625


def patch(card: bytes, map_id: int, block: int = 1) -> bytes:
    c = bytearray(card)
    base = block * BLOCK
    if not 0 <= map_id <= MAX_MAP:
        raise ValueError(f"map id out of range (0..{MAX_MAP})")
    for off in MAP_OFFSETS:
        c[base + off : base + off + 2] = map_id.to_bytes(2, "little")
    c[base + SUM_AT : base + SUM_AT + 3] = (sum(c[base : base + SUM_AT]) & 0xFFFFFF).to_bytes(3, "little")
    return bytes(c)


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    block = int(argv[argv.index("--block") + 1]) if "--block" in argv else 1
    if "--block" in argv:
        args.remove(argv[argv.index("--block") + 1])
    if len(args) != 3:
        print(__doc__)
        return 2
    Path(args[1]).write_bytes(patch(Path(args[0]).read_bytes(), int(args[2]), block))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
