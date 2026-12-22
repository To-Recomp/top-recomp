"""The portable toolchain of `top prepare --bootstrap-toolchain` (Windows): pins, download, unpacking, selection, doctor."""
import hashlib
import io
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import top  # noqa: E402


def make_zip(path: Path, members: dict[str, bytes]) -> str:
    with zipfile.ZipFile(path, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def fake_pins(tmp_path, monkeypatch):
    """Three small zips with the layout of the real ones (llvm-mingw and cmake in one top folder, ninja flat), served as file:// URLs."""
    src = tmp_path / "src"
    src.mkdir()
    layouts = {
        "llvm-mingw": ("llvm-mingw-1-ucrt-x86_64/", ["bin/x86_64-w64-mingw32-clang.exe", "bin/x86_64-w64-mingw32-clang++.exe", "i686-w64-mingw32/lib/x.a", "share/doc/y"]),
        "cmake": ("cmake-1-windows-x86_64/", ["bin/cmake.exe", "doc/z.html"]),
        "ninja": ("", ["ninja.exe"]),
    }
    pins = []
    for name, (top_dir, files) in layouts.items():
        z = src / f"{name}.zip"
        digest = make_zip(z, {top_dir + f: f"{name}:{f}".encode() for f in files})
        pins.append({"name": name, "mib": 1, "strip": bool(top_dir), "url": z.as_uri(), "sha256": digest,
                     "skip": ("i686-w64-mingw32/", "share/") if name == "llvm-mingw" else (("doc/",) if name == "cmake" else ())})
    monkeypatch.setattr(top, "TOOLCHAIN_PINS", pins)
    monkeypatch.setenv("TOP_CACHE", str(tmp_path / "cache"))
    return pins


def test_pins_are_well_formed():
    assert [p["name"] for p in top.TOOLCHAIN_PINS] == ["llvm-mingw", "cmake", "ninja"]
    for p in top.TOOLCHAIN_PINS:
        assert p["url"].startswith("https://github.com/") and p["url"].endswith(".zip")
        assert len(p["sha256"]) == 64 and int(p["sha256"], 16) >= 0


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


def test_install_makes_a_ready_toolchain_only_in_the_cache(tmp_path, fake_pins):
    assert not top.portable_ready()
    top.install_portable_toolchain()
    assert top.portable_ready()
    root = top.toolchain_dir()
    assert root == tmp_path / "cache" / "toolchain"
    assert (root / "llvm-mingw" / "bin" / "x86_64-w64-mingw32-clang.exe").read_bytes() == b"llvm-mingw:bin/x86_64-w64-mingw32-clang.exe"
    assert not (root / "llvm-mingw" / "i686-w64-mingw32").exists() and not (root / "cmake" / "doc").exists()
    assert sorted(p.name for p in (tmp_path / "cache").iterdir()) == ["toolchain"]   # no downloads or partial folders left behind


def test_a_failed_download_installs_nothing_and_keeps_a_ready_toolchain(tmp_path, fake_pins, monkeypatch):
    top.install_portable_toolchain()
    bad = [dict(p) for p in fake_pins]
    bad[2]["sha256"] = "0" * 64
    monkeypatch.setattr(top, "TOOLCHAIN_PINS", bad)
    assert not top.portable_ready()               # other pins: the stamp no longer matches
    with pytest.raises(top.TopError, match="pinned SHA-256"):
        top.install_portable_toolchain()
    monkeypatch.setattr(top, "TOOLCHAIN_PINS", fake_pins)
    assert top.portable_ready()                   # the earlier install is untouched
    assert [p.name for p in (tmp_path / "cache").iterdir()] == ["toolchain"]


def test_a_toolchain_missing_a_tool_is_refused(tmp_path, fake_pins, monkeypatch):
    pins = [dict(p) for p in fake_pins]
    z = tmp_path / "empty.zip"
    pins[2]["sha256"] = make_zip(z, {"readme": b"no ninja here"})
    pins[2]["url"] = z.as_uri()
    monkeypatch.setattr(top, "TOOLCHAIN_PINS", pins)
    with pytest.raises(top.TopError, match="lacks ninja"):
        top.install_portable_toolchain()
    assert not top.portable_ready()


def windows_without_tools(monkeypatch, tool=False):
    monkeypatch.setattr(top, "WINDOWS", True)
    monkeypatch.setattr(top, "bootstrap_supported", lambda: True)
    monkeypatch.setattr(top, "which", lambda *n: "cmake.exe" if tool else None)
    monkeypatch.setattr(top, "cxx_compiler", lambda: "MSVC" if tool else None)


def test_system_tools_win_over_the_portable_toolchain(monkeypatch, fake_pins):
    windows_without_tools(monkeypatch, tool=True)
    tc = top.select_toolchain(bootstrap=True)
    assert (tc.kind, tc.cmake, tc.configure, tc.build) == ("system", "cmake", [], ["--config", "Release"])
    assert not top.portable_ready()


def test_missing_tools_on_windows_ask_for_consent_and_download_nothing(monkeypatch, fake_pins, tmp_path):
    windows_without_tools(monkeypatch)
    with pytest.raises(top.TopError, match="--bootstrap-toolchain"):
        top.select_toolchain(bootstrap=False)
    assert not (tmp_path / "cache").exists()


def test_consent_downloads_and_a_later_prepare_reuses_it(monkeypatch, fake_pins, tmp_path):
    windows_without_tools(monkeypatch)
    tc = top.select_toolchain(bootstrap=True)
    paths = top.portable_paths()
    assert tc.kind == "portable" and tc.cmake == str(paths["cmake"])
    assert ["-G", "Ninja"] == tc.configure[:2] and "-DCMAKE_EXE_LINKER_FLAGS=-static" in tc.configure
    assert f"-DCMAKE_CXX_COMPILER={paths['clangxx']}" in tc.configure
    assert tc.env["PATH"].split(top.os.pathsep)[:3] == [str(paths["clang"].parent), str(paths["cmake"].parent), str(paths["ninja"].parent)]
    monkeypatch.setattr(top, "install_portable_toolchain", lambda: pytest.fail("downloaded twice"))
    assert top.select_toolchain(bootstrap=False).kind == "portable"


def test_linux_keeps_an_install_hint_and_never_downloads(monkeypatch, fake_pins, tmp_path):
    monkeypatch.setattr(top, "WINDOWS", False)
    monkeypatch.setattr(top, "bootstrap_supported", lambda: False)
    monkeypatch.setattr(top, "which", lambda *n: None)
    monkeypatch.setattr(top, "cxx_compiler", lambda: None)
    with pytest.raises(top.TopError, match="top doctor"):
        top.select_toolchain(bootstrap=False)
    with pytest.raises(top.TopError, match="package manager"):
        top.select_toolchain(bootstrap=True)
    assert not (tmp_path / "cache").exists()


def test_doctor_offers_the_download_on_windows_and_says_ready_after_it(monkeypatch, fake_pins, tmp_path):
    windows_without_tools(monkeypatch)
    monkeypatch.setattr(top, "engine_dir", lambda name: tmp_path)
    state, notes = top.platform_readiness("ps1", tmp_path)
    assert state == "needs-download" and any("--bootstrap-toolchain" in n for n in notes)
    top.install_portable_toolchain()
    state, notes = top.platform_readiness("ps1", tmp_path)
    assert state == "ready" and any("portable toolchain" in n for n in notes)


def test_doctor_on_linux_without_cmake_stays_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(top, "WINDOWS", False)
    monkeypatch.setattr(top, "bootstrap_supported", lambda: False)
    monkeypatch.setattr(top, "which", lambda *n: None)
    monkeypatch.setattr(top, "cxx_compiler", lambda: None)
    monkeypatch.setattr(top, "engine_dir", lambda name: tmp_path)
    state, notes = top.platform_readiness("psp", tmp_path)
    assert state == "missing" and "cmake 3.20" in notes[-1] and not any("bootstrap" in n for n in notes)


def test_prepare_ps_runs_the_portable_cmake_with_its_environment(monkeypatch, fake_pins, tmp_path):
    """The commands of a PlayStation prepare: absolute cmake, Ninja and clang from the cache, PATH with them first, no --config."""
    windows_without_tools(monkeypatch)
    disc = tmp_path / "game.cue"
    disc.write_bytes(b"")
    calls = []
    monkeypatch.setattr(top, "engine_dir", lambda name: tmp_path / "ps2")
    monkeypatch.setattr(top, "run_cmd", lambda cmd, env=None, cwd=None, quiet_ok=False: calls.append((cmd, env)))
    exe = tmp_path / "built.exe"
    exe.write_bytes(b"exe")
    monkeypatch.setattr(top, "find_built", lambda build, name: exe)
    a = type("A", (), dict(bootstrap_toolchain=True, jobs=2, module_file=None, keep_build=False))()
    c = {"profile": "ps1-jp", "file": str(disc), "platform": "ps1"}
    data = tmp_path / "data"
    data.mkdir()
    installed, mode = top.prepare_ps(c, data, a, "ps1")
    assert mode == "generated" and installed.read_bytes() == b"exe"
    cmakes = [cmd for cmd, env in calls if str(cmd[0]) == str(top.portable_paths()["cmake"])]
    assert len(cmakes) == 4 and all("--config" not in cmd for cmd in cmakes)
    assert all("-G" in cmd for cmd in cmakes if "--build" not in cmd)
    assert all(env["PATH"].startswith(str(top.portable_paths()["clang"].parent)) for cmd, env in calls if env)


# ---------------------------------------------------------------- tools/win_toolchain_check.py

import win_toolchain_check as wtc  # noqa: E402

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
    dlls = wtc.imported_dlls(OBJDUMP)
    assert dlls == ["KERNEL32.dll", "api-ms-win-crt-stdio-l1-1-0.dll", "VCRUNTIME140.dll", "MSVCP140.dll", "libc++.dll"]
    assert wtc.runtime_imports(dlls) == ["VCRUNTIME140.dll", "MSVCP140.dll", "libc++.dll"]


def test_system_libraries_and_the_universal_crt_are_not_runtimes():
    ok = ["KERNEL32.dll", "USER32.dll", "WINMM.dll", "SETUPAPI.dll", "ole32.dll", "api-ms-win-crt-runtime-l1-1-0.dll", "ucrtbase.dll"]
    assert wtc.runtime_imports(ok) == []
    assert wtc.runtime_imports(["libgcc_s_seh-1.dll", "libstdc++-6.dll", "libwinpthread-1.dll"]) == ["libgcc_s_seh-1.dll", "libstdc++-6.dll", "libwinpthread-1.dll"]


def test_the_checker_refuses_to_run_off_windows(monkeypatch, capsys):
    monkeypatch.setattr(top, "WINDOWS", False)
    assert wtc.main(["probe"]) == 2


def test_dumpbin_output_is_read_too():
    out = "Dump of file a.exe\n\n  Section contains the following imports:\n\n    KERNEL32.dll\n             140012000 Import Address Table\n\n    VCRUNTIME140.dll\n"
    assert wtc.imported_dlls(out) == ["KERNEL32.dll", "VCRUNTIME140.dll"]
