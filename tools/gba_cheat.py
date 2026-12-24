#!/usr/bin/env python3
"""Cheats for Tales of Phantasia on the GBA (AN8P): read and write the party, items, gald and the world-map position, in a running
session (`top-gba --repl`, see gba_session.py) or in a save file (the 8 KiB EEPROM image), so that any state can be reached for play tests.

    gba_cheat.py show SAVE [--slot N]                          the party, gald and position stored in a save slot
    gba_cheat.py edit SAVE OUT [--slot N] CHEAT...             write a changed copy of SAVE (the checksum is recomputed)
    gba_cheat.py live PLAYER ROM CHEAT... [--save F] [--run N] start a session, apply the cheats, run N frames, print the party
    gba_cheat.py places                                        the named world-map positions
    gba_cheat.py stories                                       the named story states of `story`

A CHEAT is `NAME ARGS...` (quote it as one argument: "gald 5000"), the same words a session file takes after `cheat`:

    gald N                       money
    item ID [N]                  N (default 1, at most 15) of item ID (0..401; 119 = Apple Gel), also marked as seen
    level WHO N                  the level field only (menus, level checks); HP/TP/stats are separate, `grow` does real level-ups
    hp WHO N                     maximum and current HP;  tp WHO N   the same for TP
    exp WHO N                    experience still needed for the next level (1 = the next won battle levels WHO up)
    tech WHO ID...               the techniques WHO knows (ids as the Skill menu lists them: Cress 1 Demon Fang, 2 Swallow Dance, 3 Lightning Tiger
                                 Blade, 4 Sword Rain, 5 Tiger Blade; Chester 0x25 Hell Pyre, 0x26 Ice Fang, 0x27 Thunder Blitz); `tech WHO 0` clears
    skill WHO ID...              the techniques on the four D-pad slots of the Skill screen (cast with B and direction + B in battle: A is the plain attack); ids as `tech`,
                                 `skill WHO 0` empties them
    stats WHO N                  the twelve battle-stat words (character +0x20..+0x3A: 68 at level 40 for Cress) set to N; which one is attack, defence,
                                 ... is not decoded, but N = 500 turns 10-damage hits on a late boss into 400-damage hits
    equip WHO ID...              the equipment in the order of the Equip screen (weapon, body, shield, head, arm, accessory 1, accessory 2; 0 = none),
                                 ids as item names: 162 Long Sword .. 187 Excalibur, 208 Short Bow .. 219 Berserker Bow, 253 Leather Armor .. 264 Golden Armor
    party WHO...                 who is in the party (up to four, in the order of the field menu and the battle; the first one is the character the player
                                 controls in a battle; the others fight on their own): found as the four u16 character ids at 0x03000F80 (Cress 1, Mint 2,
                                 Arche 3, Klarth 4, Chester 5, Suzu 6), verified in the field menu (Cress, Mint, Arche, Klarth listed); saved with the slot
    language NAME|N              english, deutsch, francais, italiano, espanol (0..4): the language of the menus and of the maps loaded from now on, in a running
                                 session only (EWRAM 0x020032E0, found by diffing the boot-menu choices; the game restores the saved one on Continue)
    heal [WHO]                   full HP/TP and no status (KO included) for WHO or the whole party
    hurt WHO HP [TP]             current HP (and TP) only, the maximum stays; HP 0 knocks WHO out (status KO)
    world X Y | world PLACE     the world-map position (pixels) or a named one (`places`); only a save edit moves the player for real
    story N | story NAME         the story-progress word (script variable 0x4c, see STORY below; 0x400 when the party reaches Euclid) as a number or a
                                 named state (`stories`): `story euclid-gate` (0x402) makes the watchmen of Euclid Castle say "All is well!" / "Please,
                                 go right on in."; in a save file or a running game alike (it is part of the saved work RAM)

WHO is a name (`cress`, `mint`, `arche`, `claus` = Klarth, `chester`, `suzu`) or a party slot 0..7. Everything here was found by playing and
diffing RAM, not by reading the game's code: `docs/gba.md` lists what is verified.

The world-map position is read when the game loads a save, so the way to a place is: edit a save (`edit`), then `boot()` it (title screen,
Continue, Data N) and walk in. Poking the position into a running game only moves the coordinates, not the picture.

As a library: `Cheats(SessionMemory(session))` or `Cheats(SlotMemory(slot))`; `grow(session, levels)` plays real level-ups.
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

IWRAM = 0x03000000
# IWRAM windows that the save slot holds verbatim, (first, end, slot offset): found by matching the EEPROM against IWRAM right after a save
# and checked byte for byte. The slot starts with a 0x28-byte header; what lies between the windows (the field position at 0x19E0, ...) is
# either not saved or kept in a form not understood.
SEGMENTS = ((0x16B8, 0x19E0, 0x028), (0x19E8, 0x19FC, 0x350), (0x0A60, 0x1680, 0x378))
SLOT_SIZE = 0x1000
SLOT_DATA = (0x20, 0xFF8)  # the checksum (u16 at 0x12) is the byte sum of this range
SIGNATURE = b"TALESOFPHANTASIA"

MODE = IWRAM + 0xA28  # u32: 0x0C village/dungeon field, 0x0D world map, 0x0E battle
CHAR_BASE = IWRAM + 0xA60
CHAR_SIZE = 0xA4
NAMES = ("cress", "mint", "arche", "claus", "chester", "suzu", "rhea", "brambert")  # claus = Klarth; the last two are placeholders
ITEM_COUNTS = IWRAM + 0xF9C  # one nibble per item id: even ids low, odd ids high
ITEM_SEEN = IWRAM + 0x14AC  # one bit per item id
ITEM_IDS = 402
LANGUAGE = 0x020032E0  # EWRAM byte: 1 English, 2 Deutsch, 3 Francais, 4 Italiano, 5 Espanol (the order of the boot menu); poked live it switches the
# menus at once and the text of every map loaded afterwards; Continue sets it back to the language the slot was saved in
LANGUAGES = ("english", "deutsch", "francais", "italiano", "espanol")
PARTY = IWRAM + 0xF80  # four u16 character ids (record index + 1), 0 = empty slot; the field menu and the battle list them in this order
GALD = (IWRAM + 0xF94, IWRAM + 0x16CC)  # u32, kept twice
WORLD = (IWRAM + 0x19E8, IWRAM + 0x19EC)  # u32 x, y in pixels
# The story-progress word, a u32 in the saved work RAM that the map scripts read as variable 0x4c (`e8 4c`: the interpreter copies it into its
# variable bank at 0x030016F8 whenever a script starts, 0x030016AC + 0x4c, and back after it; a poke into the bank alone is overwritten, this
# word is the storage; found by tracing the script interpreter's variable read, `trap 08004E94` of the player's --repl). 0x400 in the saves
# made by the journey (Euclid reached); the gate watchmen of Euclid Castle compare it with 0x402.
STORY = IWRAM + 0x151C
STORIES = {"euclid-gate": (0x402, "the watchmen of Euclid Castle let the party in")}
KO = 0x08  # bit of the status byte at character +0x4A
SKILL_SLOTS = 0x74  # character +0x74: the technique ids on the four D-pad slots of the Skill screen (0 = empty); found by diffing the record after assigning
STAT_WORDS = (0x20, 0x22, 0x24, 0x26, 0x28, 0x2A, 0x2C, 0x32, 0x34, 0x36, 0x38, 0x3A)  # u16 fields that grow with level (found by diffing a level-1 and a level-40 record)
EQUIP = 0x3C  # character +0x3C: seven u16 item ids, weapon, body, shield, head, arm, accessory 1 and 2 (Cress starts with 162 Long Sword, 253 Leather Armor)
TECH_LIST = 0x50  # character +0x50: the techniques learned, one id byte each in the order learned, 0 ends the list (11 seen for Cress)
# Names of the ids seen in the Skill menu (Cress 1.. ; Chester 0x25..): a level-up that teaches a technique appends its id.
TECHS = {
    1: "Demon Fang", 2: "Swallow Dance", 3: "Lightning Tiger Blade", 4: "Sword Rain", 5: "Tiger Blade",
    0x25: "Hell Pyre", 0x26: "Ice Fang", 0x27: "Thunder Blitz",
}


class SlotMemory:
    """One save slot (0x1000 bytes as the EEPROM holds them) read and written like the IWRAM addresses it images."""

    def __init__(self, raw: bytes):
        if len(raw) != SLOT_SIZE:
            raise ValueError(f"a slot is {SLOT_SIZE} bytes, got {len(raw)}")
        self.data = bytearray(b"".join(raw[i : i + 8][::-1] for i in range(0, SLOT_SIZE, 8)))  # the EEPROM keeps each 8-byte block reversed
        if bytes(self.data[:16]) != SIGNATURE:
            raise ValueError("not a Tales of Phantasia save slot (signature missing)")

    def raw(self) -> bytes:
        self.data[0x12:0x14] = struct.pack("<H", self.checksum())
        return b"".join(bytes(self.data[i : i + 8][::-1]) for i in range(0, SLOT_SIZE, 8))

    def checksum(self) -> int:
        return sum(self.data[SLOT_DATA[0] : SLOT_DATA[1]]) & 0xFFFF

    def valid(self) -> bool:
        return struct.unpack_from("<H", self.data, 0x12)[0] == self.checksum()

    def _offsets(self, addr: int, n: int):
        lo = addr - IWRAM
        for a, b, slot in SEGMENTS:
            if a <= lo and lo + n <= b:
                yield slot + lo - a

    def read(self, addr: int, n: int) -> bytes:
        for off in self._offsets(addr, n):
            return bytes(self.data[off : off + n])
        raise ValueError(f"{addr:08x}+{n} is not in the saved work RAM")

    def write(self, addr: int, data: bytes) -> None:
        offs = list(self._offsets(addr, len(data)))
        if not offs:
            raise ValueError(f"{addr:08x}+{len(data)} is not in the saved work RAM")
        for off in offs:
            self.data[off : off + len(data)] = data


class SessionMemory:
    """The IWRAM of a running `gba_session.Session`."""

    def __init__(self, session):
        self.s = session

    def read(self, addr: int, n: int) -> bytes:
        return self.s.peek(addr, n)

    def write(self, addr: int, data: bytes) -> None:
        for i, b in enumerate(data):
            self.s.poke(addr + i, b)


def load_slot(path, slot: int = 1) -> tuple[bytearray, SlotMemory]:
    """(the whole save file, the memory of slot `slot` (1 or 2))."""
    image = bytearray(Path(path).read_bytes())
    if len(image) < slot * SLOT_SIZE:
        raise ValueError(f"{path} is {len(image)} bytes: no slot {slot}")
    return image, SlotMemory(bytes(image[(slot - 1) * SLOT_SIZE : slot * SLOT_SIZE]))


def store_slot(image: bytearray, mem: SlotMemory, slot: int = 1) -> bytes:
    image[(slot - 1) * SLOT_SIZE : slot * SLOT_SIZE] = mem.raw()
    return bytes(image)


def who(name) -> int:
    if isinstance(name, int):
        return name
    n = str(name).lower()
    if n.isdigit() and int(n) < len(NAMES):
        return int(n)
    if n == "klarth":
        n = "claus"
    if n not in NAMES:
        raise ValueError(f"unknown character {name!r} (known: {', '.join(NAMES)} or 0..7)")
    return NAMES.index(n)


class Char:
    """One 0xA4-byte character record. Fields: id u16 +0, level u16 +2, exp u32 +4, exp to next u32 +8, name +0xC (8 bytes),
    max HP u16 +0x14 (and the base value +0x16), HP u16 +0x18, max TP +0x1A (+0x1C), TP +0x1E, status byte +0x4A (0x08 = KO)."""

    def __init__(self, mem, index: int):
        self.mem, self.index = mem, index
        self.base = CHAR_BASE + CHAR_SIZE * index

    def u(self, off: int, size: int) -> int:
        return int.from_bytes(self.mem.read(self.base + off, size), "little")

    def put(self, off: int, size: int, value: int) -> None:
        self.mem.write(self.base + off, int(value).to_bytes(size, "little"))

    @property
    def name(self) -> str:
        return self.mem.read(self.base + 0xC, 8).split(b"\0")[0].decode("latin-1")

    level = property(lambda s: s.u(2, 2), lambda s, v: s.put(2, 2, v))
    exp = property(lambda s: s.u(4, 4), lambda s, v: s.put(4, 4, v))
    exp_next = property(lambda s: s.u(8, 4), lambda s, v: s.put(8, 4, v))
    hp = property(lambda s: s.u(0x18, 2), lambda s, v: s.put(0x18, 2, v))
    tp = property(lambda s: s.u(0x1E, 2), lambda s, v: s.put(0x1E, 2, v))
    status = property(lambda s: s.u(0x4A, 1), lambda s, v: s.put(0x4A, 1, v))

    @property
    def techs(self) -> list[int]:
        """Ids of the techniques learned (the Skill menu lists them; assign one to a D-pad direction there and cast it in battle with direction + B)."""
        ids = []
        for b in self.mem.read(self.base + TECH_LIST, 16):
            if not b:
                break
            ids.append(b)
        return ids

    @techs.setter
    def techs(self, ids) -> None:
        ids = [int(i) for i in ids if int(i) != 0]
        if len(ids) > 16 or any(not 1 <= i <= 255 for i in ids):
            raise ValueError("a technique id is 1..255 and a character holds at most 16")
        self.mem.write(self.base + TECH_LIST, bytes(ids).ljust(16, b"\0"))

    def set_stats(self, v: int) -> None:
        for off in STAT_WORDS:
            self.put(off, 2, v)

    @property
    def equipment(self) -> list[int]:
        return [self.u(EQUIP + 2 * i, 2) for i in range(7)]

    @equipment.setter
    def equipment(self, ids) -> None:
        ids = [int(i) for i in ids]
        if len(ids) > 7 or any(not 0 <= i < ITEM_IDS for i in ids):
            raise ValueError(f"seven equipment slots, item ids 0..{ITEM_IDS - 1} (0 = none)")
        for i, v in enumerate(ids):
            self.put(EQUIP + 2 * i, 2, v)

    @property
    def slots(self) -> list[int]:
        """The technique ids on the four D-pad slots (0 = empty)."""
        return list(self.mem.read(self.base + SKILL_SLOTS, 4))

    @slots.setter
    def slots(self, ids) -> None:
        ids = [int(i) for i in ids]
        if len(ids) > 4 or any(not 0 <= i <= 255 for i in ids):
            raise ValueError("a character has four D-pad slots, ids 0..255 (0 = empty)")
        self.mem.write(self.base + SKILL_SLOTS, bytes(ids).ljust(4, b"\0"))

    @property
    def max_hp(self) -> int:
        return self.u(0x14, 2)

    @max_hp.setter
    def max_hp(self, v: int) -> None:
        self.put(0x14, 2, v)
        self.put(0x16, 2, v)

    @property
    def max_tp(self) -> int:
        return self.u(0x1A, 2)

    @max_tp.setter
    def max_tp(self, v: int) -> None:
        self.put(0x1A, 2, v)
        self.put(0x1C, 2, v)

    def heal(self) -> None:
        self.status = 0
        self.hp = self.max_hp
        self.tp = self.max_tp

    def hurt(self, hp: int, tp: int | None = None) -> None:
        """Current HP (and TP) below the maximum; 0 HP is a knock-out."""
        if not 0 <= hp <= self.max_hp or (tp is not None and not 0 <= tp <= self.max_tp):
            raise ValueError(f"HP 0..{self.max_hp}, TP 0..{self.max_tp}")
        self.hp = hp
        if tp is not None:
            self.tp = tp
        self.status = (self.status | KO) if hp == 0 else (self.status & ~KO)

    def __str__(self) -> str:
        ko = " KO" if self.status & KO else ""
        techs = " techs " + ",".join(TECHS.get(i, f"#{i}") for i in self.techs) if self.techs else ""
        return f"{self.index} {self.name:<8} lv {self.level:<3} exp {self.exp} (+{self.exp_next}) hp {self.hp}/{self.max_hp} tp {self.tp}/{self.max_tp}{ko}{techs}"


class Cheats:
    """The persistent state in `mem` (a SlotMemory or a SessionMemory)."""

    def __init__(self, mem):
        self.mem = mem

    def char(self, who_) -> Char:
        return Char(self.mem, who(who_))

    def party(self):
        """The characters that have a name (the roster; who is in the battle party is the game's business)."""
        return [c for c in (Char(self.mem, i) for i in range(len(NAMES))) if c.name]

    @property
    def gald(self) -> int:
        return int.from_bytes(self.mem.read(GALD[0], 4), "little")

    @gald.setter
    def gald(self, v: int) -> None:
        for a in GALD:
            self.mem.write(a, int(v).to_bytes(4, "little"))

    def item(self, item_id: int) -> int:
        self._check_item(item_id)
        b = self.mem.read(ITEM_COUNTS + item_id // 2, 1)[0]
        return b >> 4 if item_id & 1 else b & 15

    def inventory(self) -> dict[int, int]:
        """{item id: count} of every item held (one read of the whole table)."""
        raw = self.mem.read(ITEM_COUNTS, ITEM_IDS // 2)
        return {2 * i + h: (b >> 4 * h) & 15 for i, b in enumerate(raw) for h in (0, 1) if (b >> 4 * h) & 15}

    def give_item(self, item_id: int, n: int = 1) -> None:
        self._check_item(item_id)
        if not 0 <= n <= 15:
            raise ValueError("a stack holds 0..15 (one nibble)")
        a = ITEM_COUNTS + item_id // 2
        b = self.mem.read(a, 1)[0]
        b = (b & 0x0F) | n << 4 if item_id & 1 else (b & 0xF0) | n
        self.mem.write(a, bytes([b]))
        if n:
            a = ITEM_SEEN + item_id // 8
            self.mem.write(a, bytes([self.mem.read(a, 1)[0] | 1 << (item_id & 7)]))

    @staticmethod
    def _check_item(item_id: int) -> None:
        if not 0 <= item_id < ITEM_IDS:
            raise ValueError(f"item ids are 0..{ITEM_IDS - 1}")

    @property
    def language(self) -> int:
        """0 English, 1 Deutsch, 2 Francais, 3 Italiano, 4 Espanol (running session only: the language is not in the saved windows)."""
        return self.mem.read(LANGUAGE, 1)[0] - 1

    @language.setter
    def language(self, n) -> None:
        n = LANGUAGES.index(n.lower()) if isinstance(n, str) and not n.isdigit() else int(n)
        if not 0 <= n < len(LANGUAGES):
            raise ValueError(f"language 0..{len(LANGUAGES) - 1} ({', '.join(LANGUAGES)})")
        self.mem.write(LANGUAGE, bytes([n + 1]))

    @property
    def party_ids(self) -> list[int]:
        """The party as character indices (0..7), in order."""
        raw = self.mem.read(PARTY, 8)
        ids = [int.from_bytes(raw[i : i + 2], "little") for i in range(0, 8, 2)]
        return [i - 1 for i in ids if 1 <= i <= len(NAMES)]

    @party_ids.setter
    def party_ids(self, who_) -> None:
        ids = [who(w) for w in who_]
        if not 1 <= len(ids) <= 4 or len(set(ids)) != len(ids):
            raise ValueError("a party is one to four different characters")
        self.mem.write(PARTY, b"".join((i + 1).to_bytes(2, "little") for i in ids) + bytes(8 - 2 * len(ids)))

    @property
    def world(self) -> tuple[int, int]:
        return tuple(int.from_bytes(self.mem.read(a, 4), "little") for a in WORLD)

    @world.setter
    def world(self, xy) -> None:
        for a, v in zip(WORLD, xy):
            self.mem.write(a, int(v).to_bytes(4, "little"))

    @property
    def story(self) -> int:
        return int.from_bytes(self.mem.read(STORY, 4), "little")

    @story.setter
    def story(self, v) -> None:
        if isinstance(v, str) and v.lower() in STORIES:
            v = STORIES[v.lower()][0]
        v = int(v, 0) if isinstance(v, str) else int(v)
        if not 0 <= v <= 0xFFFFFFFF:
            raise ValueError("the story word is a u32")
        self.mem.write(STORY, v.to_bytes(4, "little"))

    def heal(self, who_=None) -> None:
        for c in self.party() if who_ is None else [self.char(who_)]:
            c.heal()

    def report(self) -> str:
        x, y = self.world
        return "\n".join([*map(str, self.party()), f"party {' '.join(NAMES[i] for i in self.party_ids)}", f"gald {self.gald}", f"world position {x},{y}", f"story {self.story:#x}"])


def apply(c: Cheats, words: list[str]) -> str:
    """Run one cheat given as words (`["gald", "5000"]`); the text to print."""
    d, a = words[0].lower(), words[1:]
    if d == "gald" and len(a) == 1:
        c.gald = int(a[0], 0)
    elif d == "item" and 1 <= len(a) <= 2:
        c.give_item(int(a[0], 0), int(a[1], 0) if len(a) == 2 else 1)
    elif d in ("level", "hp", "tp", "exp") and len(a) == 2:
        ch, v = c.char(a[0]), int(a[1], 0)
        if d == "level":
            ch.level = v
        elif d == "exp":
            ch.exp_next = v
        elif d == "hp":
            ch.max_hp = v
            ch.hp = v
        else:
            ch.max_tp = v
            ch.tp = v
    elif d == "tech" and len(a) >= 2:
        c.char(a[0]).techs = [int(x, 0) for x in a[1:]]
    elif d == "skill" and len(a) >= 2:
        c.char(a[0]).slots = [int(x, 0) for x in a[1:]]
    elif d == "stats" and len(a) == 2:
        c.char(a[0]).set_stats(int(a[1], 0))
    elif d == "equip" and len(a) >= 2:
        c.char(a[0]).equipment = [int(x, 0) for x in a[1:]]
    elif d == "language" and len(a) == 1:
        c.language = a[0]
    elif d == "party" and a:
        c.party_ids = a
    elif d == "heal" and len(a) <= 1:
        c.heal(a[0] if a else None)
    elif d == "hurt" and len(a) in (2, 3):
        c.char(a[0]).hurt(int(a[1], 0), int(a[2], 0) if len(a) == 3 else None)
    elif d == "world" and len(a) == 1 and a[0].lower() in PLACES:
        c.world = PLACES[a[0].lower()][0]
    elif d == "world" and len(a) == 2:
        c.world = (int(a[0], 0), int(a[1], 0))
    elif d == "story" and len(a) == 1:
        c.story = a[0]
    else:
        raise ValueError(f"cheat?  {' '.join(words)}  (gald N | item ID [N] | level WHO N | hp WHO N | tp WHO N | exp WHO N | tech WHO ID... | skill WHO ID... | equip WHO ID... | party WHO... | language NAME|N | stats WHO N | heal [WHO] | hurt WHO HP [TP] | world X Y|PLACE | story N|NAME)")
    return ""


MODE_FIELD, MODE_WORLD, MODE_BATTLE = 0x0C, 0x0D, 0x0E

# The field (towns, buildings, dungeons): the player's position as two u16 pixels (x, y) at FIELD_POS, 2 pixels a frame, the map's 16-byte
# descriptor (exit table pointers; it differs for every building) at FIELD_MAP. A live poke of the position is overwritten again at once.
FIELD_POS = IWRAM + 0x19E0
FIELD_MAP = 0x02004F5C


def field_pos(session) -> tuple[int, int]:
    b = session.peek(FIELD_POS, 4)
    return int.from_bytes(b[:2], "little"), int.from_bytes(b[2:], "little")


def field_map(session) -> bytes:
    return session.peek(FIELD_MAP, 16)

# Random encounters (found with the engine's write watch, `watch` of the player's --repl, and the disassembly of the ROM):
# a u16 countdown that every step of the field (16) or the world map (12) lowers; at 0 the game picks an enemy group from the table of the
# current area (the area is the u32 at 0x030016E0) and starts the encounter routine, a state machine (state u32 at ENCOUNTER_STATE: 1 and 2 the
# swirl, 3 builds the battle from the group id and the terrain in ENCOUNTER_ARGS). It only counts while the byte at 0x02004F4C is set.
STEP_COUNTDOWN = IWRAM + 0x1524
ENCOUNTER_STATE = IWRAM + 0x1C04
ENCOUNTER_ARGS = IWRAM + 0x1BF8  # u32 enemy group id, u32 terrain

# World-map positions checked by warping there (edit + Continue) and walking in; what entering does is noted.
PLACES = {
    "toltus": ((736, 2400), "walk up: the Village of Toltus, south gate"),
}


def boot_events(slot: int = 1):
    """The key taps `boot` plays: A through the language menu (English), health screen and intro, Start at the title screen, Continue, the slot, Yes."""
    events = [(f, "A") for f in range(300, 9000, 50)] + [(9000, "START"), (9100, "A")]
    if slot == 2:
        events.append((9150, "DOWN"))
    return events + [(9200, "A"), (9300, "UP"), (9320, "A")]


def boot(player, rom, save, slot: int = 1, lock=None, interp: bool = False, out=None, language: int = 0):
    """A `gba_session.Session` on `save` (a file the player may write to), taken through the language menu, intro and title screen to
    Continue > Data `slot` > Yes: the world map at the saved position, as `gba_scripts.continue_events` does (about 10 500 frames).
    `language` (0 English, 1 Deutsch, 2 Francais, 3 Italiano, 4 Espanol) is poked in once the world map shows: Continue restores the language the
    save was made in (the menu choice at boot is lost), so picking it in the menu would not do."""
    import tempfile

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import gba_scripts
    from gba_session import Session

    s = Session(player, rom, out=out, save=save, interp=interp, lock=lock)
    with tempfile.TemporaryDirectory() as d:
        script = Path(d) / "continue.txt"
        script.write_text(gba_scripts.taps(boot_events(slot)))
        s.play(script, 10500)
    if language:
        Cheats(SessionMemory(s)).language = language
    return s


def grow(session, levels: int = 1, who_=("cress", "chester"), steer=("left", "right", "up", "down"), step=24, max_steps=400, max_taps=300) -> int:
    """Real level-ups through play: before each round everybody in `who_` is healed and needs 1 exp for the next level, then the party walks
    (`steer` in turn, `step` frames each) until a random battle starts, attack presses end it, and the game itself awards the level and its
    stats. Needs a field with random encounters. Returns the rounds played; raises when no battle comes within `max_steps`."""
    c = Cheats(SessionMemory(session))
    for r in range(levels):
        c.heal()
        for w in who_:
            c.char(w).exp_next = 1
        for i in range(max_steps):
            session.run(step, steer[i % len(steer)])
            if int.from_bytes(session.peek(MODE, 4), "little") == MODE_BATTLE:
                break
        else:
            raise RuntimeError(f"no random battle after {max_steps * step} frames: is this a field with encounters?")
        for _ in range(max_taps):
            session.tap("a")
            if int.from_bytes(session.peek(MODE, 4), "little") != MODE_BATTLE:
                session.run(120, "none")  # the result screens finish by themselves
                if int.from_bytes(session.peek(MODE, 4), "little") != MODE_BATTLE:
                    break
        else:
            raise RuntimeError("the battle did not end")
    return levels


def start_battle(session, group=None, steer=("left", "right", "up", "down"), step=6, max_steps=120) -> int:
    """Start a battle at once: the step countdown is set to 1, the party walks (`steer` in turn, `step` frames each) until the encounter routine
    runs and, when `group` is given, the enemy group is replaced before the battle is built (0 = Red Roper, 5 = Dhaos, ...: any id the game's
    group table holds). Returns the group id once the game is in battle mode (0xE); raises when none starts. Needs a field or world map with encounters."""
    u32 = lambda a: int.from_bytes(session.peek(a, 4), "little")
    session.poke(STEP_COUNTDOWN, 1, 2)
    for i in range(max_steps):
        session.run(step, steer[i % len(steer)])
        if u32(ENCOUNTER_STATE) >= 2 or u32(MODE) == MODE_BATTLE:
            break
    else:
        raise RuntimeError("no encounter started: is this a field with random encounters?")
    if group is not None:
        session.poke(ENCOUNTER_ARGS, group, 4)
    for _ in range(max_steps):
        if u32(MODE) == MODE_BATTLE:
            return group if group is not None else int.from_bytes(session.peek(IWRAM + 0x1522, 2), "little")
        session.run(step, "none")
    raise RuntimeError("the encounter did not turn into a battle")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("show")
    p.add_argument("save")
    p.add_argument("--slot", type=int, default=1)
    p = sub.add_parser("edit")
    p.add_argument("save")
    p.add_argument("out")
    p.add_argument("--slot", type=int, default=1)
    p.add_argument("cheat", nargs="+")
    sub.add_parser("places")
    sub.add_parser("stories")
    p = sub.add_parser("live")
    p.add_argument("player")
    p.add_argument("rom")
    p.add_argument("--save")
    p.add_argument("--run", type=int, default=0)
    p.add_argument("cheat", nargs="*")
    a = ap.parse_args(argv)
    if a.cmd == "places":
        for name, ((x, y), note) in PLACES.items():
            print(f"{name:<10} {x},{y}  {note}")
    elif a.cmd == "stories":
        for name, (v, note) in STORIES.items():
            print(f"{name:<12} {v:#x}  {note}")
    elif a.cmd in ("show", "edit"):
        image, mem = load_slot(a.save, a.slot)
        if not mem.valid():
            print(f"warning: slot {a.slot} checksum is not valid (the game would refuse it)", file=sys.stderr)
        c = Cheats(mem)
        if a.cmd == "show":
            print(c.report())
            return
        for text in a.cheat:
            apply(c, text.split())
        Path(a.out).write_bytes(store_slot(image, mem, a.slot))
        print(c.report())
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from gba_session import Session

        s = Session(a.player, a.rom, save=a.save)
        try:
            c = Cheats(SessionMemory(s))
            for text in a.cheat:
                apply(c, text.split())
            if a.run:
                print(s.run(a.run))
            print(c.report())
        finally:
            s.close()


if __name__ == "__main__":
    main()
