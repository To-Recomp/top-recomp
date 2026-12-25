import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import psp_soak as ps  # noqa: E402

SUMMARY = """psprt: sceIoDevctl(mscmhc0:, 0x02025806) answered with 0
ran 380.62 s, 22800 frames (59.90 frames per second)
sound: 122 underruns, 75300 ms of silence after the start, 238000 ms dropped
sound device: 16000 callbacks of 23.2 ms, 3 late, longest gap 61.5 ms; queue 64 ms on average, 12 ms at the lowest, target 100 ms; 22000 frames paced by the device, 800 by the clock
game thread: 12 frames took longer than a video frame to run (3 longer than two), longest 61.2 ms
window: longest texture upload 1.5 ms, longest present 640.2 ms, 4 presents over 100 ms
"""


def test_summary_is_read_from_the_players_stderr():
    r = ps.parse_summary(SUMMARY)
    assert (r["seconds"], r["frames"], r["fps"]) == (380.62, 22800, 59.90)
    assert (r["underruns"], r["silence_ms"], r["dropped_ms"]) == (122, 75300.0, 238000.0)
    assert (r["callbacks"], r["late_callbacks"], r["longest_gap_ms"], r["target_ms"]) == (16000, 3, 61.5, 100.0)
    assert (r["device_paced"], r["clock_paced"]) == (22000, 800)
    assert (r["slow_frames"], r["very_slow_frames"], r["longest_frame_ms"]) == (12, 3, 61.2)
    assert (r["upload_ms"], r["present_ms"], r["slow_presents"]) == (1.5, 640.2, 4)


def test_a_run_without_sound_counters_gives_none_of_them():
    r = ps.parse_summary("ran 1.00 s, 60 frames (60.00 frames per second)\n")
    assert "underruns" not in r and r["frames"] == 60


def test_press_files_of_the_soak_routes_are_well_formed():
    tools = Path(__file__).resolve().parents[1] / "tools"
    for name in ("psp-soak-fve.press", "psp-soak-ndx.press", "ps1-soak.press"):
        args = ps.press_file_args(tools / name)
        assert len(args) > 100 and args[0] == "--press"
        assert args[1].split(":")[0].isdigit()


def test_save_and_continue_routes_are_well_formed():
    tools = Path(__file__).resolve().parents[1] / "tools"
    for name in ("psp-route-fve.press", "psp-route-ndx.press"):  # new game to the world map and Save (the soak route, then more)
        args = ps.press_file_args(tools / name)
        soak = ps.press_file_args(tools / name.replace("route", "soak"))
        assert args[: len(soak)] == soak and len(args) > len(soak) + 100
    for name in ("psp-continue-fve.press", "psp-continue-ndx.press"):  # title, Continue, field menu
        args = ps.press_file_args(tools / name)
        assert 4 <= len(args) // 2 <= 10


def test_a_press_file_gives_press_arguments_and_rejects_nonsense(tmp_path):
    f = tmp_path / "p.press"
    f.write_text("10:start:4\n\n20:cross+up:2\n")
    assert ps.press_file_args(f) == ["--press", "10:start:4", "--press", "20:cross+up:2"]
    for bad in ("10:start", "10:jump:4", "10:start:0", "x:start:4", "20:up:4\n10:up:4"):
        f.write_text(bad + "\n")
        with pytest.raises(ValueError):
            ps.press_file_args(f)


def test_a_press_file_carries_pokes_of_data_not_of_code(tmp_path):
    f = tmp_path / "p.press"
    f.write_text("10:start:4\npoke 12:0x0908a0a4:01\n20:cross:2\n")
    assert ps.press_file_args(f) == ["--press", "10:start:4", "--poke", "12:0x0908a0a4:01", "--press", "20:cross:2"]
    for bad in ("poke 12:0x0908a0a4", "poke 12:0x0908a0a4:zz", "poke x:0x0908a0a4:01", "poke 12:0908a0a4:01", "poke 12:0x08804100:01"):  # the last is program text
        f.write_text(bad + "\n")
        with pytest.raises(ValueError):
            ps.press_file_args(f)


def test_mash_expands_to_press_arguments():
    assert ps.mash_args("100:300:100:circle") == ["--press", "100:circle:4", "--press", "200:circle:4", "--press", "300:circle:4"]
    assert ps.mash_args("5:5:1:cross+up:2") == ["--press", "5:cross+up:2"]
    for bad in ("1:2:3", "10:5:1:up", "1:5:0:up", "1:5:1:up:0"):
        with pytest.raises(ValueError):
            ps.mash_args(bad)


def test_stalls_run_in_time_order():
    assert ps.stall_plan(["30:2", "10:1.5"]) == [(10.0, 1.5), (30.0, 2.0)]
