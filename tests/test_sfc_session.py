"""tools/sfc_session.py against a stand-in `session` that speaks its line protocol (no game needed)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sfc_session as ss  # noqa: E402

# Every reply line is flushed: a stand-in that leaves lines in a pipe buffer would hang the driver (run these tests with
# `env -u PYTHONUNBUFFERED` to make sure of it).
FAKE = r"""
import json, sys
log_path = sys.argv[1]
mem = {}
frame = 0
door_after = 3          # the third `seq up` brings the door's target into the map word
seq_up = 0
presses = 0             # `seq a.` presses; the staff roll (BG mode 5) shows after `credits_after` of them
credits_after = 7
log = open(log_path, "a")
def out(*lines):
    for l in lines:
        sys.stdout.write(l + "\n")
        sys.stdout.flush()
for line in sys.stdin:
    t = line.split()
    log.write(line); log.flush()
    c = t[0]
    if c == "peek":
        a, n = int(t[1], 16), int(t[2]) if len(t) > 2 else 1
        out(f"{a:05x}: " + " ".join(f"{mem.get(a + i, 0):02x}" for i in range(n)))
        assert n <= 16
    elif c == "poke":
        a = int(t[1], 16)
        for i, v in enumerate(t[2:]):
            mem[a + i] = int(v, 16)
    elif c in ("run", "seq"):
        frame += 4
        if c == "seq" and t[1].startswith("a."):
            presses += 1
        if c == "seq" and t[1].startswith("up."):
            seq_up += 1
            if seq_up == door_after:
                mem[0x21A1], mem[0x21A2], mem[0x21A4], mem[0x21A5] = 9, 0, 5, 6
    elif c == "call":
        if t[1] == "bad":
            out("ERR call_long: emulation mode")
            continue
        mem[0x70000] = 1  # the routine ran
        out("returned after 12 instructions, a=0000 x=0000 y=0000 carry=0")
    elif c == "ppu":
        out(f"inidisp=0f bgmode={5 if presses >= credits_after else 7:02x} mosaic=00")
    elif c == "break":
        out("stopped at ca8869 in frame 7")
    elif c == "savestate":
        open(t[1], "w").write(json.dumps({str(k): v for k, v in mem.items()}))
    elif c == "quit":
        out(f"ok {frame}")
        break
    out(f"ok {frame}")
"""


@pytest.fixture
def session(tmp_path):
    fake = tmp_path / "fake_session.py"
    fake.write_text(FAKE)
    log = tmp_path / "log.txt"
    s = ss.SfcSession([sys.executable, str(fake)], str(log), stderr=None)  # argv: fake, ROM argument = the log path
    s.log = log
    yield s
    s.close()


def commands(s):
    return [l.split() for l in s.log.read_text().splitlines()]


def test_keymask_accepts_names_hex_and_nothing_and_rejects_unknown_keys():
    assert ss.keymask("right+a") == 0x180
    assert ss.keymask("0x30") == 0x30
    assert ss.keymask("-") == 0
    with pytest.raises(KeyError):
        ss.keymask("fire")


def test_peek_reads_long_ranges_in_sixteen_byte_commands_and_returns_the_bytes_in_order(session):
    session.poke(0x100, *range(40))
    assert list(session.peek(0x100, 40)) == list(range(40))
    peeks = [c for c in commands(session) if c[0] == "peek"]
    assert [(c[1], c[2]) for c in peeks] == [("100", "16"), ("110", "16"), ("120", "8")]


def test_poke_int_is_little_endian_and_masks_each_byte(session):
    session.poke_int(0x6AFF, 0x12345, 3)
    assert list(session.peek(0x6AFF, 3)) == [0x45, 0x23, 0x01]
    assert session.peek_int(0x6AFF, 3) == 0x12345


def test_an_err_reply_raises_with_the_command_and_a_finished_session_is_reported(session):
    with pytest.raises(ss.SessionError, match="call bad.*emulation mode"):
        session.cmd("call bad")
    session.close()
    with pytest.raises(ss.SessionError, match="ended"):
        session.cmd("run 1")


def test_add_member_runs_the_join_routine_with_the_slot_record_and_puts_direct_page_20_back(session):
    session.poke(0x20, 0x77)
    session.add_member(ss.MINT, 2)
    cmds = commands(session)
    call = next(c for c in cmds if c[0] == "call")
    assert call == ["call", "c8898f", f"x={0x6A91 + 0x200:x}"]
    # $20 held the character id while the routine ran, and the caller's value is back afterwards
    before = cmds.index(call)
    assert cmds[before - 1] == ["poke", "20", "2"]
    assert cmds[before + 1] == ["poke", "20", "77"]


def test_members_are_the_slots_whose_character_byte_is_not_zero(session):
    session.poke(ss.PARTY + ss.CHAR, 1)
    session.poke(ss.PARTY + 2 * ss.SLOT + ss.CHAR, 2)
    assert session.members() == [0, 2]


def test_learn_all_techs_and_spells_set_flags_at_their_tables(session):
    session.learn_all_techs()
    session.learn_all_spells(2)
    assert list(session.peek(ss.TECH_FLAGS, 15)) == [1] * 15
    assert list(session.peek(ss.SPELL_FLAGS + 0x40, 27)) == [1] * 27
    assert session.peek(ss.SPELL_FLAGS + 0x40 + 27)[0] == 0
    assert session.peek(ss.TECH_FLAGS - 1)[0] == 0


def test_warp_walks_until_the_door_target_appears_then_rewrites_map_and_tile(session):
    session.warp(0x400, 0x28, 0x60)
    cmds = commands(session)
    assert len([c for c in cmds if c[0] == "seq" and c[1] == "up.4"]) == 3
    assert list(session.peek(ss.MAP_DOOR, 5)) == [0x00, 0x04, 0, 0x28, 0x60]
    assert cmds[-1][:2] == ["seq", "-.300"] or cmds[-2][:2] == ["seq", "-.300"]


def test_warp_without_a_door_gives_up_instead_of_poking(session):
    with pytest.raises(ss.SessionError, match="no door"):
        session.warp(0x400, tries=2)  # the stand-in shows the door only on the third step
    assert list(session.peek(ss.MAP_DOOR, 5)) == [0] * 5


def test_forced_group_is_written_at_the_encounter_breakpoint_not_before(session):
    session.force_battle(group=0xCA)
    cmds = commands(session)
    names = [c[0] for c in cmds]
    brk = names.index("break")
    assert cmds[brk][2] == "ca8869"
    poke_group = next(i for i, c in enumerate(cmds) if c[:2] == ["poke", "3c0"])
    assert cmds[poke_group][2:] == ["ca", "0"]
    assert poke_group > brk
    assert not any(c[:2] == ["poke", "3c0"] for c in cmds[:brk])
    assert cmds[0][:3] == ["poke", "143c", "1"], "the step counter is set to fire on the next step"


def test_unforced_battle_pokes_no_group(session):
    session.force_battle()
    assert not any(c[0] == "break" or c[:2] == ["poke", "3c0"] for c in commands(session))


def test_field_scenario_main_writes_scripts_and_the_state(tmp_path, capsys):
    fake = tmp_path / "fake_session.py"
    fake.write_text(FAKE)
    out = tmp_path / "out"
    # the stand-in takes the ROM argument as its log path
    ss.main(["scenario", "field", "--session", sys.executable, str(fake), "--rom", str(tmp_path / "log.txt"), "--out", str(out)])
    assert (out / "scripts" / "field.txt").exists()
    assert (out / "field.state").exists()
    assert "field.state" in capsys.readouterr().out
    load = [c for c in (tmp_path / "log.txt").read_text().splitlines() if c.startswith("load ")]
    assert load == [f"load {out / 'scripts' / 'field.txt'} {ss.FIELD_FRAME}"]


def test_every_scenario_name_has_a_function():
    assert sorted(ss.SCENARIOS) == ["boss", "casters", "ending", "field", "inn", "party99", "save", "shop", "world"]


def test_heal_party_refills_hp_from_max_hp_and_tp_of_all_four_slots(session):
    for i in range(4):
        r = ss.SfcSession.record(i)
        session.poke_int(r + ss.MAX_HP, 3000 + i, 2)
        session.poke_int(r + ss.HP, 5, 2)
    session.heal_party()
    for i in range(4):
        r = ss.SfcSession.record(i)
        assert session.peek_int(r + ss.HP, 2) == 3000 + i
        assert session.peek_int(r + ss.TP, 2) == 0x1FF


def test_tour_returns_to_the_marked_spot_before_the_warp_and_saves_a_state_per_map(session, tmp_path):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "field.txt").write_text("")
    paths = ss.tour(session, str(tmp_path), str(tmp_path / "scripts"), [0x1E])
    assert [Path(p).name for p in paths] == ["map01e.state"]
    assert all(Path(p).exists() for p in paths)
    names = [c[0] for c in commands(session)]
    assert names.count("back") == 1 and names.index("mark") < names.index("back") < names.index("savestate")


def test_story_flags_are_bits_of_the_flag_array_and_variables_are_bytes(session):
    session.set_flag(0x55)
    session.set_flag(0x56)
    session.set_flag(0xC0)
    session.set_var(0x3C, 3)
    assert session.peek(ss.STORY_FLAGS + 0x0A)[0] == 0x60
    assert session.peek(ss.STORY_FLAGS + 0x18)[0] == 0x01
    assert session.flag(0x55) and session.flag(0xC0) and not session.flag(0x57)
    assert session.peek(ss.STAGE_VARS + 0x3C)[0] == 3


def prepared_scripts(tmp_path):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "field.txt").write_text("")
    return str(tmp_path), str(tmp_path / "scripts")


def test_ending_sets_the_story_before_the_world_loads_steps_down_and_presses_a_until_the_staff_roll(session, tmp_path):
    what = ss.scenario_ending(session, *prepared_scripts(tmp_path))
    cmds = commands(session)
    settle = next(i for i, c in enumerate(cmds) if c[:2] == ["seq", "-.300"])
    pokes = {c[1]: c[2:] for c in cmds[:settle] if c[0] == "poke"}
    assert pokes["14a5"] == ["1", "4"], "era word: the world script's init reads it when the map loads"
    assert pokes["14db"] == ["1"] and pokes["14cd"] == ["20"] and pokes["9d87"] == ["3"]
    assert pokes["21a1"] == ["1", "4"] and pokes["21a4"] == ["2f", "98"], "ruined world map, one tile above the Yggdrasil tile"
    step = next(i for i, c in enumerate(cmds) if c[:2] == ["seq", "down.16"])
    assert step > settle, "the step onto the tile is input, after the map is up"
    assert [c[1] for c in cmds[step:] if c[0] == "seq"].count("a.6") == 7, "stops at the first press that shows BG mode 5"
    assert "staff roll" in what


def test_ending_reports_a_staff_roll_that_never_starts(session, tmp_path):
    with pytest.raises(ss.SessionError, match="staff roll"):
        ss.scenario_ending(session, *prepared_scripts(tmp_path), max_presses=3)
def test_add_item_uses_the_first_free_slot_marks_it_identified_and_stacks_on_a_second_call(session):
    session.poke(ss.ITEM_IDS, 0xF2, 0x17)
    session.poke(ss.ITEM_COUNTS, 2, 0x83)  # an apple gummy x2 and a Protect Ring x3 (bit 7 set on the ring)
    session.add_item(ss.STONE_CHECK, 4)
    assert list(session.peek(ss.ITEM_IDS, 3)) == [0xF2, 0x17, ss.STONE_CHECK]
    assert list(session.peek(ss.ITEM_COUNTS, 3)) == [2, 0x83, 0x84]
    session.add_item(ss.STONE_CHECK, 2)
    assert list(session.peek(ss.ITEM_COUNTS, 3)) == [2, 0x83, 0x86], "the same item stacks instead of taking a second slot"
    assert session.item_count(ss.STONE_CHECK) == 6
    assert session.item_count(0x17) == 3, "the identified bit is not part of the count"
    assert session.item_count(0xF2) == 2
    assert session.item_count(0x01) == 0
