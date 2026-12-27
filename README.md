# top-recomp

to-recomp/top-recomp

Static recompilation of Tales of Phantasia for the four platforms it came out on: Super Famicom (1995), PlayStation (1998), Game Boy Advance (2003) and PlayStation Portable (2006, Full Voice Edition). It is not an emulator of the original console in a box: the game's own code is recompiled into a program for your PC. One repository, four CPU targets (65816, R3000A, ARM7TDMI, Allegrex).

**Early software.** Every release below is `alpha`: it starts from your own image and plays a stretch of the game, nothing more is promised. Read "Known limits" before you try it.

## Legal: bring your own image

This repository contains no game. You need your own legally obtained ROM or disc image of a release in the table. `top prepare` reads your image on your machine and builds the game from it; the code derived from your image stays in your data folder and is never uploaded or shipped. Nothing here decrypts a game: an encrypted PSP executable is not handled (see "Known limits"). Not affiliated with or endorsed by Bandai Namco Entertainment, Sony Interactive Entertainment, Nintendo or any game publisher or developer.

## Supported releases

Status words are defined in `docs/status.md` and come from `dumps.toml`, the list of images this project knows by hash. `top identify <file>` tells which of them an image is.

| Release | Console | Region | Status | Image (verified against) | Where it stands |
| --- | --- | --- | --- | --- | --- |
| `sfc-jp` | Super Famicom | Japan | `alpha` | `.sfc`, 6 MiB, no copier header (No-Intro) | New game, name entry, the opening battle, field and menus, Sound Mode, save and Continue seen; interpreted or lifted (`docs/sfc.md`) |
| `gba-eu` | Game Boy Advance | Europe | `alpha` | `.gba`, 16 MiB, AN8P (No-Intro) | Language screen, new game, Toltus, the world map and three random battles, EEPROM save and Continue; interpreted or lifted (`docs/gba.md`) |
| `gba-jp` | Game Boy Advance | Japan | `alpha` | `.gba`, 8 MiB, AN8J (hash of the maintainer's file, not in a database) | Interpreter only; see `docs/gba.md` |
| `gba-us` | Game Boy Advance | USA | `alpha` | `.gba`, 8 MiB, AN8E (hash of the maintainer's file, not in a database) | Interpreter only; see `docs/gba.md` |
| `ps1-jp` | PlayStation | Japan | `alpha` | `.cue` + `.bin`, SLPS-01770 and SLPS-91210, one image (Redump 151); the Absolute Zero English patch of it is also known | From the Namco logo through the opening movie, name entry, the opening battle and the prologue to the first walkable map (`docs/ps1.md`) |
| `psp-jp-fve` | PlayStation Portable | Japan | `alpha` | `.iso`, ULJS-00079 / ULJS-19016, Full Voice Edition v1.02 (Redump 33038) | Logos, title, name entry, the opening battle and the prologue to the first walkable map (`docs/psp.md`) |
| `psp-jp-ndx` | PlayStation Portable | Japan | `alpha` | Narikiri Dungeon X, **a different game** with the Phantasia cast, kept here only so it is never taken for the port; its English translations reach the first walkable map | `docs/psp.md` |

Any other image is reported by `top identify` and refused by `top prepare` unless you pass `--force` (it may not boot). Fan translations of the known images are listed in `dumps.toml` where they have been tried.

## Play

Requirements, per platform, are in `docs/product.md`; `top doctor` checks them on your machine. In short: **Super Famicom and Game Boy Advance play with nothing installed** (a prebuilt player for any dump; a Rust toolchain only adds the lifted build); **PlayStation and PSP need nothing installed either** (the generated code is compiled on your machine with the cmake and C++ compiler it has, or, when there are none that work, with a portable toolchain that `top prepare` downloads by itself, once: 117 MiB on Linux, 237 MiB on Windows), plus a few GiB of scratch space and memory.

```sh
scripts/top identify "Tales of Phantasia (Japan).sfc"     # which release is this file? (never writes)
scripts/top doctor "Tales of Phantasia (Japan).sfc"       # can this machine prepare it? what is missing?
scripts/top prepare "Tales of Phantasia (Japan).sfc"      # builds the player for this image into your data folder
scripts/top run "Tales of Phantasia (Japan).sfc"          # plays; saves go to the data folder
```

On Windows use `scripts\top.cmd`; a release archive (Linux or Windows) bundles its own Python, a checkout needs Python 3.11+. (`scripts\top.ps1` does the same, but Windows refuses an unsigned script that came from a browser download: run `Unblock-File scripts\top.ps1` once, or use `top.cmd`.) A PlayStation image is given as its `.cue`, a PSP image as its `.iso`. `--data DIR` chooses the data folder (default `~/.local/share/top-recomp`, `%LOCALAPPDATA%\top-recomp` on Windows); `run` takes `--scale N`, `--fullscreen`, `--no-audio` where the platform's player supports them and says so where it does not; everything after `--` goes to the player. The To-Recomp launcher drives the same commands through `recomplauncher.json`.

Release archives (`top-recomp-<version>-linux|windows-x86_64`, with `SHA256SUMS`) hold the code to prepare the game, the prebuilt generic players and the docs, never game data. `docs/product.md` describes what is inside and why a PlayStation or PSP player must compile on your machine.

One data folder holds **one** prepared game: preparing another release replaces the player, and `top run` then refuses the first image. To keep several playable side by side, give each its own folder, on both commands:

```sh
scripts/top prepare game.sfc --data ~/top/sfc && scripts/top run game.sfc --data ~/top/sfc
scripts/top prepare game.cue --data ~/top/ps1 && scripts/top run game.cue --data ~/top/ps1
```

Saves live inside the data folder, so each release keeps its own.

### Controls

| Platform | Keyboard | Gamepad |
| --- | --- | --- |
| Super Famicom | arrows, Z = B, X = A, A = Y, S = X, Q = L, W = R, Enter = Start, Right Shift = Select | any pad the OS reports: bottom button = B, right = A, left = Y, top = X, shoulders = L/R, Start, Select, d-pad |
| Game Boy Advance | arrows, Z = A, X = B, A = L, S = R, Enter = Start, Backspace = Select | any pad the OS reports |
| PlayStation | arrows, X = cross, C = circle, Z = square, S = triangle, Q/W = L1/R1, E/R = L2/R2, Enter = Start, Right Shift or Backspace = Select, F11 = full screen, F9 = change disc, F1 = settings menu | SDL game controller layout (A = cross, B = circle, X = square, Y = triangle, shoulders L1/R1, triggers L2/R2, sticks and their clicks L3/R3), Guide = settings menu |
| PSP | the same keys: X cross, C circle, Z square, S triangle, Q/W triggers, Enter Start, Right Shift or Backspace Select, F1 = settings menu | SDL game controller layout, Guide = settings menu |

The PlayStation and PSP players have a settings menu in the game (F1 or the pad's Guide button): window size, full screen, picture filter, volume and sound device, language, and every key and pad button above can be changed there. The choices are kept in `settings.toml` in the data folder (`docs/settings.md`).

### Saves

Under the data folder, in `saves/`: `<profile>.srm` (SFC), `<profile>.sav` (GBA), `<profile>.mcd` (PlayStation memory card, port 1), `<profile>-memstick/PSP/SAVEDATA` (PSP). `<profile>` is the release name (`sfc-jp`, `gba-eu`, `ps1-jp`, ...). Copy that folder to back up or move your saves. The games' own rules apply (on the SFC and PlayStation the Save entry is greyed out away from save points; in Toltus it stays greyed).

### Troubleshooting

- `top: Python 3.11 or newer is needed`: you run a checkout, not a release archive; install Python from python.org or your package manager.
- `top doctor` says `missing: ...`: install what it names and run it again. A Rust toolchain from rustup.rs is optional (SFC and GBA). PlayStation and PSP need nothing: without a working cmake and C++ compiler `top prepare` downloads its own toolchain; only a machine other than x86-64 Windows or Linux has to install cmake and g++ or clang++ itself.
- `top prepare` stops with `SDL3 ... no real video driver` or `no real audio driver`: the SDL3 it would link has no window or sound driver (a checkout without the archive's `sdl3/` folder, using a system SDL3 built for servers). Use the release archive.
- `cargo: ... does not run` in `top doctor`: rustup is installed without a toolchain (`rustup default stable`). `top prepare` then installs the prebuilt player, as it does when the lifted build fails.
- `not a Tales of Phantasia release` or `not in dumps.toml`: the file is another dump, a patched image, a `.bin` without its `.cue` or a different game. `top identify` shows what it found. Use the `.cue` of a PlayStation disc, not the `.bin`.
- `the image's executable is encrypted`: Narikiri Dungeon X retail needs an executable decrypted by a third-party tool you run yourself (`--module-file`); the Full Voice Edition is handled without one.
- No sound or no window on a machine without a device: `top run <file> --no-audio`; the PlayStation and PSP players take `-- --no-window` for a run without a window.
- A build that stops with "less than 1 GiB free" or runs out of memory: free space in the data folder, or pass `--jobs 2`.
- The first PlayStation or PSP `prepare` on a machine without a working cmake and C++ compiler needs the network for the toolchain download (117 MiB on Linux, 237 MiB on Windows, once); the archive carries everything else the build needs (SDL3 for the window and the sound, the settings menu and its libraries), so nothing more is downloaded.

## Known limits

- All `alpha`: the stretch each row above names is what was seen working; past it nothing was checked. No release has been played to the ending.
- **Windows**: the players and the PlayStation build were verified under wine and by cross-compilation, and the entry point (`top.ps1`, `top.cmd`) runs on a real Windows runner in CI; release v0.1.0 was then run on a real Windows 11 machine (SFC, GBA, PlayStation, PSP; see `docs/status.md`), on the sign-in screen with no gamepad attached. macOS is not built.
- **Sound and controllers**: checked by capturing the audio output and by a virtual pad where the platform has them (`docs/`); no one has listened to or played the result for long. Treat feel, timing and audio quality as unverified.
- **PSP**: the opening movie plays; the Full Voice Edition's voices are not checked; save and Continue work from the world map south of Euclid, the first save point (Euclid sewers) has not been reached on this platform (`docs/psp.md`). Encrypted executables are never read.
- **PlayStation**: seen past Toltus (world map, random battles, save and Continue); story bosses, mini-games, CD-DA and XA voices are not verified (`docs/ps1.md`).
- **Game Boy Advance**: Flash saves are not implemented (the Europe dump uses EEPROM); code copied to RAM at run time (the mixer) always runs interpreted (`docs/gba.md`). Japan and USA have no lifted build.
- **Super Famicom**: indirect-jump targets nobody seeded run interpreted; only the NTSC Japanese dump was exercised (`docs/sfc.md`).

## Developing

- `gba/`: `top-gba`, the GBA player. Lifts the blocks named by `config/gba-eu.cover` from the player's ROM at build time (`build.rs`), runs them, `--verify N` checks recompiled blocks against the interpreter, `--coverage FILE` harvests the cover file (`tools/gba_harvest.sh`, `top prepare --harvest`). `tools/gba_scripts.py` writes the input scripts, `tools/gba_verify.sh` the lifted-against-interpreted acceptance run, `tools/gba_savetest.py` the EEPROM save and Continue test.
- `sfc/`: `top-sfc`, the SFC player. Lifts the player's ROM at build time (`build.rs`, seeds in `config/sfc-jp.seeds`), runs it, `--verify N` checks recompiled blocks against the interpreter, `--coverage FILE` harvests seeds. `tools/sfc_scripts.py` writes the input scripts.
- `ps1/`, `psp/`: three-line mains linked with `ps1rt` / `psprt` of `ps2recomp`; the code is generated from the image by `top prepare`.
- `tools/window_test.py sfc|gba PLAYER ROM WORK_DIR`: acceptance test of the windowed players on a desktop (window size and pacing, keyboard and virtual gamepad, fullscreen, sound captured from a PipeWire null sink and compared with the emulated samples, save and Continue through the window, the Windows exe under wine); `tools/winlib.py` holds its helpers. Controls, options and results are in `docs/sfc.md` and `docs/gba.md`.
- `tools/top.py` (`scripts/top`): the entry point. `tools/dump_identify.py dumps.toml <file-or-folder>...`: reads the header of a ROM or disc image, hashes it and matches it against `dumps.toml` (read-only). `tools/check_docs.py`: links, paths, status and manifest consistency. `tools/synth_rom.py`: tiny synthetic ROMs for smoke tests.
- `tools/window_test.ps1 sfc|gba|ps1|psp ...` and `tools/win_console.ps1`: the same kind of acceptance test on a Windows desktop (real screen capture, real key presses); `win_console.ps1` runs it on the console from an SSH session.
- `tools/frontend_check.py`: starts a game's SDL window and plays it like a player (screenshots, keys sent to that window only, a virtual gamepad through `/dev/uinput`, resize, close) and records the sound; `tools/wav_analyze.py` measures a recording (silence, clipping, balance, dropouts, frequency). Used for the PS1 and PSP windows (`docs/ps1.md`, `docs/psp.md`).
- `python3 -m pytest tests`. CI: `.github/workflows/ci.yml` (Linux and Windows), packaging: `scripts/package.sh`, `.github/workflows/release.yml`. Engines: `snes-core`, `nds-core` and `ps2recomp`, see `docs/adr/`. Per-platform findings and the order of work: `docs/platforms.md`.

## AI assistance

This project is developed with the help of AI coding assistants (large language models). A large part of the code, tests, documentation and issues is written by AI agents; the maintainer directs the work and reviews it. The result can still contain mistakes: check what matters to you before relying on it. Generated code is under the same licence as the rest of the repository.

License: GPL v3 (`LICENSE`). Contributions: `CONTRIBUTING.md` (sign-off required, `DCO`).
