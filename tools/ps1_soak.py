#!/usr/bin/env python3
"""Soak of a PlayStation player: one session run twice, with generated code and with --interpret, and the two compared.

    ps1_soak.py GAME --disc DISC.cue --script SESSION --card SRC.mcd --frames N --out DIR [--shot-every N]

Both runs start from copies of SRC.mcd (a scratch card: `tools/ps1_savepatch.py` makes one), write a per-frame hash log (picture, audio
block, cycles; `ps1_session.py compare`) and, at the end, the memory card. The report says how many pictures, audio blocks and cycle
counts differ, whether the two cards are byte identical, how many distinct pictures the generated run drew, how many audio blocks
were not silence and how long each run took. Exit status 0 only when nothing differs. Pictures every N frames (--shot-every) land in
DIR/gen and DIR/int to be looked at: a soak that sat on one screen proves little. Nothing it writes may be committed.

The two runs go in parallel (two cores); take the shared heavy lock around the whole command where there is one.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ps1_session as ps  # noqa: E402


def distinct_pictures(log: Path) -> int:
    with log.open() as f:
        return len({line.split()[1] for line in f})


def silent_blocks(log: Path) -> int:
    with log.open() as f:
        return sum(line.split()[2].split("=")[1] == ps.SILENCE for line in f)


def report(gen: Path, interp: Path, card_gen: Path, card_int: Path) -> tuple[list[str], bool]:
    res = ps.compare(gen / "hash.log", interp / "hash.log")
    same_card = card_gen.read_bytes() == card_int.read_bytes()
    frames = res["frames"]
    lines = [
        f"{frames} frames: {res['video']} pictures differ, {res['audio']} audio blocks differ, cycles differ by at most {res['max_cycles']}",
        f"memory cards {'byte identical' if same_card else 'DIFFER'}",
        f"{distinct_pictures(gen / 'hash.log')} distinct pictures, {frames - silent_blocks(gen / 'hash.log')} audio blocks not silent (generated run)",
    ]
    return lines, not (res["video"] or res["audio"] or res["max_cycles"] or not same_card) and frames > 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("game")
    ap.add_argument("--disc", required=True)
    ap.add_argument("--script", required=True)
    ap.add_argument("--card", required=True)
    ap.add_argument("--frames", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--shot-every", type=int, default=0)
    opts = ap.parse_args(argv)
    out = Path(opts.out)
    procs, cards = {}, {}
    for name, flag in (("gen", []), ("int", ["--interpret"])):
        d = out / name
        d.mkdir(parents=True, exist_ok=True)
        cards[name] = d / "card.mcd"
        shutil.copyfile(opts.card, cards[name])
        cmd = [sys.executable, str(Path(__file__).resolve().parent / "ps1_session.py"), "run", opts.game, "--disc", opts.disc, "--script", opts.script,
               "--card", str(cards[name]), "--frames", str(opts.frames), "--out", str(d), "--hash", *flag]
        if opts.shot_every:
            cmd += ["--sheet", f"{opts.shot_every}:8"]
        procs[name] = (subprocess.Popen(cmd), time.monotonic())
    wall = {}
    for name, (p, t0) in procs.items():
        rc = p.wait()
        wall[name] = time.monotonic() - t0
        if rc:
            print(f"{name} run failed with status {rc}", file=sys.stderr)
            return rc
    lines, ok = report(out / "gen", out / "int", cards["gen"], cards["int"])
    print("\n".join(lines + [f"wall time: generated {wall['gen']:.0f} s, interpreter {wall['int']:.0f} s"]))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
