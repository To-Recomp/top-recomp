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


@pytest.mark.skipif(os.name == "nt" or not (ROOT / ".git").exists(), reason="needs bash and a git checkout")
def test_linux_archive_carries_its_own_python_and_sdl2(tmp_path):
    py = tmp_path / "py"
    (py / "python" / "bin").mkdir(parents=True)
    (py / "python" / "bin" / "python3").write_text("#!/bin/sh\n")
    (py / "python" / "bin" / "python3").chmod(0o755)
    (py / "python" / "bin" / "python").symlink_to("python3")  # python-build-standalone ships symlinks
    os.link(py / "python" / "bin" / "python3", py / "python" / "bin" / "python3.12")
    pytgz = tmp_path / "python.tar.gz"
    with tarfile.open(pytgz, "w:gz") as t:
        t.add(py / "python", arcname="python")
    sdl = tmp_path / "sdl2"
    (sdl / "lib" / "cmake" / "SDL2").mkdir(parents=True)
    (sdl / "lib" / "libSDL2.a").write_bytes(b"!<arch>\n")
    (sdl / "include" / "SDL2").mkdir(parents=True)
    (sdl / "include" / "SDL2" / "SDL.h").write_text("")
    out = tmp_path / "out"
    cmd = [str(ROOT / "scripts" / "package.sh"), "linux", "0.0.0-test", "--out", str(out), "--python-standalone", str(pytgz), "--sdl2", str(sdl)]
    subprocess.run(cmd, check=True, capture_output=True)
    with tarfile.open(out / "top-recomp-0.0.0-test-linux-x86_64.tar.gz") as t:
        names = [n.split("/", 1)[1] for n in t.getnames() if "/" in n]
        links = [m.name for m in t.getmembers() if m.issym() or m.islnk()]
    assert not links, links  # the launcher refuses an archive with links
    for must in ("runtime/python/bin/python3", "runtime/python/bin/python", "sdl2/lib/libSDL2.a", "sdl2/lib/cmake/SDL2", "sdl2/include/SDL2/SDL.h"):
        assert must in names, must
    # a folder that is not the output of scripts/build-sdl2.sh is refused
    (tmp_path / "junk").mkdir()
    bad = subprocess.run(cmd[:-1] + [str(tmp_path / "junk")], capture_output=True, text=True)
    assert bad.returncode != 0 and "build-sdl2.sh" in bad.stderr


@pytest.mark.skipif(os.name == "nt" or not (ROOT / ".git").exists(), reason="needs bash and a git checkout")
def test_linux_archive_carries_the_player_window_library_as_copies(tmp_path):
    lib = tmp_path / "lib"
    (lib / "LICENSES").mkdir(parents=True)
    (lib / "libtorec_player.so.real").write_bytes(b"\x7fELF")
    (lib / "libtorec_player.so").symlink_to("libtorec_player.so.real")  # the archive must hold copies, never links
    (lib / "LICENSES" / "SDL3-LICENSE.txt").write_text("zlib")
    out = tmp_path / "out"
    cmd = [str(ROOT / "scripts" / "package.sh"), "linux", "0.0.0-test", "--out", str(out), "--player-lib", str(lib)]
    subprocess.run(cmd, check=True, capture_output=True)
    with tarfile.open(out / "top-recomp-0.0.0-test-linux-x86_64.tar.gz") as t:
        names = [n.split("/", 1)[1] for n in t.getnames() if "/" in n]
        links = [m.name for m in t.getmembers() if m.issym() or m.islnk()]
    assert not links, links
    assert "playerlib/libtorec_player.so" in names and "playerlib/LICENSES/SDL3-LICENSE.txt" in names
    # a folder without the library is refused
    (tmp_path / "junk").mkdir()
    bad = subprocess.run(cmd[:-1] + [str(tmp_path / "junk")], capture_output=True, text=True)
    assert bad.returncode != 0 and "build-overlay-player.sh" in bad.stderr


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell")
def test_the_entry_point_uses_the_bundled_python_and_drops_leaked_variables(tmp_path):
    """The To-Recomp launcher, started from an AppImage, leaks PYTHONHOME and LD_LIBRARY_PATH: the bundled Python must not see them."""
    root = tmp_path / "top"
    (root / "scripts").mkdir(parents=True)
    (root / "tools").mkdir()
    (root / "runtime" / "python" / "bin").mkdir(parents=True)
    (root / "scripts" / "top").write_bytes((ROOT / "scripts" / "top").read_bytes())
    (root / "scripts" / "top").chmod(0o755)
    (root / "tools" / "top.py").write_text("")
    fake = root / "runtime" / "python" / "bin" / "python3"
    fake.write_text('#!/bin/sh\necho "bundled home=${PYTHONHOME-unset} path=${PYTHONPATH-unset} ld=${LD_LIBRARY_PATH-unset} args=$*"\n')
    fake.chmod(0o755)
    env = {"PATH": os.environ["PATH"], "PYTHONHOME": "/tmp/leak", "PYTHONPATH": "/tmp/leak/lib", "LD_LIBRARY_PATH": "/tmp/leak/usr/lib"}
    r = subprocess.run([str(root / "scripts" / "top"), "prepare", "x.iso"], env=env, capture_output=True, text=True)
    assert r.stdout.strip() == f"bundled home=unset path=unset ld=unset args={root}/tools/top.py prepare x.iso"
