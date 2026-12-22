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
