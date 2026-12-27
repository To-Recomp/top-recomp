import hashlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import synth_rom  # noqa: E402
import top  # noqa: E402


def gba_image(serial=b"AN8E") -> bytes:
    rom = bytearray(synth_rom.gba_rom())
    rom[0xA0:0xAC] = b"PHANTASIA".ljust(12, b"\0")
    rom[0xAC:0xB0] = serial
    rom[0xBD] = (-sum(rom[0xA0:0xBD]) - 0x19) & 0xFF
    return bytes(rom)


@pytest.fixture
def listed(tmp_path, monkeypatch):
    """A synthetic GBA image that a fake dumps.toml lists, plus the releases list."""
    image = tmp_path / "listed.gba"
    image.write_bytes(gba_image())
    sha1 = hashlib.sha1(image.read_bytes()).hexdigest()
    releases = [{"id": "gba-us", "platform": "game-boy-advance", "region": "USA", "title": "Tales of Phantasia", "status": "alpha",
                 "dump": [{"name": "synthetic", "kind": "retail", "sha1": sha1, "profile": "gba-us"}]}]
    monkeypatch.setattr(top, "load_releases", lambda: releases)
    return image


def test_listed_image_is_known_with_its_profile(listed):
    c = top.classify(listed)
    assert (c["platform"], c["release"], c["profile"], c["status"], c["tested"]) == ("gba", "gba-us", "gba-us", "alpha", True)


def test_other_dump_of_the_same_game_is_recognised_but_not_known(tmp_path, listed):
    other = tmp_path / "other.gba"
    other.write_bytes(gba_image(b"AN8P"))
    c = top.classify(other)
    assert c["profile"] == "gba-eu" and c["tested"] is False and c["status"] == "unsupported"
    assert "not in dumps.toml" in c["note"]


def test_a_rom_of_another_game_is_not_a_release(tmp_path, listed):
    foreign = tmp_path / "foreign.gba"
    foreign.write_bytes(synth_rom.gba_rom())
    assert top.classify(foreign)["release"] is None


def test_a_folder_and_a_missing_file_are_errors(tmp_path):
    with pytest.raises(top.TopError):
        top.classify(tmp_path)
    with pytest.raises(top.TopError):
        top.classify(tmp_path / "nope.gba")


def args(**kw):
    base = dict(data=None, jobs=1, interpreter_only=False, keep_build=False, harvest=False, force=False, module_file=None,
                scale=None, no_audio=False, fullscreen=False, file="")
    base.update(kw)
    return type("A", (), base)()


def test_prepare_without_toolchain_installs_the_bundled_player_and_run_finds_it(tmp_path, listed, monkeypatch):
    fake_player = tmp_path / "top-gba"
    fake_player.write_text("#!/bin/sh\n")
    monkeypatch.setattr(top, "bundled_player", lambda plat: fake_player)
    monkeypatch.setattr(top, "which", lambda *n: None)
    data = tmp_path / "data"
    assert top.cmd_prepare(args(file=str(listed), data=str(data))) == 0
    rec = json.loads((data / "prepared.json").read_text())
    assert (rec["profile"], rec["mode"], rec["platform"]) == ("gba-us", "interpreter", "gba")
    assert (data / rec["exe"]).exists()
    c = top.classify(listed, with_hash=False)
    cmd = top.runner_command(rec, c, data, args(scale=3, no_audio=True), [])
    assert cmd[0] == str(data / rec["exe"]) and cmd[1] == str(listed.resolve())
    assert cmd[cmd.index("--save") + 1] == str(data / "saves" / "gba-us.sav")
    assert cmd[cmd.index("--scale") + 1] == "3" and "--no-audio" in cmd


def fake_cargo(tmp_path, monkeypatch, version_ok, build_ok):
    """A `cargo` on the PATH: `--version` and `build` succeed or fail as asked (rustup without a default toolchain fails both)."""
    bindir = tmp_path / "cargobin"
    bindir.mkdir()
    script = bindir / "cargo"
    script.write_text("#!/bin/sh\ncase \"$1\" in\n"
                      f"--version) {'echo cargo 1.0' if version_ok else 'echo \"error: no default toolchain configured\" >&2; exit 1'};;\n"
                      f"*) {'exit 0' if build_ok else 'echo boom >&2; exit 101'};;\nesac\n")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    player = tmp_path / "top-gba"
    player.write_text("#!/bin/sh\n")
    monkeypatch.setattr(top, "bundled_player", lambda plat: player)
    monkeypatch.setattr(top, "engine_dir", lambda name: tmp_path)
    monkeypatch.setattr(top, "LIFTED_PROFILES", {"gba-us"})


@pytest.mark.skipif(os.name == "nt", reason="the fake cargo is a shell script")
@pytest.mark.parametrize("version_ok", [False, True])
def test_a_cargo_that_cannot_build_leaves_the_bundled_player_not_a_failed_prepare(tmp_path, listed, monkeypatch, capsys, version_ok):
    fake_cargo(tmp_path, monkeypatch, version_ok=version_ok, build_ok=False)
    data = tmp_path / "data"
    assert top.cmd_prepare(args(file=str(listed), data=str(data))) == 0
    assert json.loads((data / "prepared.json").read_text())["mode"] == "interpreter"
    assert (data / "bin" / "top-game").exists() and not (data / "build").exists()
    out = capsys.readouterr().out
    assert ("does not run: error: no default toolchain" if not version_ok else "the lifted build failed") in out


@pytest.mark.skipif(os.name == "nt", reason="the fake cargo is a shell script")
def test_doctor_says_a_cargo_that_does_not_run_is_not_a_toolchain(tmp_path, monkeypatch):
    fake_cargo(tmp_path, monkeypatch, version_ok=False, build_ok=True)
    state, notes = top.platform_readiness("gba", tmp_path)
    assert state == "interpreter-only"
    assert any("does not run" in n and "rustup default stable" in n for n in notes)


def test_a_translation_prepared_from_its_image_runs_from_the_same_image(tmp_path, monkeypatch):
    """The header of a fan translation says the retail release; only its hash says which profile it was prepared as."""
    image = tmp_path / "patched.gba"
    image.write_bytes(gba_image())
    sha1 = hashlib.sha1(image.read_bytes()).hexdigest()
    releases = [{"id": "gba-us", "platform": "game-boy-advance", "region": "USA", "title": "Tales of Phantasia", "status": "alpha",
                 "dump": [{"name": "patched", "kind": "translation", "sha1": sha1, "profile": "gba-us-fan"}]}]
    monkeypatch.setattr(top, "load_releases", lambda: releases)
    player = tmp_path / "top-gba"
    player.write_text("#!/bin/sh\n")
    monkeypatch.setattr(top, "bundled_player", lambda plat: player)
    monkeypatch.setattr(top, "which", lambda *n: None)
    data = tmp_path / "data"
    assert top.cmd_prepare(args(file=str(image), data=str(data))) == 0
    assert json.loads((data / "prepared.json").read_text())["profile"] == "gba-us-fan"
    execs = []
    monkeypatch.setattr(top.os, "execv", lambda exe, cmd: execs.append(cmd))
    monkeypatch.setattr(top.subprocess, "run", lambda cmd, **kw: execs.append(cmd) or type("R", (), {"returncode": 0})())  # Windows
    assert top.cmd_run(args(file=str(image), data=str(data)), []) == 0
    assert execs and execs[0][1] == str(image.resolve())
    other = tmp_path / "retail.gba"
    other.write_bytes(gba_image() + b"\0")
    with pytest.raises(top.TopError, match="prepared for gba-us-fan"):
        top.cmd_run(args(file=str(other), data=str(data)), [])


@pytest.mark.skipif(top.WINDOWS, reason="SDL driver choice is for Linux desktops")
@pytest.mark.parametrize("wayland, preset, expected", [
    ("wayland-0", None, "wayland,x11"),
    ("wayland-0", "x11", "x11"),
    (None, None, None),
])
def test_run_prefers_native_wayland_unless_the_player_chose(tmp_path, listed, monkeypatch, wayland, preset, expected):
    monkeypatch.setattr(top.os, "environ", {k: v for k, v in (("WAYLAND_DISPLAY", wayland), ("SDL_VIDEODRIVER", preset)) if v})
    data = tmp_path / "data"
    (data / "bin").mkdir(parents=True)
    (data / "bin" / "top-game").write_text("")
    profile = top.classify(listed, with_hash=False)["profile"]
    (data / "prepared.json").write_text(json.dumps({"profile": profile, "platform": "sfc", "exe": "bin/top-game"}))
    monkeypatch.setattr(top, "runner_command", lambda *a: [str(data / "bin" / "top-game")])
    monkeypatch.setattr(top.os, "execv", lambda exe, cmd: None)
    top.cmd_run(args(file=str(listed), data=str(data)), [])
    assert top.os.environ.get("SDL_VIDEODRIVER") == expected


def test_run_before_prepare_says_what_to_do(tmp_path, listed):
    with pytest.raises(top.TopError, match="top prepare"):
        top.cmd_run(args(file=str(listed), data=str(tmp_path / "empty")), [])


def test_run_refuses_a_build_made_for_another_release(tmp_path, listed):
    data = tmp_path / "data"
    (data / "bin").mkdir(parents=True)
    (data / "bin" / "top-game").write_text("x")
    (data / "prepared.json").write_text(json.dumps({"profile": "gba-eu", "platform": "gba", "exe": "bin/top-game"}))
    with pytest.raises(top.TopError, match="prepare"):
        top.cmd_run(args(file=str(listed), data=str(data)), [])


def test_prepare_refuses_an_unknown_dump_without_force(tmp_path, listed):
    other = tmp_path / "other.gba"
    other.write_bytes(gba_image(b"AN8P"))
    with pytest.raises(top.TopError, match="--force"):
        top.cmd_prepare(args(file=str(other), data=str(tmp_path / "d")))


def test_encrypted_psp_image_needs_a_player_supplied_module(tmp_path, monkeypatch):
    fake = {"file": "x.iso", "platform": "psp", "release": "psp-jp-ndx", "profile": "psp-jp-ndx", "status": "alpha", "tested": True,
            "module_file": True, "title": "t", "region": "Japan", "note": ""}
    monkeypatch.setattr(top, "classify", lambda *a, **k: fake)
    with pytest.raises(top.TopError, match="--module-file"):
        top.cmd_prepare(args(file="x.iso", data=str(tmp_path)))


def test_unsupported_runner_option_is_said_not_silently_dropped(tmp_path, capsys):
    rec = {"profile": "ps1-jp", "platform": "ps1", "exe": "bin/top-game"}
    cmd = top.runner_command(rec, {"file": "disc.cue"}, tmp_path, args(no_audio=True), [])
    assert "--no-audio" not in cmd and "--memcard-a" in cmd and "--disc" in cmd
    assert "no effect" in capsys.readouterr().out


@pytest.mark.parametrize("plat", ["ps1", "psp"])
def test_the_command_line_scale_and_fullscreen_reach_the_playstation_and_psp_players(tmp_path, plat):
    """They win over settings.toml for one run; the players take them as they always did."""
    rec = {"profile": f"{plat}-jp", "platform": plat, "exe": "bin/top-game"}
    cmd = top.runner_command(rec, {"file": "disc"}, tmp_path, args(scale=2, fullscreen=True), [])
    assert cmd[cmd.index("--scale") + 1] == "2" and "--fullscreen" in cmd


def test_run_gives_the_player_its_manifest_and_data_folder_in_the_environment(tmp_path, listed, monkeypatch):
    """The in-game menu finds the manifest by TOREC_MANIFEST and settings.toml in RECOMPLAUNCHER_DATA: what the contract with the players says."""
    monkeypatch.setattr(top.os, "environ", {})
    data = tmp_path / "data"
    (data / "bin").mkdir(parents=True)
    (data / "bin" / "top-game").write_text("")
    profile = top.classify(listed, with_hash=False)["profile"]
    (data / "prepared.json").write_text(json.dumps({"profile": profile, "platform": "sfc", "exe": "bin/top-game"}))
    monkeypatch.setattr(top, "runner_command", lambda *a: [str(data / "bin" / "top-game")])
    monkeypatch.setattr(top.os, "execv", lambda exe, cmd: None)
    monkeypatch.setattr(top.subprocess, "run", lambda cmd, **kw: type("R", (), {"returncode": 0})())
    top.cmd_run(args(file=str(listed), data=str(data)), [])
    assert top.os.environ["RECOMPLAUNCHER_DATA"] == str(data)
    assert Path(top.os.environ["TOREC_MANIFEST"]).name == "recomplauncher.json" and Path(top.os.environ["TOREC_MANIFEST"]).is_file()


def test_engine_dir_prefers_the_environment(tmp_path, monkeypatch):
    (tmp_path / "snes-core" / "crates" / "snes-lift").mkdir(parents=True)
    monkeypatch.setenv("TOP_ENGINE_DIR", str(tmp_path))
    assert top.engine_dir("snes-core") == tmp_path / "snes-core"


@pytest.mark.skipif(os.name == "nt", reason="sh wrapper")
def test_shell_wrapper_identifies_and_reports_exit_status(tmp_path):
    rom = tmp_path / "s.gba"
    rom.write_bytes(synth_rom.gba_rom())
    r = subprocess.run([str(ROOT / "scripts" / "top"), "identify", str(rom)], capture_output=True, text=True)
    assert r.returncode == 1 and "release: unknown" in r.stdout
    r = subprocess.run([str(ROOT / "scripts" / "top"), "--version"], capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.startswith("top ")


def test_doctor_reports_every_platform_on_this_machine(tmp_path, capsys):
    assert top.main(["doctor", "--data", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    for name in top.PLATFORM_NAMES.values():
        assert name in out


def test_redirected_output_is_utf8_even_on_a_legacy_code_page(monkeypatch):
    out = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", newline="\n")
    monkeypatch.setattr(sys, "stdout", out)
    top.utf8_streams()
    top.say("title: テイルズ オブ ファンタジア")
    out.flush()
    assert out.buffer.getvalue().decode("utf-8") == "title: テイルズ オブ ファンタジア\n"
