#!/usr/bin/env python3
"""Measures a recording of a game's sound: is it silent, does it clip, is it balanced, does it drop out.

    wav_analyze.py FILE.wav | --raw FILE.raw [--rate 44100] [--per-second] [--json] [--tone HZ]

--raw reads headerless signed 16-bit little endian stereo (what SDL's disk audio driver writes). For each file it reports the length, the
level per channel (RMS and peak in dBFS), the share of one-second windows that are silent, the share of clipped samples, the DC offset, the
left/right balance, the dominant frequency per second, and the dropouts: runs of exact zeros of at least 5 ms between two stretches of
signal (an underrun of the sound device, or a voice that stopped abruptly). --tone checks a test tone: the share of the energy within 2 % of HZ.
"""
import argparse
import json
import sys
import wave

import numpy as np

SILENT_DB = -70.0


def load(path, raw, rate):
    if raw:
        data = np.fromfile(path, dtype="<i2")
        return data[: len(data) // 2 * 2].reshape(-1, 2), rate
    with wave.open(path, "rb") as w:
        if w.getsampwidth() != 2:
            raise SystemExit("only 16-bit PCM is handled")
        ch = w.getnchannels()
        n = w.getnframes()
        data = np.frombuffer(w.readframes(n), dtype="<i2").reshape(-1, ch)
        if ch == 1:
            data = np.repeat(data, 2, axis=1)
        return data[:, :2], w.getframerate()


def db(x):
    return 20 * np.log10(max(x, 1e-9) / 32768.0)


def dominant(block, rate):
    mono = block.astype(np.float64).mean(axis=1)
    if not mono.any():
        return 0.0
    spec = np.abs(np.fft.rfft(mono * np.hanning(len(mono))))
    spec[0] = 0
    return float(np.argmax(spec) * rate / len(mono))


def dropouts(data, rate, min_ms=5, context_ms=20):
    """Starts (seconds) of runs of exact-zero frames of at least `min_ms` that have signal within `context_ms` on both sides."""
    zero = ~data.any(axis=1)
    out = []
    n = len(zero)
    min_len, ctx = int(rate * min_ms / 1000), int(rate * context_ms / 1000)
    edges = np.flatnonzero(np.diff(np.concatenate(([0], zero.view(np.int8), [0]))))
    for s, e in zip(edges[::2], edges[1::2]):
        if e - s >= min_len and s >= ctx and e + ctx <= n and data[s - ctx:s].any() and data[e:e + ctx].any():
            out.append(round(s / rate, 3))
    return out


def analyze(data, rate, tone=None):
    n = len(data)
    f = data.astype(np.float64)
    res = {"seconds": round(n / rate, 2), "rate": rate}
    if n == 0:
        res["empty"] = True
        return res
    rms = np.sqrt((f ** 2).mean(axis=0))
    res["rms_db"] = [round(db(v), 1) for v in rms]
    res["peak_db"] = [round(db(np.abs(f[:, c]).max()), 1) for c in range(2)]
    res["dc"] = [round(float(f[:, c].mean()), 1) for c in range(2)]
    res["clipped_share"] = round(float((np.abs(data) >= 32760).mean()), 6)
    res["lr_balance_db"] = round(db(rms[0]) - db(rms[1]), 1)
    secs = []
    for i in range(0, n - rate + 1, rate):
        b = f[i:i + rate]
        r = float(np.sqrt((b ** 2).mean()))
        secs.append({"t": i // rate, "rms_db": round(db(r), 1), "peak_db": round(db(np.abs(b).max()), 1), "dominant_hz": round(dominant(b, rate), 0),
                     "zero_share": round(float((~b.any(axis=1)).mean()), 3)})
    res["per_second"] = secs
    res["silent_seconds_share"] = round(sum(s["rms_db"] < SILENT_DB for s in secs) / len(secs), 3) if secs else None
    res["dropouts_at"] = dropouts(data, rate)
    if tone:
        mono = f.mean(axis=1)
        spec = np.abs(np.fft.rfft(mono * np.hanning(len(mono)))) ** 2
        freqs = np.fft.rfftfreq(len(mono), 1 / rate)
        band = (freqs > tone * 0.98) & (freqs < tone * 1.02)
        res["tone_energy_share"] = round(float(spec[band].sum() / max(spec[1:].sum(), 1e-9)), 4)
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("file")
    ap.add_argument("--raw", action="store_true")
    ap.add_argument("--rate", type=int, default=44100)
    ap.add_argument("--per-second", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--tone", type=float)
    ap.add_argument("--skip", type=float, default=0, help="seconds to skip at the start")
    ap.add_argument("--length", type=float, help="seconds to analyse")
    a = ap.parse_args()
    data, rate = load(a.file, a.raw, a.rate)
    data = data[int(a.skip * rate):]
    if a.length:
        data = data[:int(a.length * rate)]
    res = analyze(data, rate, a.tone)
    if a.json:
        json.dump(res, sys.stdout, indent=1)
        print()
        return
    per = res.pop("per_second", [])
    print(json.dumps(res, indent=1))
    if a.per_second:
        for s in per:
            print(f"{s['t']:4d}s rms {s['rms_db']:7.1f} dB  peak {s['peak_db']:7.1f} dB  dominant {s['dominant_hz']:7.0f} Hz  zeros {s['zero_share']:.3f}")


if __name__ == "__main__":
    main()
