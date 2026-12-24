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


@pytest.mark.parametrize("name", sorted(sc.SCENARIOS))
def test_scenario_cheats_apply_to_a_slot_and_the_party_ends_up_as_the_scenario_says(name):
    mem = make_slot()
    c = gc.Cheats(mem)
    for word in sc.SCENARIOS[name][0]:
        gc.apply(c, word.split())
    assert c.world == (720, 2448)
    assert gc.SlotMemory(mem.raw()).valid()
    if name == "boss":
        assert (c.char("cress").level, c.char("cress").slots) == (40, [5, 4, 3, 1])
        assert c.char("chester").equipment[0] == 219 and c.item(119) == 15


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
