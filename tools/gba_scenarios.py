#!/usr/bin/env python3
"""Recorded play scenarios of the GBA release: played once through `top-gba --repl` (gba_session.py), saved as an input script plus the
`--poke` arguments of the cheats that were not in the save, and replayed headless by tools/gba_verify.sh (lifted against --interp, --verify).

    gba_scenarios.py list                       the scenarios and their cheats
    gba_scenarios.py save NAME BASE.sav OUT     BASE.sav (the save of tools/gba_scripts.py save.txt) with the cheats of NAME applied
    gba_scenarios.py record NAME PLAYER ROM BASE.sav OUTDIR [--shots DIR]
                                                play NAME from BASE.sav and write OUTDIR/gba-sc-NAME.txt (keys) and .args (pokes)

A scenario starts at the title screen, picks Continue > Data 1 on the edited save and then plays; everything it does after that is keys, except
the forced encounters (`battle GROUP`), which are pokes. The files hold nothing taken from the game. Each scenario checks what it plays (the
screen mode, items used up, HP restored) and raises when the game did something else.
"""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gba_cheat as gc  # noqa: E402

# Cress and Chester at level 40 with the late-game stats and equipment that the bosses need (a Lv40 pair with the stats the game
# itself gives deals 10 damage to Hell Master): HP 9999, stat words 900, Excalibur / Berserker Bow, Golden Armor, Star Shield, Golden Helm,
# Star Gloves, the techniques on the D-pad slots, 15 Apple Gel and 15 Life Bottles; the South Forest field.
STRONG = [
    "heal", "level cress 40", "level chester 40", "hp cress 9999", "hp chester 9999", "tp cress 999", "tp chester 999",
    "stats cress 900", "stats chester 900", "equip cress 187 264 284 293 312", "equip chester 219 264 284 293 312",
    "tech cress 1 2 3 4 5", "tech chester 0x25 0x26 0x27", "skill cress 5 4 3 1", "skill chester 0x25 0x26 0x27 0",
    "item 119 15", "item 136 15", "gald 9999", "world 720 2448",
]
WEAK = ["heal", "world 720 2448"]  # the party as the journey left it: level 1

MODE = gc.MODE
BATTLE_HP = 0x020221D4  # u16: HP of the first party member in the battle (the battle copies the record when it starts); its TP is at 0x020221E4
BATTLE_HP_COPIES = (0x020221D4, 0x020230B8)  # the game keeps two copies of the first member's HP: poke both
BATTLE_TP = (0x020221E4, 0x0202334C)  # u16: TP of the first and second party member in the battle
PRESS, GAP = 6, 40


def u32(s, a):
    return int.from_bytes(s.peek(a, 4), "little")


def mode(s):
    return u32(s, MODE)


def battle_tp(s):
    return sum(int.from_bytes(s.peek(a, 2), "little") for a in BATTLE_TP)


def dialogs(s, n=40):
    """Titles earned (and other boxes) wait for A after loading: tap through them."""
    for _ in range(n):
        s.tap("a", PRESS, GAP)


def battle(s, group):
    """A forced encounter against `group`; retries with longer steps when the first ones did not start it."""
    for t in range(8):
        try:
            gc.start_battle(s, group, step=8 + t)
            break
        except RuntimeError:
            for k in ("a", "b", "a", "b"):
                s.tap(k, PRESS, GAP)
    else:
        raise RuntimeError(f"no battle against group {group}")
    s.run(250, "none")
    assert mode(s) == gc.MODE_BATTLE
    RING["at"] = 0


def finish(s, keys, gap=30, max_rounds=3000):
    """Press `keys` in turn until the battle is over; the rounds it took."""
    for i in range(max_rounds):
        s.tap(keys[i % len(keys)], PRESS, gap)
        if mode(s) != gc.MODE_BATTLE:
            return i + 1
    raise RuntimeError("the battle did not end")


RING = {"at": 0}  # the battle ring (Skill, Strat, Form, Items) opens on the entry used last in this battle: 0 at its start


def ring_item(s):
    """Select (the ring), right to Items, A, A (the user), A on the first item, A on the first target in the HP panel."""
    s.tap("select", PRESS, GAP)
    for _ in range((3 - RING["at"]) % 4):
        s.tap("right", PRESS, 30)
    RING["at"] = 3
    for _ in range(4):
        s.tap("a", PRESS, 60)


def after_victory(s, frames=900):
    """The result screens finish by themselves; A closes the rest (level-ups and new skills wait for it)."""
    s.run(frames, "none")
    for _ in range(40):
        if mode(s) == gc.MODE_WORLD:
            break
        s.tap("a", PRESS, 60)
    s.run(300, "none")
    assert mode(s) == gc.MODE_WORLD, hex(mode(s))


def walk(s, until, seed, keys=("up", "down", "left", "right", "a", "b", "none")):
    """Seeded random d-pad / A / B play on the field until frame `until`."""
    rnd = random.Random(seed)
    total = lambda: sum(n for n, _ in s.history)  # noqa: E731
    while total() < until:
        s.run(min(rnd.choice((20, 40, 60, 90)), until - total()), rnd.choice(keys))


def total_frames(s):
    return sum(n for n, _ in s.history)


def boss(s):
    """Hell Master, Meia, Ares + Jahmir and Maxwell, one after the other: every technique of the D-pad cast once, an Apple Gel used on a hurt
    character, the fight finished with attacks and techniques, the result screens. Then random play on the world map."""
    dialogs(s)
    for group in (38, 48, 49, 84):
        battle(s, group)
        if group == 38:
            hp0 = int.from_bytes(s.peek(BATTLE_HP, 2), "little")
            tp0 = battle_tp(s)
            s.tap("start", PRESS, GAP)  # the second character fights on its own
            for d in ("up", "down", "left", "right"):
                s.tap(d + "+a", PRESS, 70)
                s.run(60, "none")
            tp1 = battle_tp(s)
            assert tp1 < tp0, f"techniques cost no TP ({tp0} -> {tp1})"
            for a in BATTLE_HP_COPIES:
                s.poke(a, 2000, 2)
            have = gc.Cheats(gc.SessionMemory(s)).item(119)
            ring_item(s)
            s.run(240, "none")
            hp = int.from_bytes(s.peek(BATTLE_HP, 2), "little")
            assert hp > 2100 and gc.Cheats(gc.SessionMemory(s)).item(119) == have - 1, f"the Apple Gel did not heal (HP {hp}, {hp0} before)"
        finish(s, ("a", "up+a", "a", "left+a"))
        after_victory(s)
    walk(s, 100_000, seed=38)


def gameover(s):
    """Maxwell against level 1 Cress and Chester: both fall, the game-over text, the title screen, Continue > Data 1 gives the world map again;
    then Hell Master with the same party (the weak side of it) and random play."""
    dialogs(s, 10)
    battle(s, 84)
    for _ in range(120):
        s.run(60, "none")
        if mode(s) != gc.MODE_BATTLE:
            break
    s.run(300, "none")
    for _ in range(4):
        s.tap("a", PRESS, 200)
    assert mode(s) == 2, f"no title screen after the game over (mode {mode(s):#x})"
    s.run(300, "none")
    for k in ("start", "a", "a", "up", "a"):  # title: Start, Continue, Data 1, Yes
        s.tap(k, PRESS, 120)
    s.run(900, "none")
    assert mode(s) == gc.MODE_WORLD
    walk(s, 100_000, seed=84)


FIELD_MENU = {"at": 0}  # Skill .. Save = 0..9, 0 after a load
SAVE_CURSOR = {"slot": 1}  # the Save and Continue lists open on the slot saved last (Data 1 in the journey's save)


def save_to(s, slot):
    """Field menu > Save (last entry) > Data `slot` > Yes; the EEPROM image afterwards, as `gba_cheat.load_slot` reads it."""
    import tempfile

    s.tap("select", PRESS, GAP)
    for _ in range((9 - FIELD_MENU["at"]) % 10):  # the menu opens on the entry used last
        s.tap("down", PRESS, 20)
    FIELD_MENU["at"] = 9
    s.tap("a", PRESS, 200)
    if slot != SAVE_CURSOR["slot"]:  # the list opens on the slot saved last
        s.tap("down" if slot == 2 else "up", PRESS, 60)
    SAVE_CURSOR["slot"] = slot
    s.tap("a", PRESS, 120)
    s.tap("up", PRESS, 120)  # the question starts on No
    s.tap("a", PRESS, 120)
    s.run(600, "none")
    for _ in range(4):  # "Data successfully saved." and the Save list: B closes them
        s.tap("b", PRESS, 60)
    with tempfile.TemporaryDirectory() as d:
        s.save_file(str(Path(d) / "image.sav"))
        image, mem = gc.load_slot(Path(d) / "image.sav", slot)
    assert mem.valid(), f"Data {slot} has a wrong checksum"
    return gc.Cheats(mem)


def power_cycle_to(s, slot):
    """A soft reset (A+B+Start+Select), the health screen, the title screen and Continue > Data `slot` > Yes (the list opens on the slot saved
    last, also after a reset: `SAVE_CURSOR`), as gc.boot does from a fresh start."""
    import gba_scripts
    import tempfile

    s.run(10, "a+b+start+select")
    base = total_frames(s)
    events = [(base + f, "A") for f in range(300, 9000, 50)] + [(base + 9000, "START"), (base + 9100, "A")]
    with tempfile.TemporaryDirectory() as d:
        script = Path(d) / "title.txt"
        script.write_text(gba_scripts.taps(events))
        s.play(script, base + 9250, first=base)
    if slot != SAVE_CURSOR["slot"]:
        s.tap("down", PRESS, 60)
    FIELD_MENU["at"] = 0
    s.tap("a", PRESS, 100)
    s.tap("up", PRESS, 100)
    s.tap("a", PRESS, 100)
    s.run(1200, "none")
    assert mode(s) == gc.MODE_WORLD, hex(mode(s))


def saves(s):
    """Data 2 written (a fresh slot) next to Data 1, Data 1 overwritten with other gald, a soft reset, Continue > Data 2 and Continue > Data 1 each give
    their own gald back; then random play."""
    dialogs(s)
    c = gc.Cheats(gc.SessionMemory(s))
    assert c.gald == 100, c.gald
    two = save_to(s, 2)
    assert two.gald == 100 and two.world == c.world
    c.gald = 4321
    one = save_to(s, 1)
    assert one.gald == 4321, f"Data 1 holds {one.gald} gald"
    c.gald = 55  # a live value that neither slot holds
    power_cycle_to(s, 2)
    assert c.gald == 100, f"Continue > Data 2 gave {c.gald} gald, not 100"
    dialogs(s, 10)
    power_cycle_to(s, 1)
    assert c.gald == 4321, f"Continue > Data 1 gave {c.gald} gald, not 4321"
    dialogs(s, 10)
    walk(s, 100_000, seed=2)


SCENARIOS = {
    "boss": (STRONG, boss),
    "gameover": (WEAK, gameover),
    "saves": (["heal", "world 720 2448"], saves),
}


def apply_cheats(base, out, words):
    image, mem = gc.load_slot(base, 1)
    c = gc.Cheats(mem)
    for w in words:
        gc.apply(c, w.split())
    Path(out).write_bytes(gc.store_slot(image, mem, 1))


def record(name, player, rom, base, outdir, shots=None):
    import tempfile

    cheats, play = SCENARIOS[name]
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        save = str(Path(d) / "scenario.sav")
        apply_cheats(base, save, cheats)
        s = gc.boot(player, rom, save, out=shots)
        try:
            try:
                play(s)
            except Exception:
                if shots:
                    s.shot("failed.png")
                raise
            s.run(0, "none")
            last = s.last
            script = s.script(outdir / f"gba-sc-{name}.txt")
            (outdir / f"gba-sc-{name}.args").write_text(" ".join(s.poke_args()) + "\n")
            print(f"{name}: {total_frames(s)} frames, {script.count(chr(10))} key lines, {len(s.pokes)} poked bytes; {last}")
        finally:
            s.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    p = sub.add_parser("save")
    p.add_argument("name")
    p.add_argument("base")
    p.add_argument("out")
    p = sub.add_parser("record")
    for a in ("name", "player", "rom", "base", "outdir"):
        p.add_argument(a)
    p.add_argument("--shots")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        for n, (cheats, _) in SCENARIOS.items():
            print(n, "|", "; ".join(cheats))
    elif a.cmd == "save":
        apply_cheats(a.base, a.out, SCENARIOS[a.name][0])
    else:
        record(a.name, a.player, a.rom, a.base, a.outdir, a.shots)


if __name__ == "__main__":
    main()
