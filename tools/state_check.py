#!/usr/bin/env python3
"""Save state determinism check for the PlayStation and PSP players (headless, no game data in the repository).

    state_check.py PLAYER --disc IMAGE --save-at FRAME --frames N [--press-file FILE] [--ms-root DIR] [-- extra player arguments]

Runs the player twice on a scratch data folder: once straight through, taking a state at FRAME (`--save-state FRAME:3`), and once in a new process that
starts from that state (`--load-state 3`). The picture hashes of the frames after FRAME (`--hash-log`; the PlayStation's lines also carry the audio hash
and the cycle count) must be identical. Exit status 0 when they are. `PLAYER` is the built `top_ps1` or `top_psp`.
"""
import argparse, subprocess, sys, tempfile
from pathlib import Path


def run(cmd, out):
    with open(out, "w") as f:
        return subprocess.run(cmd, stdout=f, stderr=subprocess.PIPE, text=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("player")
    ap.add_argument("--disc", required=True)
    ap.add_argument("--save-at", type=int, required=True)
    ap.add_argument("--frames", type=int, required=True)
    ap.add_argument("--press-file")
    ap.add_argument("--ms-root")
    ap.add_argument("extra", nargs="*")
    a = ap.parse_args()
    presses = []
    if a.press_file:
        for line in Path(a.press_file).read_text().split():
            if line.count(":") == 2:
                presses += ["--press", line]
    with tempfile.TemporaryDirectory(prefix="state-check-") as tmp:
        tmp = Path(tmp)
        psp = "psp" in Path(a.player).name
        base = [a.player, "--disc", a.disc, "--no-window", "--data", str(tmp), "--frames", str(a.frames)] + (["--ms-root", a.ms_root or str(tmp / "ms")] if psp else []) + presses + a.extra
        log_a, log_b = tmp / "a.log", tmp / "b.log"
        hash_args = ["--hash-log"] + ([] if psp else [str(tmp / "ps1.hash")])
        first = run(base + ["--save-state", f"{a.save_at}:3"] + hash_args, log_a)
        if not (tmp / "states").exists():
            print("no state was written:\n" + first.stderr[-600:])
            return 2
        second = run(base + ["--load-state", "3"] + (["--hash-log"] if psp else ["--hash-log", str(tmp / "ps1b.hash")]), log_b)
        if psp:
            ha = log_a.read_text().split("\n")
            hb = log_b.read_text().split("\n")
        else:
            ha = (tmp / "ps1.hash").read_text().split("\n")
            hb = (tmp / "ps1b.hash").read_text().split("\n")
        after = lambda lines: [l for l in lines if l.strip() and int(l.split()[0]) > a.save_at]
        ha, hb = after(ha), after(hb)
        if not hb or ha != hb:
            n = next((i for i, (x, y) in enumerate(zip(ha, hb)) if x != y), min(len(ha), len(hb)))
            print(f"DIFFERENT after {len(hb)} frames loaded (first difference at line {n}); player said:\n" + second.stderr[-600:])
            return 1
        print(f"deterministic: {len(hb)} frames after frame {a.save_at} are identical in a new process")
        return 0


if __name__ == "__main__":
    sys.exit(main())
