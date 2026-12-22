#!/usr/bin/env python3
"""Measures how far the sound of a PlayStation movie runs from its picture in a headless run of `top_ps1`.

    ps1_avsync.py measure DISC.cue --wav OUT.wav --shots DIR --hash-log HASH.log [--file DAT/MOVIE.BIN] [--start-sector 0]
                          [--shot-name 's{}.png'] [--seconds 40] [--crop 8,40,312,200] [--fps 15] [--json]
    ps1_avsync.py extract DISC.cue OUT.str [--file DAT/MOVIE.BIN] [--start-sector 0] [--sectors 9000]

The run that is measured is `top_ps1 --disc DISC.cue --no-window --wav OUT.wav --shot-every 1:DIR/s --hash-log HASH.log --frames N` with
no input (the opening movie plays by itself). `measure` takes the movie's raw sectors from the disc (an XA/STR stream the game's own
player consumes), decodes them with FFmpeg (`-f psxstr`: the reference picture and sound, whose presentation times are 0 for the first
sound sample and (k - 1) / fps for picture k, which is how the stream is meant to be played) and finds in the run:

  * when the sound started: the lag at which the reference sound (3 s windows every 10 s) best matches the recording (normalised
    cross-correlation), per window, so a drift shows;
  * when each picture k became visible: the recorded pictures are compared with the reference pictures (inside --crop, the area the
    game draws the movie to), in increasing order of k. A picture is visible from the start of the emulated frame it first shows in.

skew(k) = (time picture k became visible) - (time the sound started + (k - 1) / fps): positive when the picture is late against the sound. Times are emulated
(the hash log's cycle counts at 33 868 800 cycles per second, the recording's sample numbers at 44 100 Hz), so the numbers do not depend on how fast
the host ran. The resolution of the picture side is one video frame (16.7 ms); the sound side is sub-millisecond. Nothing it writes may be
committed: the pictures and the recording are derived from the game. Needs numpy, Pillow and ffmpeg.
"""
from __future__ import annotations

import argparse
import json
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

CPU_HZ = 33868800
RATE = 44100
SECTOR = 2352


# ------------------------------------------------------------------------------------------------------------------ audio

def to_mono(data: np.ndarray) -> np.ndarray:
    m = data.astype(np.float64)
    return m.mean(axis=1) if m.ndim == 2 else m


def xcorr_lag(ref: np.ndarray, sig: np.ndarray, rate: int, lo: float, hi: float) -> tuple[float, float]:
    """Seconds at which `ref` (mono) best matches `sig` (mono), looked for in [lo, hi] seconds, and the normalised correlation there.

    The score at lag L is sum(ref[i] * sig[L + i]) over the length of ref divided by the energies of both, so a gain does not matter.
    """
    n = len(ref)
    a, b = max(0, int(lo * rate)), min(len(sig) - n, int(hi * rate))
    if b < a:
        return float("nan"), 0.0
    seg = sig[a : b + n]
    size = 1 << (len(seg) + n).bit_length()
    corr = np.fft.irfft(np.fft.rfft(seg, size) * np.conj(np.fft.rfft(ref, size)), size)[: b - a + 1]
    # energy of the signal under the window at each lag
    c2 = np.concatenate(([0.0], np.cumsum(seg * seg)))
    energy = c2[n : n + b - a + 1] - c2[: b - a + 1]
    score = corr / np.sqrt(np.maximum(energy, 1e-9) * max(float(ref @ ref), 1e-9))
    i = int(np.argmax(score))
    return (a + i) / rate, float(score[i])


def sound_start(ref: np.ndarray, sig: np.ndarray, rate: int, window: float = 3.0, step: float = 10.0, search: float = 40.0) -> list[dict]:
    """Per window of the reference: where the reference's t = 0 falls in the recording (lag minus the window's own offset), and how well it matched."""
    out: list[dict] = []
    n = int(window * rate)
    expected = None
    for start in np.arange(0.0, len(ref) / rate - window, step):
        i = int(start * rate)
        w = ref[i : i + n]
        if not w.any():
            continue
        lo, hi = (0.0, search) if expected is None else (max(0.0, expected + start - 0.5), expected + start + 0.5)
        lag, score = xcorr_lag(w, sig, rate, lo, hi)
        if score < 0.3:  # nothing there (silence, other sound): do not let it steer the search
            continue
        t0 = lag - start
        if expected is None:
            expected = t0
        out.append({"ref_s": round(float(start), 2), "start_s": round(t0, 4), "match": round(score, 3)})
    return out


# ------------------------------------------------------------------------------------------------------------------ picture

def thumb(img: np.ndarray, cell: int = 8) -> np.ndarray:
    """A small float vector for an (h, w, 3) picture: the mean of cell x cell blocks."""
    h, w = img.shape[0] // cell * cell, img.shape[1] // cell * cell
    return img[:h, :w].astype(np.float32).reshape(h // cell, cell, w // cell, cell, 3).mean(axis=(1, 3)).ravel()


def match_pictures(ref: np.ndarray, shots: list[np.ndarray], reach: int = 6, tolerance: float = 10.0) -> list[int | None]:
    """For each recorded picture (a thumb vector) the index of the reference picture it shows, or None when it is not one of them.

    `ref` is (K, D). Pictures are shown in order, so once one has matched, the next is looked for among the current reference and the
    next `reach` ones. Without a current match (the start, or after a picture that matched nothing) it is looked for among all of them,
    and accepted only when it is clearly that one: close to it, and at least four times as far from every reference that is not next to it.
    """
    res: list[int | None] = []
    cur: int | None = None
    for v in shots:
        k = None
        if cur is not None:
            lo, hi = cur, min(len(ref), cur + reach + 1)
            d = ((ref[lo:hi] - v) ** 2).mean(axis=1)
            j = int(np.argmin(d))
            if d[j] < tolerance:
                k = lo + j
        if k is None:
            d = ((ref - v) ** 2).mean(axis=1)
            j = int(np.argmin(d))
            far = np.ones(len(d), bool)
            far[max(0, j - 2) : j + 3] = False
            if d[j] < tolerance and (not far.any() or d[far].min() > 4 * max(d[j], 1.0)):
                k = j
        res.append(k)
        cur = k
    return res


def first_visible(matches: list[int | None], times: list[float]) -> dict[int, float]:
    """The time each reference picture is first seen: the first recording whose match is that picture."""
    seen: dict[int, float] = {}
    for k, t in zip(matches, times):
        if k is not None and k not in seen:
            seen[k] = t
    return seen


def skew_report(visible: dict[int, float], expected: dict[int, float]) -> dict:
    """skew(k) = visible[k] - expected[k] for the pictures in both; statistics in milliseconds and the drift per minute."""
    ks = np.array(sorted(set(visible) & set(expected)))
    if len(ks) < 2:
        return {"pictures": int(len(ks))}
    t = np.array([expected[int(k)] for k in ks])
    skew = np.array([visible[int(k)] - expected[int(k)] for k in ks]) * 1000.0
    slope = np.polyfit(t, skew, 1)[0] * 60.0
    return {"pictures": int(len(ks)), "first": int(ks[0]), "last": int(ks[-1]), "median_ms": round(float(np.median(skew)), 1),
            "min_ms": round(float(skew.min()), 1), "max_ms": round(float(skew.max()), 1), "drift_ms_per_min": round(float(slope), 2)}


def movie_sectors(raw: bytes) -> int:
    """How many sectors the first movie of a raw sector stream has: up to where the picture numbers start again."""
    prev = 0
    for i in range(len(raw) // SECTOR):
        s = raw[i * SECTOR : (i + 1) * SECTOR]
        if s[18] & 4:
            continue
        magic, chunk, chunks, frame = struct.unpack_from("<IHHI", s, 24)
        if magic == 0x80010160:
            if frame < prev:
                return i
            prev = frame
    return len(raw) // SECTOR


def stream_layout(raw: bytes) -> tuple[dict[int, int], list[int]]:
    """From raw 2352-byte sectors: the index of the sector that completes each picture (0-based picture number -> sector), and the sectors that carry sound."""
    last: dict[int, int] = {}
    audio: list[int] = []
    for i in range(len(raw) // SECTOR):
        s = raw[i * SECTOR : (i + 1) * SECTOR]
        if s[18] & 4:  # submode: audio
            audio.append(i)
            continue
        magic, chunk, chunks, frame = struct.unpack_from("<IHHI", s, 24)
        if magic == 0x80010160:
            last[frame - 1] = i
    return last, audio


# ------------------------------------------------------------------------------------------------------------------ disc and ffmpeg

def raw_sectors(disc: Path, name: str, start: int, count: int) -> bytes:
    from dump_identify import Iso9660
    from ps1_unpack import disc_image

    img = disc_image(disc)
    loc = Iso9660(img).find(name)
    if loc is None:
        raise SystemExit(f"{name} is not on the disc")
    first, size = loc
    count = min(count, (size + 2047) // 2048 - start)
    with img.open("rb") as f:
        f.seek((first + start) * SECTOR)
        return f.read(count * SECTOR)


def ffmpeg_pictures(str_path: Path, seconds: float, fps: float, size: tuple[int, int]) -> np.ndarray:
    w, h = size
    cmd = ["ffmpeg", "-v", "error", "-f", "psxstr", "-i", str(str_path), "-frames:v", str(int(seconds * fps) + 2), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    raw = subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    n = len(raw) // (w * h * 3)
    return np.frombuffer(raw[: n * w * h * 3], np.uint8).reshape(n, h, w, 3)


def ffmpeg_sound(str_path: Path, seconds: float) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-f", "psxstr", "-i", str(str_path), "-vn", "-t", str(seconds), "-ac", "2", "-ar", str(RATE), "-f", "s16le", "-"]
    raw = subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    return np.frombuffer(raw[: len(raw) // 4 * 4], "<i2").reshape(-1, 2)


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        if w.getframerate() != RATE or w.getsampwidth() != 2:
            raise SystemExit(f"{path}: expected 16-bit {RATE} Hz")
        d = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, w.getnchannels())
    return d if d.shape[1] == 2 else np.repeat(d, 2, axis=1)


def frame_times(hash_log: Path) -> list[float]:
    """The emulated time at the end of each frame (index 0 is frame 1), from the cycle counts of a --hash-log file."""
    out = []
    for line in hash_log.read_text().splitlines():
        for w in line.split():
            if w.startswith("cycles="):
                out.append(int(w[7:]) / CPU_HZ)
    return out


def measure(a: argparse.Namespace) -> dict:
    from PIL import Image

    str_path = Path(a.work or ".") / "movie.str"
    raw = raw_sectors(Path(a.disc), a.file, a.start_sector, int(a.seconds * 150 * 1.1) + 300)
    str_path.write_bytes(raw[: movie_sectors(raw) * SECTOR])
    ref_pics = ffmpeg_pictures(str_path, a.seconds, a.fps, (304, 160))
    ref_sound = to_mono(ffmpeg_sound(str_path, a.seconds))
    sig = to_mono(read_wav(Path(a.wav)))
    starts = sound_start(ref_sound, sig, RATE)
    if not starts:
        raise SystemExit("the reference sound is not in the recording")
    t0 = float(np.median([s["start_s"] for s in starts]))

    x0, y0, x1, y1 = (int(v) for v in a.crop.split(","))
    times = frame_times(Path(a.hash_log))
    refv = np.stack([thumb(p) for p in ref_pics])
    shots, stamps, prev = [], [], None
    for t in range(1, len(times) + 1):
        p = Path(a.shots) / a.shot_name.format(t)
        if not p.exists():
            continue
        im = np.asarray(Image.open(p).convert("RGB"))[y0:y1, x0:x1]
        if im.shape[:2] != (y1 - y0, x1 - x0):
            continue
        v = thumb(im)
        if prev is not None and float(((v - prev) ** 2).mean()) < 0.05:
            continue  # the same picture still: not a new one
        prev = v
        shots.append(v)
        stamps.append(times[t - 2] if t >= 2 else 0.0)  # visible from the start of frame t
    visible = first_visible(match_pictures(refv, shots), stamps)
    last, audio = stream_layout(str_path.read_bytes())
    # By presentation time: picture k is due k / fps after the first sound sample.
    pts = {k: t0 + k / a.fps for k in visible}
    # By position on the disc: the sound is played the same time after its sector arrived whatever the sector; a picture that was
    # displayed later (relative to its last sector) than that is late against the sound. First sound sector arrives at (audio[0] + 1) / 150.
    disc = {k: t0 + (last[k] + 1 - (audio[0] + 1)) / 150.0 for k in visible if k in last}
    return {"sound_start": starts, "sound_t0_s": round(t0, 4), "sound_start_spread_ms": round((max(s["start_s"] for s in starts) - min(s["start_s"] for s in starts)) * 1000, 2),
            "pictures_seen": len(shots), "pictures_matched": len(visible),
            "skew_against_presentation_time": skew_report(visible, pts), "skew_against_disc_position": skew_report(visible, disc)}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("disc")
    e.add_argument("out")
    e.add_argument("--file", default="DAT/MOVIE.BIN")
    e.add_argument("--start-sector", type=int, default=0)
    e.add_argument("--sectors", type=int, default=9000)
    m = sub.add_parser("measure")
    m.add_argument("disc")
    m.add_argument("--wav", required=True)
    m.add_argument("--shots", required=True)
    m.add_argument("--hash-log", required=True)
    m.add_argument("--file", default="DAT/MOVIE.BIN")
    m.add_argument("--start-sector", type=int, default=0)
    m.add_argument("--shot-name", default="s{}.png")
    m.add_argument("--seconds", type=float, default=40.0)
    m.add_argument("--crop", default="8,40,312,200")
    m.add_argument("--fps", type=float, default=15.0)
    m.add_argument("--work", help="directory for the extracted stream (default: the current one)")
    m.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if shutil.which("ffmpeg") is None:
        raise SystemExit("ffmpeg is needed")
    if a.cmd == "extract":
        Path(a.out).write_bytes(raw_sectors(Path(a.disc), a.file, a.start_sector, a.sectors))
        return 0
    r = measure(a)
    if a.json:
        json.dump(r, sys.stdout, indent=1)
        print()
    else:
        print(f"sound starts at {r['sound_t0_s']:.4f} s (windows differ by {r['sound_start_spread_ms']} ms over {len(r['sound_start'])} windows)")
        print(f"{r['pictures_matched']} of {r['pictures_seen']} recorded pictures matched to reference pictures")
        for key in ("skew_against_presentation_time", "skew_against_disc_position"):
            print(f"{key} (positive: picture late): " + ", ".join(f"{k} {v}" for k, v in r[key].items()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
