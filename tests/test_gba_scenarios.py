"""The recorded GBA scenarios (tools/gba_scenarios.py): their cheats apply to a save slot and the committed key scripts and poke arguments are well formed."""
import re
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gba_cheat as gc  # noqa: E402
import gba_scenarios as sc  # noqa: E402
from test_gba_cheat import make_slot  # noqa: E402


WORLD_START = {"euclid": (544, 1632)}


@pytest.mark.parametrize("name", sorted(sc.SCENARIOS))
def test_scenario_cheats_apply_to_a_slot_and_the_party_ends_up_as_the_scenario_says(name):
    mem = make_slot()
    c = gc.Cheats(mem)
    for word in sc.SCENARIOS[name][0]:
        gc.apply(c, word.split())
    assert c.world == WORLD_START.get(name, (720, 2448))
    assert gc.SlotMemory(mem.raw()).valid()
    if name == "boss":
        assert (c.char("cress").level, c.char("cress").slots) == (40, [5, 4, 3, 1])
        assert c.char("chester").equipment[0] == 219 and c.item(119) == 15
    if name == "euclid":  # hurt, not weak: the maximum stays, Chester is knocked out, the shops get gald to spend
        cress, chester = c.char("cress"), c.char("chester")
        assert (cress.hp, cress.max_hp, cress.tp, cress.max_tp) == (40, 300, 5, 100)
        assert (chester.hp, chester.status & gc.KO, c.gald) == (0, gc.KO, 3000)


@pytest.mark.parametrize("name", sorted(sc.SCENARIOS))
def test_committed_script_and_pokes_are_well_formed(name):
    lines = [re.sub(r"#.*", "", x).split() for x in (TOOLS / f"gba-sc-{name}.txt").read_text().splitlines()]
    frames = [int(t[0]) for t in lines if t]
    assert frames[0] == 1 and frames == sorted(frames) and len(set(frames)) == len(frames)
    assert all(0 <= int(t[1], 16) <= 0x3FF for t in lines if t)
    assert frames[-1] <= 100_001  # the last release comes with the frame after the run
    args = (TOOLS / f"gba-sc-{name}.args").read_text().split()
    assert args[::2] == ["--poke"] * (len(args) // 2)
    for a in args[1::2]:
        frame, addr, val = a.split(":")
        assert int(frame) >= 10_000 and int(addr, 16) >> 24 in (2, 3) and int(val, 16) <= 0xFF  # after the Continue


class FakeTown:
    """A field as `go` sees it: the player at (x, y) moves 2 pixels a frame unless a wall rectangle is in the way; stepping into the exit strip
    ends the field (mode 0xD) as walking off a map does; snap/restore keep the whole state."""

    WALLS = [(60, 0, 70, 100)]  # a wall with a gap below y = 100
    EXIT = (0, -50, 400, 4)  # the strip along the top edge

    def __init__(self, x=20, y=50):
        self.x, self.y, self.world, self.saved, self.history = x, y, False, {}, []

    def peek(self, addr, n=16):
        if addr == gc.FIELD_POS:
            return self.x.to_bytes(2, "little") + self.y.to_bytes(2, "little")
        if addr == gc.FIELD_MAP:
            return bytes(range(16))
        if addr == gc.MODE:
            return (gc.MODE_WORLD if self.world else gc.MODE_FIELD).to_bytes(4, "little")
        raise AssertionError(hex(addr))

    def run(self, frames, keys=None):
        dx, dy = {"left": (-2, 0), "right": (2, 0), "up": (0, -2), "down": (0, 2)}.get(keys, (0, 0))
        for _ in range(frames):
            nx, ny = self.x + dx, self.y + dy
            if any(a <= nx <= c and b <= ny <= d for a, b, c, d in self.WALLS) or not 0 <= nx <= 400 or ny < -50 or ny > 300:
                break
            self.x, self.y = nx, ny
            if self.y <= 4 and not self.world:
                self.world = True
                break

    def snap(self, name):
        self.saved[name] = (self.x, self.y, self.world)

    def restore(self, name):
        self.x, self.y, self.world = self.saved[name]


def test_go_walks_round_a_wall_and_stops_on_the_target_without_leaving_the_map():
    s = FakeTown()
    assert sc.go(s, 120, 50, tol=1) == (120, 50)
    assert s.x == 120 and s.y == 50 and not s.world
    # a target next to the exit strip: a side step that crosses it is taken back and tried again
    assert sc.go(s, 30, 10, tol=1) == (30, 10) and not s.world


def test_go_says_where_it_started_when_the_target_cannot_be_reached():
    s = FakeTown()
    with pytest.raises(RuntimeError, match=r"no way to \(65, 50\) from"):
        sc.go(s, 65, 50, steps=300)


class Stumbling(FakeTown):
    """The first frame of every run is lost (a villager in the way): the key runs of a route fall short."""

    def run(self, frames, keys=None):
        super().run(frames - 1 if frames > 1 else frames, keys)


def test_follow_holds_each_key_until_its_corner_even_when_frames_are_lost():
    s = Stumbling()
    sc.follow(s, (20, 50), [("down", 30), ("right", 30), ("up", 10)])
    assert (s.x, s.y) == (80, 90)


def test_follow_gives_up_with_the_position_when_a_wall_stays_in_the_way():
    s = FakeTown()
    with pytest.raises(AssertionError, match=r"stuck at \(58, 50\) on the way to \(100, 50\)"):
        sc.follow(s, (20, 50), [("right", 40)])
