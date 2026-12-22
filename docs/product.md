# The product: preparing and playing from your own image

`top-recomp` ships no game. A player brings a ROM or disc image of a release listed in `dumps.toml`; the game's code is
recompiled **on their machine** from that image, and only then runs. This page is the contract between the repository, the
release archive, the `top` entry point and the To-Recomp launcher.

## Entry point

```
scripts/top identify <file>...     # Linux/macOS shell; scripts/top.ps1 or scripts/top.cmd on Windows
scripts/top doctor [<file> | --platform sfc|gba|ps1|psp]
scripts/top prepare <file> [--data DIR] [--jobs N] [--force] [--interpreter-only] [--module-file FILE] [--keep-build] [--bootstrap-toolchain]
scripts/top run <file> [--data DIR] [--scale N] [--fullscreen] [--no-audio] [-- <options of the player>]
```

All four are `tools/top.py` (standard library only, Python 3.11+); the three wrappers only find a Python. A Windows release
archive carries its own (`runtime/python`, the python.org embeddable build), so a Windows player needs no Python.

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
| PlayStation | Builds `ps1-gen` from `ps2recomp`, expands the packed overlays of `DAT/DATA.BIN`, generates C++ from the disc, compiles it with the runtime into `top-game` | cmake 3.20+, a C++17 compiler (g++/clang++; on Windows Visual Studio Build Tools with "Desktop development with C++", **or nothing: `--bootstrap-toolchain` downloads a portable one**), the `ps2recomp` sources (`engine/ps2recomp` of an archive), network once for SDL2 unless it is installed, about 6 GiB of scratch space, 4 GiB of memory |
| PSP | Builds `psp-gen`, generates C++ from `PSP_GAME/SYSDIR/BOOT.BIN` of the image, compiles it | Same as PlayStation |

Measured on the maintainer's machine (16 threads, ccache warm, cold build directory, `--jobs 4`): SFC lifted 3 min, GBA Europe lifted 3 min 45 s, PlayStation 1 min 56 s, PSP 2 min 43 s; the bundled-player path takes a second. Run `top prepare` on a laptop and expect several times that.

So: **PlayStation and PSP need a C++ toolchain on the player's machine** (the game's code is generated C++ that must be
compiled); SFC and GBA need a Rust toolchain only to get the lifted build, not to play. The release cannot ship a PlayStation or
PSP player, because the generated code makes any such player derived from the game. `top doctor` names what is missing. Retail *Narikiri Dungeon X* (a different game) needs a decrypted
executable supplied by the player (`--module-file`); this repository never decrypts anything.

### Windows: no toolchain installed

On Windows `top prepare` uses the cmake and the C++ compiler (Visual Studio Build Tools, or MinGW) it finds. When either is missing,
`top doctor` says `needs-download` and `top prepare <image> --bootstrap-toolchain` (the player's explicit consent, never implied)
downloads a **portable toolchain** into the cache folder (`%LOCALAPPDATA%\top-recomp\cache\toolchain`, or `$TOP_CACHE/toolchain`):
llvm-mingw (clang, lld, libc++, MinGW-w64 headers, UCRT), CMake and Ninja, 237 MiB from their projects' GitHub releases, each
archive pinned by SHA-256 in `tools/top.py` (a file that does not match is deleted, nothing is installed). It needs about 2.5 GiB free while it unpacks (the
archives are removed afterwards), and is not a Visual Studio and is not on the PATH: only `top prepare` uses it, and only the cache
folder is written (no registry, PATH or system folder). Once downloaded, later `prepare` runs (the launcher's too) use it without the flag, and a Windows with cmake and a compiler
never downloads anything. Delete the cache folder to remove it. On Linux and macOS `--bootstrap-toolchain` is refused: install cmake and
g++ or clang++ with the package manager.

The players built this way need no Visual C++ redistributable and no compiler DLL: the C and C++ runtimes are linked statically (MinGW `-static`;
for MSVC, `CMAKE_MSVC_RUNTIME_LIBRARY` is `MultiThreaded`, `/MT`, in `ps1/` and `psp/`, SDL2 included). The executable imports only Windows' own DLLs
(`kernel32`, `user32`, `winmm`, ... and the universal C runtime that Windows 10 and later carry); `tools/win_toolchain_check.py imports <exe>` lists them and fails on a runtime DLL.

On Linux the prebuilt SFC/GBA players link the system's `libudev` (gamepads) and ALSA (audio) dynamically; any desktop distribution has them. They open windows through X11 or Wayland libraries loaded at run time.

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
- `engine/snes-core`, `engine/nds-core`, `engine/ps2recomp` (tracked files of the pinned commits, with their revisions in
  `engine/REVISIONS`), with the players' path dependencies rewritten to point there;
- Windows: `runtime/python`, the python.org embeddable Python (the release workflow checks its SHA-256).

`package.sh` stops when any file name in the result looks game-derived (images, ROM extensions, `generated/`, saves). The
`Release` workflow (`.github/workflows/release.yml`) runs it for both OSes on a `v*` tag or by hand, smoke-tests the unpacked archive on
synthetic ROMs (`tools/synth_rom.py`) and publishes only on a tag. The version is never computed by the workflow: it is the tag, created from `convco version --bump`. A tag build creates the GitHub release itself (archives, `SHA256SUMS`, notes from `convco changelog`, a pre-release when the tag has a `-` suffix). Running the workflow by hand (`gh workflow run release.yml -f version=0.0.0-dryrun`) is a dry run: it uploads the archives and the notes as artifacts and creates no tag and no release.

## CI

`.github/workflows/ci.yml` (Linux and Windows): `pytest tests` (tools, `top`, packaging), `tools/check_docs.py` (links, repository
paths named in the docs, `dumps.toml` against `docs/status.md` and the README table, the launcher manifest), on Windows the portable toolchain (`tools/win_toolchain_check.py probe`: download, pinned checksums, a C++17 program that runs with a bare PATH and imports no runtime DLL, then the same with the runner's Visual Studio), then the Rust players
built interpreter-only, `cargo test`, and each started headless on a synthetic ROM. The Rust players are built from `To-Recomp/snes-core` and `To-Recomp/nds-core` (main, public), checked out next to the repository; the `players` job always runs. `dco.yml` rejects
a pull request with an unsigned commit. The PlayStation and PSP players are not built in CI: they need a disc to generate code
from (the generator and runtime are tested by `ps2recomp`'s own CI).
