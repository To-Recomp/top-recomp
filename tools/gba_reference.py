#!/usr/bin/env python3
"""A reference run of the GBA release on an independent emulator: any libretro core of mGBA, driven by the same input scripts as `top-gba --script`.
It writes the picture every N frames (PNG) and the sound (WAV, 32 768 Hz stereo like `top-gba --wav`), and compares them with the player's.

    gba_reference.py run CORE ROM SCRIPT --frames N [--dump-every K] [--dump-dir DIR] [--wav FILE] [--save FILE]
    gba_reference.py compare DIR_A DIR_B                       picture difference of the frame_NNNNNN.png files two directories share
    gba_reference.py audio A.wav B.wav [--seconds S]           level, spectrum and best-lag correlation of two recordings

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
    import numpy as np

    with wave.open(path) as w:
        raw = w.readframes(w.getnframes())
        return np.frombuffer(raw, "<i2").reshape(-1, w.getnchannels()).astype(float).mean(axis=1) / 32768, w.getframerate()


def audio(a) -> None:
    import numpy as np

    x, ra = read_wav(a.a)
    y, rb = read_wav(a.b)
    n = int(a.seconds * ra) if a.seconds else min(len(x), len(y))
    x, y = x[:n], y[:n]
    rms = lambda v: float(np.sqrt((v**2).mean()) + 1e-12)  # noqa: E731
    print(f"rate {ra}/{rb}, {len(x) / ra:.1f} s / {len(y) / rb:.1f} s; RMS {20 * np.log10(rms(x)):.1f} / {20 * np.log10(rms(y)):.1f} dBFS; peak {abs(x).max():.2f} / {abs(y).max():.2f}")
    seg = ra // 2  # half-second slices: magnitude spectra correlation (phase and exact start do not matter), and the best lag of the waveform within +-1 s
    cors = []
    for i in range(0, min(len(x), len(y)) - seg, seg):
        sx = abs(np.fft.rfft(x[i : i + seg] * np.hanning(seg)))
        sy = abs(np.fft.rfft(y[i : i + seg] * np.hanning(seg)))
        if sx.std() > 1e-6 and sy.std() > 1e-6:
            cors.append(float(np.corrcoef(sx[: seg // 4], sy[: seg // 4])[0, 1]))
    if cors:
        print(f"spectrum correlation per 0.5 s slice: median {np.median(cors):.3f}, min {min(cors):.3f}, 10th percentile {np.percentile(cors, 10):.3f} ({len(cors)} slices)")
    m = min(len(x), len(y), ra * 20)
    c = np.fft.irfft(np.fft.rfft(x[:m], 2 * m) * np.conj(np.fft.rfft(y[:m], 2 * m)))
    lag = int(np.argmax(np.concatenate([c[-ra:], c[: ra + 1]]))) - ra
    peak = float(c.max() / (np.linalg.norm(x[:m]) * np.linalg.norm(y[:m]) + 1e-12))
    print(f"best lag of the first {m / ra:.0f} s: {lag / ra * 1000:.1f} ms, normalised correlation {peak:.3f}")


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
    p.add_argument("--seconds", type=float)
    a = ap.parse_args(argv)
    {"run": run, "compare": compare, "audio": audio}[a.cmd](a)


if __name__ == "__main__":
    main()
