import struct
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ps1_avsync as av  # noqa: E402

RATE = 44100


def noise(seconds, seed=1):
    """Band-limited noise (a 400-sample moving average of white noise): a stand-in for music that a small speed change still correlates with."""
    w = np.random.default_rng(seed).normal(0, 20000, int(seconds * RATE) + 399)
    return np.convolve(w, np.ones(400) / 400, mode="valid")


def test_sound_start_is_found_to_the_sample_with_a_different_gain_and_other_sound_around_it():
    ref = noise(25)
    lead = 4.2183
    sig = np.concatenate([noise(lead, seed=2), 0.656 * ref + noise(25, seed=3) * 0.05])
    found = av.sound_start(ref, sig, RATE, window=2.0, step=10.0, search=10.0)
    assert len(found) == 3
    assert all(abs(f["start_s"] - lead) < 2 / RATE for f in found)
    assert all(f["match"] > 0.95 for f in found)


def test_a_drifting_recording_shows_in_the_windows():
    ref = noise(30)
    # the recording plays 0.1 % fast (it is 0.1 % shorter): resampled with linear interpolation
    t = np.arange(int(30 * RATE * 0.999)) / 0.999
    sig = np.interp(t, np.arange(len(ref)), ref)
    starts = [f["start_s"] for f in av.sound_start(ref, sig, RATE, window=2.0, step=10.0, search=3.0)]
    assert 0.015 < starts[0] - starts[-1] < 0.03  # 20 s * 0.1 % = 20 ms earlier at the last window


def test_silence_is_not_a_match():
    ref = noise(6)
    assert av.sound_start(ref, np.zeros(RATE * 8), RATE, window=2.0, step=3.0, search=2.0) == []


def pictures(n, seed=0):
    rng = np.random.default_rng(seed)
    return rng.integers(0, 256, (n, 160, 304, 3), dtype=np.uint8)


def test_pictures_are_found_in_order_and_unrelated_ones_are_not():
    ref = pictures(40)
    rv = np.stack([av.thumb(p) for p in ref])
    stranger = av.thumb(pictures(1, seed=9)[0])
    shown = [rv[3], rv[3], rv[4], stranger, rv[6], rv[10], rv[11]]
    got = av.match_pictures(rv, [x + 0.5 for x in shown])  # a decoder's rounding
    assert got == [3, 3, 4, None, 6, 10, 11]
    assert av.first_visible(got, [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7]) == {3: 0.1, 4: 0.3, 6: 0.5, 10: 0.6, 11: 0.7}


def test_skew_statistics():
    expected = {k: k / 15 for k in range(100)}
    visible = {k: k / 15 + 0.1 + 0.0005 * k / 15 for k in range(100)}  # 100 ms late and 0.5 ms later every second
    r = av.skew_report(visible, expected)
    assert abs(r["median_ms"] - (100 + 0.5 * 49.5 / 15)) < 0.1
    assert abs(r["drift_ms_per_min"] - 30) < 0.1
    assert av.skew_report({1: 0.0}, {1: 0.0}) == {"pictures": 1}


def sector(frame=None, chunk=0, audio=False):
    s = bytearray(av.SECTOR)
    if audio:
        s[18] = 0x64
    else:
        s[18] = 0x48
        struct.pack_into("<IHHI", s, 24, 0x80010160, chunk, 9, frame)
    return bytes(s)


def test_stream_layout_and_movie_end():
    one = [sector(1, 0), sector(1, 1), sector(audio=True), sector(1, 2), sector(2, 0), sector(2, 1)]
    last, audio = av.stream_layout(b"".join(one))
    assert audio == [2] and last == {0: 3, 1: 5}
    both = b"".join(one + [sector(1, 0), sector(1, 1)])  # the next movie starts counting again
    assert av.movie_sectors(both) == 6
    assert av.movie_sectors(b"".join(one)) == 6
