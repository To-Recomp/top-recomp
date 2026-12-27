import hashlib
import io
import os
import subprocess
import tarfile
import zipfile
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
def test_linux_archive_carries_its_own_python_and_sdl3(tmp_path):
    py = tmp_path / "py"
    (py / "python" / "bin").mkdir(parents=True)
    (py / "python" / "bin" / "python3").write_text("#!/bin/sh\n")
    (py / "python" / "bin" / "python3").chmod(0o755)
    (py / "python" / "bin" / "python").symlink_to("python3")  # python-build-standalone ships symlinks
    os.link(py / "python" / "bin" / "python3", py / "python" / "bin" / "python3.12")
    pytgz = tmp_path / "python.tar.gz"
    with tarfile.open(pytgz, "w:gz") as t:
        t.add(py / "python", arcname="python")
    sdl = tmp_path / "sdl3"
    (sdl / "lib" / "cmake" / "SDL3").mkdir(parents=True)
    (sdl / "lib" / "libSDL3.a").write_bytes(b"!<arch>\n")
    (sdl / "include" / "SDL3").mkdir(parents=True)
    (sdl / "include" / "SDL3" / "SDL.h").write_text("")
    out = tmp_path / "out"
    cmd = [str(ROOT / "scripts" / "package.sh"), "linux", "0.0.0-test", "--out", str(out), "--python-standalone", str(pytgz), "--sdl3", str(sdl)]
    subprocess.run(cmd, check=True, capture_output=True)
    with tarfile.open(out / "top-recomp-0.0.0-test-linux-x86_64.tar.gz") as t:
        names = [n.split("/", 1)[1] for n in t.getnames() if "/" in n]
        links = [m.name for m in t.getmembers() if m.issym() or m.islnk()]
    assert not links, links  # the launcher refuses an archive with links
    for must in ("runtime/python/bin/python3", "runtime/python/bin/python", "sdl3/lib/libSDL3.a", "sdl3/lib/cmake/SDL3", "sdl3/include/SDL3/SDL.h"):
        assert must in names, must
    # a folder that is not the output of scripts/build-sdl3.sh is refused
    (tmp_path / "junk").mkdir()
    bad = subprocess.run(cmd[:-1] + [str(tmp_path / "junk")], capture_output=True, text=True)
    assert bad.returncode != 0 and "build-sdl3.sh" in bad.stderr


def fake_tarball(path, top, files, mode="w:gz"):
    with tarfile.open(path, mode) as t:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(f"{top}/{name}")
            info.size = len(data)
            info.mtime = 1_700_000_000
            t.addfile(info, io.BytesIO(data))


@pytest.mark.skipif(os.name == "nt" or not (ROOT / ".git").exists(), reason="needs bash and a git checkout")
def test_archive_carries_the_overlay_and_everything_it_builds_with_so_that_nothing_is_downloaded(tmp_path):
    overlay = tmp_path / "overlay"
    (overlay / "src" / "ui").mkdir(parents=True)
    (overlay / "tests").mkdir()
    (overlay / "CMakeLists.txt").write_text("project(torecomp_overlay)\n")
    (overlay / "src" / "ui" / "CMakeLists.txt").write_text("")
    (overlay / "tests" / "t.cpp").write_text("")
    for cmd in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x"]):
        subprocess.run(["git", "-C", str(overlay), *cmd], check=True)
    imgui, json_, sdl = tmp_path / "imgui.tar.gz", tmp_path / "json.tar.xz", tmp_path / "sdl3.tar.gz"
    fake_tarball(imgui, "imgui-1.92.5", {"imgui.cpp": "", "LICENSE.txt": "MIT", "examples/main.cpp": "", "backends/imgui_impl_sdl3.cpp": ""})
    fake_tarball(json_, "json", {"CMakeLists.txt": "cmake_minimum_required(VERSION 3.1)\nproject(nlohmann_json VERSION 3.11.3)\n", "LICENSE.MIT": "MIT"}, "w:xz")
    fake_tarball(sdl, "SDL3-3.2.28", {"CMakeLists.txt": "", "LICENSE.txt": "zlib", "test/testgl.c": "", "src/SDL.c": ""})
    out = tmp_path / "out"
    base = [str(ROOT / "scripts" / "package.sh"), "windows", "0.0.0-test", "--out", str(out)]
    subprocess.run(base + ["--overlay", str(overlay), "--imgui", str(imgui), "--nlohmann-json", str(json_), "--sdl3-src", str(sdl)], check=True, capture_output=True)
    with zipfile.ZipFile(out / "top-recomp-0.0.0-test-windows-x86_64.zip") as z:
        names = [n.split("/", 1)[1] for n in z.namelist() if "/" in n]
        revisions = z.read("top-recomp-0.0.0-test-windows-x86_64/engine/REVISIONS").decode()
    for must in ("engine/overlay/CMakeLists.txt", "engine/overlay/src/ui/CMakeLists.txt", "engine/imgui/imgui.cpp", "engine/imgui/LICENSE.txt",
                 "engine/imgui/backends/imgui_impl_sdl3.cpp", "engine/nlohmann_json/CMakeLists.txt", "engine/nlohmann_json/LICENSE.MIT", "sdl3-src/CMakeLists.txt",
                 "sdl3-src/LICENSE.txt", "sdl3-src/src/SDL.c"):
        assert must in names, must
    assert "engine/overlay/tests/t.cpp" not in names and "engine/imgui/examples/main.cpp" not in names and "sdl3-src/test/testgl.c" not in names
    assert "overlay " in revisions and "imgui imgui-1.92.5" in revisions and "nlohmann_json 3.11.3" in revisions
    # the overlay without the sources it builds with would make the player's build download them: refused
    bad = subprocess.run(base + ["--overlay", str(overlay)], capture_output=True, text=True)
    assert bad.returncode != 0 and "--imgui" in bad.stderr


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
