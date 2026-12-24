import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import psp_cheats as pc  # noqa: E402

INI = """
;comment
_S ULJS-00293
_C0 Some Party
_L 0x008893D0 0x00000001
_L 0x108893D2 0x00000102
_L 0x208893D4 0x04030201
_L 0xD082E889 0x20000080
_C1 Other
_L 0x10889AB8 0x00001234
"""


class Fake:
    def __init__(self):
        self.frame = 0
        self.writes = []

    def poke(self, addr, data):
        self.writes.append((addr, bytes(data)))

    def run(self, n):
        self.frame += n
        return self.frame


def test_parse_widths_and_addresses():
    codes = pc.parse_ppsspp_cheats(INI)
    # the type nibble picks the width, the rest is an offset from 0x08800000; conditional codes (0xD...) are not plain writes
    assert codes["Some Party"] == [
        (0x090893D0, b"\x01"),
        (0x090893D2, b"\x02\x01"),
        (0x090893D4, bytes([1, 2, 3, 4])),
    ]
    assert codes["Other"] == [(0x09089AB8, b"\x34\x12")]


def test_hold_rewrites_every_step_and_runs_all_frames():
    s = Fake()
    assert pc.hold(s, [(0x09000000, b"\x01")], 10, step=4) == 10
    assert len(s.writes) == 3  # frames 0, 4 and 8


def test_fve_party_writes_both_copies():
    s = Fake()
    pc.fve_party(s, [1, 2, 3, 4, 5])
    assert s.writes == [(a, struct.pack("<5H", 1, 2, 3, 4, 5)) for a in pc.FVE_PARTY]


def test_fve_unlock_all_fills_the_record_of_each_character():
    s = Fake()
    pc.fve_unlock_all(s, hp=777, tp=55)
    by_addr = dict(s.writes)
    mint = pc.FVE_RECORDS + 1 * pc.FVE_RECORD_SIZE
    assert by_addr[mint] == struct.pack("<3H", 777, 777, 777)
    assert by_addr[mint + 6] == struct.pack("<4H", 55, 55, 55, 55)
    assert by_addr[mint + 0x3C] == bytes(range(0x5B, 0x6D))
    chester = pc.FVE_RECORDS + 4 * pc.FVE_RECORD_SIZE
    assert by_addr[chester + 0x3C][0] == 0x25


def test_ndx_debug_room_writes_target_the_next_map_and_the_debug_flag():
    assert pc.ndx_debug_room_writes() == [(0x09089AAC, b"\x05\x00"), (0x0908A0A4, b"\x01")]
    s = Fake()
    pc.hold(s, pc.ndx_debug_room_writes(), 6, step=3)
    assert len(s.writes) == 4


def test_a_cheat_that_patches_the_program_text_is_told_from_a_data_cheat():
    assert pc.patches_code([(0x08804100, b"\x01\x00\x02\x24")])
    assert pc.patches_code([(0x0894FFFE, b"\x00\x00\x00\x00")])  # straddles the end of the text
    assert not pc.patches_code([(0x09088F20, b"\x01"), (0x090C546C, b"\x00\x00\x00\x00")])
