#!/usr/bin/env python3
"""Acceptance test of the windowed SFC and GBA players on this machine: window, input, pacing, audio, saves.

usage: window_test.py sfc|gba PLAYER ROM WORK_DIR [--only window,audio,save,wine]

PLAYER is `top-sfc` / `top-gba` (or `snes-run` / `gba-run`), ROM the player's dump, WORK_DIR a scratch directory (never
next to the ROM). Runs on X11 (the player is started with WAYLAND_DISPLAY unset, so it opens an XWayland window), needs
xdotool, ImageMagick, python3-evdev (+ write access to /dev/uinput), numpy, Pillow, PipeWire (`pactl`, `pw-record`).
Windows are short-lived and one at a time; only the started PIDs are signalled. Sound goes to a PipeWire null sink created
for the run (never to the speakers) and is recorded from it.

  window  one real-time session: size/aspect, frame pacing from `--stats`, CPU use, keyboard and virtual gamepad moving a menu
          cursor, resize, fullscreen toggle (F11), close by the window manager, exit code, no panic in the log
  audio   the same scripted input run headless, headless --interp, and in the window (`--window --script --wav`): the three
          sample streams must be identical; the window's device output is captured from the null sink and checked for
          level, dominant frequencies against the source, dropouts, clicks and drift over the run
  save    (needs cheats: SFC pokes the "may save" flag) a scripted run in the window saves, the window is closed, and a second
          window run continues from that file; the loaded screen is compared with the headless run of the same script
  wine    (`--only wine`, PLAYER = the Windows exe from `cargo xwin build`, needs `wine`) the exe in a wine virtual desktop: the window
          renders a picture; a scripted window run gives the same samples as Linux (after `audio` ran) and a clean device capture
Prints PASS/FAIL per check; screenshots and WAVs stay in WORK_DIR for a look. Exit status 1 when a check failed.
"""
import argparse
import hashlib
import os
import re
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gba_scripts  # noqa: E402
import sfc_scripts  # noqa: E402
import winlib as wl  # noqa: E402

SYSTEMS = {
    "sfc": dict(size=(256, 224), scale=3, fps=60.0988, ext=".srm", up="Up", down="Down", sound_frames=2900),
    "gba": dict(size=(240, 160), scale=4, fps=59.7275, ext=".sav", up="Up", down="Down", sound_frames=2400),
}
FAILED = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}{': ' + detail if detail else ''}", flush=True)
    if not ok:
        FAILED.append(name)
    return ok


def start(player, args, sink=None, log=None):
    env = dict(os.environ)
    env.pop("WAYLAND_DISPLAY", None)  # winit 0.30 picks Wayland when it is set; the tests drive X11 windows
    if sink:
        env.update(sink.env())
    return subprocess.Popen([player] + args, env=env, stderr=open(log, "w") if log else subprocess.DEVNULL)


def stats_fps(log):
    """[(fps, longest interval ms)] of the `--stats` lines."""
    return [(float(a), float(b)) for a, b in re.findall(r"([\d.]+) fps, longest frame interval ([\d.]+) ms", open(log).read())]


def wait_frame(log, frame, timeout):
    """Wait until the `--stats` line of the player reports at least `frame` emulated frames."""
    end = time.time() + timeout
    while time.time() < end:
        n = re.findall(r", frame (\d+)", open(log).read())
        if n and int(n[-1]) >= frame:
            return True
        time.sleep(0.5)
    return False


def has_panic(log):
    t = open(log).read()
    return "panicked" in t or "RUST_BACKTRACE" in t


def content(img, native, k=None):
    """The emulated picture sampled out of a window screenshot (integer scale, centred): (k, native-size array)."""
    h, w = img.shape[:2]
    nw, nh = native
    k = k or min(w // nw, h // nh)
    ox, oy = (w - nw * k) // 2, (h - nh * k) // 2
    ys = oy + np.arange(nh) * k + k // 2
    xs = ox + np.arange(nw) * k + k // 2
    return k, img[ys][:, xs].astype(int)


# ---- cursor detection per game ---------------------------------------------------------------------------------------

def cursor_y(system, img):
    """Vertical position of the menu highlight: SFC title menu = green text, GBA language menu = grey band."""
    r, g, b = (img[..., i].astype(int) for i in range(3))
    if system == "sfc":
        m = (g > 180) & (r < 120) & (b < 120)
    else:
        m = (abs(r - g) < 4) & (abs(g - b) < 4) & (r > 40) & (r < 90)
    ys = np.nonzero(m)[0]
    return (float(ys.mean()), int(m.sum())) if len(ys) > 40 else (None, 0)


def reach_menu(system, win, shot):
    """Get a static menu with a visible cursor on screen: GBA language menu (at once), SFC title menu (Enter through the intro)."""
    for _ in range(40):
        wl.screenshot(win, shot)
        y, n = cursor_y(system, wl.read_png(shot))
        if y is not None and n > (300 if system == "sfc" else 3000):
            return True
        if system == "sfc":
            wl.key(win, "Return", 0.12)
        time.sleep(1.0)
    return False


# ---- checks ----------------------------------------------------------------------------------------------------------------

def t_window(system, player, rom, work, sink):
    cfg = SYSTEMS[system]
    log = f"{work}/window.log"
    sav = f"{work}/window{cfg['ext']}"
    if os.path.exists(sav):
        os.remove(sav)
    pad = wl.VirtualPad()
    p = None
    try:
        p = start(player, [rom, "--stats", "--save", sav], sink, log)
        win = wl.find_window(p.pid, 30)
        time.sleep(1.5)
        nw, nh = cfg["size"]
        geo = wl.geometry(win)
        check("window opens at native size x scale", geo == (nw * cfg["scale"], nh * cfg["scale"]), f"{geo[0]}x{geo[1]}, expected {nw * cfg['scale']}x{nh * cfg['scale']}")
        # quiet 24 s: pacing and CPU
        c0, t0 = wl.cpu_seconds(p.pid), time.time()
        time.sleep(24)
        cpu = (wl.cpu_seconds(p.pid) - c0) / (time.time() - t0)
        wl.screenshot(win, f"{work}/window-intro.png")
        img = wl.read_png(f"{work}/window-intro.png")
        check("the window shows a picture", img.mean() > 3, f"mean level {img.mean():.1f}")
        st = stats_fps(log)[2:]  # the first two lines include start-up
        mean_fps = sum(f for f, _ in st) / len(st)
        check(f"frame rate is real time ({cfg['fps']} Hz)", abs(mean_fps / cfg["fps"] - 1) < 0.004 and min(f for f, _ in st) > cfg["fps"] * 0.99 and max(f for f, _ in st) < cfg["fps"] * 1.01,
              f"mean {mean_fps:.3f} fps, min {min(f for f, _ in st):.2f}, max {max(f for f, _ in st):.2f} over {len(st)} x 2 s; longest frame interval {max(m for _, m in st):.1f} ms (nominal {1000 / cfg['fps']:.1f})")
        check("no busy loop", cpu < 0.9, f"{cpu * 100:.0f} % of one core over 24 s (machine loaded, other jobs run)")
        # audio counters from the player's own stats
        last = open(log).read().strip().splitlines()[-1]
        m = re.search(r"underrun (\d+) frames, dropped (\d+) frames", last)
        check("audio queue: no underrun, no dropped audio", bool(m) and m.group(1) == "0" and m.group(2) == "0", last)
        # menu cursor: keyboard, then gamepad
        ok = reach_menu(system, win, f"{work}/menu.png")
        check("a menu with a cursor is reachable by key presses", ok)
        if ok:
            def cur():
                wl.screenshot(win, f"{work}/cursor.png")
                return cursor_y(system, wl.read_png(f"{work}/cursor.png"))[0]
            y0 = cur()
            wl.key(win, "Down")
            y1 = cur()
            check("keyboard Down moves the cursor down", y1 is not None and y1 > y0 + 5, f"{y0} -> {y1}")
            wl.key(win, "Up")
            y2 = cur()
            check("keyboard Up moves the cursor back", y2 is not None and abs(y2 - y0) < 3, f"{y1} -> {y2}")
            pad.hat_tap(0, 1)
            time.sleep(0.2)
            y3 = cur()
            check("gamepad D-pad Down moves the cursor down", y3 is not None and y3 > y0 + 5, f"{y2} -> {y3}")
            pad.hat_tap(0, -1)
            time.sleep(0.2)
            y4 = cur()
            check("gamepad D-pad Up moves the cursor back", y4 is not None and abs(y4 - y0) < 3, f"{y3} -> {y4}")
            pad.stick(0, 1.0)
            time.sleep(0.3)
            pad.stick(0, 0)
            time.sleep(0.2)
            y5 = cur()
            check("gamepad left stick Down moves the cursor down", y5 is not None and y5 > y0 + 5, f"{y4} -> {y5}")
            pad.hat_tap(0, -1)
            time.sleep(0.2)
            # same picture at three window sizes (integer scale, centred)
            wl.screenshot(win, f"{work}/size-a.png")
            a = wl.read_png(f"{work}/size-a.png")
            ka, ca = content(a, cfg["size"])
            subprocess.run(["xdotool", "windowsize", win, str(nw * 2 + 40), str(nh * 2 + 30)], check=True)
            time.sleep(1.0)
            geo2 = wl.geometry(win)
            wl.screenshot(win, f"{work}/size-b.png")
            kb, cb = content(wl.read_png(f"{work}/size-b.png"), cfg["size"])
            check("resize: picture rescaled to the largest integer factor, centred", kb == 2 and ka == cfg["scale"] and np.abs(ca - cb).mean() < 2, f"{geo2[0]}x{geo2[1]} -> factor {kb}, mean diff {np.abs(ca - cb).mean():.2f}")
            wl.key(win, "F11", 0.1)
            time.sleep(1.5)
            geo3 = wl.geometry(win)
            screen = tuple(int(v) for v in subprocess.run(["xdotool", "getdisplaygeometry"], capture_output=True, text=True).stdout.split())
            wl.screenshot(win, f"{work}/fullscreen.png")
            kc, cc = content(wl.read_png(f"{work}/fullscreen.png"), cfg["size"])
            check("F11: fullscreen, picture scaled to the screen", geo3[0] >= screen[0] - 8 and geo3[1] >= screen[1] - 8 and kc == min(screen[0] // nw, screen[1] // nh) and np.abs(ca - cc).mean() < 2,
                  f"window {geo3[0]}x{geo3[1]}, screen {screen[0]}x{screen[1]}, factor {kc}, mean diff {np.abs(ca - cc).mean():.2f}")
            wl.key(win, "F11", 0.1)
            time.sleep(1.5)
            geo4 = wl.geometry(win)
            check("F11 again: back to the window", geo4[0] < screen[0] - 8 and geo4 != geo3, f"{geo4[0]}x{geo4[1]}")
        t_close = time.time()
        wl.close_window(win)
        code = wl.terminate(p)
        p = None
        check("closing the window exits cleanly", code == 0, f"exit code {code}, {time.time() - t_close:.1f} s")
        check("no panic in the log", not has_panic(log))
    finally:
        if p:
            p.kill()
        pad.close()


def hash_run(player, rom, args):
    out = subprocess.run([player, rom, "--headless"] + args, check=True, capture_output=True, text=True).stdout
    return re.search(r"fb_hash=(\w+) audio_hash=(\w+)", out).groups()


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def t_audio(system, player, rom, work, sink):
    cfg = SYSTEMS[system]
    n = cfg["sound_frames"]
    scripts = f"{work}/scripts"
    script = f"{scripts}/{'sound' if system == 'sfc' else 'newgame'}.txt"
    hw, ww, cap = f"{work}/headless.wav", f"{work}/window.wav", f"{work}/device.wav"
    args = ["--frames", str(n), "--script", script]
    h = hash_run(player, rom, args + ["--wav", hw])
    hi = hash_run(player, rom, args + ["--interp"]) if system == "sfc" or True else None
    check("lifted and interpreted runs: same audio hash", h == hi, f"{h[1]} / {hi[1]}")
    rec = sink.record(cap)
    time.sleep(1.0)
    t0 = time.time()
    p = start(player, [rom, "--window", "--stats"] + args + ["--wav", ww], sink, f"{work}/audio.log")
    try:
        code = p.wait(n / cfg["fps"] + 60)
    except subprocess.TimeoutExpired:
        p.kill()
        code = None
    wall = time.time() - t0
    time.sleep(1.0)
    wl.stop_record(rec)
    check("scripted window run ends by itself, exit 0", code == 0, f"exit {code}, {wall:.1f} s for {n} frames (real time {n / fps:.1f} s + start-up)")
    check("window and headless runs: identical samples", sha(hw) == sha(ww), f"{sha(ww)[:16]} vs {sha(hw)[:16]}")
    check("no panic in the log", not has_panic(f"{work}/audio.log"))
    log = open(f"{work}/audio.log").read().strip().splitlines()[-1]
    m = re.search(r"underrun (\d+) frames, dropped (\d+) frames", log)
    check("player's counters: no underrun, no dropped audio", bool(m) and m.group(1) == "0" and m.group(2) == "0", log)

    analyze_audio(ww, cap, n, fps=cfg["fps"])


def analyze_audio(ww, cap, n, fps, max_lost=0):
    """Checks of the device capture `cap` (null sink, 48 kHz) against the samples `ww` the player handed to the device."""
    sr, src = wl.read_wav(ww)
    dr, dev = wl.read_wav(cap)
    dev = wl.trim_silence(dev)
    src_t = wl.trim_silence(src)
    check("source audio is not silent", len(src_t) / sr > 0.5 * n / fps, f"{len(src_t) / sr:.1f} s of {n / fps:.1f} s above the noise floor")
    rms = wl.rms_per_second(dev, dr)
    silent = sum(r < 0.002 for r in rms)
    check("device output is not silent", len(dev) / dr > 0.5 * n / fps and silent <= 0.3 * len(rms), f"{len(dev) / dr:.1f} s captured, {silent} of {len(rms)} one-second slices near silent; peak {np.abs(dev).max():.2f}")
    # compare with the source resampled to the capture rate: global offset first, then 5 s slices each with its own lag
    ref = wl.resample_to(src, sr, dr).mean(axis=1)
    full_dev = wl.read_wav(cap)[1].mean(axis=1)
    base = int(round(wl.best_lag(ref, full_dev, dr, max_s=5.0) * dr))
    seg, pad = 5 * dr, dr // 2
    lags, ccs, gains, lost, clicks = [], [], [], 0, 0
    for s in range(0, len(ref) - seg, seg):
        a = ref[s:s + seg]
        if np.abs(a).max() < 0.02 or s + base - pad < 0 or s + base + seg + pad > len(full_dev):
            continue
        wide = full_dev[s + base - pad:s + base + seg + pad]
        lag = int(round(wl.best_lag(a, wide[pad:pad + seg], dr, max_s=0.3) * dr))
        b = full_dev[s + base + lag:s + base + lag + seg]
        lags.append(lag / dr)
        ccs.append(wl.spectral_similarity(a, b))
        gains.append(float(np.sqrt((b ** 2).mean() / (a ** 2).mean())))
        lost += wl.dropouts(a[:, None], b[:, None], dr)
        clicks += wl.residual_clicks(a[:, None], b[:, None], dr)
    steady = lags[1:]  # the first slice includes the start-up of the stream
    drift = (max(steady) - min(steady)) * 1000 if steady else None
    check("audio keeps pace with emulated time (no drift)", drift is not None and drift < 25,
          f"lag of each 5 s slice against the source (ms): {[round(x * 1000, 1) for x in lags]}; spread {drift:.1f} ms; capture starts {base / dr * 1000:.0f} ms after the first emulated sample (includes the recorder's own start)")
    check("device output is the emulated audio (spectrogram correlation, level per 5 s slice)", bool(ccs) and min(ccs) > 0.95 and 0.8 < min(gains) and max(gains) < 1.25,
          f"spectrogram correlation {min(ccs):.3f}..{max(ccs):.3f}, level ratio {min(gains):.3f}..{max(gains):.3f}")
    fs, fd = wl.dominant_freqs(src_t, sr), wl.dominant_freqs(dev, dr)
    ok = sum(any(abs(f - g) / f < 0.015 for g in fd) for f in fs[:3]) >= 2
    check("dominant frequencies match the source", ok, f"source {[round(f) for f in fs]} Hz, device {[round(f) for f in fd]} Hz")
    check("no dropouts in the device output (audible source, silent output)", lost <= max_lost, f"{lost} windows of 2.5 ms (with both neighbours)")
    check("no clicks in the device output (jumps the source does not have)", clicks <= 3, f"{clicks} windows of 2 ms")


def t_wine(system, player, rom, work, sink):
    """PLAYER is the Windows exe (cargo xwin build), run by wine in a virtual desktop: window picture, scripted audio run."""
    cfg = SYSTEMS[system]
    env = dict(os.environ, WINEPREFIX=f"{work}/wineprefix", WINEDEBUG="-all", WINEDLLOVERRIDES="mscoree,mshtml=")
    env.update(sink.env())
    env.pop("WAYLAND_DISPLAY", None)
    win_path = lambda p: "Z:" + os.path.abspath(p).replace("/", "\\")
    subprocess.run(["wine", "wineboot", "-i"], env=env, capture_output=True, timeout=300)
    w, h = cfg["size"][0] * cfg["scale"], cfg["size"][1] * cfg["scale"]
    # 1. interactive window: a picture on the desktop
    p = subprocess.Popen(["wine", "explorer", f"/desktop=toptest,{w}x{h}", player, win_path(rom)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline, win = time.time() + 60, None
        while time.time() < deadline and not win:
            r = subprocess.run(["xdotool", "search", "--name", "toptest"], capture_output=True, text=True).stdout.split()
            win = r[-1] if r else None
            time.sleep(0.5)
        time.sleep(20)
        wl.screenshot(win, f"{work}/wine-window.png")
        img = wl.read_png(f"{work}/wine-window.png")
        # the player's own window is the non-desktop-coloured box at the top left: look for a picture of the right size
        sub = img[:h + 40, :w + 20]
        check("wine: the player's window renders a picture", sub.std() > 20 and (sub.reshape(-1, 3).sum(axis=1) < 30).sum() > 1000, f"see {work}/wine-window.png")
    finally:
        p.terminate()
        try:
            p.wait(15)
        except subprocess.TimeoutExpired:
            p.kill()
        subprocess.run(["wineserver", "-k"], env=env, capture_output=True)
    # 2. scripted window run: same samples as Linux, device capture analysed
    n = cfg["sound_frames"]
    script = f"{work}/scripts/{'sound' if system == 'sfc' else 'newgame'}.txt"
    ww, cap = f"{work}/wine.wav", f"{work}/wine-device.wav"
    rec = sink.record(cap)
    time.sleep(1.0)
    p = subprocess.Popen(["wine", "explorer", f"/desktop=toptest,{w}x{h}", player, win_path(rom), "--window", "--script", win_path(script), "--frames", str(n), "--wav", win_path(ww)],
                         env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        code = p.wait(n / cfg["fps"] + 90)
    except subprocess.TimeoutExpired:
        p.kill()
        code = None
    subprocess.run(["wineserver", "-k"], env=env, capture_output=True)
    time.sleep(1.0)
    wl.stop_record(rec)
    check("wine: scripted window run ends by itself", code == 0, f"exit {code}")
    if os.path.exists(f"{work}/headless.wav"):  # written by the `audio` check on Linux
        check("wine: samples equal the Linux headless run", sha(ww) == sha(f"{work}/headless.wav"), f"{sha(ww)[:16]} vs {sha(f'{work}/headless.wav')[:16]}")
    # wine's own mixer (WASAPI on its pulse driver) gaps by a few ms now and then on a loaded machine: allow two such windows
    analyze_audio(ww, cap, n, fps=cfg["fps"], max_lost=2)


def t_save(system, player, rom, work, sink):
    cfg = SYSTEMS[system]
    scripts = f"{work}/scripts"
    sav = f"{work}/win-save{cfg['ext']}"
    if os.path.exists(sav):
        os.remove(sav)
    if system == "sfc":
        save_args = ["--script", f"{scripts}/save.txt", "--poke", "14990:137e:1"]
        cont_args = ["--script", f"{scripts}/continue.txt"]
        nsave, ncont, size = 15600, 2000, 8192
        ref_args = ["--frames", str(ncont), "--script", f"{scripts}/continue.txt", "--dump-every", str(ncont)]
    else:
        save_args = ["--script", f"{scripts}/save.txt"]
        cont_args = ["--script", f"{scripts}/continue.txt"]
        nsave, ncont, size = gba_scripts.SAVE_DONE_FRAME + 100, 10500, 8192
        ref_args = ["--frames", str(ncont), "--script", f"{scripts}/continue.txt", "--dump-every", str(ncont)]
    # 1. save in the window at full speed, wait for the file, close with the window manager
    p = start(player, [rom, "--window", "--speed", "0", "--save", sav, "--stats"] + save_args, sink, f"{work}/save.log")
    try:
        win = wl.find_window(p.pid, 30)
        reached = wait_frame(f"{work}/save.log", nsave, 110)
        wrote = os.path.exists(sav)
        wl.close_window(win)
        code = wl.terminate(p)
        p = None
    finally:
        if p:
            p.kill()
    data = open(sav, "rb").read() if os.path.exists(sav) else b""
    check("the game saved through the window", reached and wrote and len(data) == size and (any(data[0x100:0x1B7]) if system == "sfc" else any(b != 0xFF for b in data)), f"frame {nsave} reached: {reached}, {len(data)} bytes")
    check("closing the window after the save: exit 0, no panic", code == 0 and not has_panic(f"{work}/save.log"), f"exit {code}")
    before = hashlib.sha256(data).hexdigest()
    # 2. continue in a second window run (full speed, screenshot when it is on the loaded screen), compare with the headless run
    p = start(player, [rom, "--window", "--speed", "0", "--stats", "--save", sav] + cont_args, sink, f"{work}/cont.log")
    try:
        win = wl.find_window(p.pid, 30)
        reached = wait_frame(f"{work}/cont.log", ncont, 110)
        time.sleep(1)
        wl.screenshot(win, f"{work}/continue-window.png")
        wl.close_window(win)
        code = wl.terminate(p)
        p = None
    finally:
        if p:
            p.kill()
    check("Continue run closes cleanly, save untouched", reached and code == 0 and sha(sav) == before, f"frame {ncont} reached: {reached}, exit {code}")
    subprocess.run([player, rom, "--headless", "--save", sav, "--dump-dir", f"{work}/cont-ref"] + ref_args, check=True, capture_output=True, text=True)
    img = wl.read_png(f"{work}/continue-window.png")
    _, c = content(img, cfg["size"])
    from PIL import Image
    ref = np.asarray(Image.open(f"{work}/cont-ref/frame_{ncont:06d}.png").convert("RGB")).astype(int)
    ref = ref[:cfg["size"][1]]
    rows = min(len(ref), len(c))
    diff = np.abs(ref[:rows] - c[:rows]).mean()
    check("Continue in the window shows a loaded game (picture equals the headless Continue)", diff < 12 and c.mean() > 10, f"mean diff {diff:.1f}; the window ran at unlimited speed, so it may be a few frames away from the reference: look at {work}/continue-window.png")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("system", choices=SYSTEMS)
    ap.add_argument("player")
    ap.add_argument("rom")
    ap.add_argument("work")
    ap.add_argument("--only", default="window,audio,save", help="comma list of window,audio,save,wine (wine: PLAYER is the .exe)")
    a = ap.parse_args()
    a.work = os.path.abspath(a.work)
    a.player, a.rom = os.path.abspath(a.player), os.path.abspath(a.rom)
    os.makedirs(a.work, exist_ok=True)
    (sfc_scripts if a.system == "sfc" else gba_scripts).main.__globals__  # noqa: B018 (module is imported)
    sys.argv = [a.system + "_scripts.py", f"{a.work}/scripts"]
    (sfc_scripts if a.system == "sfc" else gba_scripts).main()
    sink = wl.NullSink()
    try:
        for name, fn in (("window", t_window), ("audio", t_audio), ("save", t_save), ("wine", t_wine)):
            if name in a.only.split(","):
                print(f"--- {name}", flush=True)
                fn(a.system, a.player, a.rom, a.work, sink)
    finally:
        sink.close()
    print("PASS" if not FAILED else f"FAIL ({len(FAILED)}): " + "; ".join(FAILED))
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
