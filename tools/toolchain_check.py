#!/usr/bin/env python3
"""Checks the portable toolchain that `top prepare` downloads when it finds no working cmake and C++ compiler (llvm-mingw on Windows, Zig on
Linux), and the executables it builds.

    toolchain_check.py probe [--system] [--sdl3 DIR]
                                    download the pinned toolchain (unless it is in the cache), build a small C++17 program with it the way
                                    `top prepare` builds a player, run it with a bare PATH, check what it imports (Windows: DLLs; Linux:
                                    shared libraries, only the C library is allowed); --system uses the cmake and compiler of this machine
                                    instead (Visual Studio: the /MT setting); --sdl3 DIR (Linux) then links tools/sdl_probe against the
                                    SDL3 in DIR (scripts/build-sdl3.sh) and requires X11, Wayland and PulseAudio/PipeWire/ALSA drivers
    toolchain_check.py imports EXE...
                                    Windows: list the DLLs EXE imports and fail when one is a C or C++ runtime that a player's machine
                                            may not have (vcruntime140, msvcp140, libc++, libgcc, libstdc++, libwinpthread)

Nothing of a game is involved; CI runs `probe` on a Windows and a Linux runner.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import top  # noqa: E402

# Runtimes that a clean Windows 10 or 11 does not necessarily have: a player must not import them. The universal C runtime
# (api-ms-win-crt-*, ucrtbase) is part of Windows 10 and later and is allowed.
RUNTIME_DLLS = re.compile(r"^(vcruntime|msvcp|vcomp|concrt|msvcr|libc\+\+|libunwind|libgcc|libstdc\+\+|libwinpthread)", re.I)
# Linux: the C library (and its helpers) is what every distribution has; the C++ runtime and the compiler's support library must be inside the player.
RUNTIME_SOS = re.compile(r"^(libstdc\+\+|libc\+\+|libgcc_s|libunwind|libatomic)\.so", re.I)

PROBE_CMAKE = """cmake_minimum_required(VERSION 3.20)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
project(probe LANGUAGES C CXX)
set(CMAKE_CXX_STANDARD 17)
add_executable(probe probe.cpp)
if(MINGW)
  target_link_options(probe PRIVATE -static)
endif()
"""
PROBE_CPP = """#include <chrono>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <thread>
#include <vector>
int main() {
  int total = 0;
  std::thread t([&] { total += 40; });
  t.join();
  try { throw std::runtime_error("e"); } catch (const std::exception&) { total += 2; }
  std::vector<int> v(4, 1);
  std::cout << "probe " << total << " " << v.size() << " " << std::filesystem::current_path().empty() << "\\n";
  return total == 42 ? 0 : 1;
}
"""


def imported_dlls(objdump_p: str) -> list[str]:
    """The DLL names in the import table, from `llvm-objdump -p` (`DLL Name: x.dll`) or `dumpbin /imports` (a line `x.dll`), once each."""
    seen: list[str] = []
    for m in re.finditer(r"^\s*(?:DLL Name:\s*)?(\S+\.dll)\s*$", objdump_p, re.M | re.I):
        if m.group(1).lower() not in (s.lower() for s in seen):
            seen.append(m.group(1))
    return seen


def runtime_imports(dlls: list[str]) -> list[str]:
    return [d for d in dlls if RUNTIME_DLLS.match(d)]


def needed_libraries(ldd_output: str) -> list[str]:
    """The shared libraries `ldd` lists (by name, once each), whether found or not."""
    seen: list[str] = []
    for m in re.finditer(r"^\s*(\S+\.so[.\d]*)\s*(?:=>|\()", ldd_output, re.M):
        name = os.path.basename(m.group(1))
        if name not in seen:
            seen.append(name)
    return seen


def runtime_libraries(libs: list[str]) -> list[str]:
    return [l for l in libs if RUNTIME_SOS.match(l)]


def check_libraries(exe: Path) -> list[str]:
    out = subprocess.run(["ldd", str(exe)], capture_output=True, text=True, check=True).stdout
    libs = needed_libraries(out)
    print(f"{exe}: needs {', '.join(libs)}")
    bad = runtime_libraries(libs)
    if bad:
        print(f"{exe}: needs a runtime that the player's machine may not have: {', '.join(bad)}", file=sys.stderr)
    return bad


def objdump() -> str:
    """llvm-objdump: the portable toolchain's, else the one on the PATH (Visual Studio ships none, but LLVM does)."""
    exe = top.portable_paths()["cc"].parent / "llvm-objdump.exe"
    found = str(exe) if exe.exists() else top.which("llvm-objdump", "dumpbin")
    if not found:
        raise top.TopError("no llvm-objdump: run `toolchain_check.py probe` to install the portable toolchain")
    return found


def check_imports(exe: Path) -> list[str]:
    tool = objdump()
    flags = ["/imports"] if Path(tool).stem.lower() == "dumpbin" else ["-p"]
    out = subprocess.run([tool, *flags, str(exe)], capture_output=True, text=True, check=True).stdout
    dlls = imported_dlls(out)
    print(f"{exe}: imports {', '.join(dlls)}")
    bad = runtime_imports(dlls)
    if bad:
        print(f"{exe}: imports a runtime that the player's machine may not have: {', '.join(bad)}", file=sys.stderr)
    return bad


def probe(system: bool, sdl3: Path | None) -> int:
    if system:
        tc = top.select_toolchain()
        if tc.kind != "system":
            raise top.TopError("--system needs a cmake and a C++ compiler on this machine that build a test program")
    else:
        if not top.portable_ready():
            top.install_portable_toolchain()
        tc = top.portable_toolchain()
    env = top.child_env(tc.env)
    with tempfile.TemporaryDirectory() as tmp:
        src, build = Path(tmp) / "src", Path(tmp) / "build"
        src.mkdir()
        (src / "CMakeLists.txt").write_text(PROBE_CMAKE)
        (src / "probe.cpp").write_text(PROBE_CPP)
        for cmd in ([tc.cmake, "-S", src, "-B", build, *tc.configure, "-DCMAKE_BUILD_TYPE=Release"], [tc.cmake, "--build", build, *tc.build]):
            subprocess.run([str(c) for c in cmd], env=env, check=True)
        exe = top.find_built(build, "probe")
        # A bare PATH: only Windows' own folders, so no DLL of the toolchain can be found next to the system's.
        if top.WINDOWS:
            bare = {"SystemRoot": os.environ.get("SystemRoot", r"C:\Windows"), "PATH": os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")}
        else:
            bare = {"PATH": "/usr/bin:/bin"}
        r = subprocess.run([str(exe)], env=bare, capture_output=True, text=True)
        print(r.stdout.strip())
        if r.returncode != 0 or not r.stdout.startswith("probe 42 4"):
            print(f"the probe program failed with a bare PATH (exit {r.returncode}): {r.stderr}", file=sys.stderr)
            return 1
        # Linux: the portable toolchain's player needs only the C library; the machine's own g++ links the machine's libstdc++, which is fine here.
        if top.WINDOWS and check_imports(exe) or not top.WINDOWS and not system and check_libraries(exe):
            return 1
        if sdl3:
            os.environ["TOP_SDL3_DIR"] = str(sdl3.resolve())
            top.check_sdl3(tc, Path(tmp))
        return 0


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("probe")
    s.add_argument("--system", action="store_true")
    s.add_argument("--sdl3", type=Path)
    s = sub.add_parser("imports")
    s.add_argument("exe", nargs="+", type=Path)
    a = p.parse_args(argv)
    if not top.bootstrap_supported():
        print("toolchain_check.py: x86-64 Windows or Linux only", file=sys.stderr)
        return 2
    if a.cmd == "imports" and not top.WINDOWS:
        print("toolchain_check.py: imports is for Windows executables", file=sys.stderr)
        return 2
    try:
        if a.cmd == "probe":
            return probe(a.system, a.sdl3)
        return 1 if any([check_imports(e) for e in a.exe]) else 0
    except top.TopError as e:
        print(f"toolchain_check.py: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
