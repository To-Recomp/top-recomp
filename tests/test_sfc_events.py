"""tools/sfc_events.py: the script graph from a hand-made script and a stand-in for the game's own command parsing."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sfc_events as ev  # noqa: E402

BASE = 9
# 0: base, 2: 0, 4: entry (02, id 1, offset 0), 8: end of table
# 9: scene (3 bytes)   12: if (then 23, else 24; one condition of five bytes, then ff)   23: return   24: set flag 55   27: end
SCRIPT = bytes([BASE, 0, 0, 0, 2, 1, 0, 0, 0xFF]
               + [0x0F, 0x00, 0x3A]
               + [0x07, 23 - BASE, 0, 24 - BASE, 0] + [0x00, 0xC1, 0x0C, 0x01, 0x02] + [0xFF]
               + [0x06]
               + [0x31, 0x00, 0x55]
               + [0xFF])
HANDLERS = {0x0F: 0xC40F00, 0x31: 0xC43100}
ARG_BYTES = {0xC40F00: 2, 0xC43100: 2, ev.COND_HANDLER: 5}


def ends(addr, y):
    return y + ARG_BYTES[addr]


def decoder():
    return ev.ScriptDecoder(SCRIPT, HANDLERS, ends)


def test_entry_table_lists_event_ids_with_absolute_offsets():
    assert decoder().entries() == [(1, 9)]


def test_if_takes_its_length_from_the_conditions_and_both_branches_are_followed():
    d = decoder()
    seen = d.explore([9])
    assert sorted(seen) == [9, 12, 23, 24, 27]
    assert seen[9][:2] == (0x0F, 3)
    assert seen[12] == (0x07, 11, [23, 24], False), "7 + 5 + terminator; neither branch falls through"
    assert seen[23][3] is False and seen[27][3] is False


def test_path_leads_to_the_command_that_contains_an_offset_and_none_when_unreachable():
    d = decoder()
    seen = d.explore([9])
    assert d.path(seen, [9], 26) == [9, 12, 24]
    assert d.path(seen, [23], 26) is None


def test_text_shows_names_bytes_and_targets():
    d = decoder()
    seen = d.explore([9])
    assert "set flag" in d.text(24, seen) and "31 00 55" in d.text(24, seen)
    assert d.text(12, seen).endswith("-> 0017, 0018")


def test_a_command_the_game_cannot_parse_is_listed_but_not_followed():
    def failing(addr, y):
        if addr == 0xC43100:
            raise ev.Undecodable("no return")
        return ends(addr, y)

    d = ev.ScriptDecoder(SCRIPT, HANDLERS, failing)
    seen = d.explore([9])
    assert seen[24] == (0x31, 1, [], False)
    assert 27 not in seen, "nothing is decoded behind a command of unknown length"


def test_a_command_without_handler_is_not_run():
    d = ev.ScriptDecoder(SCRIPT, {**HANDLERS, 0x31: 0xC40000}, ends)
    assert d.explore([24])[24] == (0x31, 1, [], False)
