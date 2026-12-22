#!/usr/bin/env python3
"""Drives a game's SDL window like a player would and records what happens: geometry, screenshots at given times, keyboard input sent to
that window only, a window close, and the sound the game made.

    frontend_check.py [--out DIR] [--driver x11|wayland|dummy] [--audio disk|dummy] [--step T:ACTION[:ARG]]... -- GAME ARGS...

Steps (T = seconds after the window is mapped):
    T:shot:NAME      window picture to DIR/NAME.png (ImageMagick `import`)
    T:key:KEY[:MS]   press KEY (xdotool name, e.g. Return, Up, z) for MS milliseconds (default 120), sent to the window with XSendEvent
    T:pad:BTN[:MS]   press a button of a virtual Xbox 360 controller (/dev/uinput; a b x y lb rb lt rt back start l3 r3 up down left right)
    T:size:W:H       resize the window (the picture must keep its shape: bars at the sides or the top)
    T:close          WM_DELETE_WINDOW (what the close button does); the run then must end by itself
    T:end            stop the run here (SIGTERM) when it did not end by itself

The game's sound goes to DIR/audio.raw (SDL's disk audio driver: 44.1 kHz stereo signed 16-bit little endian, what the game asked for), analyse
it with wav_analyze.py --raw. The summary (JSON on stdout) holds the window size, whether the window ended by itself, the exit status and the
game's stderr. Only the window of the started process is touched (found by its PID); nothing is typed into any other window.
"""
import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time


def make_pad():
    """A virtual Xbox 360 controller (a device SDL knows by its vendor/product id) through /dev/uinput; needs write access to it."""
    import evdev
    from evdev import AbsInfo, UInput, ecodes as e

    caps = {
        e.EV_KEY: [e.BTN_SOUTH, e.BTN_EAST, e.BTN_NORTH, e.BTN_WEST, e.BTN_TL, e.BTN_TR, e.BTN_SELECT, e.BTN_START, e.BTN_MODE, e.BTN_THUMBL, e.BTN_THUMBR],
        e.EV_ABS: [(e.ABS_X, AbsInfo(0, -32768, 32767, 16, 128, 0)), (e.ABS_Y, AbsInfo(0, -32768, 32767, 16, 128, 0)),
                   (e.ABS_RX, AbsInfo(0, -32768, 32767, 16, 128, 0)), (e.ABS_RY, AbsInfo(0, -32768, 32767, 16, 128, 0)),
                   (e.ABS_Z, AbsInfo(0, 0, 255, 0, 0, 0)), (e.ABS_RZ, AbsInfo(0, 0, 255, 0, 0, 0)),
                   (e.ABS_HAT0X, AbsInfo(0, -1, 1, 0, 0, 0)), (e.ABS_HAT0Y, AbsInfo(0, -1, 1, 0, 0, 0))],
    }
    return UInput(caps, name="Microsoft X-Box 360 pad", vendor=0x045E, product=0x028E, version=0x0110, bustype=0x03)


PAD_BUTTONS = {"a": "BTN_SOUTH", "b": "BTN_EAST", "x": "BTN_WEST", "y": "BTN_NORTH", "lb": "BTN_TL", "rb": "BTN_TR", "back": "BTN_SELECT",
               "start": "BTN_START", "l3": "BTN_THUMBL", "r3": "BTN_THUMBR"}
PAD_HATS = {"up": ("ABS_HAT0Y", -1), "down": ("ABS_HAT0Y", 1), "left": ("ABS_HAT0X", -1), "right": ("ABS_HAT0X", 1)}


def pad_press(ui, name, ms):
    from evdev import ecodes as e
    if name in PAD_HATS:
        code, val = PAD_HATS[name]
        ui.write(e.EV_ABS, getattr(e, code), val)
        ui.syn()
        time.sleep(ms / 1000)
        ui.write(e.EV_ABS, getattr(e, code), 0)
        ui.syn()
    elif name in ("lt", "rt"):
        code = e.ABS_Z if name == "lt" else e.ABS_RZ
        ui.write(e.EV_ABS, code, 255)
        ui.syn()
        time.sleep(ms / 1000)
        ui.write(e.EV_ABS, code, 0)
        ui.syn()
    else:
        code = getattr(e, PAD_BUTTONS[name])
        ui.write(e.EV_KEY, code, 1)
        ui.syn()
        time.sleep(ms / 1000)
        ui.write(e.EV_KEY, code, 0)
        ui.syn()


def window_of(pid):
    out = subprocess.run(["xdotool", "search", "--pid", str(pid)], capture_output=True, text=True).stdout.split()
    for wid in reversed(out):
        info = subprocess.run(["xwininfo", "-id", wid], capture_output=True, text=True).stdout
        if "IsViewable" in info:
            return wid, info
    return None, ""


def geometry(info):
    w = re.search(r"Width: (\d+)", info)
    h = re.search(r"Height: (\d+)", info)
    return (int(w.group(1)), int(h.group(1))) if w and h else (0, 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="/var/tmp/frontend-check")
    ap.add_argument("--driver", default="x11")
    ap.add_argument("--audio", default="disk")
    ap.add_argument("--map-timeout", type=float, default=30)
    ap.add_argument("--pad", action="store_true", help="create the virtual controller before the game starts (needed for pad steps)")
    ap.add_argument("--step", action="append", default=[])
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if not cmd:
        ap.error("no game command")
    os.makedirs(a.out, exist_ok=True)
    steps = []
    for s in a.step:
        t, action, *arg = s.split(":")
        steps.append((float(t), action, arg))
    steps.sort(key=lambda x: x[0])
    env = dict(os.environ, SDL_VIDEODRIVER=a.driver, SDL_AUDIODRIVER=a.audio, SDL_DISKAUDIOFILE=os.path.join(a.out, "audio.raw"))
    if a.audio == "disk" and os.path.exists(env["SDL_DISKAUDIOFILE"]):
        os.remove(env["SDL_DISKAUDIOFILE"])
    pad = make_pad() if a.pad else None
    if pad:
        time.sleep(1)  # let udev and SDL see the device
    err_path = os.path.join(a.out, "game.err")
    with open(err_path, "w") as err:
        proc = subprocess.Popen(cmd, env=env, stderr=err, stdout=subprocess.DEVNULL)
    summary = {"pid": proc.pid, "steps": []}
    rc = 0
    try:
        wid, info = None, ""
        deadline = time.time() + a.map_timeout
        while time.time() < deadline and proc.poll() is None:
            wid, info = window_of(proc.pid)
            if wid:
                break
            time.sleep(0.2)
        if not wid:
            summary["error"] = "no mapped window (is the screen on? the X11 driver waits for the window to be shown)"
            rc = 1
            raise SystemExit
        summary["window"] = {"id": wid, "size": geometry(info)}
        t0 = time.time()
        for t, action, arg in steps:
            while time.time() - t0 < t and proc.poll() is None:
                time.sleep(0.02)
            if proc.poll() is not None:
                summary["steps"].append({"t": t, "action": action, "skipped": "game already ended"})
                continue
            if action == "shot":
                path = os.path.join(a.out, arg[0] + ".png")
                subprocess.run(["import", "-window", wid, path], check=True)
            elif action == "key":
                ms = int(arg[1]) if len(arg) > 1 else 120
                subprocess.run(["xdotool", "keydown", "--window", wid, arg[0]], check=True)
                time.sleep(ms / 1000)
                subprocess.run(["xdotool", "keyup", "--window", wid, arg[0]], check=True)
            elif action == "size":
                subprocess.run(["xdotool", "windowsize", wid, arg[0], arg[1]], check=True)
            elif action == "pad":
                pad_press(pad, arg[0], int(arg[1]) if len(arg) > 1 else 120)
            elif action == "close":
                subprocess.run(["xdotool", "windowquit", wid], check=True)
                summary["steps"].append({"t": t, "action": action, "at": time.time() - t0})
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    summary["close_hung"] = True
                continue
            elif action == "end":
                break
            summary["steps"].append({"t": t, "action": action, "arg": arg, "at": round(time.time() - t0, 2)})
    except SystemExit:
        pass
    finally:
        if pad:
            pad.close()
        finish(proc, summary, err_path, rc)


def finish(proc, summary, err_path, rc):
    if proc.poll() is None:
        summary["ended_by_itself"] = False
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    else:
        summary["ended_by_itself"] = True
    summary["exit_status"] = proc.returncode
    with open(err_path) as f:
        summary["stderr"] = f.read()[-2000:]
    print(json.dumps(summary, indent=1))
    sys.exit(rc)


if __name__ == "__main__":
    main()
