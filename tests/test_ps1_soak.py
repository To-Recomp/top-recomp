import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ps1_session as ps  # noqa: E402
import ps1_soak as soak  # noqa: E402


def log(path: Path, rows: list[tuple[str, str, int]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{i} {p} {a} cycles={c}\n" for i, (p, a, c) in enumerate(rows)))
    return path


def test_report_counts_differences_and_distinct_pictures(tmp_path):
    quiet = "audio=" + ps.SILENCE
    rows = [("p1", quiet, 10), ("p2", "audio=1111", 10), ("p2", "audio=2222", 10), ("p3", quiet, 10)]
    log(tmp_path / "g" / "hash.log", rows)
    log(tmp_path / "i" / "hash.log", rows)
    (tmp_path / "g" / "c").write_bytes(b"card")
    (tmp_path / "i" / "c").write_bytes(b"card")
    lines, ok = soak.report(tmp_path / "g", tmp_path / "i", tmp_path / "g" / "c", tmp_path / "i" / "c")
    assert ok
    assert lines[0].startswith("4 frames: 0 pictures differ, 0 audio blocks differ")
    assert "3 distinct pictures, 2 audio blocks not silent" in lines[2]


def test_one_changed_picture_or_card_byte_fails_the_soak(tmp_path):
    rows = [("p1", "audio=1", 5), ("p2", "audio=2", 5)]
    log(tmp_path / "g" / "hash.log", rows)
    log(tmp_path / "i" / "hash.log", [rows[0], ("p9", "audio=2", 5)])
    for d in "gi":
        (tmp_path / d / "c").write_bytes(b"x")
    lines, ok = soak.report(tmp_path / "g", tmp_path / "i", tmp_path / "g" / "c", tmp_path / "i" / "c")
    assert not ok and "1 pictures differ" in lines[0]
    log(tmp_path / "i" / "hash.log", rows)
    (tmp_path / "i" / "c").write_bytes(b"y")
    lines, ok = soak.report(tmp_path / "g", tmp_path / "i", tmp_path / "g" / "c", tmp_path / "i" / "c")
    assert not ok and "DIFFER" in lines[1]


def test_the_english_soak_session_expands():
    args = ps.expand((Path(__file__).resolve().parents[1] / "tools" / "ps1-soak-en.session").read_text())
    presses = [args[i + 1] for i in range(0, len(args), 2) if args[i] == "--press"]
    assert len(presses) > 10000 and presses[0] == "3500:cross:6"
