import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ps1_unpack as pu  # noqa: E402
from test_dump_identify import build_iso  # noqa: E402


def test_literals_and_an_overlapping_ring_copy():
    # items: literal A, literal B, copy 4 bytes from the ring position the first literal went to (0x1000 - 0x11 in kind 3)
    assert pu.lzss(bytes([0x03, ord("A"), ord("B"), 0xEF, 0xF1]), 3) == b"ABABAB"


def test_flag_byte_is_reloaded_after_eight_items():
    assert pu.lzss(bytes([0xFF]) + b"abcdefgh" + bytes([0xFF]) + b"i", 3) == b"abcdefghi"


def test_ring_starts_with_the_pattern_the_game_builds():
    assert pu.lzss(bytes([0x00, 0x08, 0x00]), 1) == bytes([1, 0, 1])  # [i, 0] pairs over the first 2048 bytes
    assert pu.lzss(bytes([0x00, 0x00, 0x81]), 1) == bytes([0, 255, 0, 255])  # [i, 255] triples from 0x800


def test_write_position_differs_between_kind_1_and_kind_3():
    # a literal, then a copy of 3 from ring position 0xfee, which is the zero-filled byte before kind 3's first write but kind 1's first write
    stream = bytes([0x01, ord("X"), 0xEE, 0xF0])
    assert pu.lzss(stream, 1) == b"XXXX"
    assert pu.lzss(stream, 3) == b"X\0X\0"


def test_kind_3_runs_use_the_15_length_nibble_and_kind_1_does_not():
    assert pu.lzss(bytes([0x00, 0x05, 0x0F, ord("Z")]), 3) == b"Z" * 24  # position < 256: the next byte, position + 19 times
    assert pu.lzss(bytes([0x00, 0x41, 0x2F]), 3) == b"A" * 5  # position 0x241: the byte 0x41, (position >> 8) + 3 times
    assert pu.lzss(bytes([0x00, 0x00, 0x0F]), 1) == bytes([0] * 8 + [1, 0, 1, 0, 1, 0, 1, 0] + [2, 0])  # plain 18-byte copy


def packed(kind: int, stream: bytes, expanded: int) -> bytes:
    return bytes([kind]) + struct.pack("<II", len(stream), expanded) + stream


def test_unpack_expands_stores_and_leaves_other_entries_alone():
    assert pu.unpack(packed(3, bytes([0x03, ord("A"), ord("B"), 0xEF, 0xF1]), 6).ljust(2048, b"\0")) == b"ABABAB"
    assert pu.unpack(packed(0, b"WXYZ", 4).ljust(2048, b"\0")) == b"WXYZ"
    table = bytes([6, 0, 0, 0]) + b"\x04\xb1\x08\x80" * 8  # code that is stored as it is: no valid header
    assert pu.unpack(table) == table
    wrong_size = packed(3, bytes([0x03, ord("A"), ord("B"), 0xEF, 0xF1]), 7).ljust(2048, b"\0")  # header lies about the expanded size
    assert pu.unpack(wrong_size) == wrong_size


def test_run_writes_the_overlays_and_a_config_for_ps1_gen(tmp_path):
    first = packed(3, bytes([0x03, ord("A"), ord("B"), 0xEF, 0xF1]), 6).ljust(2048, b"\0")
    second = bytes([2, 0, 0, 0]) + b"\x11" * 100  # stored code
    data = first + second.ljust(2048, b"\0")
    head = struct.pack("<III", 0 << 11 | 936, 1 << 11 | 5, 2 << 11 | 7)  # the low 11 bits are not an address
    disc = tmp_path / "g.bin"
    build_iso(disc, {"DAT/HEAD.BIN": head, "DAT/DATA.BIN": data, "SLPS_017.70": b"PS-X EXE"}, raw=True)
    cue = tmp_path / "g.cue"
    cue.write_text('FILE "g.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n')
    cfg = tmp_path / "game.cfg"
    cfg.write_text(
        "exe SLPS_017.70  # the program\n"
        "packed_files DAT/HEAD.BIN DAT/DATA.BIN\n"
        "packed_overlay engine 0 0x8008e970\n"
        "packed_overlay other 1 0x800e6008  # stored\n"
        "slot a 0x1000 0x2000\n"
    )
    out = tmp_path / "out"
    assert pu.run(cue, cfg, out) == ["engine", "other"]
    assert (out / "engine.bin").read_bytes() == b"ABABAB"
    assert (out / "other.bin").read_bytes() == second.ljust(2048, b"\0")
    lines = (out / "ps1-gen.cfg").read_text().splitlines()
    assert "exe SLPS_017.70  # the program" in lines and "slot a 0x1000 0x2000" in lines
    assert f"overlay_file engine {(out / 'engine.bin').resolve()} 0x8008e970" in lines
    assert not any(line.startswith("packed_") for line in lines)
