#!/usr/bin/env python3
"""A reference run of the GBA release on an independent emulator: any libretro core of mGBA, driven by the same input scripts as `top-gba --script`.
It writes the picture every N frames (PNG) and the sound (WAV, at the rate the core reports: 65 536 Hz stereo for the mGBA libretro core, `top-gba --wav` writes 32 768 Hz), and compares them with the player's.

    gba_reference.py run CORE ROM SCRIPT --frames N [--dump-every K] [--dump-dir DIR] [--wav FILE] [--save FILE]
    gba_reference.py compare DIR_A DIR_B                       picture difference of the frame_NNNNNN.png files two directories share
    gba_reference.py audio A.wav B.wav [--start S --seconds D --start-b S --max-lag S --rate HZ]
                                                               two recordings at one rate: lag and its drift, levels, octave bands, spectrum, note onsets

CORE is `mgba_libretro.so` (RetroArch, or RetroDECK's `components/retroarch/rd_extras/cores`); nothing is installed or written next to the ROM.
`--save FILE` loads and stores the cartridge save through the core (the player's `.sav` is the same 8 KiB EEPROM image). The two emulators do not start
on the same frame (no BIOS animation here, other pacing): scripts that tap A every few frames, as `gba_scripts.py` writes, reach the same screens, and `compare`
reports how many pixels equal and the mean difference, per picture.
"""
from __future__ import annotations

import argparse
import ctypes as C
import struct
import sys
import wave
import zlib
from pathlib import Path

RETRO_ENVIRONMENT_GET_SYSTEM_DIRECTORY = 9
RETRO_ENVIRONMENT_SET_PIXEL_FORMAT = 10
RETRO_ENVIRONMENT_GET_VARIABLE = 15
RETRO_ENVIRONMENT_GET_VARIABLE_UPDATE = 17
RETRO_ENVIRONMENT_GET_SAVE_DIRECTORY = 31
RETRO_ENVIRONMENT_GET_LOG_INTERFACE = 27
RETRO_MEMORY_SAVE_RAM = 0
# retro_joypad ids: B Y Select Start Up Down Left Right A X L R
JOY = {0x1: 8, 0x2: 0, 0x4: 2, 0x8: 3, 0x10: 7, 0x20: 6, 0x40: 4, 0x80: 5, 0x100: 11, 0x200: 10}  # GBA key bit -> retro id


class GameInfo(C.Structure):
    _fields_ = [("path", C.c_char_p), ("data", C.c_void_p), ("size", C.c_size_t), ("meta", C.c_char_p)]


class AvInfo(C.Structure):
    _fields_ = [("base_width", C.c_uint), ("base_height", C.c_uint), ("max_width", C.c_uint), ("max_height", C.c_uint), ("aspect", C.c_float),
                ("fps", C.c_double), ("sample_rate", C.c_double)]


class Var(C.Structure):
    _fields_ = [("key", C.c_char_p), ("value", C.c_char_p)]


def parse_script(text: str):
    steps = []
    for line in text.splitlines():
        t = line.split("#")[0].split()
        if t:
            steps.append((int(t[0]), int(t[1], 16)))
    return sorted(steps)


def png(path: Path, w: int, h: int, rgb: bytes) -> None:
    raw = b"".join(b"\0" + rgb[y * w * 3 : (y + 1) * w * 3] for y in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b""))


class Core:
    def __init__(self, core: str, rom: str, save: str | None):
        self.lib = C.CDLL(core)
        self.keys = 0
        self.fmt = 0  # 0 = 0RGB1555, 1 = XRGB8888, 2 = RGB565
        self.frame = None  # (width, height, pitch, pixel format, bytes) of the last frame
        self.audio = bytearray()
        self.tmp = str(Path(save).resolve().parent if save else "/tmp")
        self.vars = {b"mgba_skip_bios": b"ON", b"mgba_use_bios": b"OFF", b"mgba_audio_low_pass_filter": b"disabled", b"mgba_frameskip": b"0"}
        self._keep = []
        ENV = C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p)
        VID = C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)
        AUD1 = C.CFUNCTYPE(None, C.c_int16, C.c_int16)
        AUDN = C.CFUNCTYPE(C.c_size_t, C.POINTER(C.c_int16), C.c_size_t)
        POLL = C.CFUNCTYPE(None)
        INP = C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)
        self._cbs = (ENV(self._env), VID(self._video), AUD1(self._audio1), AUDN(self._audio), POLL(lambda: None), INP(self._input))
        env, vid, a1, an, poll, inp = self._cbs
        self.lib.retro_set_environment(env)
        self.lib.retro_init()
        self.lib.retro_set_video_refresh(vid)
        self.lib.retro_set_audio_sample(a1)
        self.lib.retro_set_audio_sample_batch(an)
        self.lib.retro_set_input_poll(poll)
        self.lib.retro_set_input_state(inp)
        data = Path(rom).read_bytes()
        self.rom = C.create_string_buffer(data, len(data))
        info = GameInfo(str(rom).encode(), C.cast(self.rom, C.c_void_p), len(data), None)
        if not self.lib.retro_load_game(C.byref(info)):
            raise SystemExit(f"{core} refused {rom}")
        av = AvInfo()
        self.lib.retro_get_system_av_info(C.byref(av))
        self.av = av
        self.lib.retro_get_memory_data.restype = C.c_void_p
        self.lib.retro_get_memory_size.restype = C.c_size_t
        self.save = save
        if save and Path(save).exists():
            img = Path(save).read_bytes()
            n = self.lib.retro_get_memory_size(RETRO_MEMORY_SAVE_RAM)
            p = self.lib.retro_get_memory_data(RETRO_MEMORY_SAVE_RAM)
            if n and p:
                C.memmove(p, img[:n], min(n, len(img)))

    def _env(self, cmd, data):
        if cmd == RETRO_ENVIRONMENT_SET_PIXEL_FORMAT:
            self.fmt = C.cast(data, C.POINTER(C.c_int)).contents.value
            return True
        if cmd in (RETRO_ENVIRONMENT_GET_SYSTEM_DIRECTORY, RETRO_ENVIRONMENT_GET_SAVE_DIRECTORY):
            buf = C.create_string_buffer(self.tmp.encode())
            self._keep.append(buf)
            C.cast(data, C.POINTER(C.c_char_p)).contents.value = C.cast(buf, C.c_char_p).value
            self._keep.append(C.cast(data, C.POINTER(C.c_char_p)))
            return True
        if cmd == RETRO_ENVIRONMENT_GET_VARIABLE:
            v = C.cast(data, C.POINTER(Var)).contents
            val = self.vars.get(v.key)
            if val is None:
                return False
            self._keep.append(val)
            v.value = val
            return True
        if cmd == RETRO_ENVIRONMENT_GET_VARIABLE_UPDATE:
            C.cast(data, C.POINTER(C.c_bool)).contents.value = False
            return True
        return False

    def _video(self, data, w, h, pitch):
        if data:
            self.frame = (w, h, pitch, self.fmt, C.string_at(data, pitch * h))  # converted only when a picture is written

    def picture(self):
        """The last frame as (width, height, RGB bytes)."""
        import numpy as np

        w, h, pitch, fmt, raw = self.frame
        a = np.frombuffer(raw, np.uint8).reshape(h, pitch)
        if fmt == 1:
            px = a[:, : w * 4].reshape(h, w, 4)
            rgb = px[:, :, 2::-1]
        else:
            v = a[:, : w * 2].copy().view("<u2").reshape(h, w).astype(np.uint16)
            if fmt == 2:
                r, g, b = (v >> 11) & 31, (v >> 5) & 63, v & 31
                rgb = np.stack([r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2], axis=2)
            else:
                r, g, b = (v >> 10) & 31, (v >> 5) & 31, v & 31
                rgb = np.stack([r << 3 | r >> 2, g << 3 | g >> 2, b << 3 | b >> 2], axis=2)
        return w, h, np.ascontiguousarray(rgb.astype(np.uint8)).tobytes()

    def _audio1(self, left, right):
        self.audio += struct.pack("<hh", left, right)

    def _audio(self, data, frames):
        self.audio += C.string_at(data, frames * 4)
        return frames

    def _input(self, port, device, index, ident):
        if port or device != 1:
            return 0
        return int(any(self.keys & bit and ident == rid for bit, rid in JOY.items()))

    def run(self):
        self.lib.retro_run()

    def flush_save(self):
        if not self.save:
            return
        n = self.lib.retro_get_memory_size(RETRO_MEMORY_SAVE_RAM)
        p = self.lib.retro_get_memory_data(RETRO_MEMORY_SAVE_RAM)
        if n and p:
            Path(self.save).write_bytes(C.string_at(p, n))


def run(a) -> None:
    core = Core(a.core, a.rom, a.save)
    steps = parse_script(Path(a.script).read_text()) if a.script else []
    at, keys = 0, 0
    if a.dump_dir:
        Path(a.dump_dir).mkdir(parents=True, exist_ok=True)
    for f in range(1, a.frames + 1):
        while at < len(steps) and steps[at][0] <= f:
            keys = steps[at][1]
            at += 1
        core.keys = keys
        core.run()
        due = (f % a.dump_every == 0) if a.dump_every else f == a.frames
        if a.dump_dir and due and core.frame:
            w, h, rgb = core.picture()
            png(Path(a.dump_dir) / f"frame_{f:06d}.png", w, h, rgb)
    core.flush_save()
    if a.wav:
        with wave.open(a.wav, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(int(core.av.sample_rate))
            w.writeframes(bytes(core.audio))
    print(f"frames={a.frames} {core.av.base_width}x{core.av.base_height} {core.av.fps:.4f} fps {core.av.sample_rate:.0f} Hz, {len(core.audio) // 4} audio frames")


def read_png(path):
    from PIL import Image

    im = Image.open(path).convert("RGB")
    return im.size, im.tobytes()


def compare(a) -> None:
    import numpy as np

    da, db = Path(a.a), Path(a.b)
    names = sorted(p.name for p in da.glob("frame_*.png") if (db / p.name).exists())
    if not names:
        sys.exit("no frame_NNNNNN.png in common")
    worst = 0.0
    for n in names:
        (wa, ha), x = read_png(da / n)
        (wb, hb), y = read_png(db / n)
        if (wa, ha) != (wb, hb):
            print(f"{n}: sizes differ {wa}x{ha} / {wb}x{hb}")
            continue
        x = np.frombuffer(x, np.uint8).reshape(-1, 3).astype(int)
        y = np.frombuffer(y, np.uint8).reshape(-1, 3).astype(int)
        same = float((x == y).all(axis=1).mean())
        close = float((abs(x - y).max(axis=1) <= 8).mean())  # 5-bit colour expansion differs by up to 7
        worst = max(worst, 1 - close)
        print(f"{n}: {100 * same:6.2f} % pixels equal, {100 * close:6.2f} % within 8/255, mean difference {abs(x - y).mean():.2f}")
    print(f"worst picture: {100 * (1 - worst):.2f} % of pixels within 8/255")


def read_wav(path):
    """(mono float samples in -1..1, sample rate): the mean of the channels."""
    import numpy as np

    with wave.open(path) as w:
        raw = w.readframes(w.getnframes())
        return np.frombuffer(raw, "<i2").reshape(-1, w.getnchannels()).astype(float).mean(axis=1) / 32768, w.getframerate()


def resample(x, rate_in, rate_out):
    """Fourier resampling (drops what is above the lower Nyquist frequency, no aliasing); the length changes by rate_out / rate_in."""
    import numpy as np

    if rate_in == rate_out:
        return x
    n = int(round(len(x) * rate_out / rate_in))
    spec = np.fft.rfft(x)
    out = np.zeros(n // 2 + 1, complex)
    k = min(len(spec), len(out))
    out[:k] = spec[:k]
    return np.fft.irfft(out, n) * (n / len(x))


BANDS = ((31, 62), (62, 125), (125, 250), (250, 500), (500, 1000), (1000, 2000), (2000, 4000), (4000, 8000), (8000, 16000))  # octaves, Hz


def band_levels(x, rate):
    """Level of each octave band in dB relative to full scale, from the mean power spectrum of 4096-sample Hann slices."""
    import numpy as np

    n = 4096
    win = np.hanning(n)
    slices = [x[i : i + n] * win for i in range(0, len(x) - n, n // 2)]
    power = np.mean([abs(np.fft.rfft(v)) ** 2 for v in slices], axis=0) / (win**2).sum() / n * 4
    freq = np.fft.rfftfreq(n, 1 / rate)
    return [10 * np.log10(power[(freq >= lo) & (freq < hi)].sum() + 1e-18) for lo, hi in BANDS]


def onsets(x, rate, hop_ms=10):
    """Times (s) of note onsets: peaks of the positive change of the log energy of 23 ms slices every `hop_ms`, above the median plus 3 deviations."""
    import numpy as np

    hop = int(rate * hop_ms / 1000)
    n = int(rate * 0.023)
    e = np.array([np.log10((x[i : i + n] ** 2).mean() + 1e-10) for i in range(0, len(x) - n, hop)])
    d = np.maximum(np.diff(e, prepend=e[0]), 0)
    thr = np.median(d) + 3 * d.std()
    keep = [i for i in range(1, len(d) - 1) if d[i] > thr and d[i] >= d[i - 1] and d[i] > d[i + 1]]
    out, last = [], -1.0
    for i in keep:
        t = i * hop / rate
        if t - last > 0.06:  # one onset per 60 ms
            out.append(t)
            last = t
    return out


def best_lag(x, y, rate, max_s):
    """Lag (s) of y behind x that maximises their cross-correlation (+: y is later), searched within +-max_s, and the normalised peak."""
    import numpy as np

    m = len(x)
    c = np.fft.irfft(np.fft.rfft(x, 2 * m) * np.conj(np.fft.rfft(y[:m], 2 * m)))
    k = int(max_s * rate)
    c = np.concatenate([c[-k:], c[: k + 1]])
    i = int(np.argmax(c))
    return (k - i) / rate, float(c[i] / (np.linalg.norm(x) * np.linalg.norm(y[:m]) + 1e-12))


def audio_report(x, y, rate, max_lag=5.0, block_s=10.0):
    """Compare two mono recordings at one rate: levels, octave bands, slice-wise spectrum correlation, the lag of y behind x, how it drifts block
    by block, and how many note onsets of one have a partner in the other within 30 ms after the global lag. Returns the numbers as a dict."""
    import numpy as np

    out = {}
    lag, peak = best_lag(x, y, rate, max_lag)
    out["lag_ms"], out["lag_corr"] = lag * 1000, peak
    k = int(round(lag * rate))
    xa, ya = (x[: len(x) - k], y[k:]) if k >= 0 else (x[-k:], y[: len(y) + k])
    n = min(len(xa), len(ya))
    xa, ya = xa[:n], ya[:n]
    rms = lambda v: float(np.sqrt((v**2).mean()) + 1e-12)  # noqa: E731
    out["rms_db"] = (20 * np.log10(rms(xa)), 20 * np.log10(rms(ya)))
    out["peak"] = (float(abs(xa).max()), float(abs(ya).max()))
    blk = int(block_s * rate)
    diffs, lags = [], []
    for i in range(0, n - blk + 1, blk):
        a, b = xa[i : i + blk], ya[i : i + blk]
        if rms(a) > 1e-4 and rms(b) > 1e-4:
            diffs.append(20 * np.log10(rms(a) / rms(b)))
            lags.append(best_lag(a, b, rate, 0.5)[0] * 1000)
    out["block_level_diff_db"] = diffs
    out["block_lag_ms"] = lags
    bx, by = band_levels(xa, rate), band_levels(ya, rate)
    out["bands"] = [(lo, hi, float(u), float(v)) for (lo, hi), u, v in zip(BANDS, bx, by)]
    seg = rate // 2
    cors = []
    for i in range(0, n - seg, seg):
        sx = abs(np.fft.rfft(xa[i : i + seg] * np.hanning(seg)))
        sy = abs(np.fft.rfft(ya[i : i + seg] * np.hanning(seg)))
        if sx.std() > 1e-6 and sy.std() > 1e-6:
            cors.append(float(np.corrcoef(sx[: seg // 4], sy[: seg // 4])[0, 1]))
    out["spectrum_corr"] = cors
    ox, oy = np.array(onsets(xa, rate)), np.array(onsets(ya, rate))
    out["onsets"] = (len(ox), len(oy))
    if len(ox) and len(oy):
        d = np.array([abs(oy - t).min() for t in ox])
        e = np.array([abs(ox - t).min() for t in oy])
        out["onset_match"] = (float((d <= 0.03).mean()), float((e <= 0.03).mean()))
        out["onset_dt_ms"] = (float(np.median(d) * 1000), float(np.percentile(d, 90) * 1000))
    return out


def audio(a) -> None:
    import numpy as np

    x, ra = read_wav(a.a)
    y, rb = read_wav(a.b)
    rate = a.rate or min(ra, rb)
    # the slice [start, start + seconds) of each file, in its own seconds (B may start later than A: --start-b)
    sa, sb = a.start, a.start if a.start_b is None else a.start_b
    ln = a.seconds
    x = x[int(sa * ra) : int((sa + ln) * ra) if ln else None]
    y = y[int(sb * rb) : int((sb + ln + a.max_lag) * rb) if ln else None]
    x, y = resample(x, ra, rate), resample(y, rb, rate)
    r = audio_report(x, y, rate, a.max_lag)
    print(f"common rate {rate} Hz (A {ra} Hz, B {rb} Hz), {len(x) / rate:.1f} s of A against B from {sb:.1f} s")
    print(f"best lag of B behind A: {r['lag_ms']:.1f} ms (normalised correlation {r['lag_corr']:.3f}); per {10:.0f} s block, the lag within +-0.5 s: "
          + ", ".join(f"{v:.0f}" for v in r["block_lag_ms"]) + " ms")
    print(f"RMS {r['rms_db'][0]:.1f} / {r['rms_db'][1]:.1f} dBFS, peak {r['peak'][0]:.2f} / {r['peak'][1]:.2f}; per block A minus B: "
          + ", ".join(f"{v:+.1f}" for v in r["block_level_diff_db"]) + " dB")
    print("octave band level A / B (dB re full scale): " + ", ".join(f"{lo}-{hi} Hz {u:.0f}/{v:.0f}" for lo, hi, u, v in r["bands"]))
    c = r["spectrum_corr"]
    if c:
        print(f"spectrum correlation per 0.5 s slice: median {np.median(c):.3f}, 10th percentile {np.percentile(c, 10):.3f}, min {min(c):.3f} ({len(c)} slices)")
    if "onset_match" in r:
        print(f"note onsets A / B: {r['onsets'][0]} / {r['onsets'][1]}; with a partner within 30 ms: {100 * r['onset_match'][0]:.0f} % of A, {100 * r['onset_match'][1]:.0f} % of B; "
              f"distance to the nearest onset of the other: median {r['onset_dt_ms'][0]:.0f} ms, 90th percentile {r['onset_dt_ms'][1]:.0f} ms")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("core")
    p.add_argument("rom")
    p.add_argument("script", nargs="?")
    p.add_argument("--frames", type=int, required=True)
    p.add_argument("--dump-every", type=int)
    p.add_argument("--dump-dir")
    p.add_argument("--wav")
    p.add_argument("--save")
    p = sub.add_parser("compare")
    p.add_argument("a")
    p.add_argument("b")
    p = sub.add_parser("audio")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--seconds", type=float, help="length of the slice of A compared (default: all)")
    p.add_argument("--start", type=float, default=0.0, help="start of the slice in A, seconds (frame / 59.7275)")
    p.add_argument("--start-b", type=float, help="start of the search in B (default --start): B may be ahead or behind by a few seconds")
    p.add_argument("--max-lag", type=float, default=5.0, help="largest lag of B behind A looked for, seconds")
    p.add_argument("--rate", type=int, help="common sample rate (default: the lower of the two)")
    a = ap.parse_args(argv)
    {"run": run, "compare": compare, "audio": audio}[a.cmd](a)


if __name__ == "__main__":
    main()
