import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ps1_session as ps  # noqa: E402


def test_press_mash_poke_and_shot_expand_to_runner_arguments():
    text = """
    # comment
    press 300 start
    press 400 up+circle 12   # inline comment
    mash 100 120 10 cross 3
    poke 50 0x80090000 0x1234 2
    poke 60 0x80090004 7
    shot 500
    ram 600
    peek 0x80090000 4
    """
    assert ps.expand(text) == [
        "--press", "300:start:6", "--press", "400:up+circle:12",
        "--press", "100:cross:3", "--press", "110:cross:3", "--press", "120:cross:3",
        "--poke", "50:0x80090000:0x1234:2", "--poke", "60:0x80090004:0x7:4",
        "--shot-at", "500:{out}/shot-500.png", "--dump-ram-at", "600:{out}/ram-600.bin", "--peek", "0x80090000:4",
    ]


def test_watch_directives_expand_to_runner_arguments():
    text = """
    watch 0x80138e2c
    watch 0x800fe9c4 0x30 rw   # reads and writes of a row
    watch 0x80088918 2 c
    watchframes 100 200
    watchmax 50
    """
    assert ps.expand(text) == [
        "--watch", "0x80138e2c:4:w", "--watch", "0x800fe9c4:48:rw", "--watch", "0x80088918:2:c",
        "--watch-frames", "100:200", "--watch-max", "50",
    ]


@pytest.mark.parametrize("line", ["watch", "watch 0x80000000 4 x", "watch 0x80000000 0", "watchframes 5"])
def test_a_bad_watch_line_names_itself(line):
    with pytest.raises(SystemExit) as e:
        ps.expand(line)
    assert line in str(e.value)


def test_random_is_seeded_and_only_uses_the_given_buttons():
    a = ps.expand("random 7 0 200 20 up down cross+circle")
    assert a == ps.expand("random 7 0 200 20 up down cross+circle")
    assert a != ps.expand("random 8 0 200 20 up down cross+circle")
    assert len(a) == 2 * 11
    assert {a[i].split(":")[1] for i in range(1, len(a), 2)} <= {"up", "down", "cross+circle"}


@pytest.mark.parametrize("line", ["press 1 triangel", "jump 1", "press", "random 1 0 10 1"])
def test_a_bad_line_names_itself(line):
    with pytest.raises(SystemExit) as e:
        ps.expand(line)
    assert line in str(e.value)


def test_compare_counts_differing_pictures_and_audio(tmp_path):
    a, b = tmp_path / "a.log", tmp_path / "b.log"
    a.write_text("1 video=aa audio=11 cycles=100 pc_ra=0\n2 video=bb audio=22 cycles=200 pc_ra=0\n3 video=cc audio=33 cycles=300 pc_ra=0\n")
    b.write_text("1 video=aa audio=11 cycles=100 pc_ra=0\n2 video=xx audio=22 cycles=190 pc_ra=0\n3 video=cc audio=34 cycles=305 pc_ra=0\n")
    assert ps.compare(a, b) == {"frames": 3, "video": 1, "audio": 1, "max_cycles": 10}


def test_audio_summary_counts_blocks_that_are_not_silence(tmp_path):
    log = tmp_path / "h.log"
    lines = [f"{f} video=aa audio={ps.SILENCE if f <= 3 else format(f, '016x')} cycles=1 pc_ra=0" for f in range(1, 7)]
    log.write_text("\n".join(lines) + "\n")
    assert ps.audio_summary(log, 3) == [(1, 3, 0, 1), (4, 3, 3, 3)]
    assert ps.audio_summary(log, 4) == [(1, 4, 1, 2), (5, 2, 2, 2)]


@pytest.mark.skipif(sys.platform == "win32", reason="Unix sockets: `serve` is POSIX only")
def test_serve_request_sends_arguments_and_returns_console(tmp_path):
    import socket
    import threading

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import ps1_session

    path = str(tmp_path / "s.sock")
    got = []
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(path)
    srv.listen(1)

    def serve():
        conn, _ = srv.accept()
        data = b""
        while not data.endswith(b"\n\n"):
            data += conn.recv(4096)
        got.append(data.decode())
        conn.sendall(b"stopped after 10 frames\n")
        conn.close()

    t = threading.Thread(target=serve)
    t.start()
    log = tmp_path / "console.log"
    with log.open("wb") as f:
        ps1_session.serve_request(path, ["--press", "5:cross:6", "--frames", "10"], f)
    t.join()
    srv.close()
    assert got == ["--press\n5:cross:6\n--frames\n10\n\n"]
    assert log.read_text() == "stopped after 10 frames\n"


@pytest.mark.parametrize("name", ["ps1-soak-en", "ps1-window-en-save", "ps1-window-en-continue", "ps1-window-jp-save", "ps1-window-jp-continue"])
def test_the_shipped_sessions_expand_to_presses_in_frame_order(name):
    args = ps.expand((Path(ps.__file__).parent / f"{name}.session").read_text())
    frames = [int(a.split(":")[0]) for a in args if not a.startswith("--")]
    assert args.count("--press") > 10
    assert frames[:3] == sorted(frames[:3])
