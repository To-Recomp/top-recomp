#!/usr/bin/env python3
"""top: the one entry point for players of Tales of Phantasia (top-recomp).

    top identify <file>              which release a ROM or disc image is (read-only)
    top doctor [<file>|--platform P] checks the machine: toolchain, disk, memory, engine sources
    top prepare <file>               builds the player for that image on this machine (nothing is written next to it)
                                     [--bootstrap-toolchain: Windows, no cmake or compiler: download a portable one first]
    top run <file> [options] [-- runner options]   starts the prepared game

The platform (Super Famicom, Game Boy Advance, PlayStation, PSP) comes from the file. Everything the game derives from
the player's image (lifted or generated code, build trees) lives in the data folder, never in the repository or the
release archive. Standard library only (Python 3.11+).
"""
from __future__ import annotations

import argparse
import json
import os
import platform as host_platform
import hashlib
import re
import shutil
import subprocess
import sys
import tomllib
import urllib.request
import zipfile
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import dump_identify as di  # noqa: E402

WINDOWS = os.name == "nt"
EXE = ".exe" if WINDOWS else ""
PLATFORM_NAMES = {"sfc": "Super Famicom", "gba": "Game Boy Advance", "ps1": "PlayStation", "psp": "PlayStation Portable"}
EXPECTED_EXT = {".sfc": "sfc", ".smc": "sfc", ".gba": "gba", ".cue": "ps1", ".bin": "ps1", ".iso": None, ".img": None}
# Free disk space (GiB) and memory (GiB) a platform's prepare step wants; see docs/product.md for where they come from.
NEEDS = {"sfc": (3, 2), "gba": (6, 4), "ps1": (6, 4), "psp": (6, 4)}

# What a header says about an image that is not in dumps.toml (another dump of the same game): family -> profile.
FAMILY = {
    ("gba", "AN8P"): "gba-eu", ("gba", "AN8J"): "gba-jp", ("gba", "AN8E"): "gba-us",
    ("psp", "ULJS00079"): "psp-jp-fve", ("psp", "ULJS00293"): "psp-jp-ndx",
}
# Dumps the committed seeds/cover file were harvested from: only for these does lifting pay off (any other dump matches no block).
LIFTED_PROFILES = {"sfc-jp", "gba-eu"}


class TopError(Exception):
    pass


# The portable toolchain `top prepare --bootstrap-toolchain` downloads on Windows when there is no cmake or no C++ compiler:
# llvm-mingw (clang, lld, libc++, MinGW-w64 headers, UCRT), CMake and Ninja, every archive pinned by SHA-256. All three are
# open source and come from their projects' GitHub releases; the player's executables link them statically (docs/product.md).
# `skip` leaves out the members that a build for x86-64 Windows never reads; `strip` drops the archive's one top folder.
TOOLCHAIN_PINS = [
    {"name": "llvm-mingw", "mib": 182, "strip": True,
     "url": "https://github.com/mstorsjo/llvm-mingw/releases/download/20261215/llvm-mingw-20261215-ucrt-x86_64.zip",
     "sha256": "3a8a99a53ba23f48e8f9c41214e3170a97aeb1b0b7d9dd2eb4e2c514669a2797",
     "skip": ("i686-w64-mingw32/", "aarch64-w64-mingw32/", "armv7-w64-mingw32/", "share/", "doc/")},
    {"name": "cmake", "mib": 54, "strip": True,
     "url": "https://github.com/Kitware/CMake/releases/download/v4.5.2/cmake-4.5.2-windows-x86_64.zip",
     "sha256": "146cb18047db605762c0ac1297fc52236d6d03ac0b866a40bbd680534d96d01d", "skip": ("doc/", "man/")},
    {"name": "ninja", "mib": 1, "strip": False,
     "url": "https://github.com/ninja-build/ninja/releases/download/v1.13.2/ninja-win.zip",
     "sha256": "07fc8261b42b20e71d1720b39068c2e14ffcee6396b76fb7a795fb460b78dc65", "skip": ()},
]
TOOLCHAIN_NEEDS_GIB = 2.5   # downloads (kept until verified, then removed) plus the unpacked tools


def version() -> str:
    f = ROOT / "VERSION"
    return f.read_text().strip() if f.exists() else "dev"


def utf8_streams() -> None:
    """Redirected output is UTF-8 whatever the Windows code page is (a Japanese game title must not crash `identify`)."""
    for stream in (sys.stdout, sys.stderr):
        if not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="replace")


def say(msg: str = "") -> None:
    print(msg, flush=True)


def launcher_line(msg: str) -> None:
    """The step protocol of the To-Recomp launcher (docs/product.md): extra lines it reads from a prepare step."""
    if os.environ.get("RECOMPLAUNCHER"):
        say(msg)


# ---------------------------------------------------------------- identification

def load_releases() -> list[dict]:
    with open(ROOT / "dumps.toml", "rb") as f:
        return tomllib.load(f).get("release", [])


def classify(path: Path, with_hash: bool = True) -> dict:
    """Facts about a file plus what it is: platform, release, dump, profile, status, tested."""
    path = Path(path)
    if not path.exists():
        raise TopError(f"no such file: {path}")
    if path.is_dir():
        raise TopError(f"{path} is a folder: give the ROM or the disc image (.cue for a PlayStation disc)")
    try:
        info = di.identify(path, with_hash)
    except (ValueError, OSError, struct_error()) as e:
        info = {"file": str(path), "error": str(e)}
    out = {"file": str(path), "header": info, "platform": None, "release": None, "profile": None, "status": None,
           "tested": False, "kind": None, "dump": None, "title": None, "module_file": False, "note": ""}
    if "error" in info:
        out["note"] = info["error"]
        return out
    plat = {"snes": "sfc", "gba": "gba", "ps1": "ps1", "psp": "psp"}.get(info.get("platform"))
    out["platform"] = plat
    releases = load_releases()
    for rel in releases:
        for dump in rel.get("dump", []):
            if info.get("sha1") and dump.get("sha1") == info["sha1"]:
                out.update(release=rel["id"], profile=dump.get("profile", rel["id"]), status=rel["status"], tested=True,
                           kind=dump["kind"], dump=dump["name"], title=rel["title"], module_file=bool(dump.get("module_file")),
                           region=rel.get("region"))
                return out
    profile = None
    if plat == "sfc" and info.get("title", "").startswith("TALES OF PHANTASIA"):
        profile = "sfc-jp"
    elif plat == "gba":
        profile = FAMILY.get(("gba", info.get("serial")))
    elif plat == "ps1" and info.get("boot", "").upper().startswith("SLPS_017.70"):
        profile = "ps1-jp"
    elif plat == "psp":
        profile = FAMILY.get(("psp", info.get("disc_id")))
    if profile:
        rel = next((r for r in releases if r["id"] == profile), {"id": profile, "title": "Tales of Phantasia"})
        out.update(release=rel["id"], profile=profile, status="unsupported", tested=False, kind="unlisted",
                   title=rel["title"], region=rel.get("region"),
                   module_file=profile == "psp-jp-ndx",
                   note="the header says this game, but this exact image is not in dumps.toml (another dump or a patched one): "
                        "nothing guarantees it works")
    else:
        out["note"] = "not a Tales of Phantasia release listed in dumps.toml"
    return out


def struct_error():
    import struct
    return struct.error


def describe(c: dict) -> str:
    lines = [f"file: {c['file']}"]
    h = c["header"]
    if c["platform"]:
        lines.append(f"platform: {PLATFORM_NAMES[c['platform']]}")
    for k in ("title", "serial", "disc_id", "boot", "size", "sha1"):
        if h.get(k):
            lines.append(f"{k}: {h[k]}")
    if c["release"]:
        lines.append(f"release: {c['release']} ({c['title']}, {c.get('region')})")
        lines.append(f"dump: {c['dump'] or 'not listed'}" + (f" [{c['kind']}]" if c["kind"] and c["kind"] != "unlisted" else ""))
        lines.append(f"status: {c['status']}")
        lines.append("known image: " + ("yes (dumps.toml)" if c["tested"] else "no"))
        if c["module_file"]:
            lines.append("needs a decrypted executable supplied by the player (--module-file), docs/psp.md")
    else:
        lines.append("release: unknown")
    if c["note"]:
        lines.append(f"note: {c['note']}")
    return "\n".join(lines)


def cmd_identify(a) -> int:
    rc = 0
    for f in a.files:
        try:
            c = classify(Path(f), with_hash=not a.fast)
        except TopError as e:
            say(f"{f}: {e}")
            rc = 1
            continue
        if a.json:
            say(json.dumps({k: v for k, v in c.items() if k != "header"} | {"header": c["header"]}, ensure_ascii=False))
        else:
            say(describe(c))
            say()
        if not c["release"]:
            rc = 1
        elif not c["tested"] and a.strict:
            rc = 1
    return rc


# ---------------------------------------------------------------- locations

def data_dir(arg: str | None) -> Path:
    if arg:
        return Path(arg)
    for var in ("RECOMPLAUNCHER_DATA", "TOP_DATA"):
        if os.environ.get(var):
            return Path(os.environ[var])
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "top-recomp"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "top-recomp"


def cache_dir() -> Path:
    """Where downloads that are not a game's (the portable toolchain) live; shared by all data folders."""
    if os.environ.get("TOP_CACHE"):
        return Path(os.environ["TOP_CACHE"])
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "top-recomp" / "cache"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "top-recomp"


def engine_dir(name: str) -> Path | None:
    """Sources of an engine: $TOP_ENGINE_DIR/<name>, engine/<name> of a release archive, or the sibling checkout of a development tree."""
    cands = []
    if name == "ps2recomp" and os.environ.get("PS2RECOMP_DIR"):
        cands.append(Path(os.environ["PS2RECOMP_DIR"]))
    if os.environ.get("TOP_ENGINE_DIR"):
        cands.append(Path(os.environ["TOP_ENGINE_DIR"]) / name)
    cands.append(ROOT / "engine" / name)
    cands.append((ROOT.parent if name == "ps2recomp" else ROOT.parent.parent) / name)
    probe = {"snes-core": "crates/snes-lift", "nds-core": "crates/nds-lift", "ps2recomp": "CMakeLists.txt"}[name]
    return next((c for c in cands if (c / probe).exists()), None)


def bundled_player(plat: str) -> Path | None:
    p = ROOT / "bin" / f"top-{plat}{EXE}"
    return p if p.exists() else None


# The prebuilt Linux players link these dynamically (docs/product.md); the package names are Debian's and Fedora's.
PLAYER_LIBS = {"libasound.so.2": "libasound2 (Debian/Ubuntu: libasound2 or libasound2t64) / alsa-lib (Fedora)"}


def which(*names: str) -> str | None:
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return None


def free_gib(path: Path) -> float:
    p = path
    while not p.exists():
        p = p.parent
    return shutil.disk_usage(p).free / 2**30


def memory_gib() -> float | None:
    try:
        if sys.platform.startswith("linux"):
            for line in open("/proc/meminfo"):
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 2**20
        if WINDOWS:
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong),
                            ("tpf", ctypes.c_ulonglong), ("apf", ctypes.c_ulonglong), ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong),
                            ("ae", ctypes.c_ulonglong)]
            m = MS()
            m.l = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.ap / 2**30
        out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True)
        return int(out.stdout) / 2**30
    except (OSError, ValueError):
        return None


def sdl2_installed() -> bool:
    pkg = which("pkg-config")
    return bool(pkg) and subprocess.run([pkg, "--exists", "sdl2"], capture_output=True).returncode == 0


def tool_version(cmd: list[str]) -> str:
    try:
        r = subprocess.run([which(cmd[0]) or cmd[0], *cmd[1:]], capture_output=True, text=True, timeout=20)
        return (r.stdout or r.stderr).splitlines()[0].strip() if (r.stdout or r.stderr) else ""
    except (OSError, subprocess.TimeoutExpired, IndexError):
        return ""


def missing_player_libs() -> list[str]:
    """Shared libraries the prebuilt Linux players load at start-up that this machine lacks (a server or container
    image without the sound libraries); empty elsewhere. Even `--no-audio` needs them: the loader refuses the player."""
    if sys.platform != "linux":
        return []
    import ctypes
    missing = []
    for lib in PLAYER_LIBS:
        try:
            ctypes.CDLL(lib)
        except OSError:
            missing.append(lib)
    return missing


def cargo_problem() -> str | None:
    """Why `cargo` cannot build here: None when it runs, else its first line of complaint (a rustup with no default
    toolchain installed is on the PATH and fails every call). Only called when `cargo` is on the PATH."""
    try:
        r = subprocess.run([which("cargo") or "cargo", "--version"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return str(e)
    if r.returncode == 0:
        return None
    lines = [l for l in (r.stderr or r.stdout).splitlines() if l.strip()]
    return lines[0].strip() if lines else f"exit status {r.returncode}"


def msvc_present() -> bool:
    if which("cl"):
        return True
    vswhere = Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if vswhere.exists():
        r = subprocess.run([str(vswhere), "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                            "-property", "installationPath"], capture_output=True, text=True)
        return bool(r.stdout.strip())
    return False


def cxx_compiler() -> str | None:
    if WINDOWS:
        return "MSVC" if msvc_present() else which("clang-cl", "g++", "clang++")
    return which("c++", "g++", "clang++")


# ---------------------------------------------------------------- portable toolchain (Windows)

class Toolchain(NamedTuple):
    kind: str            # "system": cmake and a compiler found on this machine; "portable": the one downloaded into the cache
    cmake: str
    env: dict            # extra environment of every build command
    configure: list      # configure arguments choosing generator and compilers ([] for the system's default)
    build: list          # extra `cmake --build` arguments (--config Release for a multi-config generator)


def bootstrap_supported() -> bool:
    return WINDOWS and host_platform.machine().lower() in ("amd64", "x86_64")


def toolchain_dir() -> Path:
    return cache_dir() / "toolchain"


def toolchain_stamp() -> str:
    return hashlib.sha256(json.dumps([(p["name"], p["url"], p["sha256"]) for p in TOOLCHAIN_PINS]).encode()).hexdigest()


def portable_paths(root: Path | None = None) -> dict[str, Path]:
    root = root or toolchain_dir()
    return {"clang": root / "llvm-mingw" / "bin" / "x86_64-w64-mingw32-clang.exe",
            "clangxx": root / "llvm-mingw" / "bin" / "x86_64-w64-mingw32-clang++.exe",
            "cmake": root / "cmake" / "bin" / "cmake.exe", "ninja": root / "ninja" / "ninja.exe"}


def portable_ready() -> bool:
    """The downloaded toolchain is complete and is the one this version of `top` pins."""
    root = toolchain_dir()
    stamp = root / "READY"
    return stamp.exists() and stamp.read_text().strip() == toolchain_stamp() and all(p.exists() for p in portable_paths(root).values())


def download(url: str, dest: Path, sha256: str, label: str) -> None:
    """Fetch url into dest and verify its SHA-256; a file that does not match is deleted, never used."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    req = urllib.request.Request(url, headers={"User-Agent": f"top-recomp/{version()}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            mark = 0
            while chunk := r.read(1 << 20):
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if total and done * 10 // total > mark:
                    mark = done * 10 // total
                    say(f"  {label}: {mark * 10}% of {total >> 20} MiB")
    except OSError as e:
        dest.unlink(missing_ok=True)
        raise TopError(f"cannot download {url}: {e}") from e
    if h.hexdigest() != sha256:
        dest.unlink(missing_ok=True)
        raise TopError(f"{label}: the download does not match the pinned SHA-256 (got {h.hexdigest()}, expected {sha256}); nothing was installed")


def unpack_pin(archive: Path, pin: dict, dest: Path) -> None:
    """Unpack a verified zip into dest, left out what `skip` names and without the archive's top folder when `strip`."""
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            parts = Path(info.filename).parts
            if pin["strip"]:
                parts = parts[1:]
            rel = "/".join(parts)
            if not parts or ".." in parts or any(rel.startswith(sk) for sk in pin["skip"]):
                continue
            out = dest.joinpath(*parts)
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)


def install_portable_toolchain() -> None:
    """Download the pinned toolchain into the cache. Only the cache folder is written: no PATH, registry or system folder changes."""
    root = toolchain_dir()
    cache = root.parent
    cache.mkdir(parents=True, exist_ok=True)
    if free_gib(cache) < TOOLCHAIN_NEEDS_GIB:
        raise TopError(f"the toolchain needs about {TOOLCHAIN_NEEDS_GIB} GiB free in {cache}")
    total = sum(p["mib"] for p in TOOLCHAIN_PINS)
    say(f"downloading the portable toolchain ({total} MiB, SHA-256 pinned) into {root}")
    stage = cache / "toolchain.partial"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir()
    try:
        for i, pin in enumerate(TOOLCHAIN_PINS):
            launcher_line(f"progress {0.01 + 0.03 * i / len(TOOLCHAIN_PINS):.2f} Downloading {pin['name']}")
            archive = stage / (pin["name"] + ".zip")
            download(pin["url"], archive, pin["sha256"], pin["name"])
            unpack_pin(archive, pin, stage / pin["name"])
            archive.unlink()
        missing = [n for n, p in portable_paths(stage).items() if not p.exists()]
        if missing:
            raise TopError(f"the downloaded toolchain lacks {', '.join(missing)}")
        (stage / "READY").write_text(toolchain_stamp() + "\n")
        shutil.rmtree(root, ignore_errors=True)
        stage.rename(root)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    say("toolchain ready")


def portable_toolchain() -> Toolchain:
    paths = portable_paths()
    path = os.pathsep.join([str(paths["clang"].parent), str(paths["cmake"].parent), str(paths["ninja"].parent), os.environ.get("PATH", "")])
    return Toolchain("portable", str(paths["cmake"]), {"PATH": path},
                     ["-G", "Ninja", f"-DCMAKE_MAKE_PROGRAM={paths['ninja']}", f"-DCMAKE_C_COMPILER={paths['clang']}",
                      f"-DCMAKE_CXX_COMPILER={paths['clangxx']}", "-DCMAKE_EXE_LINKER_FLAGS=-static"], [])


def select_toolchain(bootstrap: bool) -> Toolchain:
    """cmake and a C++ compiler of this machine; else the portable toolchain already in the cache; else (Windows, with the
    player's explicit consent) download it."""
    if which("cmake") and cxx_compiler():
        return Toolchain("system", "cmake", {}, [], ["--config", "Release"] if WINDOWS else [])
    if bootstrap_supported():
        if portable_ready():
            return portable_toolchain()
        if bootstrap:
            install_portable_toolchain()
            return portable_toolchain()
        raise TopError("cmake and a C++ compiler are missing. Allow `top` to download a portable toolchain "
                       f"({sum(p['mib'] for p in TOOLCHAIN_PINS)} MiB, pinned, into {toolchain_dir()}; nothing else on this computer changes) "
                       "by running `top prepare <image> --bootstrap-toolchain` once, or install Visual Studio Build Tools and cmake yourself")
    if bootstrap:
        raise TopError("--bootstrap-toolchain is for Windows on x86-64; here install cmake and a C++17 compiler (g++ or clang++) with your package manager")
    raise TopError("cmake, a C++ compiler and the ps2recomp sources are needed: run `top doctor`")


# ---------------------------------------------------------------- doctor

def platform_readiness(plat: str, data: Path) -> tuple[str, list[str]]:
    """('ready' | 'interpreter-only' | 'needs-download' | 'missing', details)."""
    notes: list[str] = []
    problems: list[str] = []
    disk_need, mem_need = NEEDS[plat]
    if plat in ("sfc", "gba"):
        engine = engine_dir("snes-core" if plat == "sfc" else "nds-core")
        cargo = which("cargo")
        broken = cargo_problem() if cargo else None
        lift = bool(cargo and not broken and engine)
        if broken:
            notes.append(f"cargo: {cargo} does not run ({broken}); install a toolchain (`rustup default stable`) to lift the game; not needed to play")
        elif cargo:
            notes.append(f"cargo: {tool_version(['cargo', '--version'])}")
        else:
            notes.append("cargo: not found (install Rust from https://rustup.rs to lift the game; not needed to play)")
        notes.append(f"engine sources: {engine}" if engine else
                     f"engine sources ({'snes-core' if plat == 'sfc' else 'nds-core'}): not found (a release archive carries them in engine/)")
        player = bundled_player(plat)
        notes.append(f"bundled player: {player}" if player else "bundled player (bin/): none in this tree")
        libs = missing_player_libs() if player else []
        if libs:
            return "missing", notes + [f"missing: {lib}, install {PLAYER_LIBS[lib]}" for lib in libs]
        if lift:
            return "ready", notes + [f"prepare lifts the game into native code (about {disk_need} GiB scratch, {mem_need} GiB memory)"]
        if player:
            return "interpreter-only", notes + ["prepare installs the bundled interpreter-only player (slower, same game)"]
        return "missing", notes + ["neither a Rust toolchain with the engine sources nor a bundled player"]
    cmake = which("cmake")
    cxx = cxx_compiler()
    ps2 = engine_dir("ps2recomp")
    notes.append(f"cmake: {tool_version(['cmake', '--version'])}" if cmake else "cmake: not found")
    notes.append(f"C++ compiler: {cxx}" if cxx else "C++ compiler: not found")
    notes.append(f"ps2recomp sources: {ps2}" if ps2 else "ps2recomp sources: not found (a release archive carries them in engine/)")
    if not cmake:
        problems.append("cmake 3.20 or newer")
    if not cxx:
        problems.append("a C++17 compiler (" + ("Visual Studio Build Tools, 'Desktop development with C++'" if WINDOWS else "g++ or clang++") + ")")
    if not ps2:
        problems.append("the ps2recomp sources")
    if not WINDOWS and not sdl2_installed():
        notes.append("SDL2: not installed; the build downloads and builds its own (needs the network once)")
    if bootstrap_supported() and (not cmake or not cxx) and ps2:
        if portable_ready():
            return "ready", notes + [f"portable toolchain: {toolchain_dir()} (downloaded earlier; prepare uses it)"]
        mib = sum(p["mib"] for p in TOOLCHAIN_PINS)
        return "needs-download", notes + [f"missing: {', '.join(problems)}",
                                          f"`top prepare <image> --bootstrap-toolchain` downloads a pinned portable toolchain ({mib} MiB: llvm-mingw, CMake, Ninja) "
                                          f"into {toolchain_dir()}; nothing else on this computer changes"]
    if problems:
        return "missing", notes + ["missing: " + ", ".join(problems)]
    return "ready", notes + [f"prepare generates C++ from the image and compiles it (about {disk_need} GiB scratch, {mem_need} GiB memory)"]


def cmd_doctor(a) -> int:
    data = data_dir(a.data)
    plats = list(PLATFORM_NAMES)
    wanted = None
    if a.file:
        wanted = classify(Path(a.file), with_hash=False)["platform"]
        if not wanted:
            raise TopError(f"{a.file} is not a Tales of Phantasia image")
    elif a.platform:
        wanted = a.platform
    ok = True
    say(f"top {version()} on {host_platform.system()} {host_platform.machine()}, Python {sys.version.split()[0]}")
    if sys.version_info < (3, 11):
        say("python: 3.11 or newer is required")
        ok = False
    say(f"data folder: {data} ({free_gib(data):.1f} GiB free)")
    mem = memory_gib()
    say(f"memory available: {mem:.1f} GiB" if mem is not None else "memory available: unknown")
    for plat in ([wanted] if wanted else plats):
        state, notes = platform_readiness(plat, data)
        disk_need, mem_need = NEEDS[plat]
        extra = []
        if free_gib(data) < disk_need:
            extra.append(f"needs {disk_need} GiB free in {data}")
        if mem is not None and mem < mem_need and state != "interpreter-only":
            extra.append(f"needs about {mem_need} GiB of memory available")
        say(f"\n{PLATFORM_NAMES[plat]} ({plat}): {state}" + (" -- " + "; ".join(extra) if extra else ""))
        for n in notes:
            say(f"  {n}")
        if wanted and (state == "missing" or extra):
            ok = False
    return 0 if ok else 1


# ---------------------------------------------------------------- prepare

def run_cmd(cmd: list, env: dict | None = None, cwd: Path | None = None, quiet_ok: bool = False) -> None:
    say("$ " + " ".join(str(c) for c in cmd))
    full_env = dict(os.environ)
    full_env.update(env or {})
    r = subprocess.run([str(c) for c in cmd], env=full_env, cwd=cwd)
    if r.returncode != 0:
        raise TopError(f"command failed ({r.returncode}): {' '.join(str(c) for c in cmd[:3])} ...")


def find_built(build: Path, name: str) -> Path:
    for sub in (".", "Release", "bin", "tools", "tools/Release"):
        p = build / sub / (name + EXE)
        if p.exists():
            return p
    hits = list(build.rglob(name + EXE))
    if not hits:
        raise TopError(f"build finished but {name}{EXE} is not under {build}")
    return hits[0]


def install_player(exe: Path, data: Path) -> Path:
    bin_dir = data / "bin"
    shutil.rmtree(bin_dir, ignore_errors=True)
    bin_dir.mkdir(parents=True)
    dest = bin_dir / f"top-game{EXE}"
    shutil.copy2(exe, dest)
    for dll in exe.parent.glob("*.dll"):
        shutil.copy2(dll, bin_dir)
    return dest


def prepare_rust(c: dict, data: Path, a, plat: str) -> tuple[Path, str]:
    engine = engine_dir("snes-core" if plat == "sfc" else "nds-core")
    cargo = which("cargo")
    broken = cargo_problem() if cargo else None
    liftable = c["profile"] in LIFTED_PROFILES or not bundled_player(plat)
    why = ""
    if not a.interpreter_only and cargo and not broken and engine and liftable:
        build = data / "build"
        target = build / "target"
        crate = f"top-{plat}"
        env = {("TOP_SFC_ROM" if plat == "sfc" else "TOP_GBA_ROM"): str(Path(c["file"]).resolve()), "CARGO_TARGET_DIR": str(target)}
        launcher_line("progress 0.10 Lifting the game into native code (a few minutes)")
        try:
            run_cmd(["cargo", "build", "--release", f"-j{a.jobs}", "-p", crate, "--manifest-path", ROOT / "Cargo.toml"], env=env)
            exe = target / "release" / (crate + EXE)
            if a.harvest:
                harvest = HERE / "gba_harvest.sh"
                if plat != "gba" or WINDOWS or c["profile"] != "gba-eu" or not which("bash"):
                    raise TopError("--harvest needs the GBA Europe dump (gba-eu), Linux and bash")
                work = build / "harvest"
                run_cmd(["bash", harvest, exe, c["file"], work])
                shutil.copy2(work / "new.cover", ROOT / "config" / "gba-eu.cover")
                say("rebuilding with the grown cover file")
                run_cmd(["cargo", "build", "--release", f"-j{a.jobs}", "-p", crate, "--manifest-path", ROOT / "Cargo.toml"], env=env)
            installed = install_player(exe, data)
        except TopError as e:
            # The lifted build is an optimisation of a game that already plays: an old rustc, no network for crates.io or
            # too little memory must not leave the player with nothing.
            if a.harvest or not bundled_player(plat):
                raise
            shutil.rmtree(build, ignore_errors=True)
            why = f"the lifted build failed ({e})"
        else:
            if not a.keep_build:
                shutil.rmtree(build, ignore_errors=True)
            return installed, "lifted"
    player = bundled_player(plat)
    if not player:
        raise TopError(f"cannot build: {'no Rust toolchain' if not cargo else 'no engine sources'} and no bundled player; run `top doctor`")
    libs = missing_player_libs()
    if libs:
        raise TopError(f"the prebuilt player needs {', '.join(libs)}, which this computer lacks: install {'; '.join(PLAYER_LIBS[l] for l in libs)} (run `top doctor`)")
    why = why or ("asked for" if a.interpreter_only else (f"{cargo} does not run: {broken}" if broken else "no Rust toolchain" if not cargo else "no engine sources" if not engine else "no lifted code exists for this dump"))
    say(f"note: {why}: installing the bundled interpreter-only player "
        "(slower than the lifted one, same game)")
    launcher_line("warn the game runs on the interpreter: slower, same game")
    return install_player(player, data), "interpreter"


def prepare_ps(c: dict, data: Path, a, plat: str) -> tuple[Path, str]:
    ps2 = engine_dir("ps2recomp")
    if not ps2:
        raise TopError("the ps2recomp sources are needed (engine/ps2recomp of a release archive): run `top doctor`")
    tc = select_toolchain(a.bootstrap_toolchain)
    profile = c["profile"]
    cfg = ROOT / "config" / f"{profile}.cfg"
    if not cfg.exists():
        raise TopError(f"no configuration for {profile}")
    disc = Path(c["file"]).resolve()
    build = data / "build"
    out = build / "generated" / profile
    gen_name = "ps1-gen" if plat == "ps1" else "psp-gen"
    game_target = "top_ps1" if plat == "ps1" else "top_psp"
    shutil.rmtree(build, ignore_errors=True)

    def cmake(*args):
        run_cmd([tc.cmake, *args], env=tc.env)

    gen_flags = ["-DCMAKE_BUILD_TYPE=Release", "-DBUILD_TESTING=OFF"] + ([] if plat == "ps1" else ["-DPS2RT_WITH_SDL=OFF"])
    launcher_line("progress 0.05 Building the code generator")
    cmake("-S", ps2, "-B", build / "tools", *tc.configure, *gen_flags)
    cmake("--build", build / "tools", f"-j{a.jobs}", "--target", gen_name, *tc.build)
    gen = find_built(build / "tools", gen_name)
    launcher_line("progress 0.25 Generating code from the disc image")
    if plat == "ps1":
        unpacked = build / "unpacked"
        run_cmd([sys.executable, HERE / "ps1_unpack.py", disc, cfg, unpacked])
        run_cmd([gen, "-", out, "--iso", disc, "--config", unpacked / "ps1-gen.cfg", "--namespace", "game", "--stats"], env=tc.env)
    elif a.module_file:
        run_cmd([gen, a.module_file, out, "--namespace", "game", "--stats"], env=tc.env)
    else:
        run_cmd([gen, "-", out, "--iso", disc, "--config", cfg, "--namespace", "game", "--stats"], env=tc.env)
    launcher_line("progress 0.45 Compiling the game (the longest step)")
    cmake("-S", ROOT / plat, "-B", build / "game", *tc.configure, f"-DGENERATED_DIR={out}", f"-DPS2RECOMP_DIR={ps2}",
          "-DCMAKE_BUILD_TYPE=Release", "-DPS2RT_FETCH_SDL=ON")
    cmake("--build", build / "game", f"-j{a.jobs}", "--target", game_target, *tc.build)
    installed = install_player(find_built(build / "game", game_target), data)
    if not a.keep_build:
        shutil.rmtree(build, ignore_errors=True)
    return installed, "generated"


def cmd_prepare(a) -> int:
    c = classify(Path(a.file), with_hash=True)
    plat = c["platform"]
    if not c["release"]:
        raise TopError(f"{a.file}: {c['note'] or 'not a Tales of Phantasia image'} (see `top identify`)")
    launcher_line(f"release {c['release']} {c['status']} {c['title']} ({c.get('region')})")
    if not c["tested"]:
        launcher_line("warn this image is not one of the tested dumps")
        if not a.force:
            raise TopError(f"{c['note']}\nPrepare it anyway with --force (it may not boot).")
    if c["module_file"] and not a.module_file:
        raise TopError(f"{c['profile']}: the image's executable is encrypted. Give a decrypted copy made with a third-party tool "
                       "on your own machine: --module-file <file> (docs/psp.md). This repository never decrypts anything.")
    data = data_dir(a.data)
    data.mkdir(parents=True, exist_ok=True)
    if free_gib(data) < 1:
        raise TopError(f"less than 1 GiB free in {data}")
    if hasattr(os, "nice"):
        try:
            os.nice(10)
        except OSError:
            pass
    say(f"preparing {c['release']} ({c['profile']}) from {a.file} into {data}")
    launcher_line("progress 0.02 Checking the image")
    exe, mode = (prepare_rust if plat in ("sfc", "gba") else prepare_ps)(c, data, a, plat)
    record = {"profile": c["profile"], "release": c["release"], "platform": plat, "mode": mode, "version": version(),
              "exe": str(exe.relative_to(data)), "module_file": a.module_file}
    (data / "prepared.json").write_text(json.dumps(record, indent=2) + "\n")
    launcher_line("progress 1.0 Done")
    say(f"prepared ({mode}): {exe}")
    say(f"play: top run \"{a.file}\"" + (f" --data \"{data}\"" if a.data else ""))
    return 0


# ---------------------------------------------------------------- run

RUNNER_SCALE = {"sfc": "--scale", "gba": "--scale"}
RUNNER_NO_AUDIO = {"sfc": "--no-audio", "gba": "--no-audio"}
RUNNER_FULLSCREEN = {"sfc": "--fullscreen"}


def runner_command(rec: dict, c: dict, data: Path, a, extra: list[str]) -> list[str]:
    plat = rec["platform"]
    exe = data / rec["exe"]
    saves = data / "saves"
    saves.mkdir(parents=True, exist_ok=True)
    file = str(Path(c["file"]).resolve())
    prof = rec["profile"]
    if plat == "sfc":
        cmd = [exe, file, "--save", saves / f"{prof}.srm"]
    elif plat == "gba":
        cmd = [exe, file, "--save", saves / f"{prof}.sav"]
    elif plat == "ps1":
        cmd = [exe, "--disc", file, "--memcard-a", saves / f"{prof}.mcd"]
    else:
        ms = saves / f"{prof}-memstick"
        ms.mkdir(parents=True, exist_ok=True)
        cmd = [exe, "--disc", file, "--ms-root", ms]
        if rec.get("module_file"):
            cmd += ["--module-file", rec["module_file"]]
    opts: list[tuple[str, dict, list]] = []
    if a.scale:
        opts.append(("--scale", RUNNER_SCALE, [str(a.scale)]))
    if a.no_audio:
        opts.append(("--no-audio", RUNNER_NO_AUDIO, []))
    if a.fullscreen:
        opts.append(("--fullscreen", RUNNER_FULLSCREEN, []))
    for name, table, vals in opts:
        if plat in table:
            cmd += [table[plat], *vals]
        else:
            say(f"note: {name} has no effect on {PLATFORM_NAMES[plat]} yet")
    return [str(x) for x in cmd] + extra


def cmd_run(a, extra: list[str]) -> int:
    data = data_dir(a.data)
    rec_file = data / "prepared.json"
    if not rec_file.exists():
        raise TopError(f"nothing prepared in {data}: run `top prepare \"{a.file}\"` first")
    rec = json.loads(rec_file.read_text())
    c = classify(Path(a.file), with_hash=False)
    if not c["release"]:
        raise TopError(f"{a.file}: {c['note'] or 'not a Tales of Phantasia image'}")
    if c["profile"] != rec["profile"] and c["release"] == rec.get("release"):
        c = classify(Path(a.file))  # a fan translation has a profile of its own that only the image's hash tells from the retail one
    if c["profile"] != rec["profile"]:
        raise TopError(f"{data} was prepared for {rec['profile']} but this file is {c['profile']}: run `top prepare` again (or use another --data)")
    exe = data / rec["exe"]
    if not exe.exists():
        raise TopError(f"{exe} is missing: run `top prepare` again")
    cmd = runner_command(rec, c, data, a, extra)
    say("$ " + " ".join(cmd))
    if WINDOWS:
        return subprocess.run(cmd).returncode
    os.execv(cmd[0], cmd)
    return 0


# ---------------------------------------------------------------- main

def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="top", description=__doc__.split("\n\n")[0])
    p.add_argument("--version", action="version", version=f"top {version()}")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("identify", help="say which release a ROM or disc image is")
    s.add_argument("files", nargs="+")
    s.add_argument("--json", action="store_true")
    s.add_argument("--fast", action="store_true", help="header only, no SHA-1 (so the image is never 'known')")
    s.add_argument("--strict", action="store_true", help="exit 1 for an image that is not in dumps.toml")
    s = sub.add_parser("doctor", help="check the machine")
    s.add_argument("file", nargs="?")
    s.add_argument("--platform", choices=list(PLATFORM_NAMES))
    s.add_argument("--data")
    s = sub.add_parser("prepare", help="build the player for an image")
    s.add_argument("file")
    s.add_argument("--data", help="where the prepared game lives (default: the launcher's folder, else the user data folder)")
    s.add_argument("--jobs", "-j", type=int, default=4)
    s.add_argument("--interpreter-only", action="store_true", help="SFC/GBA: install the bundled player instead of lifting")
    s.add_argument("--keep-build", action="store_true")
    s.add_argument("--harvest", action="store_true", help="GBA Europe, development tree: grow config/gba-eu.cover from scripted runs (about 8 minutes) and rebuild")
    s.add_argument("--force", action="store_true", help="prepare an image that is not in dumps.toml")
    s.add_argument("--module-file", help="PSP: a decrypted executable you supply (docs/psp.md)")
    s.add_argument("--bootstrap-toolchain", action="store_true",
                   help="Windows, PlayStation and PSP: when cmake or a C++ compiler is missing, download a pinned portable toolchain into the cache folder")
    s = sub.add_parser("run", help="start the prepared game")
    s.add_argument("file")
    s.add_argument("--data")
    s.add_argument("--scale", type=int)
    s.add_argument("--no-audio", action="store_true")
    s.add_argument("--fullscreen", action="store_true")
    utf8_streams()
    args, extra = p.parse_known_args(argv)
    if extra and extra[0] == "--":
        extra = extra[1:]
    try:
        if args.cmd == "run":
            return cmd_run(args, extra)
        if extra:
            p.error(f"unrecognized arguments: {' '.join(extra)}")
        return {"identify": cmd_identify, "doctor": cmd_doctor, "prepare": cmd_prepare}[args.cmd](args)
    except TopError as e:
        launcher_line(f"result failed 1 {str(e).splitlines()[0]}")
        print(f"top: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
