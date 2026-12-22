"""The measurements of tools/window_test.py must see what they claim to see: synthetic signals with known faults."""
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")  # the window tools need it; the CI python job does not install it

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import winlib as wl  # noqa: E402

RATE = 48000


def tone(freq, seconds, amp=0.3):
    t = np.arange(int(RATE * seconds)) / RATE
    x = amp * np.sin(2 * np.pi * freq * t) + 0.5 * amp * np.sin(2 * np.pi * 2.01 * freq * t)
    return np.stack([x, x], axis=1)


def test_dominant_frequency_and_lag():
    x = tone(440, 3)
    assert abs(wl.dominant_freqs(x, RATE, count=1)[0] - 440) < 2
    delayed = np.concatenate([np.zeros((2400, 2)), x])
    lag = wl.best_lag(x.mean(axis=1), delayed.mean(axis=1), RATE)
    assert abs(lag - 0.05) < 0.0005


def test_dropout_found_but_misaligned_onset_is_not():
    x = tone(440, 2).mean(axis=1)
    y = x.copy()
    y[40000:40800] = 0  # 16 ms of lost audio
    assert wl.dropouts(x[:, None], y[:, None], RATE) >= 1
    onset = x.copy()
    onset[:48000 // 400] = 0  # 2.5 ms late start of the signal: a timing shift, not a dropout
    assert wl.dropouts(x[:, None], onset[:, None], RATE) == 0


def test_click_found_in_clean_signal_only():
    x = tone(220, 2).mean(axis=1)
    y = x.copy()
    y[30000:] += 0.5  # a step
    assert wl.residual_clicks(x[:, None], y[:, None], RATE) >= 1
    assert wl.residual_clicks(x[:, None], x[:, None], RATE) == 0


def test_spectral_similarity_ignores_small_shift_not_different_music():
    a = tone(300, 3).mean(axis=1)
    shifted = np.roll(a, 240)  # 5 ms
    other = tone(777, 3).mean(axis=1)
    assert wl.spectral_similarity(a, shifted) > 0.99
    assert wl.spectral_similarity(a, other) < 0.7


def test_resample_keeps_pitch():
    x = tone(500, 2)
    y = wl.resample_to(x, RATE, 32000)
    assert abs(wl.dominant_freqs(y, 32000, count=1)[0] - 500) < 2
