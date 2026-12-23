#!/usr/bin/env python3
"""Runs a PSP release twice, as generated code and as `--interpret`, on the same scripted input, and compares the two: the picture hash of every
frame (`--hash-log`) and everything played (`--wav`, byte for byte).

    psp_equal.py --exe top_psp --disc GAME.iso [--replay replay.json] [--frames N] [--work DIR] [--wrap 'CMD ARGS'] [-- extra top_psp args]

The replay is a JSON file `{"frames": N, "args": ["--press", "1701:start:3", "--poke", ...]}`; `PspSession.replay_args()` (psp_session.py) makes the
`args` of a session. Without one the run is `--frames` frames with no input. Both engines charge the machine clock the same way (ps2recomp
docs/adr/0007), so any difference is a bug in one of them. Exit status: 0 identical, 1 different, 2 a run failed. `--wrap` puts a command line in front of
each run (for example `flock /var/tmp/heavy.lock nice -n19`). The memory stick of each run starts empty. The output files in --work are derived from the
game (pictures hashes, sound): never commit them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

RATE = 44100  # --wav is a 44.1 kHz stereo 16-bit file


def run_one(exe, disc, work, tag, interpret, frames, args, wrap, extra):
    ms = work / f"ms-{tag}"
    shutil.rmtree(ms, ignore_errors=True)
    ms.mkdir(parents=True)
    wav, hashes, err = work / f"{tag}.wav", work / f"{tag}.hash", work / f"{tag}.err"
    cmd = [*wrap, str(exe), "--disc", str(disc), "--ms-root", str(ms), "--frames", str(frames), "--hash-log", "--wav", str(wav), *args, *extra]
    if interpret:
        cmd.append("--interpret")
    with open(hashes, "w") as out, open(err, "w") as e:
        r = subprocess.run(cmd, stdout=out, stderr=e)
    if r.returncode != 0:
        raise RuntimeError(f"{tag}: exit status {r.returncode}, see {err}")
    return hashes, wav


def load_hashes(path):
    """Frame number to picture hash, from the lines of `--hash-log` (`<frame> <16 hex digits>`; other lines are the program's own output)."""
    out = {}
    for line in Path(path).read_text().splitlines():
        p = line.split()
        if len(p) == 2 and p[0].isdigit():
            out[int(p[0])] = p[1]
    return out


def first_difference(a, b, chunk=1 << 20):
    """Byte offset of the first difference between two files, or None."""
    with open(a, "rb") as x, open(b, "rb") as y:
        pos = 0
        while True:
            p, q = x.read(chunk), y.read(chunk)
            if p != q:
                n = min(len(p), len(q))
                i = next((i for i in range(n) if p[i] != q[i]), n)
                return pos + i
            if not p:
                return None
            pos += len(p)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def compare(gen_hashes, int_hashes, gen_wav, int_wav):
    g, i = load_hashes(gen_hashes), load_hashes(int_hashes)
    frames = sorted(set(g) | set(i))
    differ = [f for f in frames if g.get(f) != i.get(f)]
    off = first_difference(gen_wav, int_wav)
    return {
        "frames": len(frames),
        "picture_differences": len(differ),
        "first_picture_difference": differ[0] if differ else None,
        "wav_identical": off is None,
        "wav_first_difference_second": None if off is None else round(off / 4 / RATE, 3),
        "wav_bytes": [Path(gen_wav).stat().st_size, Path(int_wav).stat().st_size],
        "wav_sha256": sha256(gen_wav) if off is None else None,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--exe", required=True)
    ap.add_argument("--disc", required=True)
    ap.add_argument("--replay")
    ap.add_argument("--frames", type=int)
    ap.add_argument("--work", default=".")
    ap.add_argument("--wrap", default="", help="a command line put in front of each run (shell quoting, any platform)")
    ap.add_argument("extra", nargs="*", help="further arguments for both runs (after --)")
    a = ap.parse_args(argv)
    args, frames = [], 1000
    if a.replay:
        d = json.load(open(a.replay))
        args, frames = d["args"], d["frames"]
    frames = a.frames or frames
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    try:
        gen = run_one(a.exe, a.disc, work, "generated", False, frames, args, shlex.split(a.wrap), a.extra)
        itp = run_one(a.exe, a.disc, work, "interpreted", True, frames, args, shlex.split(a.wrap), a.extra)
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 2
    r = compare(gen[0], itp[0], gen[1], itp[1])
    print(json.dumps(r, indent=1))
    return 0 if r["picture_differences"] == 0 and r["wav_identical"] and r["frames"] == frames else 1


if __name__ == "__main__":
    sys.exit(main())
