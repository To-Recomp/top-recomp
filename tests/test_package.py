import hashlib
import os
import subprocess
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = (".iso", ".cue", ".sfc", ".smc", ".gba", ".bin", ".dol", ".sav", ".srm", ".mcd")


@pytest.mark.skipif(os.name == "nt" or not (ROOT / ".git").exists(), reason="needs bash and a git checkout")
def test_linux_archive_holds_the_player_side_and_no_game_file(tmp_path):
    players = tmp_path / "players"
    players.mkdir()
    for p in ("top-sfc", "top-gba"):
        (players / p).write_text("generic player")
    out = tmp_path / "out"
    subprocess.run([str(ROOT / "scripts" / "package.sh"), "linux", "0.0.0-test", "--out", str(out), "--players", str(players)], check=True,
                   capture_output=True)
    archive = out / "top-recomp-0.0.0-test-linux-x86_64.tar.gz"
    sums = (out / "SHA256SUMS").read_text().split()
    assert sums == [hashlib.sha256(archive.read_bytes()).hexdigest(), archive.name]
    with tarfile.open(archive) as t:
        names = [n.split("/", 1)[1] for n in t.getnames() if "/" in n]
    top = "top-recomp-0.0.0-test-linux-x86_64"
    for must in ("VERSION", "recomplauncher.json", "scripts/top", "tools/top.py", "dumps.toml", "bin/top-sfc", "bin/top-gba", "README.md",
                 "config/gba-eu.cover", "sfc/build.rs"):
        assert must in names, must
    assert "scripts/top.cmd" not in names and not any(n.startswith((".github/", "tests/")) for n in names)
    assert not [n for n in names if n.endswith(FORBIDDEN) or n.startswith(("generated/", "extracted/", "saves/"))]
    with tarfile.open(archive) as t:
        assert t.extractfile(f"{top}/VERSION").read().decode().strip() == "0.0.0-test"
