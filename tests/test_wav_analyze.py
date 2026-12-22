import sys
import wave
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import wav_analyze as wa  # noqa: E402

RATE = 44100


def tone(seconds, hz, amp=8000.0, right=1.0):
    t = np.arange(int(seconds * RATE)) / RATE
    s = amp * np.sin(2 * np.pi * hz * t)
    return np.stack([s, s * right], axis=1).astype("<i2")


def test_tone_level_frequency_and_balance():
    r = wa.analyze(tone(3, 1000, right=0.5), RATE, tone=1000)
    assert r["tone_energy_share"] > 0.99
    assert all(abs(s["dominant_hz"] - 1000) < 5 for s in r["per_second"])
    assert abs(r["lr_balance_db"] - 6.0) < 0.2
    assert r["clipped_share"] == 0 and r["dropouts_at"] == [] and r["silent_seconds_share"] == 0


def test_a_gap_of_zeros_inside_a_signal_is_a_dropout_but_leading_silence_is_not():
    d = np.concatenate([np.zeros((RATE, 2), "<i2"), tone(1, 440), np.zeros((441, 2), "<i2"), tone(1, 440)])
    r = wa.analyze(d, RATE)
    assert r["dropouts_at"] == [2.0]
    assert r["silent_seconds_share"] == 0.333


def test_clipping_and_wav_roundtrip(tmp_path):
    t = np.arange(RATE) / RATE
    s = (40000.0 * np.sin(2 * np.pi * 100 * t)).clip(-32768, 32767)
    d = np.stack([s, s], axis=1).astype("<i2")
    p = tmp_path / "x.wav"
    with wave.open(str(p), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(d.tobytes())
    data, rate = wa.load(str(p), False, 0)
    assert rate == RATE and (data == d).all()
    assert wa.analyze(data, rate)["clipped_share"] > 0.15
