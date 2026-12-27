# The product: preparing and playing from your own image

`top-recomp` ships no game. A player brings a ROM or disc image of a release listed in `dumps.toml`; the game's code is
recompiled **on their machine** from that image, and only then runs. This page is the contract between the repository, the
release archive, the `top` entry point and the To-Recomp launcher.

## Entry point

```
scripts/top identify <file>...     # Linux/macOS shell; scripts/top.ps1 or scripts/top.cmd on Windows
scripts/top doctor [<file> | --platform sfc|gba|ps1|psp]
scripts/top prepare <file> [--data DIR] [--jobs N] [--force] [--interpreter-only] [--module-file FILE] [--keep-build]
scripts/top run <file> [--data DIR] [--scale N] [--fullscreen] [--no-audio] [-- <options of the player>]
```

All four are `tools/top.py` (standard library only, Python 3.11+); the three wrappers only find a Python. Both release archives
carry their own (`runtime/python`: the python.org embeddable build on Windows, python-build-standalone on Linux), so a player
needs no Python, and a Python or library path leaked into the environment (an AppImage launcher does that) is ignored: `scripts/top`
clears `PYTHONHOME`, `PYTHONPATH` and, with the bundled Python, `LD_LIBRARY_PATH` and `LD_PRELOAD`. Only a checkout needs a Python 3.11 or newer.

- **identify** reads the header (SNES/GBA header, ISO 9660 volume, `PARAM.SFO`, boot executable), hashes the file and matches
  it against `dumps.toml`; it says the release, the status (`docs/status.md`) and whether the exact image is known. It never writes
  and never decrypts. Exit status 1 when the file is not a listed Phantasia release.
- **doctor** says, per platform, whether `prepare` can work here and what is missing (see the table below).
- **prepare** builds the player for that image into the data folder and writes `prepared.json` there. The platform and the
  configuration (`config/<profile>.cfg`) come from the image, not from options.
- **run** starts the prepared game on the same image, with saves in the data folder.

Data folder: `--data`, else `$RECOMPLAUNCHER_DATA`, else `$TOP_DATA`, else `~/.local/share/top-recomp`
(`%LOCALAPPDATA%\top-recomp` on Windows). It holds `bin/top-game`, `prepared.json`, `saves/` and, while preparing, `build/`
(removed afterwards unless `--keep-build`). One data folder holds one prepared game; use several `--data` for several games.

## What `prepare` needs on the player's machine

| Platform | What `prepare` does | Needs on the player's machine |
| --- | --- | --- |
| SFC, GBA (Europe) | `cargo build` of `top-sfc` / `top-gba` with the image lifted by `build.rs` into native code | A Rust toolchain (rustup), the engine sources (`engine/` of a release archive, else the sibling checkouts of a development tree), network for crates.io once, about 3 / 6 GiB of scratch space and 2 / 4 GiB of memory |
| SFC, GBA, **without** a Rust toolchain | Installs the prebuilt interpreter-only player of the archive (`bin/`) | Nothing. Same game, same save format; the lifted build is bit-identical to the interpreter (docs/sfc.md, docs/gba.md) and on SFC no faster |
| GBA Japan, USA; any other dump of SFC/GBA | Installs the prebuilt interpreter-only player (the lifted blocks are bound to the dump they were harvested from) | Nothing |
| PlayStation | Builds `ps1-gen` from `ps2recomp`, expands the packed overlays of `DAT/DATA.BIN`, generates C++ from the disc, compiles it with the runtime into `top-game` | **Nothing installed by hand** (Windows and Linux, x86-64): a working cmake 3.20+ and C++17 compiler are used when the machine has them, else `prepare` downloads a portable toolchain by itself (117 MiB on Linux, 237 MiB on Windows, once; below). The `ps2recomp` sources (`engine/ps2recomp` of an archive), SDL3 (`sdl3/` of the Linux archive, `sdl3-src/` of the Windows one) and the settings overlay with its libraries (`engine/overlay`, `engine/imgui`, `engine/nlohmann_json`), about 6 GiB of scratch space, 4 GiB of memory |
| PSP | Builds `psp-gen`, generates C++ from `PSP_GAME/SYSDIR/BOOT.BIN` of the image, compiles it | Same as PlayStation |

Measured on the maintainer's machine (16 threads, ccache warm, cold build directory, `--jobs 4`): SFC lifted 3 min, GBA Europe lifted 3 min 45 s, PlayStation 1 min 56 s, PSP 2 min 43 s; the bundled-player path takes a second. Run `top prepare` on a laptop and expect several times that.

So: **PlayStation and PSP compile C++ on the player's machine** (the game's code is generated C++ that must be
compiled) and get the compiler by themselves when the machine has none; SFC and GBA need a Rust toolchain only to get the lifted build, not to play. The release cannot ship a PlayStation or
PSP player, because the generated code makes any such player derived from the game. `top doctor` names what is missing. Retail *Narikiri Dungeon X* (a different game) needs a decrypted
executable supplied by the player (`--module-file`); this repository never decrypts anything.

### No toolchain installed (Windows and Linux)

`top prepare` asks nothing of the player: not a flag, not a package, not a terminal, not `sudo`. It uses the cmake and the C++ compiler
of the machine (Visual Studio Build Tools, MinGW, g++, clang++) **when they work**: `top` configures, builds and runs a small C++17
program with them first (threads, `<filesystem>`), so a compiler without its standard library, a cmake older than 3.20 or a missing
`make` is found at once. Otherwise (no cmake, no compiler, or a pair that fails that test) it downloads a **portable toolchain**
into the cache folder (`%LOCALAPPDATA%\top-recomp\cache\toolchain` on Windows, `$XDG_CACHE_HOME/top-recomp/toolchain`, by default `~/.cache/top-recomp/toolchain`, on Linux; `$TOP_CACHE/toolchain` on both), each archive
from its project's release page and pinned by SHA-256 in `tools/top.py` (a file that does not match is deleted, nothing is installed):

| | Windows (237 MiB) | Linux (117 MiB) |
| --- | --- | --- |
| compiler | llvm-mingw: clang, lld, libc++, MinGW-w64 headers, UCRT | Zig 0.15.2: clang, lld, libc++ and glibc stubs of its own, so no system header, library, package or binutils is read |
| build | CMake 4.5.2, Ninja 1.13.2 | Kitware's CMake 4.5.2 (static), Ninja 1.13.2 |
| free space while unpacking | about 2.5 GiB | about 1.5 GiB |

The download is announced before it starts (a line in the terminal, and a `warn` line and `progress` lines for the launcher; the
launcher's manifest label gives the size too), happens once, writes only the cache folder (no registry, PATH or system folder; the
archives are removed after unpacking), and is not on the PATH: only `top prepare` uses it. Later `prepare` runs (the launcher's too) reuse it; a machine
with a working cmake and compiler never downloads anything. Delete the cache folder to remove it. Elsewhere (macOS, ARM) the
cmake 3.20+ and C++17 compiler of the machine are needed, and `top doctor` says so.

The players built this way need no Visual C++ redistributable and no compiler DLL: the C and C++ runtimes are linked statically (MinGW `-static`;
for MSVC, `CMAKE_MSVC_RUNTIME_LIBRARY` is `MultiThreaded`, `/MT`, in `ps1/` and `psp/`, SDL3 and the settings overlay included). The executable imports only Windows' own DLLs
(`kernel32`, `user32`, `winmm`, ... and the universal C runtime that Windows 10 and later carry); `tools/toolchain_check.py imports <exe>` lists them and fails on a runtime DLL.
On Linux, Zig links libc++ into the player: it needs only the C library (`libc.so.6`, `libm.so.6`).

### Window, sound and the settings menu with nothing installed

The PlayStation and PSP players link SDL3 (window, OpenGL picture, sound, gamepads) and the settings overlay (`To-Recomp/overlay`: Dear ImGui over
the window, F1 or the pad's Guide button; `docs/settings.md`). An SDL3 built without the X11, Wayland, PulseAudio, PipeWire or ALSA libraries would
give a player with a dummy video driver and no sound, so the Linux archive carries its own (`sdl3/`, built by `scripts/build-sdl3.sh` from the pinned
SDL3 3.2.28 sources): static, with X11, Wayland (with libdecor), PulseAudio, PipeWire, ALSA, KMS/DRM, libudev, EGL and OpenGL **loaded at run time**.
The player therefore needs only the C library at start-up and uses whatever window system, sound server and graphics driver the desktop has, with no
`-devel` package and no SDL3 package. `top prepare` builds `tools/sdl_probe` against the SDL3 it will link, before the long build, prints its drivers
(`SDL3: video drivers x11 wayland ...; audio drivers pulseaudio alsa pipewire ...`) and **fails** when there is no real video driver (X11, Wayland) or
no real audio driver (PulseAudio, PipeWire, ALSA); a development tree without `sdl3/` uses the system SDL3 development files under the same check, and
fails when there are none. Windows has its window and sound system in the OS: its archive carries the SDL3 sources (`sdl3-src/`), which the player's
build compiles static.

**No download on the player's machine** apart from the toolchain above. The settings overlay's own sources (`engine/overlay`) and the sources it builds
with, Dear ImGui (`engine/imgui`) and nlohmann/json (`engine/nlohmann_json`), are in the archive, and `top prepare` passes them to CMake
(`FETCHCONTENT_SOURCE_DIR_*`, with `FETCHCONTENT_FULLY_DISCONNECTED=ON`, so that a missing one is an error rather than a `git clone`). The pins of
SDL3, Dear ImGui and nlohmann/json, with their SHA-256, are in `scripts/fetch-deps.sh`, the one place the release workflow, `build-sdl3.sh` and the CI read.

The prebuilt SFC and GBA players are built without the winit window, cpal sound and gilrs pads (`--no-default-features`: their window, sound and gamepads come from `playerlib/`, whose SDL3 loads every window, sound and gamepad library at run time), so on Linux they need only the C library: no ALSA, no udev, no `-devel` package to build one either (`top prepare` passes `--no-default-features` when the archive has `playerlib/`). A development tree builds the default `plain-window` feature (winit, cpal, gilrs: it needs the ALSA and udev development files) and plays without the overlay.


### The window of the SFC and GBA players: `playerlib/`

The Rust players (`top-sfc`, `top-gba`) draw with winit and softbuffer, which cannot carry the overlay (a Dear ImGui menu over an SDL3 window with an OpenGL
context). So `overlay-player/` builds `torec_player`: one shared library with a small C interface (`torec_player.h`) that holds SDL3 (static, its X11, Wayland, audio
and gamepad libraries loaded at run time), Dear ImGui, the overlay and the window code (picture, keyboard and pads through the bindings of `settings.toml`, fullscreen, scale, filter, volume,
sound output). The players **load it at run time** (`dlopen` / `LoadLibrary`, the `libloading` crate): nothing links against it, so the Rust build on the player's machine needs no C++ compiler,
no CMake, no SDL3 and no download, and the prebuilt players and the ones `top prepare` lifts use the same file. The library is found at `$TOREC_PLAYER_LIB`, else `playerlib/` next to
`$TOREC_MANIFEST` (the archive root, exported by `top run`); a player that finds none (a development tree) opens the plain winit window and has no overlay, and a library that cannot
open a window (no OpenGL 3.3) is reported on stderr before the same fallback. Headless runs never touch it. `scripts/build-overlay-player.sh <out>` builds it (the overlay checkout next to this repository, SDL3 from `--sdl3 PREFIX` or
downloaded) and `package.sh --player-lib <out>` packs it as `playerlib/` with the licences (`LICENSES/`: SDL3 zlib, Dear ImGui MIT, nlohmann/json MIT, the overlay's font OFL and icons ISC).
On Linux it needs the C library only (libstdc++ and libgcc are inside, `ldd` shows no other library); the `player-window` CI job builds it on both systems and loads it. A test window can be
driven without a person with `TOREC_PLAYER_DRIVE="FRAME:key:NAME,FRAME:pad:BUTTON,FRAME:shot:FILE.ppm"` (frames are pictures shown; keys are SDL names, pad buttons a virtual gamepad's SDL names, `shot` writes the window).

## Launcher

`packaging/recomplauncher.json` (copied to the archive root) is the manifest of the To-Recomp launcher: one input (`game`: `.sfc`
`.smc` `.gba` `.cue` `.iso`), `prepare` = `top prepare {input:game} --data {data}`, `start` = `top run {input:game} --data {data}`,
`saves` = `{data}/saves`, and three launcher settings passed to `top run` (window size, full screen, sound; the platforms that
cannot honour one say so in `game.log`). `prepare` prints the launcher's step lines (`progress`, `release <id> <status> <title>`,
`warn`, `result failed`) when `RECOMPLAUNCHER` is set. Each platform is one launcher instance with its own data folder; the
image is read again at every start (a disc is hundreds of megabytes, so it is not copied: `keeps_copy` is false).

## Release archive

`scripts/package.sh <linux|windows> <version>` makes `top-recomp-<version>-<os>-x86_64.(tar.gz|zip)` plus `SHA256SUMS`:

- tracked files of this repository only (`git archive`): sources of `sfc/ gba/ ps1/ psp/`, `config/` (addresses only), `tools/`,
  `scripts/`, `docs/`, `dumps.toml`, `recomplauncher.json`, `README.md`, `LICENSE`, `VERSION`;
- `bin/top-sfc`, `bin/top-gba`: the interpreter-only players, built without a ROM, so no game byte is inside;
- `engine/snes-core`, `engine/nds-core`, `engine/ps2recomp`, `engine/overlay` (tracked files of the pinned commits, with their revisions in
  `engine/REVISIONS`), with the players' path dependencies rewritten to point there, and `engine/imgui`, `engine/nlohmann_json` (pinned tarballs, unpacked);
- Windows: `runtime/python`, the python.org embeddable Python (the release workflow checks its SHA-256);
- Linux: `runtime/python`, python-build-standalone's CPython 3.12 (`install_only_stripped`, SHA-256 checked, glibc 2.17 and later) and `sdl3/`, the static SDL3 above
  (`package.sh --python-standalone`, `--sdl3`); Windows: `sdl3-src/`, the SDL3 sources (`--sdl3-src`).
- `playerlib/`: the window library of the SFC and GBA players above (`package.sh --player-lib`), a copy, never a link.

`package.sh` stops when any file name in the result looks game-derived (images, ROM extensions, `generated/`, saves). The
`Release` workflow (`.github/workflows/release.yml`) runs it for both OSes on a `v*` tag or by hand, smoke-tests the unpacked archive on
synthetic ROMs (`tools/synth_rom.py`) and publishes only on a tag. The version is never computed by the workflow: it is the tag, created from `convco version --bump`. A tag build creates the GitHub release itself (archives, `SHA256SUMS`, notes from `convco changelog`, a pre-release when the tag has a `-` suffix). Running the workflow by hand (`gh workflow run release.yml -f version=0.0.0-dryrun`) is a dry run: it uploads the archives and the notes as artifacts and creates no tag and no release.

## CI

`.github/workflows/ci.yml` (Linux and Windows): `pytest tests` (tools, `top`, packaging), `tools/check_docs.py` (links, repository
paths named in the docs, `dumps.toml` against `docs/status.md` and the README table, the launcher manifest), the portable toolchain on Windows and on Linux (`tools/toolchain_check.py probe`: download, pinned checksums, a C++17 program that runs with a bare PATH and imports no runtime DLL (Windows) or needs only the C library (Linux), then the same with the runner's own toolchain (Linux: it may need libstdc++); on Linux also the static SDL3 built by `scripts/build-sdl3.sh`, linked with it and listing every real driver), then the Rust players
built interpreter-only, `cargo test`, and each started headless on a synthetic ROM. The Rust players are built from `To-Recomp/snes-core` and `To-Recomp/nds-core` (main, public), checked out next to the repository; the `players` job always runs. `dco.yml` rejects
a pull request with an unsigned commit. The PlayStation and PSP players are not built in CI: they need a disc to generate code
from (the generator and runtime are tested by `ps2recomp`'s own CI).
