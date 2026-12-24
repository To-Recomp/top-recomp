"""tools/gba_session.py against a stand-in player that speaks the `--repl` protocol (no game needed)."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gba_session as gs  # noqa: E402

FAKE = """#!/usr/bin/env python3
import sys
frames = 0
snaps = {}
for line in sys.stdin:
    t = line.split()
    if t[0] == "run":
        frames += int(t[1])
        print(f"frame={frames} fb_hash=00 audio_hash=00 pc=08000000")
    elif t[0] == "snap":
        snaps[t[1]] = frames
    elif t[0] == "restore":
        frames = snaps[t[1]]
        print(f"frame={frames}")
    elif t[0] == "bad":
        print("err no such thing", flush=True)
        continue
    elif t[0] == "quit":
        print("ok")
        break
    print("ok", flush=True)
"""


@pytest.fixture
def session(tmp_path):
    player = tmp_path / "fake_player.py"
    player.write_text(FAKE)
    s = gs.Session([sys.executable, player], "rom.gba", out=tmp_path / "out")
    yield s
    s.close()


def test_keymask_names_hex_and_none():
    assert gs.keymask("a+up") == 0x41
    assert gs.keymask("0x30") == 0x30
    assert gs.keymask("none") == 0
    with pytest.raises(ValueError):
        gs.keymask("fire")


def test_script_export_starts_each_key_change_at_the_frame_that_has_it_counted_from_one(session):
    session.run(10, "none")
    session.tap("a")  # 4 frames of A, 16 of nothing
    session.run(5, "right")
    # frames 1-10 nothing, 11-14 A, 15-30 nothing, 31-35 right
    assert session.script() == "1 0\n11 1\n15 0\n31 10\n"


def test_restore_goes_back_to_the_branch_it_was_taken_on_even_after_other_restores(session):
    session.run(10, "a")
    session.snap("one")
    session.run(20, "b")
    session.snap("two")
    session.restore("one")
    session.run(5, "up")
    session.restore("two")  # a snapshot of the discarded branch: its own history comes back
    assert session.script() == "1 1\n11 2\n"
    session.restore("one")
    assert session.script() == "1 1\n"


def test_pokes_are_recorded_with_the_frame_they_land_before_and_follow_restores_and_resets(session):
    session.run(10, "none")
    session.poke(0x03001524, 1, 2)  # before frame 11
    session.snap("p")
    session.run(5, "a")
    session.poke(0x03001BF8, 0x30, 4)  # before frame 16
    assert session.poke_args() == [
        "--poke", "11:3001524:1", "--poke", "11:3001525:0",
        "--poke", "16:3001bf8:30", "--poke", "16:3001bf9:0", "--poke", "16:3001bfa:0", "--poke", "16:3001bfb:0",
    ]
    session.restore("p")
    assert session.poke_args() == ["--poke", "11:3001524:1", "--poke", "11:3001525:0"]
    session.reset()
    assert session.poke_args() == []


def test_play_follows_an_input_script_like_the_headless_runner_and_stops_at_until(session, tmp_path):
    script = tmp_path / "in.txt"
    script.write_text("# comment\n5 1\n9 0\n20 8\n")
    session.play(script, until=12)
    assert session.script() == "1 0\n5 1\n9 0\n"
    assert session.cmd("run 0").startswith("frame=12")
    session.play(script, until=25)  # continues where the last play ended
    assert session.script() == "1 0\n5 1\n9 0\n20 8\n"
    assert session.played == 25


def test_player_errors_raise_and_an_interrupted_reply_is_discarded(session):
    with pytest.raises(RuntimeError, match="no such thing"):
        session.cmd("bad")
    session.proc.stdin.write("run 3\n")  # a command whose reply was never read (deadline, Ctrl-C)
    session.proc.stdin.flush()
    session.pending = 1
    assert session.cmd("run 4").startswith("frame=7")
