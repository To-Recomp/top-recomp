"""Helpers to drive and measure a windowed player from this machine: X11 window lookup, key injection (xdotool), a virtual
gamepad (/dev/uinput), screenshots, audio capture from a PipeWire sink and WAV analysis.

Used by `window_test.py`; importable on its own. Needs xdotool, ImageMagick `import`, python3-evdev, numpy; capture needs
`pw-record`/`pactl`. The owner's desktop is in use: windows are short-lived, one at a time, only the recorded PID is killed.
"""
import os
import re
import signal
import subprocess
import time
import wave

import numpy as np


# ---- windows -----------------------------------------------------------------------------------------------------

def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw).stdout


def find_window(pid, timeout=60.0):
    """X11 window id of process `pid` (waits for it to appear)."""
    end = time.time() + timeout
    while time.time() < end:
        r = subprocess.run(["xdotool", "search", "--pid", str(pid)], capture_output=True, text=True)
        ids = [i for i in r.stdout.split() if i]
        if ids:
            return ids[-1]
        time.sleep(0.2)
    raise TimeoutError(f"no window for pid {pid}")


def geometry(win):
    """(width, height) of window `win` in pixels."""
    out = run(["xdotool", "getwindowgeometry", "--shell", win])
    v = dict(re.findall(r"(\w+)=(\d+)", out))
    return int(v["WIDTH"]), int(v["HEIGHT"])


def screenshot(win, path):
    run(["import", "-window", win, path])
    return path


def read_png(path):
    from PIL import Image
    return np.asarray(Image.open(path).convert("RGB"))


def key(win, name, hold=0.12):
    """Press and release `name` (xdotool key name) in window `win`: keydown, wait, keyup (so the game sees it for several frames).

    The window is focused first (the player only takes key events while it has the input focus).
    """
    subprocess.run(["xdotool", "windowfocus", win], capture_output=True)
    run(["xdotool", "keydown", "--window", win, name])
    time.sleep(hold)
    run(["xdotool", "keyup", "--window", win, name])
    time.sleep(0.05)


def terminate(proc, timeout=10.0):
    """Close politely (SIGTERM is not a window close); returns the exit code, killing only `proc` as a last resort."""
    try:
        return proc.wait(timeout)
    except subprocess.TimeoutExpired:
        proc.send_signal(signal.SIGKILL)
        return proc.wait()


def close_window(win):
    """Ask the window manager to close the window (what the close button does: _NET_CLOSE_WINDOW)."""
    run(["xdotool", "windowquit", win])


def cpu_seconds(pid):
    """Process CPU time (user+system) in seconds."""
    f = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
    return (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")


# ---- virtual gamepad -----------------------------------------------------------------------------------------------

class VirtualPad:
    """An Xbox-360-like pad created through /dev/uinput (vendor 045e product 028e, so gilrs applies its stock mapping).

    Buttons: south east west north tl tr select start; `hat(x, y)` sets the D-pad (-1/0/1); `stick(x, y)` the left stick (-1..1).
    """
    BUTTONS = dict(south="BTN_SOUTH", east="BTN_EAST", north="BTN_NORTH", west="BTN_WEST", tl="BTN_TL", tr="BTN_TR",
                   select="BTN_SELECT", start="BTN_START", mode="BTN_MODE")

    def __init__(self, name="Microsoft X-Box 360 pad"):
        from evdev import AbsInfo, UInput, ecodes as e
        self.e = e
        caps = {
            e.EV_KEY: [getattr(e, b) for b in self.BUTTONS.values()] + [e.BTN_THUMBL, e.BTN_THUMBR],
            e.EV_ABS: [
                (e.ABS_X, AbsInfo(0, -32768, 32767, 16, 128, 0)), (e.ABS_Y, AbsInfo(0, -32768, 32767, 16, 128, 0)),
                (e.ABS_Z, AbsInfo(0, 0, 255, 0, 0, 0)),
                (e.ABS_RX, AbsInfo(0, -32768, 32767, 16, 128, 0)), (e.ABS_RY, AbsInfo(0, -32768, 32767, 16, 128, 0)),
                (e.ABS_RZ, AbsInfo(0, 0, 255, 0, 0, 0)),
                (e.ABS_HAT0X, AbsInfo(0, -1, 1, 0, 0, 0)), (e.ABS_HAT0Y, AbsInfo(0, -1, 1, 0, 0, 0)),
            ],
        }
        self.ui = UInput(caps, name=name, vendor=0x045E, product=0x028E, version=0x0110, bustype=e.BUS_USB)
        time.sleep(1.0)  # let udev tag the node and the player's gilrs see it

    def press(self, name, down=True):
        self.ui.write(self.e.EV_KEY, getattr(self.e, self.BUTTONS[name]), 1 if down else 0)
        self.ui.syn()

    def tap(self, name, hold=0.12):
        self.press(name, True)
        time.sleep(hold)
        self.press(name, False)
        time.sleep(0.05)

    def hat(self, x, y):
        self.ui.write(self.e.EV_ABS, self.e.ABS_HAT0X, x)
        self.ui.write(self.e.EV_ABS, self.e.ABS_HAT0Y, y)
        self.ui.syn()

    def hat_tap(self, x, y, hold=0.12):
        self.hat(x, y)
        time.sleep(hold)
        self.hat(0, 0)
        time.sleep(0.05)

    def stick(self, x, y):
        self.ui.write(self.e.EV_ABS, self.e.ABS_X, int(x * 32767))
        self.ui.write(self.e.EV_ABS, self.e.ABS_Y, int(y * 32767))
        self.ui.syn()

    def close(self):
        self.ui.close()


# ---- audio capture --------------------------------------------------------------------------------------------------

class NullSink:
    """A PipeWire null sink so test audio never reaches the owner's speakers; the player is pointed at it with PIPEWIRE_NODE."""

    def __init__(self, name="top_test_sink"):
        self.name = name
        self.module = run(["pactl", "load-module", "module-null-sink", f"sink_name={name}",
                           f"sink_properties=device.description={name}", "rate=48000", "channels=2"]).strip()

    def env(self):
        return {"PIPEWIRE_NODE": self.name, "PULSE_SINK": self.name}

    def record(self, path):
        """Start recording the sink's monitor to `path` (48 kHz stereo s16 WAV); returns the Popen (stop with `stop_record`)."""
        return subprocess.Popen(["pw-record", "--target", self.name, "-P", "stream.capture.sink=true",
                                 "--rate", "48000", "--channels", "2", "--format", "s16", path],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def close(self):
        subprocess.run(["pactl", "unload-module", self.module], capture_output=True)


def stop_record(p):
    p.send_signal(signal.SIGINT)
    p.wait(10)


# ---- WAV analysis ---------------------------------------------------------------------------------------------------

def read_wav(path):
    """(rate, float array shape (n, ch) in -1..1)."""
    with wave.open(path) as w:
        n, ch, rate, width = w.getnframes(), w.getnchannels(), w.getframerate(), w.getsampwidth()
        raw = w.readframes(n)
    if width != 2:
        raise ValueError(f"{path}: {width * 8}-bit WAV unsupported")
    return rate, np.frombuffer(raw, dtype="<i2").reshape(-1, ch).astype(np.float64) / 32768.0


def rms_per_second(x, rate):
    n = len(x) // rate
    return [float(np.sqrt(np.mean(x[i * rate:(i + 1) * rate] ** 2))) for i in range(n)]


def trim_silence(x, thresh=1e-4):
    """Drop leading and trailing frames whose both channels are below `thresh`."""
    loud = np.nonzero(np.max(np.abs(x), axis=1) > thresh)[0]
    return x[loud[0]:loud[-1] + 1] if len(loud) else x[:0]


def dominant_freqs(x, rate, count=5, floor_hz=40.0):
    """The `count` strongest spectral peaks (Hz) of the mono mix, windowed FFT over the whole signal."""
    m = x.mean(axis=1) if x.ndim > 1 else x
    spec = np.abs(np.fft.rfft(m * np.hanning(len(m))))
    f = np.fft.rfftfreq(len(m), 1.0 / rate)
    spec[f < floor_hz] = 0
    peaks = []
    for i in np.argsort(spec)[::-1]:
        if all(abs(f[i] - p) > 15 for p in peaks):
            peaks.append(float(f[i]))
        if len(peaks) == count:
            break
    return peaks


def zero_runs(x, min_len=8, thresh=1e-5):
    """Lengths of runs of at least `min_len` consecutive frames that are exactly (near) silent inside the signal."""
    z = np.max(np.abs(x), axis=1) <= thresh
    runs, n = [], 0
    for v in z:
        if v:
            n += 1
        else:
            if n >= min_len:
                runs.append(n)
            n = 0
    return runs


def discontinuities(x, factor=12.0, floor=0.08):
    """Frame indices where the mono signal jumps by far more than its typical step (clicks): |dx| > factor * median(|dx|) and > floor."""
    m = x.mean(axis=1)
    d = np.abs(np.diff(m))
    lim = max(floor, factor * float(np.median(d) + 1e-9))
    return np.nonzero(d > lim)[0].tolist()


def best_lag(ref, got, rate, max_s=3.0):
    """Lag (seconds, >0: `got` starts later) of the best cross-correlation between two mono signals of the same rate."""
    n = min(len(ref), len(got), int(rate * 20))
    a, b = ref[:n] - ref[:n].mean(), got[:n] - got[:n].mean()
    size = 1 << (2 * n - 1).bit_length()
    c = np.fft.irfft(np.fft.rfft(b, size) * np.conj(np.fft.rfft(a, size)), size)
    m = int(max_s * rate)
    c = np.concatenate([c[-m:], c[:m + 1]])
    return (int(np.argmax(c)) - m) / rate


def resample_to(x, src, dst):
    """Linear resample (n, ch) from `src` to `dst` Hz."""
    n = int(len(x) * dst / src)
    t = np.arange(n) * src / dst
    i = np.minimum(t.astype(int), len(x) - 2)
    fr = (t - i)[:, None]
    return x[i] * (1 - fr) + x[i + 1] * fr


def dropouts(ref, dev, rate, win_ms=2.5, ref_floor=0.02, ratio=0.2):
    """Count windows where the aligned reference is audible but the device output is (nearly) silent in the window and both
    neighbours (a few ms of misalignment at a note onset is not a dropout): lost audio of about 3 x `win_ms` or more."""
    n = int(rate * win_ms / 1000)
    L = min(len(ref), len(dev)) // n * n
    r = np.sqrt((ref[:L].mean(axis=1).reshape(-1, n) ** 2).mean(axis=1))
    d = np.sqrt((dev[:L].mean(axis=1).reshape(-1, n) ** 2).mean(axis=1))
    near = np.maximum(d, np.maximum(np.roll(d, 1), np.roll(d, -1)))
    return int(np.sum((r > ref_floor) & (near < ratio * r)))


def residual_clicks(ref, dev, rate, win_ms=2.0, factor=6.0):
    """Count windows where the device output has far more high-frequency energy (first difference) than the reference."""
    n = int(rate * win_ms / 1000)
    L = min(len(ref), len(dev)) // n * n
    a = np.abs(np.diff(ref[:L].mean(axis=1), prepend=0)).reshape(-1, n).max(axis=1)
    b = np.abs(np.diff(dev[:L].mean(axis=1), prepend=0)).reshape(-1, n).max(axis=1)
    return int(np.sum(b > factor * a + 0.05))


def spectral_similarity(a, b, n=2048):
    """Correlation of the log-magnitude spectrograms (Hann, hop n/2) of two mono signals: insensitive to timing shifts of a few ms."""
    def spec(x):
        w = np.hanning(n)
        fr = np.array([x[i:i + n] * w for i in range(0, len(x) - n, n // 2)])
        return np.log1p(200 * np.abs(np.fft.rfft(fr, axis=1)) / n)
    sa, sb = spec(a), spec(b)
    return float(np.corrcoef(sa.ravel(), sb.ravel())[0, 1])
