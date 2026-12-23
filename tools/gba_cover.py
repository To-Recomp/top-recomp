#!/usr/bin/env python3
"""Merge GBA coverage files (`top-gba --coverage`: lines `start end a|t`, hex addresses of the first and last
instruction of a run of executed ROM or internal-RAM instructions, and `ram ADDR LEN ROMADDR` lines for routines the game
copies from the ROM into IWRAM) into one deterministic cover file for `config/gba-eu.cover`.

usage: gba_cover.py merge FILE... > merged.cover
       gba_cover.py stats FILE

`merge` takes the union of every input (an existing cover file may be one of them: harvesting only adds), writes the
runs sorted by mode (ARM first) and address, then the RAM windows, and starts with a comment line. RAM windows that come
from the same ROM copy (same IWRAM-minus-ROM offset) and overlap or lie less than 64 bytes apart become one window (their
hull), so more coverage never splits or multiplies a routine. The file holds addresses only, no game bytes.
`stats` prints runs and instructions.
"""
import sys

HEADER = "# top-gba cover: executed ROM and IWRAM instruction runs `first last a|t` and `ram ADDR LEN ROMADDR` windows (hex addresses, ARM/Thumb); addresses only, see docs/gba.md\n"
STEP = {"a": 4, "t": 2}


GAP = 64  # RAM windows closer than this (bytes) merge


def parse(path):
    """-> {"a": set(addr), "t": set(addr), "ram": set((addr, len, rom_addr))}"""
    out = {"a": set(), "t": set(), "ram": set()}
    for n, line in enumerate(open(path), 1):
        text = line.split("#")[0].split()
        if not text:
            continue
        if text[0] == "ram":
            if len(text) != 4:
                sys.exit(f"{path}:{n}: want `ram ADDR LEN ROMADDR`")
            out["ram"].add(tuple(int(x, 16) for x in text[1:]))
            continue
        if len(text) != 3 or text[2] not in STEP:
            sys.exit(f"{path}:{n}: want `start end a|t`")
        start, end = int(text[0], 16), int(text[1], 16)
        out[text[2]].update(range(start, end + 1, STEP[text[2]]))
    return out


def runs(addrs, step):
    out = []
    for a in sorted(addrs):
        if out and out[-1][1] + step == a:
            out[-1][1] = a
        else:
            out.append([a, a])
    return out


def merge_windows(windows):
    """Hull of the windows that copy the same ROM bytes (equal RAM-minus-ROM offset) and touch or nearly touch."""
    out = []
    for addr, length, rom in sorted(windows, key=lambda w: (w[0] - w[2], w[0])):
        if out and out[-1][0] - out[-1][2] == addr - rom and addr <= out[-1][0] + out[-1][1] + GAP:
            last = out[-1]
            out[-1] = (last[0], max(last[0] + last[1], addr + length) - last[0], last[2])
        else:
            out.append((addr, length, rom))
    return sorted(out)


def write(sets, fh):
    fh.write(HEADER)
    for mode in ("a", "t"):
        for a, b in runs(sets[mode], STEP[mode]):
            fh.write(f"{a:08x} {b:08x} {mode}\n")
    for addr, length, rom in merge_windows(sets["ram"]):
        fh.write(f"ram {addr:08x} {length:x} {rom:08x}\n")


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "merge":
        merged = {"a": set(), "t": set(), "ram": set()}
        for p in sys.argv[2:]:
            for m, s in parse(p).items():
                merged[m] |= s
        write(merged, sys.stdout)
    elif len(sys.argv) == 3 and sys.argv[1] == "stats":
        s = parse(sys.argv[2])
        print(f"{sum(len(runs(s[m], STEP[m])) for m in STEP)} runs, {len(s['a'])} ARM and {len(s['t'])} Thumb instructions, {len(merge_windows(s['ram']))} RAM windows")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
