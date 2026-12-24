#!/usr/bin/env python3
"""Soak run of a windowed PSP player on this machine: scripted input, optional screenshots and process stalls, then the player's own sound counters.

    psp_soak.py PLAYER --frames N [--mash FIRST:LAST:STEP:BUTTON[:HOLD]]... [--press-file FILE]... [--stall AT_S:FOR_S]... [--shots EVERY_S:DIR]
                [--sink NAME] [--max-underruns N] [--json] [-- player arguments (--disc ... --ms-root ...)]

Starts PLAYER in a real X11 window (`--window --frames N`; WAYLAND_DISPLAY unset), with sound going to a PipeWire null sink created for the run
(never the speakers; --sink NAME uses and keeps an existing one), waits for it to end and reads the summary it prints on stderr:

    ran 380.62 s, 22800 frames (59.90 frames per second)
    sound: 0 underruns, 0 ms of silence after the start, 0 ms dropped
    sound device: ... / game thread: ... / window: ...

--stall AT:FOR stops the process (SIGSTOP) for FOR seconds AT seconds after the start: what a host swapping or a window server that stops
answering does to a player. --shots takes a screenshot of the window every EVERY seconds (xdotool + ImageMagick `import`), the load that
long interactive sessions put on the window server. Only the started process is signalled. The pictures are derived from the game: never
commit them. Exit status 1 when --max-underruns is exceeded.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from psp_session import patches_text  # noqa: E402

RAN = re.compile(r"ran ([0-9.]+) s, (\d+) frames \(([0-9.]+) frames per second\)")
SOUND = re.compile(r"sound: (\d+) underruns, ([0-9.]+) ms of silence after the start, ([0-9.]+) ms dropped")
DEVICE = re.compile(r"sound device: (\d+) callbacks of ([0-9.]+) ms, (\d+) late, longest gap ([0-9.]+) ms; queue ([0-9.]+) ms on average, "
                    r"([0-9.]+) ms at the lowest, target ([0-9.]+) ms; (\d+) frames paced by the device, (\d+) by the clock")
WINDOW = re.compile(r"window: longest texture upload ([0-9.]+) ms, longest present ([0-9.]+) ms, (\d+) presents over 100 ms")
GAME = re.compile(r"game thread: (\d+) frames took longer than a video frame to run \((\d+) longer than two\), longest ([0-9.]+) ms")


def parse_summary(text: str) -> dict:
    """The counters the player prints at exit; keys missing from the text are left out."""
    out: dict = {}
    if m := RAN.search(text):
        out.update(seconds=float(m[1]), frames=int(m[2]), fps=float(m[3]))
    if m := SOUND.search(text):
        out.update(underruns=int(m[1]), silence_ms=float(m[2]), dropped_ms=float(m[3]))
    if m := DEVICE.search(text):
        out.update(callbacks=int(m[1]), callback_ms=float(m[2]), late_callbacks=int(m[3]), longest_gap_ms=float(m[4]), queue_avg_ms=float(m[5]),
                   queue_min_ms=float(m[6]), target_ms=float(m[7]), device_paced=int(m[8]), clock_paced=int(m[9]))
    if m := GAME.search(text):
        out.update(slow_frames=int(m[1]), very_slow_frames=int(m[2]), longest_frame_ms=float(m[3]))
    if m := WINDOW.search(text):
        out.update(upload_ms=float(m[1]), present_ms=float(m[2]), slow_presents=int(m[3]))
    return out


def mash_args(spec: str) -> list[str]:
    """`FIRST:LAST:STEP:BUTTON[:HOLD]` as the player's --press arguments (BUTTON may be a+b)."""
    p = spec.split(":")
    if len(p) not in (4, 5):
        raise ValueError(f"bad --mash {spec!r}")
    first, last, step = int(p[0]), int(p[1]), int(p[2])
    hold = int(p[4]) if len(p) == 5 else 4
    if step <= 0 or hold <= 0 or last < first:
        raise ValueError(f"bad --mash {spec!r}")
    args: list[str] = []
    for f in range(first, last + 1, step):
        args += ["--press", f"{f}:{p[3]}:{hold}"]
    return args


BUTTONS = {"select", "start", "up", "right", "down", "left", "l", "r", "triangle", "circle", "cross", "square"}


def press_file_args(path: str | Path) -> list[str]:
    """The `--press` arguments of a press file: one `FRAME:BUTTONS:HOLD` per line (BUTTONS joined with `+`), blank lines ignored, frames never going back
    (tools/psp-soak-fve.press and psp-soak-ndx.press are the routes of the soak runs: input only, nothing derived from a game).
    `poke FRAME:0xADDR:HEXBYTES` lines become `--poke` arguments (a cheat held in the run; data only, generated code ignores writes to the program text)."""
    args: list[str] = []
    last = -1
    for n, line in enumerate(Path(path).read_text().splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if line.startswith("poke "):
            q = line[5:].strip().split(":")
            try:
                ok = len(q) == 3 and q[0].isdigit() and int(q[1], 16) >= 0 and bytes.fromhex(q[2]) != b"" and q[1].lower().startswith("0x")
            except ValueError:
                ok = False
            if not ok:
                raise ValueError(f"{path}:{n}: bad poke {line!r}")
            if patches_text(int(q[1], 16), len(q[2]) // 2):
                raise ValueError(f"{path}:{n}: poke into the program text: generated code would ignore it")
            args += ["--poke", line[5:].strip()]
            continue
        p = line.split(":")
        if len(p) != 3 or not p[0].isdigit() or not p[2].isdigit() or int(p[2]) <= 0 or not p[1] or not set(p[1].split("+")) <= BUTTONS:
            raise ValueError(f"{path}:{n}: bad press {line!r}")
        if int(p[0]) < last:
            raise ValueError(f"{path}:{n}: frame {p[0]} is before frame {last}")
        last = int(p[0])
        args += ["--press", line]
    return args


def stall_plan(specs: list[str]) -> list[tuple[float, float]]:
    plan = []
    for s in specs:
        at, dur = s.split(":")
        plan.append((float(at), float(dur)))
    return sorted(plan)


def null_sink(name: str) -> tuple[str | None, bool]:
    """(module id to unload or None, created). Reuses a sink of that name."""
    if not shutil.which("pactl"):
        return None, False
    mods = subprocess.run(["pactl", "list", "short", "modules"], capture_output=True, text=True).stdout
    for line in mods.splitlines():
        if f"sink_name={name}" in line:
            return line.split()[0], False
    out = subprocess.run(["pactl", "load-module", "module-null-sink", f"sink_name={name}"], capture_output=True, text=True)
    return (out.stdout.strip() or None), True


def run(player: str, args: list[str], frames: int, mash: list[str], stalls: list[tuple[float, float]], shots: tuple[float, Path] | None,
        sink: str, title: str) -> dict:
    env = dict(os.environ)
    env.pop("WAYLAND_DISPLAY", None)  # SDL opens an XWayland window, which xdotool and import can address
    module, created = null_sink(sink)
    if module:
        env.update(PULSE_SINK=sink, SDL_AUDIODRIVER=env.get("SDL_AUDIODRIVER", "pulseaudio"))
    cmd = [player, *args, "--window", "--frames", str(frames), "--title", title]
    for m in mash:
        cmd += mash_args(m)
    err = tempfile.NamedTemporaryFile("w+", suffix=".err", delete=False)
    proc = subprocess.Popen(cmd, env=env, stderr=err, stdout=subprocess.DEVNULL)
    t0 = time.monotonic()
    done = threading.Event()

    def stall_thread():
        for at, dur in stalls:
            if done.wait(max(0.0, t0 + at - time.monotonic())):
                return
            os.kill(proc.pid, signal.SIGSTOP)
            time.sleep(dur)
            os.kill(proc.pid, signal.SIGCONT)

    def shot_thread():
        every, folder = shots
        folder.mkdir(parents=True, exist_ok=True)
        win, n = "", 0
        while not done.wait(every):
            if not win:
                win = subprocess.run(["xdotool", "search", "--name", title], capture_output=True, text=True).stdout.split("\n")[0]
            if win:
                subprocess.run(["import", "-window", win, str(folder / f"s{n}.png")], stderr=subprocess.DEVNULL)
                n += 1

    threads = [threading.Thread(target=stall_thread, daemon=True)]
    if shots:
        threads.append(threading.Thread(target=shot_thread, daemon=True))
    for t in threads:
        t.start()
    status = proc.wait()
    done.set()
    for t in threads:
        t.join(timeout=15)
    err.seek(0)
    text = err.read()
    err.close()
    os.unlink(err.name)
    if created and module:
        subprocess.run(["pactl", "unload-module", module], stderr=subprocess.DEVNULL)
    res = parse_summary(text)
    res["exit"] = status
    res["wall_s"] = round(time.monotonic() - t0, 2)
    return res


def main(argv: list[str]) -> int:
    if "--" in argv:
        i = argv.index("--")
        argv, player_args = argv[:i], argv[i + 1:]
    else:
        player_args = []
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("player")
    ap.add_argument("--frames", type=int, required=True)
    ap.add_argument("--mash", action="append", default=[])
    ap.add_argument("--press-file", action="append", default=[])
    ap.add_argument("--stall", action="append", default=[])
    ap.add_argument("--shots")
    ap.add_argument("--sink", default="top_psp_soak")
    ap.add_argument("--max-underruns", type=int)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    shots = None
    if a.shots:
        every, folder = a.shots.split(":", 1)
        shots = (float(every), Path(folder))
    for f in a.press_file:
        player_args += press_file_args(f)
    res = run(a.player, player_args, a.frames, a.mash, stall_plan(a.stall), shots, a.sink, f"psp-soak-{os.getpid()}")
    print(json.dumps(res, indent=None if a.json else 2))
    if a.max_underruns is not None and res.get("underruns", 1 << 30) > a.max_underruns:
        return 1
    return 0 if res.get("exit") == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
