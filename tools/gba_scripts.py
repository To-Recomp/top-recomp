#!/usr/bin/env python3
"""Input scripts for `top-gba --script` / `--coverage` used to harvest the lifted-block list and to verify the GBA recompilation.

usage: gba_scripts.py OUT_DIR

Writes (one `frame keys_hex` per line, a mask holds until the next line; hardware key bits A=1 B=2 Select=4 Start=8
Right=0x10 Left=0x20 Up=0x40 Down=0x80 R=0x100 L=0x200):
  newgame.txt   A taps through the language menu, the health screen and the intro; Start on the title screen
                (frame 9000); A taps through the opening battle, cutscenes and the first dialogue (40000 frames)
  random-<seed>.txt   seeded LCG button masks every 20 frames (any button, Start and Select included), 20000 frames
Press = 4 frames. Nothing here depends on the ROM.
"""
import os
import sys

KEY = dict(A=1, B=2, SELECT=4, START=8, RIGHT=0x10, LEFT=0x20, UP=0x40, DOWN=0x80, R=0x100, L=0x200)


def taps(events):
    """[(frame, KEY name)] -> script text (each press held 4 frames)."""
    ev = {}
    for f, k in events:
        ev[f] = ev.get(f, 0) | KEY[k]
        ev.setdefault(f + 4, 0)
    return "".join(f"{f} {m:x}\n" for f, m in sorted(ev.items()))


def lcg_script(seed, frames, first=1):
    buttons = list(KEY.values())
    state = seed & 0xFFFFFFFF

    def nxt():
        nonlocal state
        state = (state * 1664525 + 1013904223) & 0xFFFFFFFF
        return state >> 8

    out = []
    for f in range(first, frames, 20):
        mask = 0
        if nxt() % 4:
            mask |= buttons[nxt() % len(buttons)]
            if nxt() % 3 == 0:
                mask |= buttons[nxt() % len(buttons)]
        out.append(f"{f} {mask:x}\n")
    return "".join(out)


def newgame_events():
    ev = [(f, "A") for f in range(300, 9000, 50)]
    ev.append((9000, "START"))
    ev += [(f, "A") for f in range(9100, 40000, 50)]
    return ev


def main():
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        sys.exit("usage: gba_scripts.py OUTPUT_DIR")
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "newgame.txt"), "w") as f:
        f.write(taps(newgame_events()))
    for seed in (7919, 15838, 23757, 12345):
        with open(os.path.join(out, f"random-{seed}.txt"), "w") as f:
            f.write(lcg_script(seed, 20000))


if __name__ == "__main__":
    main()
