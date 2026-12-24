import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gba_reference as gr  # noqa: E402

RATE = 32768


def melody(seconds, rate=RATE, seed=3):
    """Notes of 0.2 s at random pitches every 0.35 s: what the onset and lag finders must follow."""
    rng = np.random.default_rng(seed)
    x = np.zeros(int(seconds * rate))
    t = np.arange(int(0.2 * rate)) / rate
    for start in np.arange(0.5, seconds - 0.5, 0.35):
        hz = rng.choice([220, 330, 440, 660, 880])
        i = int(start * rate)
        x[i : i + len(t)] += 0.3 * np.sin(2 * np.pi * hz * t) * np.exp(-6 * t)
    return x


def test_resample_keeps_a_tone_and_its_level():
    t = np.arange(RATE * 2) / RATE
    x = 0.5 * np.sin(2 * np.pi * 1000 * t)
    y = gr.resample(x, RATE, 2 * RATE)
    assert len(y) == 2 * len(x)
    assert abs(np.sqrt((y**2).mean()) - np.sqrt((x**2).mean())) < 1e-3


def test_report_finds_the_lag_the_level_difference_and_the_onsets():
    x = melody(20)
    lag = int(0.37 * RATE)
    y = np.concatenate([np.zeros(lag), x])[: len(x)] * 0.5  # later by 370 ms and 6 dB quieter
    r = gr.audio_report(x, y, RATE, max_lag=1.0, block_s=5.0)
    assert abs(r["lag_ms"] - 370) < 2
    assert abs(r["rms_db"][0] - r["rms_db"][1] - 6.02) < 0.3
    assert all(abs(d - 6.02) < 0.5 for d in r["block_level_diff_db"])
    assert r["onset_match"][0] > 0.9 and r["onset_match"][1] > 0.9
    assert all(abs(v) < 5 for v in r["block_lag_ms"])  # no drift against the global lag


def test_report_sees_a_different_tempo_as_drift_and_a_wrong_note_as_a_low_spectrum_match():
    x = melody(30)
    y = gr.resample(x, RATE, int(RATE * 1.02))  # played 2 % too slowly when read back at RATE: later and later
    r = gr.audio_report(x, y, RATE, max_lag=2.0, block_s=5.0)
    lags = r["block_lag_ms"]
    assert lags[-1] - lags[0] > 100  # grows by about 100 ms per 5 s
    z = melody(20, seed=9)  # other pitches
    assert np.median(gr.audio_report(x[: len(z)], z, RATE, max_lag=0.2)["spectrum_corr"]) < 0.9
