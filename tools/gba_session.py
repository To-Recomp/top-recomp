#!/usr/bin/env python3
"""Interactive and scripted sessions of the GBA release (`top-gba --repl`): play step by step, look at pictures, cheat, snapshot, power-cycle.

    gba_session.py PLAYER ROM SESSION [--out DIR] [--save FILE] [--interp] [--lock FILE]      run a session file

As a library (`from gba_session import Session`): `s = Session(player, rom, out=dir)`, then `s.run(60, "A")`, `s.tap("A")`, `s.shot("x.png")`,
`s.peek(0x03000A28, 4)`, `s.poke(0x03000A28, 0x0C)`, `s.snap("a")`, `s.restore("a")`, `s.wav("x.wav")`, `s.save_file("x.sav")`, `s.reset()`.

A session file is text, one directive per line, `#` starts a comment. Directives of the machine (`run N [KEYS]`, `shot`, `peek`, `poke`,
`snap`, `restore`, `wav`, `save`, `reset`, `regs`, `stats`, `watch ADDR [LEN]` / `unwatch` (the storing instruction of every write into work RAM),
`trap PC...` / `untrap` (the registers each time an instruction is about to run; both need a player built from nds-core main)) go to the player as they are; on top:

    tap KEYS [HOLD [GAP]]      press KEYS (names joined by '+': a b l r select start up down left right) for HOLD frames (default 4),
                               then release for GAP frames (default 16)
    taps KEY... [HOLD [GAP]]   several taps in a row, e.g. `taps down down a`
    play FILE [UNTIL]          an input script of `frame keys_hex` lines (gba_scripts.py, tools/gba-journey.txt), frames counted from 0 at the
                               first `play` of the session; UNTIL stops it at that frame
    wait N                     N frames with no key
    mash KEY N [STEP]          tap KEY N times, one every STEP frames (default 20)
    expect fb_hash=... audio_hash=...   the last `run` printed these values
    battle [GROUP]             start a random battle at once (gba_cheat.start_battle), against enemy group GROUP when given
    cheat WORDS...             a cheat of gba_cheat.py on the running game, e.g. `cheat gald 5000`, `cheat item 119 9`, `cheat heal`

Pictures and logs are derived from the game: keep them out of git. Saves are written only where `save FILE` / `--save` say.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

try:
    import fcntl  # the shared-machine lock (Linux); absent on Windows
except ImportError:
    fcntl = None

BITS = {"a": 1, "b": 2, "select": 4, "start": 8, "right": 0x10, "left": 0x20, "up": 0x40, "down": 0x80, "r": 0x100, "l": 0x200}


def keymask(text: str) -> int:
    """`a+up` -> hardware key bits; a hex literal (`0x1`) or `none` are accepted too."""
    if isinstance(text, int):
        return text
    if text.lower() in ("none", "-", "0"):
        return 0
    if text.lower().startswith("0x"):
        return int(text, 16)
    mask = 0
    for name in text.lower().split("+"):
        if name not in BITS:
            raise ValueError(f"unknown key {name!r} (known: {', '.join(BITS)})")
        mask |= BITS[name]
    return mask


class _Held:
    def __init__(self, s):
        self.s = s

    def __enter__(self):
        if self.s.lock is not None and not self.s.held:
            fcntl.flock(self.s.lock, fcntl.LOCK_EX)
            self.s.held = True
            self.mine = True
        else:
            self.mine = False

    def __exit__(self, *a):
        if self.mine:
            self.s.held = False
            fcntl.flock(self.s.lock, fcntl.LOCK_UN)


class Session:
    def __init__(self, player, rom, out=None, save=None, interp=False, lock=None):
        """`lock`: a lock file held (flock) while a `run` executes, so that a long session does not hog a shared machine between commands."""
        self.lock = open(lock, "a") if lock and fcntl else None
        self.out = Path(out) if out else None
        if self.out:
            self.out.mkdir(parents=True, exist_ok=True)
        args = [*(map(str, player) if isinstance(player, (list, tuple)) else [str(player)]), str(rom), "--repl"] + (["--save", str(save)] if save else []) + (["--interp"] if interp else [])
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self.last = ""
        self.played = 0
        self.pending = 0
        self.keys = 0
        self.held = False
        self.history = []  # (frames, keys) of every run since the start, back to the last `restore`
        self.pokes = []  # (frame, addr, byte) of every poke since the start, back to the last `restore`: `--poke` arguments of a replay
        self.snaps = {}

    def cmd(self, line: str) -> str:
        """Send one machine command; the reply text (without the final `ok`). Raises on `err`.

        An interrupted command (a deadline, Ctrl-C) leaves its reply unread: the next command discards it first."""
        while self.pending:
            self.pending = 0
            try:
                self._reply()
            except RuntimeError as e:
                if "player ended" in str(e):
                    raise
        run = self.lock is not None and line.startswith("run ") and not self.held
        if run:
            fcntl.flock(self.lock, fcntl.LOCK_EX)
        try:
            self.proc.stdin.write(line + "\n")
            self.proc.stdin.flush()
            self.pending = 1
            r = self._reply(line)
            self.pending = 0
            return r
        finally:
            if run:
                fcntl.flock(self.lock, fcntl.LOCK_UN)

    def locked(self):
        """`with s.locked(): ...` holds the lock file across many commands (one wait for a whole batch)."""
        return _Held(self)

    def _reply(self, line=""):
        lines = []
        while True:
            r = self.proc.stdout.readline()
            if not r:
                raise RuntimeError(f"player ended during '{line}'")
            r = r.rstrip("\r\n")
            if r == "ok":
                break
            if r.startswith("err "):
                self.pending = 0
                raise RuntimeError(f"'{line}': {r[4:]}")
            lines.append(r)
        return "\n".join(lines)

    def _path(self, name):
        p = Path(name)
        return str(self.out / p if self.out and not p.is_absolute() else p)

    def run(self, frames, keys=None):
        if keys is not None:
            self.keys = keymask(keys)
        self.last = self.cmd(f"run {frames}" + (f" {keymask(keys):x}" if keys is not None else ""))
        self.history.append((frames, self.keys))
        return self.last

    def script(self, path=None):
        """The keys of the whole session as an input script (`frame keys_hex` lines, see gba_scripts.py): replay it with
        `top-gba --script` from a fresh start (coverage harvests, regression runs). Written to `path` when given."""
        lines, frame, last = [], 0, None
        for n, k in self.history:
            if k != last:
                lines.append(f"{frame + 1} {k:x}\n")  # `--script` frames count from 1: this key press starts frame `frame + 1`
                last = k
            frame += n
        text = "".join(lines)
        if path:
            Path(path).write_text(text)
        return text

    def tap(self, keys, hold=4, gap=16):
        self.run(hold, keys)
        return self.run(gap, "none")

    def shot(self, name):
        p = self._path(name)
        self.cmd(f"shot {p}")
        return p

    def peek(self, addr, n=16):
        return bytes.fromhex(self.cmd(f"peek {addr:x} {n}"))

    def poke(self, addr, value, size=1):
        self.cmd(f"poke {addr:x} {value:x} {size}")
        frame = sum(n for n, _ in self.history) + 1  # the poke lands before the next frame runs (`--poke` counts frames from 1)
        self.pokes += [(frame, addr + i, (value >> 8 * i) & 0xFF) for i in range(size)]

    def poke_args(self):
        """The pokes of the session as `--poke` arguments for a replay of `script()` (`top-gba --poke FRAME:ADDR:VAL`, one byte each)."""
        return [x for f, a, v in self.pokes for x in ("--poke", f"{f}:{a:x}:{v:x}")]

    def snap(self, name):
        self.cmd(f"snap {name}")
        self.snaps[name] = (list(self.history), self.keys, len(self.pokes))

    def restore(self, name):
        r = self.cmd(f"restore {name}")
        history, self.keys, pokes = self.snaps[name]
        self.history = list(history)
        del self.pokes[pokes:]
        return r

    def wav(self, name):
        return self.cmd(f"wav {self._path(name)}")

    def save_file(self, name):
        return self.cmd(f"save {self._path(name)}")

    def reset(self, fresh=False):
        r = self.cmd("reset fresh" if fresh else "reset")
        self.history, self.snaps, self.pokes = [], {}, []
        return r

    def play(self, script, until=None, first=None):
        """Feed an input script (`frame keys_hex` lines, see gba_scripts.py) from frame `first` (the machine's current frame, default where the last
        `play` ended) up to frame `until`; like `--script`, the keys of line N hold from frame N (counted from 1) on."""
        steps = []
        for line in Path(script).read_text().splitlines():
            t = re.sub(r"#.*", "", line).split()
            if t:
                steps.append((int(t[0]), int(t[1], 16)))
        steps.sort()
        frame, keys = self.played if first is None else first, 0
        for f, k in steps + ([(until + 1, None)] if until else []):
            f -= 1  # the keys of line N hold from the (N-1)-th frame done
            if until is not None and f > until:
                f = until
            if f > frame:
                self.run(f - frame, keys)
                frame = f
            if k is None or (until is not None and f >= until):
                break
            keys = k
        self.played = frame
        return self.last

    def close(self):
        try:
            self.cmd("quit")
        except RuntimeError:
            pass
        self.proc.wait(timeout=30)


def directive(s: Session, line: str) -> None:
    t = line.split()
    d = t[0]
    if d == "tap":
        s.tap(t[1], *(int(x) for x in t[2:4]))
    elif d == "taps":
        nums = [x for x in t[1:] if x.isdigit()]
        for k in [x for x in t[1:] if not x.isdigit()]:
            s.tap(k, *(int(x) for x in nums[:2]))
    elif d == "play":
        s.play(t[1], int(t[2]) if len(t) > 2 else None, s.played)
    elif d == "wait":
        s.run(int(t[1]), "none")
    elif d == "mash":
        step = int(t[3]) if len(t) > 3 else 20
        for _ in range(int(t[2])):
            s.tap(t[1], 4, max(step - 4, 1))
    elif d == "cheat":
        import gba_cheat

        gba_cheat.apply(gba_cheat.Cheats(gba_cheat.SessionMemory(s)), t[1:])
    elif d == "battle":
        import gba_cheat

        gba_cheat.start_battle(s, int(t[1], 0) if len(t) > 1 else None)
    elif d == "expect":
        for kv in t[1:]:
            if kv not in s.last.split():
                raise SystemExit(f"expected {kv}, got: {s.last}")
    else:
        if d in ("shot", "wav", "save"):
            t[1] = s._path(t[1])
            line = " ".join(t)
        elif d == "run":
            r = s.run(int(t[1]), t[2] if len(t) > 2 else None)
            print(r)
            return
        elif d == "snap":
            s.snap(t[1])
            return
        elif d == "restore":
            print(s.restore(t[1]))
            return
        elif d == "reset":
            s.reset(t[1:] == ["fresh"])
            return
        r = s.cmd(line)
        if r:
            print(r)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("player")
    ap.add_argument("rom")
    ap.add_argument("session")
    ap.add_argument("--out")
    ap.add_argument("--save")
    ap.add_argument("--interp", action="store_true")
    ap.add_argument("--lock", help="lock file held during each run command")
    a = ap.parse_args(argv)
    s = Session(a.player, a.rom, a.out, a.save, a.interp, a.lock)
    try:
        for n, raw in enumerate(Path(a.session).read_text().splitlines(), 1):
            line = re.sub(r"#.*", "", raw).strip()
            if line:
                try:
                    directive(s, line)
                except (RuntimeError, ValueError, IndexError) as e:
                    sys.exit(f"{a.session}:{n}: {e}")
    finally:
        s.close()


if __name__ == "__main__":
    main()
