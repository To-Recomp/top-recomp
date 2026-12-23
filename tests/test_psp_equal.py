import json
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import psp_equal as pe  # noqa: E402

# A stand-in for top_psp: prints a hash per frame (flushing every line: CI pipes are block-buffered), writes a wav, and differs in --interpret
# when told to by DIVERGE=<frame>.
FAKE = '''
import os, sys
a = sys.argv[1:]
frames = int(a[a.index("--frames") + 1])
wav = a[a.index("--wav") + 1]
interp = "--interpret" in a
div = int(os.environ.get("DIVERGE", "0"))
for f in range(1, frames + 1):
    h = f * 7 + (1 if interp and div and f >= div else 0)
    print(f, "%016x" % h, flush=True)
data = bytearray(4 * 44100 * 3)
if interp and div:
    data[4 * 44100 * 2 + 10] = 9
open(wav, "wb").write(bytes(data))
'''


def test_identical_runs_report_no_difference(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DIVERGE", raising=False)
    exe = tmp_path / "fake.py"
    exe.write_text(FAKE)
    argv = ["--exe", str(exe), "--disc", "x.iso", "--work", str(tmp_path / "w"), "--frames", "12", "--wrap", shlex.join([sys.executable])]
    assert pe.main(argv) == 0
    r = json.loads(capsys.readouterr().out)
    assert r["frames"] == 12 and r["picture_differences"] == 0 and r["wav_identical"]


def test_a_difference_is_located(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("DIVERGE", "5")
    exe = tmp_path / "fake.py"
    exe.write_text(FAKE)
    argv = ["--exe", str(exe), "--disc", "x.iso", "--work", str(tmp_path / "w"), "--frames", "12", "--wrap", shlex.join([sys.executable])]
    assert pe.main(argv) == 1
    r = json.loads(capsys.readouterr().out)
    assert r["picture_differences"] == 8 and r["first_picture_difference"] == 5
    assert not r["wav_identical"] and r["wav_first_difference_second"] == 2.0


def test_a_failing_run_is_status_2(tmp_path):
    exe = tmp_path / "bad.py"
    exe.write_text("import sys; sys.exit(3)")
    argv = ["--exe", str(exe), "--disc", "x.iso", "--work", str(tmp_path / "w"), "--frames", "2", "--wrap", shlex.join([sys.executable])]
    assert pe.main(argv) == 2
