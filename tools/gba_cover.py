#!/usr/bin/env python3
"""Merge GBA coverage files (`top-gba --coverage`: lines `start end a|t`, hex addresses of the first and last
instruction of a run of executed ROM instructions) into one deterministic cover file for `config/gba-eu.cover`.

usage: gba_cover.py merge FILE... > merged.cover
       gba_cover.py stats FILE

`merge` takes the union of every input (an existing cover file may be one of them: harvesting only adds), writes the
runs sorted by mode (ARM first) and address, and starts with a comment line. The file holds addresses only, no game bytes.
`stats` prints runs and instructions.
"""
import sys

HEADER = "# top-gba cover: executed ROM instruction runs `first last a|t` (hex addresses, ARM/Thumb); addresses only, see docs/gba.md\n"
STEP = {"a": 4, "t": 2}


def parse(path):
    """-> {"a": set(addr), "t": set(addr)}"""
    out = {"a": set(), "t": set()}
    for n, line in enumerate(open(path), 1):
        text = line.split("#")[0].split()
        if not text:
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


def write(sets, fh):
    fh.write(HEADER)
    for mode in ("a", "t"):
        for a, b in runs(sets[mode], STEP[mode]):
            fh.write(f"{a:08x} {b:08x} {mode}\n")


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "merge":
        merged = {"a": set(), "t": set()}
        for p in sys.argv[2:]:
            for m, s in parse(p).items():
                merged[m] |= s
        write(merged, sys.stdout)
    elif len(sys.argv) == 3 and sys.argv[1] == "stats":
        s = parse(sys.argv[2])
        print(f"{sum(len(runs(s[m], STEP[m])) for m in s)} runs, {len(s['a'])} ARM and {len(s['t'])} Thumb instructions")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
