#!/usr/bin/env python3
"""Decoder for the event scripts of the SFC release (Tales of Phantasia, JP): which commands can run, and what leads to one.

The game's script interpreter (`$C4:0000`) reads bytes at `$7E:BFA0 + Y` (Y in `$13BE`). Byte layout of a map's script (found with
`snes-core`'s `session scripttrace`, see docs/sfc.md):

    word base | word 0 | entries of 4 bytes (02, event id, word offset) ... | ff | code at `base`
    command byte (>= $80 and != $FF: a delay prefix first); arguments follow; jump targets are words + `base`
    $04 jump   $05 call   $06 return   $07 if (then word, else word, conditions ... ff)   $FF end

Command lengths are not fixed (operands have forms), so this tool asks the game: it calls each command's handler (data
bank `$7E`) with the session's `probert`, which runs it on a throwaway copy of the machine, and reads Y back. Needs a state in which
the map is loaded; the live machine is not touched (a handler started at a wrong offset reads I/O registers and writes wherever it
likes), so it can be run on a session in the middle of play.

    sfc_events.py --session BIN [ARGS...] --rom ROM --state FILE events          # the entry table
    sfc_events.py ... path OFFSET [--event ID]                                   # commands leading from init (or an event) to OFFSET
    sfc_events.py ... find 31 00 55                                              # offsets where a byte string occurs in the script

Scripts derive from the game: output is for reading, never commit it.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
from collections import deque

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sfc_session import SessionError, SfcSession  # noqa: E402

SCRIPT_BASE = 0xBFA0        # WRAM offset of script byte 0
DISPATCH_TABLE = 0xC42E5E   # word per command: handler address in bank $C4 (RTS)
COND_HANDLER = 0xC40891     # evaluates one condition at Y, returns Y behind it (carry clear = true)
JUMP, CALL, RET, IF, END = 0x04, 0x05, 0x06, 0x07, 0xFF
NAMES = {0x01: "assign", 0x04: "jump", 0x05: "call", 0x06: "return", 0x07: "if", 0x0F: "scene", 0x13: "wait", 0x15: "battle", 0x21: "trigger tile", 0x22: "trigger rect", 0x24: "map change",
         0x31: "set flag", 0x32: "clear flag", 0x33: "test flag"}


class Undecodable(ValueError):
    """The game's own parsing did not finish on these bytes (data, or a command reached at the wrong offset)."""


class ScriptDecoder:
    """`ends(addr, y)` -> Y after the routine at `addr` ran with Y = `y` (the game's own parsing)."""

    def __init__(self, script: bytes, handlers: dict[int, int], ends):
        self.script, self.handlers, self.ends = script, handlers, ends
        self.base = int.from_bytes(script[:2], "little")
        self.cache: dict[int, tuple] = {}

    def word(self, p: int) -> int:
        return int.from_bytes(self.script[p:p + 2], "little")

    def entries(self):
        """(event id, offset) of the entry table."""
        out, y = [], 4
        while not self.script[y] & 0x80:
            out.append((self.script[y + 1], self.word(y + 2) + self.base))
            y += 4
        return out

    def decode(self, pos: int):
        """(op, length, targets, falls through) of the command at `pos`."""
        if pos in self.cache:
            return self.cache[pos]
        p = pos + 1 if self.script[pos] >= 0x80 and self.script[pos] != END else pos
        op, targets, falls = self.script[p], [], True
        if op == END or op == RET:
            end, falls = p + 1, False
        elif op in (JUMP, CALL):
            targets, end, falls = [self.word(p + 1) + self.base], p + 3, op == CALL
        elif op == IF:
            targets, falls = [self.word(p + 1) + self.base, self.word(p + 3) + self.base], False
            y = p + 5
            while True:
                y = self.ends(COND_HANDLER, y)
                y += 1
                if self.script[y - 1] & 0x80:
                    break
            end = y
        else:
            if self.handlers[op] & 0xFFFF == 0:
                raise Undecodable(f"command ${op:02x} has no handler")
            end = self.ends(self.handlers[op], p + 1)
        r = (op, end - pos, targets, falls)
        self.cache[pos] = r
        return r

    def explore(self, roots):
        seen, stack = {}, list(roots)
        while stack:
            p = stack.pop()
            if p in seen or p >= len(self.script):
                continue
            try:
                seen[p] = self.decode(p)
            except Undecodable:
                seen[p] = (self.script[p], 1, [], False)  # shown, not followed
            stack += seen[p][2]
            if seen[p][3]:
                stack.append(p + seen[p][1])
        return seen

    def path(self, seen, roots, target: int):
        """Commands from a root to the command containing `target`, or None."""
        goal = next((p for p, r in seen.items() if p <= target < p + r[1]), None)
        prev = {r: None for r in roots}
        q = deque(roots)
        while q:
            p = q.popleft()
            if p not in seen:
                continue
            for n in seen[p][2] + ([p + seen[p][1]] if seen[p][3] else []):
                if n not in prev:
                    prev[n] = p
                    q.append(n)
        if goal not in prev:
            return None
        out, p = [], goal
        while p is not None:
            out.append(p)
            p = prev[p]
        return out[::-1]

    def text(self, pos: int, seen) -> str:
        op, n, targets, _ = seen[pos]
        raw = " ".join(f"{b:02x}" for b in self.script[pos:pos + n])
        return f"{pos:04x}  {NAMES.get(op, ''):<12} {raw}" + (f"  -> {', '.join(f'{t:04x}' for t in targets)}" if targets else "")


def live_decoder(s: SfcSession, rom: bytes) -> ScriptDecoder:
    """Decoder for the script now in work RAM of the session `s` (`rom`: the ROM image, `$C0:0000` = offset 0). The game's own
    parsing runs on throwaway copies of the machine (`probert`); `s` itself is never changed."""
    with tempfile.TemporaryDirectory() as d:
        dump = os.path.join(d, "wram")
        s.cmd(f"dump {dump}")
        with open(dump, "rb") as f:
            wram = f.read()
    table = DISPATCH_TABLE - 0xC00000
    handlers = {op: DISPATCH_TABLE & 0xFF0000 | int.from_bytes(rom[table + 2 * op:table + 2 * op + 2], "little") for op in range(0x100)}

    def ends(addr: int, y: int) -> int:
        try:
            reply = s.cmd(f"probert {addr:x} y={y:x} p=0 b=7e")
        except SessionError as e:
            raise Undecodable(str(e)) from e
        return int(re.search(r" y=([0-9a-f]+) ", reply)[1], 16)

    return ScriptDecoder(wram[SCRIPT_BASE:SCRIPT_BASE + 0x4000], handlers, ends)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("what", choices=["events", "path", "find"])
    ap.add_argument("args", nargs="*", help="path: OFFSET (hex); find: bytes (hex)")
    ap.add_argument("--session", required=True, nargs="+", help="snes-core `session` example binary (and leading arguments)")
    ap.add_argument("--rom", required=True)
    ap.add_argument("--state", required=True, help="save state in which the map's script is loaded")
    ap.add_argument("--event", type=lambda v: int(v, 16), help="path: start from this event id instead of the map's init script")
    ap.add_argument("--lock", help="shared-machine lock file")
    args = ap.parse_args(argv)
    with open(args.rom, "rb") as f:
        rom = f.read()
    with SfcSession(args.session, args.rom, lock=args.lock) as s:
        s.loadstate(args.state)
        dec = live_decoder(s, rom)
        if args.what == "find":
            pat = bytes(int(b, 16) for b in args.args)
            at = [m.start() for m in re.finditer(re.escape(pat), dec.script)]
            print(" ".join(f"{a:04x}" for a in at) or "not found")
        elif args.what == "events":
            print(f"base {dec.base:04x}")
            for ident, off in dec.entries():
                print(f"event {ident:02x} at {off:04x}")
        else:
            events = dict(dec.entries())
            roots = [events[args.event]] if args.event is not None else [dec.base]
            seen = dec.explore(roots)
            path = dec.path(seen, roots, int(args.args[0], 16))
            print("\n".join(dec.text(p, seen) for p in path) if path else "not reachable from there")
        s.release()


if __name__ == "__main__":
    main()
