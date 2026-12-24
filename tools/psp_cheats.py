#!/usr/bin/env python3
"""Cheats for the PSP releases, to reach states in a `psp_session.PspSession` (play-testing; a cheat is not play and is reported as such).

Nothing here is game data: the layouts below were found by diffing RAM and watching stores (`PSPRT_WATCH`), the codes of a Narikiri Dungeon X
cheat file are read from the player's own copy at run time.

    from psp_session import PspSession
    import psp_cheats as pc
    with PspSession("top_psp", "--disc", "fve.iso", "--ms-root", "ms") as s:
        ...continue a save on the world map...
        pc.fve_party(s, [1, 2, 3, 4])                # Cless, Mint, Arche, Klarth
        pc.fve_unlock_all(s, hp=999, tp=500)         # every technique and spell of the first five characters
        codes = pc.parse_ppsspp_cheats(open("ULJS00293.ini", encoding="utf-8-sig").read())
        pc.hold(s, codes["TOPX Full Debug Mode"], 600)   # NDX: the game clears some flags itself, so write them every few frames

Tales of Phantasia Full Voice Edition (FVE, ULJS-00079): the game state (`G` = 0x0905d328, 8 KiB) is what a save file holds, byte for byte.
  G+0xb00, G+0x11f0   halfwords: the party, character ids (1 Cless, 2 Mint, 3 Arche, 4 Klarth, 5 Chester); the menu shows the first four
  G+0x614 + 0xa0*i    character record i (i = id - 1): HP (current, max, max again), TP (4 halfwords from +6), level at +0x10, the learned skill ids as
                      bytes from +0x3c (Cless 0x01-0x24, Chester 0x25-0x2d, Arche 0x37-0x4e, Klarth 0x4f-0x5a, Mint 0x5b-0x6c)
"""
from __future__ import annotations

import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from psp_session import patches_text  # noqa: E402

FVE_STATE = 0x0905D328
FVE_PARTY = (FVE_STATE + 0xB00, FVE_STATE + 0x11F0)
FVE_RECORDS = 0x0905D93C
FVE_RECORD_SIZE = 0xA0
FVE_SKILLS = {  # character id -> learned skill ids
    1: range(0x01, 0x25),
    5: range(0x25, 0x2E),
    3: range(0x37, 0x4F),
    4: range(0x4F, 0x5B),
    2: range(0x5B, 0x6D),
}

# Narikiri Dungeon X v1.2 (EN), debug room (the names are those of the cheat file of the release; the cells were checked by walking through a door):
NDX_NEXT_MAP = 0x09089AAC       # halfword: the id of the map the next door loads; 5 = Debug Room
NDX_DEBUG_ROOM_ID = 5
NDX_FULL_DEBUG_MODE = 0x0908A0A4  # byte: 1 = Full Debug Mode (the game clears some flags itself: write it every few frames, see `hold`)
# In the room: green MAP pads warp to a map, blue EVENT pads start an event, `L` opens STAGE / GROUP (a debug battle starter).


def parse_ppsspp_cheats(text: str) -> dict[str, list[tuple[int, bytes]]]:
    """The writes of each cheat of a PPSSPP `.ini`: `_C0 name` then `_L 0xTAAAAAAA 0xVVVVVVVV` lines; T = 0 writes a byte, 1 a halfword, 2 a word at
    0x08800000 + A (little endian). Other types (conditions, copies) are skipped: they are not plain writes."""
    out: dict[str, list[tuple[int, bytes]]] = {}
    cur = None
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r"_C[01]\s+(.*)", line)
        if m:
            cur = out.setdefault(m.group(1).strip(), [])
            continue
        m = re.match(r"_L\s+0x([0-9A-Fa-f]{8})\s+0x([0-9A-Fa-f]{8})", line)
        if m and cur is not None:
            code, val = int(m.group(1), 16), int(m.group(2), 16)
            kind, off = code >> 28, code & 0x0FFFFFFF
            width = {0: 1, 1: 2, 2: 4}.get(kind)
            if width:
                cur.append((0x08800000 + off, (val & ((1 << (8 * width)) - 1)).to_bytes(width, "little")))
    return out


def patches_code(writes: list[tuple[int, bytes]]) -> bool:
    """True when a cheat writes into the program text: generated code ignores that, so the cheat works only in a session started with
    `--interpret` (`PspSession.poke` refuses it otherwise). Plain data cheats (items, flags, stats) work in both."""
    return any(patches_text(addr, len(data)) for addr, data in writes)


def hold(session, writes: list[tuple[int, bytes]], frames: int, step: int = 3) -> int:
    """Runs `frames` frames and writes `writes` again every `step` frames, as a cheat device does (the game resets some of these cells itself)."""
    done = 0
    while done < frames:
        for addr, data in writes:
            session.poke(addr, data)
        n = min(step, frames - done)
        session.run(n)
        done += n
    return session.frame


def fve_party(session, ids: list[int]) -> None:
    """Sets the FVE party (character ids). The menu and the battle show the first four."""
    data = struct.pack(f"<{len(ids)}H", *ids)
    for addr in FVE_PARTY:
        session.poke(addr, data)


def fve_unlock_all(session, hp: int = 999, tp: int = 500) -> None:
    """Full HP and TP and every technique and spell for the characters Cless, Mint, Arche, Klarth and Chester. The game announces the titles this earns."""
    for cid, skills in FVE_SKILLS.items():
        rec = FVE_RECORDS + (cid - 1) * FVE_RECORD_SIZE
        session.poke(rec, struct.pack("<3H", hp, hp, hp))
        session.poke(rec + 6, struct.pack("<4H", tp, tp, tp, tp))
        session.poke(rec + 0x3C, bytes(skills))


def ndx_debug_room_writes() -> list[tuple[int, bytes]]:
    """The writes of "Next Map is Debug Room" and "Full Debug Mode" for `hold`: walk through any door while they are held and the Debug Room loads."""
    return [(NDX_NEXT_MAP, struct.pack("<H", NDX_DEBUG_ROOM_ID)), (NDX_FULL_DEBUG_MODE, b"\x01")]
