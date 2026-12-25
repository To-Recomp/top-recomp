#!/usr/bin/env python3
"""Cheat and scenario driver for the SFC release: plays Tales of Phantasia through `snes-core`'s `session` example
(the interpreter with a command prompt) and writes save states that `top-sfc --load-state` runs lifted and `--interp`.

    from sfc_session import SfcSession
    with SfcSession(SESSION_BIN, ROM, lock="/var/tmp/heavy.lock") as s:
        s.load_script("scripts/field.txt", 13500)     # play the opening to the field in Toltus (frames of an input script)
        s.warp(0x400, 0x28, 0x60)                     # map change: cheat
        s.add_member(MINT, 2); s.learn_all_techs()    # cheats that run the game's own code / set its flags
        s.force_battle(group=0xCA)                    # cheat: a chosen enemy group instead of the table's
        s.save_state("world.state")

    sfc_session.py scenario NAME --session BIN [ARGS...] --rom ROM --out DIR [--lock FILE]
        NAME: field | world | casters | boss | party99 | inn | shop | save | ending     (see `SCENARIOS`; each writes DIR/NAME.state and prints what it did)
    sfc_session.py tour MAPS --session BIN [ARGS...] --rom ROM --out DIR [--lock FILE]
        MAPS: comma-separated hex map numbers; writes DIR/mapNNN.state and .png per map (warps from Toltus: cheat)

Everything here is a cheat or an observation of work RAM, not play: say so when reporting. Facts below (JP dump, `$7E` offsets) were
found by diffing WRAM around menus, level-ups and recruits, and by `session`'s `watch`/`readers` on the code that touches them.
Save states, pictures and WRAM dumps derive from the game: never commit them.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

try:
    import fcntl  # not on Windows
except ImportError:
    fcntl = None

KEYS = {"a": 0x80, "b": 0x8000, "x": 0x40, "y": 0x4000, "start": 0x1000, "select": 0x2000, "up": 0x800, "down": 0x400,
        "left": 0x200, "right": 0x100, "l": 0x20, "r": 0x10}

# --- work RAM (`$7E:` offsets) -------------------------------------------------------------------------------------------------
PARTY = 0x6A91        # party record of slot i at PARTY + 0x100 * i (slots 0..3 on screen; the menu shows a slot whose byte +1 is not 0)
SLOT = 0x100
CHAR, MAX_HP, HP, TP, LEVEL, EXP, NAME = 0x01, 0x3B, 0x3F, 0x41, 0x47, 0x89, 0x8C   # offsets inside a record (+0x00: slot number)
# Character ids (byte +1 of a record, and the argument of the game's own "initialise member" routine)
CRESS, MINT, ARCHE, CHESTER = 1, 2, 3, 4
TECH_FLAGS = 0x7091   # Cress: one byte per technique 0..14, 1 = learned (set by the level-up routine from a table, see docs/sfc.md)
SPELL_FLAGS = 0x7096  # slot i: 27 bytes at SPELL_FLAGS + 0x20 * i, 1 = learned (Mint, Arche)
GALD = 0x14B3
ITEM_IDS = 0x8969     # inventory: 160 slots, one byte item id per slot (ITEM_IDS + n) and one byte count (ITEM_COUNTS + n)
ITEM_COUNTS = 0x8AA9  # count in bits 0-6; bit 7 = identified (without it an unknown weapon shows as "?SWORD"); the menu lists by category
ITEM_SLOTS = 160
STONE_CHECK = 0x27     # 阻止 accessory "石化を防止するお守り" (prevents petrification): equip in slot そのた2 of the equipment menu
ITEMS = {0x16: "Emerald Ring", 0x17: "Protect Ring", 0x27: "Stone Check", 0xF1: "Panacea Bottle", 0xF2: "Apple Gummy",
         0xF3: "Orange Gummy", 0xEE: "Flare Bottle"}   # ids seen (JP dump); the rest of the table was read through the item menu
SAVE_FLAG = 0x137E    # bit 4: the menu may save (set on the world map)
STEP_COUNTER = 0x143C  # steps to the next fight on the world map
BATTLE_GROUP = 0x03C0  # word: enemy group of the fight being set up
MAP_DOOR = 0x21A1     # map word, then (at +3, +4) the destination tile x and y: the door object's target
ERA = 0x14A5          # word: the world-map variant ($0400 present, $0401 ruined, ...) the world script's init branches on
STORY_FLAGS = 0x14C3  # bit array: flag n is bit n % 8 of the byte at STORY_FLAGS + n // 8 (script ops $31 set, $32 clear, $33 test)
STAGE_VARS = 0x9D4B   # byte variables the event scripts index (variable i at STAGE_VARS + i; the scripts' `80 ii` operands)
# --- ROM (`$C0:0000` = file offset 0) ------------------------------------------------------------------------------------------
JOIN_MEMBER = 0xC8898F   # JSL: X = record address, direct page byte $20 = character id; fills the record with that member's data
ENCOUNTER_GROUP_SET = 0xCA8869  # world-map encounter: the group word has just been stored to BATTLE_GROUP, the fight is about to start
BOSS_GROUPS = {0x13: "Golem", 0x24: "Sylph", 0x2F: "Golem, Lilith, Demitel", 0x31: "Ares, Jamil", 0x99: "Evil Lord",
               0xB0: "Dhaos, Evil Lord", 0xCA: "Alraune, Volt", 0x145: "Basilisk King"}


def keymask(text: str) -> int:
    """`right+a` -> pad bits (hex literals and `-` for nothing are accepted)."""
    if text in ("-", "none", ""):
        return 0
    if text.lower().startswith("0x"):
        return int(text, 16)
    mask = 0
    for k in text.lower().split("+"):
        mask |= KEYS[k]
    return mask


class SessionError(RuntimeError):
    pass


class SfcSession:
    def __init__(self, session_bin, rom, lock=None, sram=None, stderr=subprocess.DEVNULL):
        """`session_bin`: snes-core's `session` example (`cargo build --release -p snes-frontend --examples`), a path or an argv list;
        `lock`: the shared-machine lock file the session holds while it runs frames (released after 10 minutes without input)."""
        cmd = list(session_bin) if isinstance(session_bin, (list, tuple)) else [str(session_bin)]
        cmd.append(str(rom))
        if lock:
            cmd += ["--lock", str(lock)]
        if sram:
            cmd += ["--sram", str(sram)]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr, text=True, bufsize=1)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self.proc.poll() is None:
            try:
                self.proc.stdin.write("quit\n")
                self.proc.stdin.flush()
                self.proc.wait(10)
            except Exception:
                self.proc.kill()

    # ---- protocol --------------------------------------------------------------------------------------------------------------
    def cmd(self, line: str) -> str:
        """One `session` command; its output without the final `ok N` line (raises SessionError on `ERR`)."""
        if self.proc.poll() is not None:
            raise SessionError("the session has ended")
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()
        out = []
        while True:
            reply = self.proc.stdout.readline()
            if not reply:
                raise SessionError(f"the session ended during {line!r}")
            if reply.startswith("ERR"):
                raise SessionError(f"{line}: {reply.strip()}")
            if reply.startswith("ok "):
                self.frame = int(reply.split()[1])
                return "".join(out)
            out.append(reply)

    frame = 0

    def release(self):
        """Give the shared-machine lock back now (a long pause between commands)."""
        self.cmd("release")

    # ---- keys and time ---------------------------------------------------------------------------------------------------------
    def run(self, frames: int, keys: str | None = None):
        self.cmd(f"run {frames}" + ("" if keys is None else f" {keymask(keys):x}"))

    def tap(self, keys: str, hold: int = 6, gap: int = 20):
        self.cmd(f"seq {keys}.{hold} -.{gap}")

    def taps(self, *keys: str, hold: int = 6, gap: int = 20):
        for k in keys:
            self.tap(k, hold, gap)

    def hold(self, keys: str, frames: int, then: int = 0):
        self.cmd(f"seq {keys}.{frames}" + (f" -.{then}" if then else ""))

    def load_script(self, path, until: int):
        """Play an input script (tools/sfc_scripts.py) from power-on up to frame `until`."""
        self.cmd(f"load {path} {until}")

    # ---- memory ----------------------------------------------------------------------------------------------------------------
    def peek(self, addr: int, n: int = 1) -> bytes:
        out = b""
        for off in range(0, n, 16):
            text = self.cmd(f"peek {addr + off:x} {min(16, n - off)}")
            out += bytes(int(t, 16) for t in text.split(":", 1)[1].split())
        return out

    def peek_int(self, addr: int, n: int = 1) -> int:
        return int.from_bytes(self.peek(addr, n), "little")

    def poke(self, addr: int, *values: int):
        """Write consecutive bytes (one `poke` command per call: values go to addr, addr+1, ...)."""
        self.cmd(f"poke {addr:x} " + " ".join(f"{v & 255:x}" for v in values))

    def poke_int(self, addr: int, value: int, n: int):
        self.poke(addr, *value.to_bytes(n, "little"))

    def savestate(self, path):
        self.cmd(f"savestate {path}")

    def loadstate(self, path):
        self.cmd(f"loadstate {path}")

    def shot(self, path):
        self.cmd(f"png {path}")

    def sram(self, path):
        """Write the battery RAM (what the game saved) to a file."""
        self.cmd(f"sram {path}")

    def power_cycle(self):
        """New machine, same ROM and battery RAM (WRAM lost, frame count restarts)."""
        self.cmd("power")

    # ---- the party -------------------------------------------------------------------------------------------------------------
    @staticmethod
    def record(slot: int) -> int:
        return PARTY + SLOT * slot

    def level(self, slot: int) -> int:
        return self.peek_int(self.record(slot) + LEVEL)

    def hp(self, slot: int) -> tuple[int, int]:
        r = self.record(slot)
        return self.peek_int(r + HP, 2), self.peek_int(r + MAX_HP, 2)

    def members(self) -> list[int]:
        """Slots whose record is in the party (byte +1 not 0)."""
        return [i for i in range(4) if self.peek(self.record(i) + CHAR)[0]]

    def set_exp(self, slot: int, exp: int):
        """EXP is added to by the next victory: level-ups come from the game's own routine (cheat on the amount)."""
        self.poke_int(self.record(slot) + EXP, exp, 3)

    def add_member(self, char: int, slot: int):
        """Cheat: run the game's own routine that fills a party record for character `char` (CRESS, MINT, ARCHE, CHESTER)."""
        scratch = self.peek(0x20)[0]  # direct page $20 is the routine's argument and scratch; put it back
        self.poke(0x20, char)
        self.cmd(f"call {JOIN_MEMBER & 0xFFFFFF:x} x={self.record(slot):x}")
        self.poke(0x20, scratch)

    def item_count(self, item: int) -> int:
        """How many of item id `item` the party holds (0 = none)."""
        ids = self.peek(ITEM_IDS, ITEM_SLOTS)
        counts = self.peek(ITEM_COUNTS, ITEM_SLOTS)
        return sum(c & 0x7F for i, c in zip(ids, counts) if c & 0x7F and i == item)

    def add_item(self, item: int, count: int = 1):
        """Cheat: put `count` of item id `item` into the first free inventory slot (identified), as a chest or a shop does."""
        ids = self.peek(ITEM_IDS, ITEM_SLOTS)
        counts = self.peek(ITEM_COUNTS, ITEM_SLOTS)
        for n, (i, c) in enumerate(zip(ids, counts)):
            if c & 0x7F and i == item:
                self.poke(ITEM_COUNTS + n, 0x80 | min(99, (c & 0x7F) + count))
                return
        slot = next(n for n, c in enumerate(counts) if not c & 0x7F)
        self.poke(ITEM_IDS + slot, item)
        self.poke(ITEM_COUNTS + slot, 0x80 | count)

    def learn_all_techs(self, count: int = 15):
        """Cheat: Cress's learned-technique flags (the game sets them by level, see docs/sfc.md)."""
        self.poke(TECH_FLAGS, *([1] * count))

    def learn_all_spells(self, slot: int, count: int = 27):
        self.poke(SPELL_FLAGS + 0x20 * slot, *([1] * count))

    # ---- maps and fights -------------------------------------------------------------------------------------------------------
    def warp(self, map_no: int, x: int = 8, y: int = 8, door_key: str = "up", settle: int = 300, tries: int = 80, pokes=()):
        """Cheat: walk (holding `door_key`) onto a door of the current map, and when the game fills the door object's target, put
        `map_no` and the tile `x`,`y` there. Maps $000-$3FF are places, $400-$403 the world map. `pokes`: (address, byte...) written
        together with the target, before the new map's own entry script runs."""
        before = self.peek(MAP_DOOR, 5)
        for _ in range(tries):
            self.cmd(f"seq {door_key}.4")
            if self.peek(MAP_DOOR, 5) != before:
                break
        else:
            raise SessionError("no door was reached: stand next to one first")
        self.poke(MAP_DOOR, map_no & 255, map_no >> 8)
        self.poke(MAP_DOOR + 3, x, y)
        for addr, *values in pokes:
            self.poke(addr, *values)
        self.cmd(f"seq -.{settle}")

    def force_battle(self, group: int | None = None, key: str = "left", wait: int = 260, steps_budget: int = 700):
        """On the world map: make the next step start a fight; with `group` the fight is against that enemy group (an id of the
        game's table at WRAM $7F:C000: BOSS_GROUPS lists the ones with their own music) instead of the one its table rolls."""
        self.poke(STEP_COUNTER, 1, 0)
        self.cmd(f"run 0 {keymask(key):x}")
        if group is not None:
            self.cmd(f"break {steps_budget} {ENCOUNTER_GROUP_SET & 0xFFFFFF:x}")
            self.poke_int(BATTLE_GROUP, group, 2)
            self.cmd("run 0 0")
            self.cmd(f"seq -.{wait}")
        else:
            self.cmd(f"seq {key}.80 -.{wait}")
        self.cmd("run 0 0")

    # ---- story state -----------------------------------------------------------------------------------------------------------
    def flag(self, n: int) -> bool:
        return bool(self.peek(STORY_FLAGS + n // 8)[0] >> (n % 8) & 1)

    def set_flag(self, n: int):
        """Cheat: story flag `n` set, as the script op `31 00 nn` does it."""
        self.poke(STORY_FLAGS + n // 8, self.peek(STORY_FLAGS + n // 8)[0] | 1 << (n % 8))

    def set_var(self, i: int, value: int):
        """Cheat: byte variable `i` of the event scripts."""
        self.poke(STAGE_VARS + i, value)

    def bg_mode(self) -> int:
        """BG mode of the screen now (7 = world map, 5 = the staff roll, 1 = fields and menus)."""
        return int(self.cmd("ppu").split("bgmode=")[1][:2], 16)

    def heal_party(self):
        """Cheat: HP and TP of every member back to full (the fight keeps its own state otherwise)."""
        for i in range(4):
            r = self.record(i)
            self.poke(r + HP, *self.peek(r + MAX_HP, 2))
            self.poke(r + TP, 0xFF, 0x01)

    def fight(self, rounds: int, attack: str = "right+a", god: bool = False):
        """Mash the attack key for `rounds` x 12 frames (the party's other members play themselves); `god` heals the party
        before every round (cheat)."""
        for _ in range(rounds):
            if god:
                self.heal_party()
            self.cmd(f"seq {attack}.4 right.8")

    def talk_through(self, presses: int, gap: int = 80):
        for _ in range(presses):
            self.cmd(f"seq a.6 -.{gap}")


# ---- scenarios: each ends in a save state the soaks start from --------------------------------------------------------------------
FIELD_FRAME = 13500  # tools/sfc_scripts.py `field.txt`: control of Cress in Toltus at about 12000


def scenario_field(s: SfcSession, out: str, scripts: str):
    s.load_script(os.path.join(scripts, "field.txt"), FIELD_FRAME)
    return "Toltus with control of Cress (played from power-on by the field script, no cheat)"


def scenario_world(s: SfcSession, out: str, scripts: str):
    scenario_field(s, out, scripts)
    s.hold("left", 10, 6)
    s.warp(0x400, 0x28, 0x60, "up")  # the door of the house to the left is the trigger; the map is replaced by the world map
    return "world map (Mode 7): the map change is a cheat"


def scenario_casters(s: SfcSession, out: str, scripts: str):
    scenario_world(s, out, scripts)
    s.add_member(MINT, 2)
    s.add_member(ARCHE, 3)
    s.learn_all_techs()
    s.learn_all_spells(2)
    s.learn_all_spells(3)
    s.force_battle()
    s.run(60)
    return ("a fight on the world map with Cress, Chester, Mint (level 2) and Arche (level 12): the last two come from the game's own "
            "routine (cheat), all techniques and spells flagged learned (cheat); Mint and Arche cast on their own")


def level_up_fight(s: SfcSession, exp: int = 0x03_00_00):
    """One ordinary fight with every member's EXP poked: the victory screens run the game's level-up (and learning) code."""
    for slot in s.members():
        s.set_exp(slot, exp)
    s.force_battle()
    s.fight(200)
    s.talk_through(260, 20)


def scenario_boss(s: SfcSession, out: str, scripts: str, group: int = 0x2F):
    scenario_casters(s, out, scripts)
    level_up_fight(s)
    s.force_battle(group=group)
    s.run(60)
    return f"inside the boss fight group ${group:X} ({BOSS_GROUPS.get(group, '?')}) with a party at level 43 (EXP poked, cheat)"


LEVEL_CAP_EXP = 0xF0_00_00  # EXP poked before a victory: every member reaches level 99 (HP 9999)


def scenario_party99(s: SfcSession, out: str, scripts: str):
    scenario_casters(s, out, scripts)
    level_up_fight(s, LEVEL_CAP_EXP)
    level_up_fight(s, LEVEL_CAP_EXP)  # a member far below the cap (Arche at 12) reaches it only on the second victory
    s.run(200)
    return ("world map, four members at level 99 (EXP poked, Mint and Arche from the join routine: cheats); with `fight(god=True)` "
            "every boss group of BOSS_GROUPS can be fought to its end, the Basilisk King included (`add_item(STONE_CHECK)` and the equipment menu "
            "give the petrification guard)")


def tour(s: SfcSession, out: str, scripts: str, maps, settle: int = 300):
    """Cheat: a save state and a picture inside each of `maps` (map numbers, see MAP_DOOR): the game runs the map's own entry
    script, so cutscene maps play their scene. Returns the state paths."""
    scenario_field(s, out, scripts)
    s.hold("left", 10, 6)
    s.cmd("mark tour_door")
    paths = []
    for m in maps:
        s.cmd("back tour_door")
        s.warp(m, 8, 8, "up", settle=settle)
        path = os.path.join(out, f"map{m:03x}.state")
        s.savestate(path)
        s.shot(os.path.join(out, f"map{m:03x}.png"))
        paths.append(path)
    return paths


def scenario_inn(s: SfcSession, out: str, scripts: str):
    scenario_field(s, out, scripts)
    s.hold("left", 10, 6)
    s.warp(0x1E, 12, 22, "up", settle=400)  # Euclid inn, reception
    s.run(100)
    s.hold("left", 30, 6)
    s.hold("up", 50, 6)
    return "the Euclid inn (map $01E) at the counter (cheat: warp); talk to the keeper with A, the night costs 10 gald and heals the party"


def scenario_shop(s: SfcSession, out: str, scripts: str):
    scenario_field(s, out, scripts)
    s.hold("left", 10, 6)
    s.warp(0x20, 8, 8, "up", settle=400)  # Euclid general store (雑貨屋『テンプ』)
    s.run(120)
    s.poke_int(GALD, 3000, 3)
    s.hold("right", 60)
    s.hold("up", 30)
    s.talk_through(2, 60)  # "いらっしゃい。何にします?", then the menu: buy (かう), sell (うる), leave (みせをでる)
    return ("Euclid general store (map $020) with the shop menu open (cheats: warp, gald poked to 3000); on the top row Right moves to sell (うる), "
            "A opens the list, Right raises the quantity, A + A buy or sell, B goes back one level")


def scenario_save(s: SfcSession, out: str, scripts: str):
    scenario_world(s, out, scripts)
    return "world map: the menu's Save is enabled there by the game itself (flag $137E bit 4, no poke); save with X, Right x3, Down, A, A, A"


# The ending (docs/sfc.md): story flags and variables as the story leaves them before the last Yggdrasil scene.
FLAG_YGGDRASIL_SEEN = 0xC0  # set by the script of map $002 (the Yggdrasil forest visited once): the world map's event 6 then enters map $003
FLAG_TOLTUS_EVENT = 0x55    # set by Toltus event $89 (which sends the party on to map $012)
VAR_YGGDRASIL_STAGE = 0x3C  # story stage of maps $002/$003: 3 is the last scene
WORLD_RUINED = 0x401
YGGDRASIL_TILE = (47, 153)  # world map, era $0401: stepping on it starts event 6


def scenario_ending(s: SfcSession, out: str, scripts: str, max_presses: int = 120):
    """From Toltus to the first frame of the staff roll. Cheats: the warp to the ruined world map, its era word, flags $C0 and $55 and
    stage variable $3C. Played: the step onto the Yggdrasil tile, the scene in map $003 and the world-map scene after it (A presses
    only), which end in the credits (BG mode 5)."""
    scenario_field(s, out, scripts)
    s.hold("left", 10, 6)
    s.set_flag(FLAG_YGGDRASIL_SEEN)
    s.set_flag(FLAG_TOLTUS_EVENT)
    s.set_var(VAR_YGGDRASIL_STAGE, 3)
    x, y = YGGDRASIL_TILE
    s.warp(WORLD_RUINED, x, y - 1, "up", pokes=[(ERA, WORLD_RUINED & 255, WORLD_RUINED >> 8)])
    s.hold("down", 16, 4)  # the step onto the tile (real input)
    for _ in range(max_presses):
        if s.bg_mode() == 5:
            return ("first frame of the staff roll (BG mode 5): from the ruined world map one step onto the Yggdrasil tile, then the "
                    "map $003 scene and the world-map scene by A presses; the warp, era word, flags $C0/$55 and variable $3C are cheats")
        s.tap("a", 6, 94)
    raise SessionError("the staff roll did not start")


SCENARIOS = {"field": scenario_field, "world": scenario_world, "casters": scenario_casters, "boss": scenario_boss,
             "party99": scenario_party99, "inn": scenario_inn, "shop": scenario_shop, "save": scenario_save, "ending": scenario_ending}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("what", choices=["scenario", "tour"])
    ap.add_argument("name", help="scenario name (" + ", ".join(sorted(SCENARIOS)) + ") or, for `tour`, comma-separated map numbers (hex: 1E,22,3F)")
    ap.add_argument("--session", required=True, nargs="+", help="snes-core `session` example binary (and leading arguments)")
    ap.add_argument("--rom", required=True)
    ap.add_argument("--out", required=True, help="scratch directory (states are derived from the game: never commit)")
    ap.add_argument("--lock", help="shared-machine lock file")
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    scripts = os.path.join(args.out, "scripts")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import sfc_scripts

    sfc_scripts_argv, sys.argv = sys.argv, ["sfc_scripts.py", scripts]
    sfc_scripts.main()
    sys.argv = sfc_scripts_argv
    with SfcSession(args.session, args.rom, lock=args.lock) as s:
        if args.what == "tour":
            for p in tour(s, args.out, scripts, [int(m, 16) for m in args.name.split(",")]):
                print(p)
            s.release()
            return
        what = SCENARIOS[args.name](s, args.out, scripts)
        path = os.path.join(args.out, f"{args.name}.state")
        s.savestate(path)
        s.release()
    print(f"{path}: {what}")


if __name__ == "__main__":
    main()
