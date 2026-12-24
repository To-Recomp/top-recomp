#!/usr/bin/env python3
"""Map a field of the GBA release by walking it: a breadth-first search over the player's pixel position in a running `top-gba --repl` session
(gba_session.py), with an in-memory snapshot per position, so the way to any reachable spot, and every door, exit or event that changes the
map or the mode, is found without knowing the map.

    gba_explore.py PLAYER ROM SAVE [--enter KEY:FRAMES] [--limit N] [--step PIXELS] [--out DIR]
                                boot SAVE (Continue > Data 1), press KEY for FRAMES (to go through the entrance the save stands at), then explore
                                the field map found there; writes DIR/explore.json (cells and the door steps)
                                door's cell, one tile each)

As a library: `explore(session, limit=...)` returns an `Explored`; `Explored.route(pos)` the key runs `[(key, frames)]` that walk from the start to
`pos`, `Explored.walk(session, pos)` plays them from a state equal to the start's (a snapshot restore first), `Explored.doors` maps the
(position, key) that left the map to what was found there (map descriptor, mode).

A step is `--step` pixels (16: one tile; the player moves 2 pixels a frame). A move that gets half way (8 pixels or more) counts as a cell of its
own, so narrow gaps off the grid are found; people walking about only delay the search. Snapshots are kept in the player (about 0.5 MB each).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gba_cheat as gc  # noqa: E402

DIRS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}


class Explored:
    def __init__(self, start, prefix):
        self.start = start
        self.prefix = prefix  # unique snapshot name prefix
        self.parent = {start: None}  # pos -> (parent pos, key, frames)
        self.doors = {}  # (pos, key) -> (map descriptor hex, mode, position after)
        self.blocked = set()  # (pos, key) that did not move the player

    def name(self, pos):
        return f"{self.prefix}{pos[0]}_{pos[1]}"

    def route(self, pos):
        runs = []
        while self.parent[pos] is not None:
            pos, key, frames = self.parent[pos]
            runs.append((key, frames))
        return runs[::-1]

    def walk(self, s, pos):
        """Restore the start and walk to `pos` (a cell found by the search) by its route; returns the position reached."""
        s.restore(self.name(self.start))
        for key, frames in self.route(pos):
            s.run(frames, key)
        s.run(2, "none")
        return gc.field_pos(s)


def explore(s, limit=4000, step=16, prefix="x", settle=2, spots=None) -> Explored:
    """Breadth-first search from the player's position on the current field map. `spots`: a list of positions (cells already known); the
    search stops when `limit` cells are found. Door positions are those whose step changed the map descriptor or the mode."""
    here, mode0 = gc.field_map(s), int.from_bytes(s.peek(gc.MODE, 4), "little")
    start = gc.field_pos(s)
    ex = Explored(start, prefix)
    s.snap(ex.name(start))
    queue = deque([start])
    frames_full = step // 2
    while queue and len(ex.parent) < limit:
        pos = queue.popleft()
        for key, (dx, dy) in DIRS.items():
            s.restore(ex.name(pos))
            s.run(frames_full, key)
            s.run(settle, "none")
            mode = int.from_bytes(s.peek(gc.MODE, 4), "little")
            new = gc.field_pos(s)
            if mode != mode0 or gc.field_map(s) != here:
                ex.doors[(pos, key)] = (gc.field_map(s).hex(), mode, new)
                continue
            moved = abs(new[0] - pos[0]) + abs(new[1] - pos[1])
            if moved * 2 < step or new in ex.parent:
                if moved == 0:
                    ex.blocked.add((pos, key))
                continue
            ex.parent[new] = (pos, key, frames_full if moved >= step else max(1, moved // 2))
            s.snap(ex.name(new))
            queue.append(new)
    return ex


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("player")
    ap.add_argument("rom")
    ap.add_argument("save")
    ap.add_argument("--enter", default="")
    ap.add_argument("--limit", type=int, default=4000)
    ap.add_argument("--step", type=int, default=16)
    ap.add_argument("--out", default=".")
    a = ap.parse_args(argv)
    s = gc.boot(a.player, a.rom, a.save)
    try:
        if a.enter:
            key, frames = a.enter.split(":")
            s.run(int(frames), key)
            s.run(200, "none")
        ex = explore(s, a.limit, a.step)
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "explore.json").write_text(json.dumps({
            "start": ex.start,
            "cells": sorted(ex.parent),
            "doors": [{"pos": p, "key": k, "map": m, "mode": md, "after": list(af)} for (p, k), (m, md, af) in ex.doors.items()],
        }))
        print(f"{len(ex.parent)} cells, {len(ex.doors)} door steps")
        for (p, k), (m, md, af) in sorted(ex.doors.items()):
            print(f"  {p} {k} -> map {m[:8]} mode {md:#x} at {af}")
    finally:
        s.close()


if __name__ == "__main__":
    main()
