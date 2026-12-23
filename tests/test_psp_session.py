import stat
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import psp_session as ps  # noqa: E402

# A stand-in for `top_psp --control`: 64 bytes of RAM, a frame counter, the protocol of psprt/control.hpp, and noise on stdout.
FAKE = r'''#!/usr/bin/env python3
import sys
ram = bytearray(64)
frame = 0
print("diagnostic line that is not part of the protocol", flush=True)
for line in sys.stdin:
    w = line.split()
    if not w:
        continue
    if w[0] == "run":
        frame += int(w[1]); print(f"ok frame {frame}", flush=True)
    elif w[0] == "press":
        print("ok" if w[1] in ("cross", "start") else "err press BUTTONS HOLD", flush=True)
    elif w[0] == "peek":
        a = int(w[1], 0) - 0x08000000; n = int(w[2])
        print("ok " + ram[a:a + n].hex(), flush=True)
    elif w[0] == "poke":
        a = int(w[1], 0) - 0x08000000; b = bytes.fromhex(w[2]); ram[a:a + len(b)] = b; print("ok", flush=True)
    elif w[0] == "dump":
        open(w[1], "wb").write(bytes(ram)); print("ok", flush=True)
    elif w[0] == "stats":
        print(f"ok frames={frame} fog=12", flush=True)
    elif w[0] == "hash":
        print(f"ok {frame:016x}", flush=True)
    elif w[0] == "quit":
        print("ok", flush=True); break
'''


@pytest.fixture
def player(tmp_path):
    p = tmp_path / "fake_player"
    p.write_text(FAKE)
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


def test_a_session_runs_frames_and_reads_and_writes_memory(player):
    with ps.PspSession(player) as s:
        assert s.run(120) == 120
        assert s.tap("cross", hold=3, wait=10) == 133
        s.poke32(0x08000008, 0xDEADBEEF)
        assert s.peek32(0x08000008) == 0xDEADBEEF
        s.poke16(0x0800000C, 0x1234)
        s.poke8(0x0800000F, 0x56)
        assert s.peek(0x0800000C, 4) == bytes([0x34, 0x12, 0, 0x56])
        assert s.hash() == 133
        assert s.stats() == {"frames": 133, "fog": 12}
        assert s.replay_args() == ["--press", "120:cross:3", "--poke", "133:0x8000008:efbeadde", "--poke", "133:0x800000c:3412", "--poke", "133:0x800000f:56"]
        ram = s.dump()
        assert len(ram) == 64 and ps.find(ram, bytes.fromhex("efbeadde")) == [0x08000008]


def test_an_error_answer_raises_and_the_session_goes_on(player):
    with ps.PspSession(player) as s:
        with pytest.raises(ps.SessionError):
            s.press("nonsense")
        assert s.run(1) == 1


def test_a_game_that_ends_is_reported(player):
    s = ps.PspSession(player)
    s.close()
    with pytest.raises(ps.SessionError):
        s.run(1)


def test_changed_words_between_two_dumps():
    a = bytes(16)
    b = bytearray(16)
    b[8:12] = (7).to_bytes(4, "little")
    assert ps.changed(a, bytes(b)) == [(0x08000008, 0, 7)]
