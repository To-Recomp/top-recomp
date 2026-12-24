#!/usr/bin/env python3
"""Input scripts for `top-gba --script` / `--coverage` used to harvest the lifted-block list and to verify the GBA recompilation.

usage: gba_scripts.py OUT_DIR

Writes (one `frame keys_hex` per line, a mask holds until the next line; hardware key bits A=1 B=2 Select=4 Start=8
Right=0x10 Left=0x20 Up=0x40 Down=0x80 R=0x100 L=0x200):
  newgame.txt   A taps through the language menu, the health screen and the intro; Start on the title screen
                (frame 9000); A taps through the opening battle, cutscenes and the first dialogue (40000 frames)
  random-<seed>.txt   seeded LCG button masks every 20 frames (any button, Start and Select included), 20000 frames
                (7919, 15838, 23757, 12345 are harvested, 424242 is the out-of-sample check)
  soak.txt      seeded random buttons (seed 777) for 120000 frames: the long run of the acceptance table
  soak-300k.txt seeded random buttons (seed 2024) for 330000 frames from a new game (the 300 000 frame equivalence soak), with a Select+L+R chord
                every 1200 frames: random play puts the game to sleep (Field menu > Sleep, BIOS Stop) and the chord is what wakes it
  soak-strong.txt  title screen, Continue > Data 1, then seeded random buttons (seed 4096, the same chord) up to frame 330000: run it on a save with
                the strong party of `gba_scenarios.py save boss` so that random play wins its battles and goes further than level 1 can
  journey-jp.txt, journey-us.txt  tools/gba-journey-jp.txt / -us.txt: the recorded new game, Toltus and a save at the world map of the Japanese (30572 frames)
                and USA (25851 frames) dumps; `--save` of a run is the world-map save the other regions' soaks and harvests continue from
  soak-strong-jp.txt  the same from the Japanese dump's Continue (continue-jp.txt), random buttons from frame 11000
  journey.txt   tools/gba-journey.txt: the recorded play (Toltus, world map, menu tour, three encounters, an item,
                a save at the world map, 38912 frames), keys only
  story.txt     tools/gba-story.txt: the journey up to its save, the world map to the South Forest, the Wild Boar scene, forest fights
                (43924 frames), keys only
  save.txt      the journey cut after its save (35012 frames): Select > Save > Data 1 > Yes on the world map
  lang-<n>.txt  language menu Down x n (1 Deutsch, 2 Francais, 3 Italiano, 4 Espanol), then the newgame taps; 12000 frames
  continue.txt  title screen, Start, A (Continue), A (Data 1), Up (Yes), A: loads the slot a save run wrote
  audioref.txt  continue.txt, then (frames 11000 to 11704) the field menu opened, Down x3, Up x2, closed, opened and closed, a second apart: the sounds for the
                comparison with another emulator (gba_reference.py audio), AUDIOREF_FRAMES = 15000 frames, on a world-map save
  continue-jp.txt  the same for the Japanese dump (AN8J): its title takes longer (a skip press, then Continue, Data 1, Yes at 9504, 10008, 10312, 10560+10600);
                load a save made by playing that dump, the screen is the world map at frame 11000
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


def lcg_script(seed, frames, first=1, wake=0):
    """Seeded random buttons every 20 frames. `wake` N: every N frames the slot presses Select+L+R instead, the chord that ends the BIOS Stop the game
    enters from Field menu > Sleep (KEYCNT 0x8304): without it random play falls asleep within some 10 000 frames and a long run is a white screen."""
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
        if wake and (f - first) % wake < 20:
            mask = KEY["SELECT"] | KEY["L"] | KEY["R"]
        out.append(f"{f} {mask:x}\n")
    return "".join(out)


def newgame_events():
    ev = field_prefix()
    ev += [(f, "A") for f in range(22450, 40000, 50)]
    return ev


JOURNEY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gba-journey.txt")
JOURNEY_JP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gba-journey-jp.txt")
JOURNEY_US = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gba-journey-us.txt")
STORY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gba-story.txt")
STORY_FRAMES = 43924
SOAK_FRAMES = 120000
SOAK_LONG_FRAMES = 330000
WAKE_EVERY = 1200  # the long soaks press Select+L+R this often (see lcg_script)
JOURNEY_FRAMES = 38912  # length of the recorded journey
SAVE_DONE_FRAME = 35012  # the recorded save finishes here; the journey continues with another battle


def field_prefix():
    """Language menu, intro, title, opening battle, cutscenes: Cress has control in Toltus from about frame 22000."""
    return [(f, "A") for f in range(300, 9000, 50)] + [(9000, "START")] + [(f, "A") for f in range(9100, 22450, 50)]


def journey_lines(last_frame=None, path=JOURNEY):
    """The recorded journey (tools/gba-journey.txt) as script lines, optionally cut after `last_frame`."""
    out = []
    for line in open(path):
        text = line.split("#")[0].strip()
        if text and (last_frame is None or int(text.split()[0]) <= last_frame):
            out.append(text + "\n")
    return "".join(out)


LANGUAGES = ("English", "Deutsch", "Francais", "Italiano", "Espanol")


def language_events(n):
    """Language menu: Down x n from English (Deutsch, Francais, Italiano, Espanol), then the newgame A taps."""
    return [(200 + 20 * i, "DOWN") for i in range(n)] + [(f, "A") for f in range(300, 9000, 50)] + [(9000, "START")] + [(f, "A") for f in range(9100, 12000, 50)]


def continue_events():
    ev = [(f, "A") for f in range(300, 9000, 50)]
    return ev + [(9000, "START"), (9100, "A"), (9200, "A"), (9300, "UP"), (9320, "A")]


AUDIOREF_FRAMES = 15000


def audioref_events():
    """For the sound comparison with another emulator (gba_reference.py audio): Continue, then a quiet world map (only the music) from the load to frame 11000,
    then the field menu opened and closed with cursor moves a second apart (the menu sounds at known frames), then the music again."""
    ev = continue_events()
    return ev + [(11000, "SELECT"), (11120, "DOWN"), (11200, "DOWN"), (11280, "DOWN"), (11360, "UP"), (11440, "UP"), (11520, "B"), (11600, "SELECT"), (11700, "B")]


def continue_jp_events():
    """Japanese dump: the title screen is slower, the first A only ends its animation; see the module doc."""
    ev = [(f, "A") for f in range(300, 9000, 50)]
    return ev + [(9000, "START"), (9504, "A"), (10008, "A"), (10312, "A"), (10560, "UP"), (10600, "A")]


def main():
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        sys.exit("usage: gba_scripts.py OUTPUT_DIR")
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "newgame.txt"), "w") as f:
        f.write(taps(newgame_events()))
    with open(os.path.join(out, "continue.txt"), "w") as f:
        f.write(taps(continue_events()))
    with open(os.path.join(out, "audioref.txt"), "w") as f:
        f.write(taps(audioref_events()))
    with open(os.path.join(out, "continue-jp.txt"), "w") as f:
        f.write(taps(continue_jp_events()))
    for n in range(1, len(LANGUAGES)):
        with open(os.path.join(out, f"lang-{n}.txt"), "w") as f:
            f.write(taps(language_events(n)))
    with open(os.path.join(out, "journey.txt"), "w") as f:
        f.write(journey_lines())
    with open(os.path.join(out, "soak.txt"), "w") as f:
        f.write(lcg_script(777, SOAK_FRAMES))
    with open(os.path.join(out, "soak-300k.txt"), "w") as f:
        f.write(lcg_script(2024, SOAK_LONG_FRAMES, wake=WAKE_EVERY))
    with open(os.path.join(out, "soak-strong.txt"), "w") as f:
        f.write(taps(continue_events()) + lcg_script(4096, SOAK_LONG_FRAMES, first=10500, wake=WAKE_EVERY))
    for tag, path in (("jp", JOURNEY_JP), ("us", JOURNEY_US)):
        with open(os.path.join(out, f"journey-{tag}.txt"), "w") as f:
            f.write(journey_lines(path=path))
    with open(os.path.join(out, "soak-strong-jp.txt"), "w") as f:
        f.write(taps(continue_jp_events()) + lcg_script(4096, SOAK_LONG_FRAMES, first=11000, wake=WAKE_EVERY))
    with open(os.path.join(out, "story.txt"), "w") as f:
        f.write(journey_lines(path=STORY))
    with open(os.path.join(out, "save.txt"), "w") as f:
        f.write(journey_lines(SAVE_DONE_FRAME))
    for seed in (7919, 15838, 23757, 12345, 424242):  # 424242 is never harvested: the out-of-sample check
        with open(os.path.join(out, f"random-{seed}.txt"), "w") as f:
            f.write(lcg_script(seed, 20000))


if __name__ == "__main__":
    main()
