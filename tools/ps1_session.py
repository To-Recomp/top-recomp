#!/usr/bin/env python3
"""Scripted headless sessions of the PlayStation release (`top_ps1`), with contact sheets and generated-vs-interpreter comparison.

    ps1_session.py run  GAME --disc DISC.cue --script SESSION [--card CARD.mcd] [--frames N] [--interpret]
                        [--out DIR] [--sheet EVERY[:COLUMNS]] [--hash] [-- extra top_ps1 arguments]
    ps1_session.py serve GAME --disc DISC.cue --script SESSION --socket PATH --at FRAME [--card CARD.mcd] [--interpret] [-- extra top_ps1 arguments]
    ps1_session.py run  --server PATH --script SESSION [--card CARD.mcd] [--frames N] [--out DIR] [--sheet EVERY[:COLUMNS]] [--hash]
    ps1_session.py compare A.log B.log                 two --hash-log files: how many pictures / audio blocks differ
    ps1_session.py audio HASH.log [WINDOW]             per WINDOW frames (default 600): how many audio blocks are not silence, how many differ
    ps1_session.py args SESSION                        the top_ps1 arguments a session expands to (no game needed)

`serve` runs the session up to frame FRAME and keeps that process waiting on a Unix socket (not on Windows); every `run --server` then
continues from that machine in a forked child (a fork is a snapshot of memory, devices and the native stack of generated code), so a state that
took a long script to reach is reused by any number of runs. Frame numbers stay absolute, events at or before FRAME are not replayed, `--card`
swaps the memory card at the start of the continued run. Stop the server with `run --server PATH --stop`. Works in generated and `--interpret` mode.

A session file is text, one directive per line, `#` starts a comment:

    press FRAME BUTTONS [HOLD]               hold BUTTONS (names joined by '+', see ps1rt/runner/runner.hpp) for HOLD frames (default 6)
    mash FIRST LAST STEP BUTTONS [HOLD]      press BUTTONS every STEP frames from FIRST to LAST
    random SEED FIRST LAST STEP BUTTONS...   from FIRST to LAST every STEP frames one of the BUTTONS (a seeded LCG; each name may be `a+b`)
    poke FRAME ADDR VALUE [BYTES]            write VALUE (1, 2 or 4 bytes, default 4) to main RAM at the start of FRAME: a cheat that reaches a state
    shot FRAME                               picture of FRAME as <out>/shot-<FRAME>.png
    ram FRAME                                the 2 MiB of main RAM at FRAME as <out>/ram-<FRAME>.bin (diff two of them to find a flag)
    peek ADDR [WORDS]                        print WORDS words (default 1) at ADDR once per frame
    watch ADDR [LEN [MODE]]                  memory watchpoint on LEN bytes (default 4) of main RAM at ADDR: a console line per access with the frame, the
                                             old and new value, ra, sp and (run with --interpret) the pc of the instruction. MODE is any of
                                             r (loads), w (stores and DMA / kernel writes, the default), c (stores that change the bytes). Repeatable
    watchframes FIRST LAST                   only watch from frame FIRST to LAST (default: all frames)
    watchmax N                               print at most N watch lines (default 2000), then only count

`run` writes the pictures (and, with --sheet, `sheet.png`), the console output (`console.log`) and, with --hash, the per-frame picture / audio
hash log (`hash.log`; it renders every frame, which makes the run several times slower) to --out (default: a new directory under /tmp). It never writes next to the disc; memory cards are the caller's scratch files. Nothing it writes
may be committed: the pictures and logs are derived from the game.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

BUTTONS = {"select", "l3", "r3", "start", "up", "right", "down", "left", "l2", "r2", "l1", "r1", "triangle", "circle", "cross", "square"}


def _buttons(text: str) -> str:
    names = text.lower().split("+")
    bad = [n for n in names if n not in BUTTONS]
    if bad:
        raise ValueError(f"unknown button {bad[0]!r}")
    return "+".join(names)


def expand(text: str) -> list[str]:
    """The top_ps1 arguments a session file stands for."""
    args: list[str] = []
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].split()
        if not line:
            continue
        op, rest = line[0], line[1:]
        try:
            if op == "press":
                hold = int(rest[2]) if len(rest) > 2 else 6
                args += ["--press", f"{int(rest[0])}:{_buttons(rest[1])}:{hold}"]
            elif op == "mash":
                first, last, step = int(rest[0]), int(rest[1]), int(rest[2])
                hold = int(rest[4]) if len(rest) > 4 else 6
                for f in range(first, last + 1, step):
                    args += ["--press", f"{f}:{_buttons(rest[3])}:{hold}"]
            elif op == "random":
                seed, first, last, step = (int(x) for x in rest[:4])
                choices = [_buttons(b) for b in rest[4:]]
                if not choices:
                    raise ValueError("no buttons")
                state = seed & 0xFFFFFFFF
                for f in range(first, last + 1, step):
                    state = (state * 1664525 + 1013904223) & 0xFFFFFFFF
                    args += ["--press", f"{f}:{choices[(state >> 16) % len(choices)]}:6"]
            elif op == "poke":
                size = int(rest[3], 0) if len(rest) > 3 else 4
                args += ["--poke", f"{int(rest[0])}:{int(rest[1], 0):#x}:{int(rest[2], 0):#x}:{size}"]
            elif op == "shot":
                args += ["--shot-at", f"{int(rest[0])}:{{out}}/shot-{int(rest[0])}.png"]
            elif op == "ram":
                args += ["--dump-ram-at", f"{int(rest[0])}:{{out}}/ram-{int(rest[0])}.bin"]
            elif op == "peek":
                args += ["--peek", f"{int(rest[0], 0):#x}:{int(rest[1], 0) if len(rest) > 1 else 1}"]
            elif op == "watch":
                mode = rest[2] if len(rest) > 2 else "w"
                if not mode or set(mode) - set("rwc"):
                    raise ValueError(f"watch mode {mode!r} is not made of r, w, c")
                length = int(rest[1], 0) if len(rest) > 1 else 4
                if length < 1:
                    raise ValueError("watch length")
                args += ["--watch", f"{int(rest[0], 0):#x}:{length}:{mode}"]
            elif op == "watchframes":
                args += ["--watch-frames", f"{int(rest[0])}:{int(rest[1])}"]
            elif op == "watchmax":
                args += ["--watch-max", str(int(rest[0]))]
            else:
                raise ValueError(f"unknown directive {op!r}")
        except (IndexError, ValueError) as e:
            raise SystemExit(f"session line {no}: {raw.strip()!r}: {e}")
    return args


def sheet(shots: list[Path], out: Path, columns: int, cell: tuple[int, int] = (240, 180)) -> None:
    from PIL import Image

    rows = (len(shots) + columns - 1) // columns
    canvas = Image.new("RGB", (cell[0] * columns, cell[1] * rows))
    for i, p in enumerate(shots):
        canvas.paste(Image.open(p).convert("RGB").resize(cell), ((i % columns) * cell[0], (i // columns) * cell[1]))
    canvas.save(out)


def compare(a: Path, b: Path) -> dict[str, int]:
    """Frames whose picture / audio hash differs between two --hash-log files, and the largest cycle difference."""
    rows = {"frames": 0, "video": 0, "audio": 0, "max_cycles": 0}
    with a.open() as fa, b.open() as fb:
        for la, lb in zip(fa, fb):
            xa, xb = la.split(), lb.split()
            rows["frames"] += 1
            rows["video"] += xa[1] != xb[1]
            rows["audio"] += xa[2] != xb[2]
            rows["max_cycles"] = max(rows["max_cycles"], abs(int(xa[3].split("=")[1]) - int(xb[3].split("=")[1])))
    return rows


def fnv1a(data: bytes) -> int:
    h = 0xCBF29CE484222325
    for b in data:
        h = ((h ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


SILENCE = f"{fnv1a(bytes(735 * 2 * 2)):016x}"  # the audio hash of a frame period of 735 stereo samples that are all zero


def audio_summary(log: Path, window: int = 600) -> list[tuple[int, int, int, int]]:
    """(first frame, frames, audio blocks that are not silence, distinct audio hashes) per window of a --hash-log file."""
    rows: list[tuple[int, int, int, int]] = []
    seen: list[str] = []
    first = 0
    with log.open() as f:
        for line in f:
            x = line.split()
            if not seen:
                first = int(x[0])
            seen.append(x[2].split("=")[1])
            if len(seen) == window:
                rows.append((first, len(seen), sum(h != SILENCE for h in seen), len(set(seen))))
                seen = []
    if seen:
        rows.append((first, len(seen), sum(h != SILENCE for h in seen), len(set(seen))))
    return rows


def serve_request(path: str, args: list[str], log) -> int:
    """Sends one run to a `serve`d process and copies its console output to `log`; returns the child's wish for an exit status (0)."""
    import socket

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.connect(path)
        s.sendall(("\n".join(args) + "\n\n").encode())
        while chunk := s.recv(65536):
            log.write(chunk)
    return 0


def run_served(opts: argparse.Namespace, extra: list[str]) -> int:
    if opts.stop:
        return serve_request(opts.server, ["--stop"], _Null())
    out = Path(opts.out) if opts.out else Path(tempfile.mkdtemp(prefix="ps1-session-"))
    out.mkdir(parents=True, exist_ok=True)
    args = [a.replace("{out}", str(out)) for a in expand(Path(opts.script).read_text())] if opts.script else []
    if opts.hash:
        args += ["--hash-log", str(out / "hash.log")]
    if opts.frames:
        args += ["--frames", str(opts.frames)]
    if opts.card:
        args += ["--memcard-a", opts.card]
    every = columns = 0
    if opts.sheet:
        m = re.fullmatch(r"(\d+)(?::(\d+))?", opts.sheet)
        if not m:
            raise SystemExit("--sheet EVERY[:COLUMNS]")
        every, columns = int(m.group(1)), int(m.group(2) or 4)
        args += ["--shot-every", f"{every}:{out}/every-"]
    print(f"output in {out}", file=sys.stderr)
    with (out / "console.log").open("wb") as log:
        serve_request(opts.server, args + extra, log)
    if every:
        shots = sorted(out.glob("every-*.png"), key=lambda p: int(p.stem.split("-")[1]))
        if shots:
            sheet(shots, out / "sheet.png", columns)
            print(f"sheet of {len(shots)} pictures: {out / 'sheet.png'}", file=sys.stderr)
    return 0


class _Null:
    def write(self, b: bytes) -> None:
        pass


def serve(opts: argparse.Namespace, extra: list[str]) -> int:
    args = [a.replace("{out}", tempfile.gettempdir()) for a in expand(Path(opts.script).read_text())]
    cmd = [opts.game, "--disc", opts.disc, "--no-window", "--serve", f"{opts.socket}:{opts.at}"]
    if opts.card:
        cmd += ["--memcard-a", opts.card]
    if opts.interpret:
        cmd.append("--interpret")
    return subprocess.call(cmd + args + extra)


def run(opts: argparse.Namespace, extra: list[str]) -> int:
    out = Path(opts.out) if opts.out else Path(tempfile.mkdtemp(prefix="ps1-session-"))
    out.mkdir(parents=True, exist_ok=True)
    args = [a.replace("{out}", str(out)) for a in expand(Path(opts.script).read_text())]
    cmd = [opts.game, "--disc", opts.disc, "--no-window"]
    if opts.hash:
        cmd += ["--hash-log", str(out / "hash.log")]
    if opts.frames:
        cmd += ["--frames", str(opts.frames)]
    if opts.card:
        cmd += ["--memcard-a", opts.card]
    if opts.interpret:
        cmd.append("--interpret")
    every = columns = 0
    if opts.sheet:
        m = re.fullmatch(r"(\d+)(?::(\d+))?", opts.sheet)
        if not m:
            raise SystemExit("--sheet EVERY[:COLUMNS]")
        every, columns = int(m.group(1)), int(m.group(2) or 4)
        cmd += ["--shot-every", f"{every}:{out}/every-"]
    cmd += args + extra
    print(f"output in {out}", file=sys.stderr)
    with (out / "console.log").open("w") as log:
        rc = subprocess.call(cmd, stdout=log, stderr=subprocess.STDOUT)
    if every:
        shots = sorted(out.glob("every-*.png"), key=lambda p: int(p.stem.split("-")[1]))
        if shots:
            sheet(shots, out / "sheet.png", columns)
            print(f"sheet of {len(shots)} pictures: {out / 'sheet.png'} (frames {[int(p.stem.split('-')[1]) for p in shots]})", file=sys.stderr)
    return rc


def main(argv: list[str]) -> int:
    if "--" in argv:
        i = argv.index("--")
        argv, extra = argv[:i], argv[i + 1 :]
    else:
        extra = []
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("game", nargs="?")
    r.add_argument("--disc")
    r.add_argument("--script")
    r.add_argument("--server")
    r.add_argument("--stop", action="store_true")
    r.add_argument("--card")
    r.add_argument("--frames", type=int)
    r.add_argument("--interpret", action="store_true")
    r.add_argument("--out")
    r.add_argument("--sheet")
    r.add_argument("--hash", action="store_true")
    sv = sub.add_parser("serve")
    sv.add_argument("game")
    sv.add_argument("--disc", required=True)
    sv.add_argument("--script", required=True)
    sv.add_argument("--socket", required=True)
    sv.add_argument("--at", type=int, required=True)
    sv.add_argument("--card")
    sv.add_argument("--interpret", action="store_true")
    c = sub.add_parser("compare")
    c.add_argument("a")
    c.add_argument("b")
    u = sub.add_parser("audio")
    u.add_argument("log")
    u.add_argument("window", nargs="?", type=int, default=600)
    a = sub.add_parser("args")
    a.add_argument("session")
    opts = ap.parse_args(argv)
    if opts.cmd == "serve":
        return serve(opts, extra)
    if opts.cmd == "run":
        if opts.server:
            return run_served(opts, extra)
        if not (opts.game and opts.disc and opts.script):
            raise SystemExit("run needs GAME --disc --script, or --server")
        return run(opts, extra)
    if opts.cmd == "compare":
        res = compare(Path(opts.a), Path(opts.b))
        print(f"{res['frames']} frames: {res['video']} pictures differ, {res['audio']} audio blocks differ, cycles differ by at most {res['max_cycles']}")
        return 0 if not (res["video"] or res["audio"]) else 1
    if opts.cmd == "audio":
        for first, n, loud, distinct in audio_summary(Path(opts.log), opts.window):
            print(f"frames {first}..{first + n - 1}: {loud}/{n} audio blocks not silent, {distinct} distinct")
        return 0
    print(" ".join(expand(Path(opts.session).read_text())))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
