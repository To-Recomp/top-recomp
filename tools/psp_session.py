#!/usr/bin/env python3
"""Interactive headless play of the PSP release (`top_psp --control`): look at the picture, press buttons, read and poke RAM.

    from psp_session import PspSession
    with PspSession("top_psp", "--disc", "game.iso", "--ms-root", "ms") as s:
        s.run(600)                       # frames
        s.tap("start")                   # hold 3 frames, then run 20
        s.shot("/tmp/a.png")
        s.poke32(0x08a12340, 7)          # cheat
        ram = s.dump()                   # whole main RAM as bytes; find(ram, b"...") to search it

The protocol is documented in ps2recomp `psprt/include/psprt/control.hpp`. `psp_session.py serve ...` is the same with the commands typed on stdin
(for a quick look: `top_psp --control` itself works too). Nothing it writes may be committed: pictures and RAM dumps are derived from the game.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile

RAM_BASE = 0x08000000
# The module's program text (both games load it at 0x08804000; FVE's is 0x141b68 bytes). Generated code never reads these words: a poke there changes
# nothing unless the player runs with `--interpret`. (Code a game loads later, such as the translation's julian.dat at 0x090c....,
# runs in the interpreter and can be patched.)
TEXT_START = 0x08804000
TEXT_END = 0x08950000


class SessionError(RuntimeError):
    pass


class CodePatchError(SessionError):
    """A poke into the program text of a player that runs generated code: it would be silently ignored."""


def patches_text(addr: int, length: int) -> bool:
    return addr < TEXT_END and addr + length > TEXT_START


class PspSession:
    def __init__(self, exe: str, *args: str, env: dict | None = None, stderr=subprocess.DEVNULL):
        self.proc = subprocess.Popen([exe, *args, "--control"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=stderr, text=True, bufsize=1, env={**os.environ, **(env or {})})
        self.interpret = "--interpret" in args
        self.frame = 0
        self.presses: list[tuple[int, str, int]] = []  # (frame, buttons, hold) of every press, to replay the run with --press
        self.pokes: list[tuple[int, int, bytes]] = []  # (frame, address, bytes) of every poke, to replay with --poke

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _send(self, line: str) -> str:
        if self.proc.poll() is not None:
            raise SessionError("the game has ended")
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()
        return self._read(line)

    def _read(self, what: str) -> str:
        while True:
            reply = self.proc.stdout.readline()
            if not reply:
                raise SessionError(f"the game ended during {what!r}")
            reply = reply.rstrip("\n")
            # the game may print its own text on stdout (--hash-log, library diagnostics): only protocol lines count
            if reply == "ok" or reply.startswith(("ok ", "err ")):
                break
        if reply.startswith("err"):
            raise SessionError(f"{what}: {reply}")
        return reply[3:].strip()

    def run(self, frames: int) -> int:
        """Runs `frames` frames; returns the frame number reached."""
        out = self._send(f"run {int(frames)}")
        self.frame = int(out.split()[1])
        return self.frame

    def press(self, buttons: str, hold: int = 3) -> None:
        self._send(f"press {buttons} {int(hold)}")
        self.presses.append((self.frame, buttons, int(hold)))

    def tap(self, buttons: str, hold: int = 3, wait: int = 20) -> int:
        """Holds the buttons for `hold` frames and runs `hold + wait` frames (the game polls every second vblank: hold at least 2)."""
        self.press(buttons, hold)
        return self.run(hold + wait)

    def shot(self, path: str) -> None:
        self._send(f"shot {path}")

    def hash(self) -> int:
        return int(self._send("hash"), 16)

    def stats(self) -> dict[str, int]:
        """Counters of the game so far: frames, prims, triangles, sprites and the GE feature counts (`fog`, `lighting_...`, `stencil_test_...`).
        Their growth tells which scene is on: a 3D map with fog draws `fog` primitives, a town does not."""
        return {k: int(v) for k, v in (item.split("=") for item in self._send("stats").split())}

    def peek(self, addr: int, length: int) -> bytes:
        return bytes.fromhex(self._send(f"peek {addr:#x} {length}"))

    def peek32(self, addr: int) -> int:
        return int.from_bytes(self.peek(addr, 4), "little")

    def poke(self, addr: int, data: bytes) -> None:
        """Writes guest memory. Into the program text it only works with `--interpret`; otherwise it raises CodePatchError (the generated code
        would ignore it): cheats that patch code (walk through walls, Save Anywhere ...) need an interpreted session."""
        if not self.interpret and patches_text(addr, len(data)):
            raise CodePatchError(f"poke {addr:#x}: the program text is generated code here and ignores writes; start the player with --interpret")
        self._send(f"poke {addr:#x} {data.hex()}")
        self.pokes.append((self.frame, addr, bytes(data)))

    def poke32(self, addr: int, value: int) -> None:
        self.poke(addr, (value & 0xFFFFFFFF).to_bytes(4, "little"))

    def poke16(self, addr: int, value: int) -> None:
        self.poke(addr, (value & 0xFFFF).to_bytes(2, "little"))

    def poke8(self, addr: int, value: int) -> None:
        self.poke(addr, bytes([value & 0xFF]))

    def dump(self) -> bytes:
        """The whole main RAM (guest address RAM_BASE on)."""
        with tempfile.TemporaryDirectory() as d:  # not NamedTemporaryFile: Windows will not let the player open it
            path = os.path.join(d, "main.ram")
            self._send(f"dump {path}")
            with open(path, "rb") as f:
                return f.read()

    def ring(self, count: int = 4096) -> list[tuple[int, list[int]]]:
        """The last `count` basic blocks the game ran, oldest first, as (address, the 32 registers at its entry). Needs a player built from code generated
        with `psp-gen --trace-blocks` and started with PSPRT_BLOCK_RING=1 in `env`."""
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "blocks.txt")
            self._send(f"ring {path} {int(count)}")
            return parse_ring(path)

    def replay_args(self) -> list[str]:
        """The `--press` and `--poke` arguments that make a plain (non-control) run do what this session did: compare the generated code with
        `--interpret`, or keep the run as a regression script."""
        args: list[str] = []
        for frame, buttons, hold in self.presses:
            args += ["--press", f"{frame}:{buttons}:{hold}"]
        for frame, addr, data in self.pokes:
            args += ["--poke", f"{frame}:{addr:#x}:{data.hex()}"]
        return args

    def close(self) -> None:
        if self.proc.poll() is None:
            try:
                self.proc.stdin.write("quit\n")
                self.proc.stdin.flush()
            except (BrokenPipeError, OSError):
                pass
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()


def find(ram: bytes, pattern: bytes, start: int = 0) -> list[int]:
    """Guest addresses where `pattern` occurs in a `dump()`."""
    out, i = [], ram.find(pattern, start)
    while i >= 0:
        out.append(RAM_BASE + i)
        i = ram.find(pattern, i + 1)
    return out


def parse_ring(path: str) -> list[tuple[int, list[int]]]:
    """Reads the file of the `ring` command: one block per line, the address then the 32 registers, hex."""
    out = []
    with open(path) as f:
        for line in f:
            w = line.split()
            if w:
                out.append((int(w[0], 16), [int(x, 16) for x in w[1:]]))
    return out


def only_in(a: list[tuple[int, list[int]]], b: list[tuple[int, list[int]]]) -> list[int]:
    """Addresses of the blocks that ran in `a` and not in `b`, in the order they first ran in `a`: two scenes of the same code (a menu entry that is
    grey in one and bright in the other) differ by the blocks behind the branch that tells them apart."""
    seen = {pc for pc, _ in b}
    out: list[int] = []
    for pc, _ in a:
        if pc not in seen and pc not in out:
            out.append(pc)
    return out


def entered_from(ring: list[tuple[int, list[int]]], pc: int) -> tuple[int, list[int]] | None:
    """The block that ran just before the first run of `pc` (its address and its registers at entry): the one with the branch that led there."""
    for i, (p, _) in enumerate(ring):
        if p == pc and i > 0:
            return ring[i - 1]
    return None


def changed(a: bytes, b: bytes, width: int = 4) -> list[tuple[int, int, int]]:
    """(guest address, before, after) of every aligned `width`-byte word that differs between two dumps."""
    out = []
    for i in range(0, min(len(a), len(b)) - width + 1, width):
        if a[i:i + width] != b[i:i + width]:
            out.append((RAM_BASE + i, int.from_bytes(a[i:i + width], "little"), int.from_bytes(b[i:i + width], "little")))
    return out


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] != "serve":
        print(__doc__)
        return 2
    exe, rest = argv[1], argv[2:]
    return subprocess.call([exe, *rest, "--control"])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
