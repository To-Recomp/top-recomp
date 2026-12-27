"""The toolchain `top prepare` finds or downloads by itself (Windows: llvm-mingw, Linux: Zig; both with CMake and Ninja): pins, download,
unpacking, selection, doctor, the SDL3 check of Linux, and tools/toolchain_check.py."""
import hashlib
import io
import os
import shutil
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import top  # noqa: E402
import toolchain_check as tcc  # noqa: E402


def make_zip(path: Path, members: dict[str, bytes]) -> str:
    with zipfile.ZipFile(path, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_tar(path: Path, members: dict[str, bytes], links: dict[str, str] | None = None) -> str:
    with tarfile.open(path, "w:gz") as t:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o755 if "/bin/" in name or name.endswith("/zig") else 0o644
            t.addfile(info, io.BytesIO(data))
        for name, target in (links or {}).items():
            info = tarfile.TarInfo(name)
            info.type = tarfile.SYMTYPE
            info.linkname = target
            t.addfile(info)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def os_pins(monkeypatch, tmp_path, windows: bool):
    """Small archives with the layout of the real ones, served as file:// URLs; the host looks like Windows or Linux."""
    monkeypatch.setattr(top, "WINDOWS", windows)
    monkeypatch.setattr(top, "LINUX", not windows)
    src = tmp_path / "src"
    src.mkdir(exist_ok=True)
    if windows:
        layouts = {
            "llvm-mingw": ("llvm-mingw-1-ucrt-x86_64/", ["bin/x86_64-w64-mingw32-clang.exe", "bin/x86_64-w64-mingw32-clang++.exe", "i686-w64-mingw32/lib/x.a", "share/doc/y"]),
            "cmake": ("cmake-1-windows-x86_64/", ["bin/cmake.exe", "doc/z.html"]),
            "ninja": ("", ["ninja.exe"]),
        }
        skips = {"llvm-mingw": ("i686-w64-mingw32/", "share/"), "cmake": ("doc/",), "ninja": ()}
    else:
        layouts = {"zig": ("zig-1/", ["zig", "lib/libc/x.h", "doc/langref.html"]), "cmake": ("cmake-1-linux-x86_64/", ["bin/cmake", "doc/z.html"]), "ninja": ("", ["ninja"])}
        skips = {"zig": ("doc/",), "cmake": ("doc/",), "ninja": ()}
    pins = []
    for name, (top_dir, files) in layouts.items():
        data = {top_dir + f: f"{name}:{f}".encode() for f in files}
        if name == "ninja" or windows:
            z = src / f"{name}.zip"
            digest = make_zip(z, data)
        else:
            z = src / f"{name}.tar.gz"
            digest = make_tar(z, data)
        pins.append({"name": name, "mib": 1, "strip": bool(top_dir), "url": z.as_uri(), "sha256": digest, "skip": skips[name]})
    monkeypatch.setattr(top, "TOOLCHAIN_PINS", {"windows": pins if windows else [], "linux": [] if windows else pins})
    monkeypatch.setenv("TOP_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(top, "bootstrap_supported", lambda: True)
    return pins


@pytest.fixture
def linux_pins(tmp_path, monkeypatch):
    return os_pins(monkeypatch, tmp_path, windows=False)


@pytest.fixture
def windows_pins(tmp_path, monkeypatch):
    return os_pins(monkeypatch, tmp_path, windows=True)


def no_system_tools(monkeypatch):
    monkeypatch.setattr(top, "which", lambda *n: None)
    monkeypatch.setattr(top, "cxx_compiler", lambda: None)


def test_pins_are_well_formed():
    assert [p["name"] for p in top.TOOLCHAIN_PINS["windows"]] == ["llvm-mingw", "cmake", "ninja"]
    assert [p["name"] for p in top.TOOLCHAIN_PINS["linux"]] == ["zig", "cmake", "ninja"]
    for pins in top.TOOLCHAIN_PINS.values():
        for p in pins:
            assert p["url"].startswith(("https://github.com/", "https://ziglang.org/")) and p["url"].endswith((".zip", ".tar.gz", ".tar.xz"))
            assert len(p["sha256"]) == 64 and int(p["sha256"], 16) >= 0 and p["mib"] >= 1


def test_download_verifies_the_checksum_and_deletes_a_mismatch(tmp_path):
    f = tmp_path / "a.zip"
    digest = make_zip(f, {"x": b"1"})
    dest = tmp_path / "out" / "a.zip"
    top.download(f.as_uri(), dest, digest, "a")
    assert dest.read_bytes() == f.read_bytes()
    with pytest.raises(top.TopError, match="pinned SHA-256"):
        top.download(f.as_uri(), dest, "0" * 64, "a")
    assert not dest.exists()


def test_download_reports_an_unreachable_url(tmp_path):
    with pytest.raises(top.TopError, match="cannot download"):
        top.download((tmp_path / "missing.zip").as_uri(), tmp_path / "o.zip", "0" * 64, "m")


def test_unpack_strips_the_top_folder_skips_and_refuses_escapes(tmp_path):
    z = tmp_path / "a.zip"
    make_zip(z, {"top/bin/a.exe": b"a", "top/share/doc": b"d", "top/../../evil": b"e", "top/keep/b": b"b"})
    dest = tmp_path / "d"
    top.unpack_pin(z, {"strip": True, "skip": ("share/",)}, dest)
    assert sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()) == ["bin/a.exe", "keep/b"]
    assert not (tmp_path / "evil").exists()


@pytest.mark.skipif(os.name == "nt", reason="file modes")
def test_unpack_a_tar_keeps_the_executable_bit_and_refuses_links(tmp_path):
    t = tmp_path / "a.tar.gz"
    make_tar(t, {"top/bin/tool": b"x", "top/lib/data": b"d", "top/doc/skip": b"s", "top/../../evil": b"e"})
    dest = tmp_path / "d"
    top.unpack_pin(t, {"name": "a", "strip": True, "skip": ("doc/",)}, dest)
    assert sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()) == ["bin/tool", "lib/data"]
    assert os.access(dest / "bin" / "tool", os.X_OK) and not os.access(dest / "lib" / "data", os.X_OK)
    assert not (tmp_path / "evil").exists()
    linked = tmp_path / "l.tar.gz"
    make_tar(linked, {"top/a": b"a"}, links={"top/b": "/etc/passwd"})
    with pytest.raises(top.TopError, match="link"):
        top.unpack_pin(linked, {"name": "l", "strip": True, "skip": ()}, tmp_path / "l")


def test_install_on_windows_makes_a_ready_toolchain_only_in_the_cache(tmp_path, windows_pins):
    assert not top.portable_ready()
    top.install_portable_toolchain()
    assert top.portable_ready()
    root = top.toolchain_dir()
    assert root == tmp_path / "cache" / "toolchain"
    assert (root / "llvm-mingw" / "bin" / "x86_64-w64-mingw32-clang.exe").read_bytes() == b"llvm-mingw:bin/x86_64-w64-mingw32-clang.exe"
    assert not (root / "llvm-mingw" / "i686-w64-mingw32").exists() and not (root / "cmake" / "doc").exists()
    assert sorted(p.name for p in (tmp_path / "cache").iterdir()) == ["toolchain"]   # no downloads or partial folders left behind


@pytest.mark.skipif(os.name == "nt", reason="shell wrappers")
def test_install_on_linux_writes_wrappers_around_zig_and_runs_them(tmp_path, linux_pins):
    top.install_portable_toolchain()
    assert top.portable_ready()
    p = top.portable_paths()
    assert all(os.access(p[k], os.X_OK) for k in ("zig", "cc", "cxx", "ar", "ranlib", "cmake", "ninja"))
    assert not (top.toolchain_dir() / "zig" / "doc").exists()
    # The wrappers call `zig <subcommand>` found relative to themselves: a stand-in zig that echoes its arguments shows which.
    (p["zig"]).write_text("#!/bin/sh\necho \"$@\"\n")
    import subprocess
    out = {k: subprocess.run([str(p[k]), "a b", "-c"], capture_output=True, text=True).stdout.strip() for k in ("cc", "cxx", "ar", "ranlib")}
    assert out == {"cc": "cc a b -c", "cxx": "c++ a b -c", "ar": "ar a b -c", "ranlib": "ranlib a b -c"}
    assert sorted(x.name for x in (tmp_path / "cache").iterdir()) == ["toolchain"]


def test_a_failed_download_installs_nothing_and_keeps_a_ready_toolchain(tmp_path, windows_pins, monkeypatch):
    top.install_portable_toolchain()
    bad = [dict(p) for p in windows_pins]
    bad[2]["sha256"] = "0" * 64
    monkeypatch.setattr(top, "TOOLCHAIN_PINS", {"windows": bad, "linux": []})
    assert not top.portable_ready()               # other pins: the stamp no longer matches
    with pytest.raises(top.TopError, match="pinned SHA-256"):
        top.install_portable_toolchain()
    monkeypatch.setattr(top, "TOOLCHAIN_PINS", {"windows": windows_pins, "linux": []})
    assert top.portable_ready()                   # the earlier install is untouched
    assert [p.name for p in (tmp_path / "cache").iterdir()] == ["toolchain"]


def test_a_toolchain_missing_a_tool_is_refused(tmp_path, windows_pins, monkeypatch):
    pins = [dict(p) for p in windows_pins]
    z = tmp_path / "empty.zip"
    pins[2]["sha256"] = make_zip(z, {"readme": b"no ninja here"})
    pins[2]["url"] = z.as_uri()
    monkeypatch.setattr(top, "TOOLCHAIN_PINS", {"windows": pins, "linux": []})
    with pytest.raises(top.TopError, match="lacks ninja"):
        top.install_portable_toolchain()
    assert not top.portable_ready()


def test_a_working_system_toolchain_wins_and_nothing_is_downloaded(monkeypatch, linux_pins, tmp_path):
    monkeypatch.setattr(top, "which", lambda *n: "/usr/bin/cmake")
    monkeypatch.setattr(top, "cxx_compiler", lambda: "/usr/bin/c++")
    monkeypatch.setattr(top, "system_toolchain_problem", lambda: None)
    tc = top.select_toolchain()
    assert (tc.kind, tc.cmake, tc.configure) == ("system", "cmake", [])
    assert not (tmp_path / "cache").exists()


def test_a_system_toolchain_that_does_not_build_is_replaced_by_the_download(monkeypatch, linux_pins, capsys):
    monkeypatch.setattr(top, "which", lambda *n: "/usr/bin/cmake")
    monkeypatch.setattr(top, "cxx_compiler", lambda: "/usr/bin/c++")
    monkeypatch.setattr(top, "system_toolchain_problem", lambda: "fatal error: cstdio: No such file or directory")
    tc = top.select_toolchain()
    assert tc.kind == "portable"
    assert "do not build a test program (fatal error: cstdio" in capsys.readouterr().out


def test_missing_tools_download_the_toolchain_without_being_asked_and_a_later_prepare_reuses_it(monkeypatch, windows_pins, capsys):
    no_system_tools(monkeypatch)
    tc = top.select_toolchain()
    out = capsys.readouterr().out
    assert "downloading a portable build toolchain (3 MiB" in out
    paths = top.portable_paths()
    assert tc.kind == "portable" and tc.cmake == str(paths["cmake"])
    assert ["-G", "Ninja"] == tc.configure[:2] and "-DCMAKE_EXE_LINKER_FLAGS=-static" in tc.configure
    assert f"-DCMAKE_CXX_COMPILER={paths['cxx']}" in tc.configure
    assert tc.env["PATH"].split(os.pathsep)[:3] == [str(paths["cc"].parent), str(paths["cmake"].parent), str(paths["ninja"].parent)]
    monkeypatch.setattr(top, "install_portable_toolchain", lambda: pytest.fail("downloaded twice"))
    assert top.select_toolchain().kind == "portable"


@pytest.mark.skipif(os.name == "nt", reason="shell wrappers")
def test_the_linux_toolchain_compiles_with_zig_and_cleans_the_environment(monkeypatch, linux_pins, tmp_path):
    no_system_tools(monkeypatch)
    tc = top.select_toolchain()
    p = top.portable_paths()
    assert f"-DCMAKE_C_COMPILER={p['cc']}" in tc.configure and f"-DCMAKE_AR={p['ar']}" in tc.configure and f"-DCMAKE_RANLIB={p['ranlib']}" in tc.configure
    assert not any("static" in a for a in tc.configure)
    assert tc.env["ZIG_GLOBAL_CACHE_DIR"].startswith(str(tmp_path / "cache"))
    assert tc.env["LD_LIBRARY_PATH"] is None and tc.env["LD_PRELOAD"] is None
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/appimage/usr/lib")
    child = top.child_env(tc.env)
    assert "LD_LIBRARY_PATH" not in child and child["ZIG_LOCAL_CACHE_DIR"] == tc.env["ZIG_LOCAL_CACHE_DIR"]


def test_a_machine_without_a_portable_toolchain_gets_an_install_hint_and_no_download(monkeypatch, linux_pins, tmp_path):
    no_system_tools(monkeypatch)
    monkeypatch.setattr(top, "bootstrap_supported", lambda: False)
    with pytest.raises(top.TopError, match="package manager"):
        top.select_toolchain()
    assert not (tmp_path / "cache").exists()


@pytest.mark.skipif(not shutil.which("cmake") or os.name == "nt", reason="needs cmake; the Visual Studio generator ignores CC and CXX")
def test_a_compiler_that_does_not_exist_is_found_by_the_probe_not_half_way_through_a_build(monkeypatch):
    monkeypatch.setenv("CXX", "/nonexistent/c++")
    monkeypatch.setenv("CC", "/nonexistent/cc")
    assert top.system_toolchain_problem()


def test_doctor_says_ready_and_names_the_download_when_there_is_no_cmake(monkeypatch, linux_pins, tmp_path):
    no_system_tools(monkeypatch)
    monkeypatch.setattr(top, "engine_dir", lambda name: tmp_path)
    monkeypatch.setattr(top, "sdl3_prefix", lambda: tmp_path)
    state, notes = top.platform_readiness("ps1", tmp_path)
    assert state == "ready" and any("downloads a portable build toolchain by itself (3 MiB" in n for n in notes)
    assert not any("bootstrap" in n for n in notes)
    top.install_portable_toolchain()
    state, notes = top.platform_readiness("ps1", tmp_path)
    assert state == "ready" and any("downloaded earlier" in n for n in notes)


def test_doctor_without_a_portable_toolchain_for_this_machine_stays_missing(monkeypatch, linux_pins, tmp_path):
    no_system_tools(monkeypatch)
    monkeypatch.setattr(top, "bootstrap_supported", lambda: False)
    monkeypatch.setattr(top, "engine_dir", lambda name: tmp_path)
    monkeypatch.setattr(top, "sdl3_prefix", lambda: tmp_path)
    state, notes = top.platform_readiness("psp", tmp_path)
    assert state == "missing" and "cmake 3.20" in notes[-1]


def test_doctor_on_linux_is_missing_without_any_sdl3(monkeypatch, linux_pins, tmp_path):
    no_system_tools(monkeypatch)
    monkeypatch.setattr(top, "engine_dir", lambda name: tmp_path)
    monkeypatch.setattr(top, "sdl3_prefix", lambda: None)
    monkeypatch.setattr(top, "sdl3_installed", lambda: False)
    state, notes = top.platform_readiness("psp", tmp_path)
    assert state == "missing" and "SDL3" in notes[-1]


def test_an_sdl3_with_only_dummy_drivers_is_refused_and_a_real_one_is_not():
    video, audio = top.sdl_drivers("video: offscreen dummy evdev\naudio: disk dummy\n")
    assert (video, audio) == (["offscreen", "dummy", "evdev"], ["disk", "dummy"])
    problems = top.sdl_driver_problems(video, audio)
    assert len(problems) == 2 and "no window" in problems[0] and "silent" in problems[1]
    assert top.sdl_driver_problems(*top.sdl_drivers("video: x11 wayland KMSDRM offscreen dummy\naudio: pulseaudio alsa pipewire dsp disk dummy\n")) == []
    assert len(top.sdl_driver_problems(["wayland"], ["dummy", "disk"])) == 1       # a window but no sound is refused too
    assert top.sdl_driver_problems(["x11"], ["alsa"]) == []


def test_sdl3_comes_from_the_archive_on_every_system_and_is_downloaded_only_in_a_development_tree(monkeypatch, tmp_path):
    sdl = tmp_path / "sdl3"
    (sdl / "lib" / "cmake" / "SDL3").mkdir(parents=True)
    src = tmp_path / "sdl3-src"
    src.mkdir()
    (src / "CMakeLists.txt").write_text("")
    monkeypatch.setenv("TOP_SDL3_DIR", str(sdl))
    monkeypatch.setenv("TOP_SDL3_SRC", str(src))
    monkeypatch.setattr(top, "LINUX", True)
    assert top.sdl_cmake_args() == [f"-DCMAKE_PREFIX_PATH={sdl}", "-DPS2RT_FETCH_SDL3=OFF"]   # a build that fetched SDL3 would have no window driver
    monkeypatch.setattr(top, "LINUX", False)
    assert top.sdl_cmake_args() == [f"-DPS2RT_SDL3_SOURCE_DIR={src}"]                         # the archive's sources, built static: no download
    monkeypatch.setenv("TOP_SDL3_SRC", str(tmp_path / "none"))
    monkeypatch.setattr(top, "ROOT", tmp_path / "tree")
    assert top.sdl_cmake_args() == ["-DPS2RT_FETCH_SDL3=ON"]


def test_the_overlay_is_built_from_the_archives_sources_and_may_not_download(monkeypatch, tmp_path):
    found = {"overlay": tmp_path / "o", "imgui": tmp_path / "i", "nlohmann_json": tmp_path / "j"}
    monkeypatch.setattr(top, "engine_dir", lambda name: found.get(name))
    args = top.overlay_cmake_args()
    assert f"-DPS2RT_OVERLAY_DIR={found['overlay']}" in args
    assert f"-DFETCHCONTENT_SOURCE_DIR_IMGUI={found['imgui']}" in args and f"-DFETCHCONTENT_SOURCE_DIR_NLOHMANN_JSON={found['nlohmann_json']}" in args
    assert "-DFETCHCONTENT_FULLY_DISCONNECTED=ON" in args
    found.pop("imgui")   # a development tree: the sources are downloaded
    assert "-DFETCHCONTENT_FULLY_DISCONNECTED=ON" not in top.overlay_cmake_args()
    found.pop("overlay")  # no overlay at all: the player has no menu but builds
    assert top.overlay_cmake_args() == ["-DPS2RT_WITH_OVERLAY=OFF"]


def test_prepare_ps_selects_the_toolchain_checks_sdl_first_and_runs_the_portable_cmake(monkeypatch, windows_pins, tmp_path):
    """The commands of a PlayStation prepare: absolute cmake, Ninja and clang from the cache, PATH with them first, no --config."""
    no_system_tools(monkeypatch)
    disc = tmp_path / "game.cue"
    disc.write_bytes(b"")
    calls = []
    monkeypatch.setattr(top, "engine_dir", lambda name: tmp_path / "ps2")
    monkeypatch.setattr(top, "run_cmd", lambda cmd, env=None, cwd=None, quiet_ok=False: calls.append((cmd, env)))
    checked = []
    monkeypatch.setattr(top, "check_sdl3", lambda tc, work: checked.append((tc.kind, work)))
    exe = tmp_path / "built.exe"
    exe.write_bytes(b"exe")
    monkeypatch.setattr(top, "find_built", lambda build, name: exe)
    a = type("A", (), dict(jobs=2, module_file=None, keep_build=False))()
    c = {"profile": "ps1-jp", "file": str(disc), "platform": "ps1"}
    data = tmp_path / "data"
    data.mkdir()
    installed, mode = top.prepare_ps(c, data, a, "ps1")
    assert mode == "generated" and installed.read_bytes() == b"exe"
    assert checked == [("portable", data / "build")]
    cmakes = [cmd for cmd, env in calls if str(cmd[0]) == str(top.portable_paths()["cmake"])]
    assert len(cmakes) == 4 and all("--config" not in cmd for cmd in cmakes)
    assert all("-G" in cmd for cmd in cmakes if "--build" not in cmd)
    assert all(env["PATH"].startswith(str(top.portable_paths()["cc"].parent)) for cmd, env in calls if env)
    assert "-DPS2RT_FETCH_SDL3=ON" in cmakes[2] and "-DPS2RT_WITH_SDL3=OFF" in cmakes[0]   # the generator needs no window; the player does


def test_the_launcher_manifest_announces_the_download_and_there_is_no_consent_flag():
    import json
    m = json.loads((ROOT / "packaging" / "recomplauncher.json").read_text())
    assert "bootstrap" not in json.dumps(m) and "MiB" in m["prepare"]["label"]
    with pytest.raises(SystemExit):
        top.main(["prepare", "x.iso", "--bootstrap-toolchain"])


# ---------------------------------------------------------------- tools/toolchain_check.py

OBJDUMP = """
The Import Tables:
 DLL Name: KERNEL32.dll
 DLL Name: api-ms-win-crt-stdio-l1-1-0.dll
 DLL Name: kernel32.DLL
 DLL Name: VCRUNTIME140.dll
 DLL Name: MSVCP140.dll
 DLL Name: libc++.dll
"""


def test_imports_are_listed_once_and_runtimes_are_found():
    dlls = tcc.imported_dlls(OBJDUMP)
    assert dlls == ["KERNEL32.dll", "api-ms-win-crt-stdio-l1-1-0.dll", "VCRUNTIME140.dll", "MSVCP140.dll", "libc++.dll"]
    assert tcc.runtime_imports(dlls) == ["VCRUNTIME140.dll", "MSVCP140.dll", "libc++.dll"]


def test_system_libraries_and_the_universal_crt_are_not_runtimes():
    ok = ["KERNEL32.dll", "USER32.dll", "WINMM.dll", "SETUPAPI.dll", "ole32.dll", "api-ms-win-crt-runtime-l1-1-0.dll", "ucrtbase.dll"]
    assert tcc.runtime_imports(ok) == []
    assert tcc.runtime_imports(["libgcc_s_seh-1.dll", "libstdc++-6.dll", "libwinpthread-1.dll"]) == ["libgcc_s_seh-1.dll", "libstdc++-6.dll", "libwinpthread-1.dll"]


def test_dumpbin_output_is_read_too():
    out = "Dump of file a.exe\n\n  Section contains the following imports:\n\n    KERNEL32.dll\n             140012000 Import Address Table\n\n    VCRUNTIME140.dll\n"
    assert tcc.imported_dlls(out) == ["KERNEL32.dll", "VCRUNTIME140.dll"]


LDD = """\tlinux-vdso.so.1 (0x00007ffd)
\tlibm.so.6 => /lib64/libm.so.6 (0x00007f)
\tlibstdc++.so.6 => /lib64/libstdc++.so.6 (0x00007f)
\tlibc.so.6 => /lib64/libc.so.6 (0x00007f)
\tlibgcc_s.so.1 => not found
\t/lib64/ld-linux-x86-64.so.2 (0x00007f)
"""


def test_only_the_c_library_may_be_needed_by_a_linux_player():
    libs = tcc.needed_libraries(LDD)
    assert libs == ["linux-vdso.so.1", "libm.so.6", "libstdc++.so.6", "libc.so.6", "libgcc_s.so.1", "ld-linux-x86-64.so.2"]
    assert tcc.runtime_libraries(libs) == ["libstdc++.so.6", "libgcc_s.so.1"]
    assert tcc.runtime_libraries(["libm.so.6", "libc.so.6", "libdl.so.2", "libpthread.so.0"]) == []


def test_the_checker_refuses_a_machine_without_a_portable_toolchain(monkeypatch):
    monkeypatch.setattr(top, "bootstrap_supported", lambda: False)
    assert tcc.main(["probe"]) == 2


def test_the_windows_import_listing_is_refused_off_windows(monkeypatch):
    monkeypatch.setattr(top, "bootstrap_supported", lambda: True)
    monkeypatch.setattr(top, "WINDOWS", False)
    assert tcc.main(["imports", "a.exe"]) == 2
