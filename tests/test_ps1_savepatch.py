import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ps1_savepatch as sp  # noqa: E402


def test_patch_sets_the_map_and_keeps_the_block_sum_consistent():
    card = bytearray(range(256)) * 512  # 128 KiB of arbitrary bytes
    out = sp.patch(bytes(card), 5)
    base = sp.BLOCK
    assert out[base + 0x11D8] == 5 and out[base + 0x1748] == 5
    assert int.from_bytes(out[base + sp.SUM_AT : base + sp.SUM_AT + 3], "little") == sum(out[base : base + sp.SUM_AT]) & 0xFFFFFF
    assert out[:base] == bytes(card[:base]) and out[base + 0x2000 :] == bytes(card[base + 0x2000 :])


def test_map_ids_above_255_are_written_as_16_bit_and_out_of_range_ids_are_refused():
    card = bytes(0x10000)
    out = sp.patch(card, 625)
    base = sp.BLOCK
    for off in sp.MAP_OFFSETS:
        assert out[base + off : base + off + 2] == (625).to_bytes(2, "little")
    with pytest.raises(ValueError):
        sp.patch(card, 626)
