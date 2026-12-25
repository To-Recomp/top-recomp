#!/usr/bin/env python3
"""Input scripts for `top-sfc --script` / `--coverage` used to harvest seeds and to verify the SFC recompilation.

usage: sfc_scripts.py OUT_DIR

Writes (one `frame keys_hex` per line, a mask holds until the next line):
  newgame.txt   title -> name entry (random name) -> opening battle, then A taps (8000 frames)
  sound.txt     title -> Sound Mode (Down, Down, Start), a few songs, then random buttons without Start (6500 frames)
  sound-all.txt title -> Sound Mode, then each of the 64 songs in turn (A starts the shown song, R shows the next) for
                SONG_FRAMES frames each: 64 x 4600 + the prefix = 296 000 frames, the long soak of docs/sfc.md
  title.txt     no input: intro, title, attract demo (3000 frames)
  soak.txt      newgame, then seeded random buttons (Start included) every 20 frames to 120000 (long soak)
  random-<seed>.txt   seeded LCG button masks every 20 frames (any button, Start included)
  save.txt      field.txt up to frame 14000, then X (menu), Right x3, Down (Save), A (slot 1): with the "may save" flag
                poked (see docs/sfc.md) the game writes slot 1; run 15600 frames
  continue.txt  Start, Start, Down (Continue), Start, A (slot 1), A (confirm), A: loads slot 1; run 2000 frames
  field.txt     new game, then A every 30 frames: opening battle, cutscenes, control of Cress in Toltus from frame ~12000
Press = 4 frames. Nothing here depends on the ROM.
"""
import os
import sys

KEY = dict(A=0x80, B=0x8000, X=0x40, Y=0x4000, START=0x1000, SEL=0x2000, UP=0x800, DOWN=0x400,
           LEFT=0x200, RIGHT=0x100, L=0x20, R=0x10)


def taps(events):
    """[(frame, KEY name)] -> script text (each press held 4 frames)."""
    ev = {}
    for f, k in events:
        ev[f] = ev.get(f, 0) | KEY[k]
        ev.setdefault(f + 4, 0)
    return "".join(f"{f} {m:x}\n" for f, m in sorted(ev.items()))


SONGS = 64
SONG_FRAMES = 4600
SOUND_ENTRY = [(f, "START") for f in (850, 890, 930, 970, 1010)] + [(1100, "DOWN"), (1140, "DOWN"), (1180, "START")]


def sound_all_events():
    """Sound Mode entry, then per song: A at its first frame, R (next song) at its last 100 frames' start."""
    ev = list(SOUND_ENTRY)
    t = 1400
    for _ in range(SONGS):
        ev.append((t, "A"))
        ev.append((t + SONG_FRAMES - 100, "R"))
        t += SONG_FRAMES
    return ev


def lcg_script(seed, frames, first=1, allow_start=True):
    buttons = [0x8000, 0x4000, 0x1000, 0x0800, 0x0400, 0x0200, 0x0100, 0x0080, 0x0040, 0x0020, 0x0010]
    if not allow_start:
        buttons.remove(0x1000)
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


def main():
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        sys.exit("usage: sfc_scripts.py OUTPUT_DIR")
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    newgame = [(850 + 40 * i, "START") for i in range(10)]
    newgame += [(1300, "RIGHT"), (1330, "A"), (1380, "LEFT"), (1400, "A"), (1440, "A"), (1480, "A")]
    newgame += [(f, "A") for f in range(1520, 2571, 30)]
    field = [(850 + 40 * i, "START") for i in range(10)]
    field += [(1300, "RIGHT"), (1330, "A"), (1380, "LEFT"), (1400, "A"), (1440, "A"), (1480, "A")]
    field += [(f, "A") for f in range(1520, 40000, 30)]
    save = [(f, "A") for f in range(1520, 14000, 30)]
    save = field[:16] + save + [(15000, "X"), (15100, "RIGHT"), (15130, "RIGHT"), (15160, "RIGHT"), (15190, "DOWN"), (15240, "A"), (15400, "A")]
    cont = [(850, "START"), (900, "START"), (1000, "DOWN"), (1050, "START"), (1150, "A"), (1250, "A"), (1350, "A"), (1450, "A")]
    sound = [(f, "START") for f in (850, 890, 930, 970, 1010)] + [(1100, "DOWN"), (1140, "DOWN"), (1180, "START")]
    prefix = taps(sound)
    with open(os.path.join(out, "newgame.txt"), "w") as f:
        f.write(taps(newgame))
    with open(os.path.join(out, "field.txt"), "w") as f:
        f.write(taps(field))
    with open(os.path.join(out, "save.txt"), "w") as f:
        f.write(taps(save))
    with open(os.path.join(out, "continue.txt"), "w") as f:
        f.write(taps(cont))
    with open(os.path.join(out, "sound.txt"), "w") as f:
        f.write(prefix + lcg_script(777, 6000, 1250, allow_start=False))
    with open(os.path.join(out, "sound-all.txt"), "w") as f:
        f.write(taps(sound_all_events()))
    with open(os.path.join(out, "title.txt"), "w") as f:
        f.write("0 0\n")
    with open(os.path.join(out, "soak.txt"), "w") as f:
        f.write(taps(newgame) + lcg_script(2024, 120000, 2600))
    for seed in (7919, 15838, 23757, 31676, 12345, 987654321):
        with open(os.path.join(out, f"random-{seed}.txt"), "w") as f:
            f.write(lcg_script(seed, 20000))


if __name__ == "__main__":
    main()
