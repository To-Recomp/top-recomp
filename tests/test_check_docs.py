import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_docs  # noqa: E402


def test_the_repository_is_consistent():
    assert check_docs.check(ROOT) == []


def tree(tmp_path: Path) -> Path:
    dest = tmp_path / "repo"
    shutil.copytree(ROOT, dest, ignore=shutil.ignore_patterns(".git", "target", "__pycache__", ".pytest_cache", "generated"))
    return dest


def test_broken_link_missing_path_and_wrong_status_are_reported(tmp_path):
    t = tree(tmp_path)
    (t / "docs" / "x.md").write_text("[gone](nowhere.md) and `scripts/missing.sh` and `tools/*`\n")
    readme = (t / "README.md").read_text().replace("| `sfc-jp` | Super Famicom | Japan | `alpha`", "| `sfc-jp` | Super Famicom | Japan | `beta`")
    (t / "README.md").write_text(readme)
    problems = check_docs.check(t)
    assert "docs/x.md: broken link (nowhere.md)" in problems
    assert "docs/x.md: `scripts/missing.sh` does not exist" in problems
    assert not any("tools/*" in p for p in problems)
    assert any("sfc-jp should be alpha" in p for p in problems)


def test_undefined_status_and_bad_hash_are_reported(tmp_path):
    t = tree(tmp_path)
    text = (t / "dumps.toml").read_text().replace('status = "alpha"', 'status = "shiny"', 1)
    text = text.replace("fdecb234f416eb1cc1924e4f3d52c080c5bcd8d0", "xyz", 1)
    (t / "dumps.toml").write_text(text)
    problems = check_docs.check(t)
    assert any("unknown status 'shiny'" in p for p in problems)
    assert any("bad sha1" in p for p in problems)
