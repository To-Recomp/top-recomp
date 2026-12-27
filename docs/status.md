# Status of a release

`status` in `dumps.toml` is one word per release (platform and region or edition). It describes what a player gets from the
image they own, measured on the maintainer's own images, never promised.

| Status | Meaning |
| --- | --- |
| `planned` | Nothing runs. Analysis may exist. |
| `alpha` | Boots from the player's image and plays a stretch (at least title, name entry and the opening battle), with known gaps listed in the platform's document. Saves may be unproven. Nothing is promised past the stretch that was seen. |
| `beta` | Plays from the new game to the ending without a known blocker; saves, sound and controls verified on Linux and Windows. |
| `stable` | `beta` plus a full playthrough by someone other than the maintainer and no open blocker. |

The launcher's catalog (`To-Recomp/catalog`) has its own vocabulary: a console is `planned`, `in-progress` or `playable` (with a
`maturity` of `alpha`, `beta` or `stable`) and only a `playable` console can be installed. A release is `playable` in the
catalog once a published archive of this repository prepares and runs it; until the first release exists, every console is
`in-progress` there even where `dumps.toml` says `alpha`.

Per image, `top identify` also says whether the file is **known** (its SHA-1 is in `dumps.toml`). An image that carries the
game's header but is not listed (another dump, a fan patch) is reported as `unsupported`: `top prepare` refuses it without
`--force`, and nothing guarantees it works. Where the release has a status, it applies to the listed images only.

## Verified on a real Windows machine (release v0.1.0)

Windows 11 Pro 10.0.26300, Core i7-6700K 4.0 GHz, 32 GB, GeForce GTX 980, 1920x1080, audio through the HDMI monitor (WASAPI, 48 kHz), no gamepad attached, nobody signed in (windows tests ran on the console through `tools/win_console.ps1`, real screen capture and real key presses). Nothing but the archive was installed for SFC/GBA.

| Check | Result |
| --- | --- |
| Download of `top-recomp-0.1.0-windows-x86_64.zip` with no credentials, SHA-256 against `SHA256SUMS` | equal |
| `top.cmd` / `top.ps1` `--version`, `doctor`, `identify` on SFC, 3 GBA, PS1 `.cue`, 4 PSP images | correct on every image, the same as Linux; found and fixed: `identify` crashed on the Japanese title of Narikiri Dungeon X when output is redirected (code page 1252) |
| `top prepare` for SFC and GBA (bundled interpreter player) | works without any toolchain |
| SFC, GBA headless frame and audio hashes (newgame, sound, title, random, journey, language, 2 400 to 38 912 frames) and the WAV files | byte-identical to Linux (`top run` adds `--save`: a run that saves changes later runs, compare with the player called directly) |
| Windows window of `top-sfc.exe` / `top-gba.exe` | native size, picture, keyboard moves the menu cursor, resize rescales by whole factors, F11 fullscreen, close exits 0; real-time by the wall clock (60.09 Hz SFC, 59.69 Hz GBA); an audio device opens with no underrun; scripted window run writes the same samples as Linux (`3ce4d86253bf9751`, `8f5b88fe1d9cb4c4`); save and Continue through the window |
| `sfc_savetest.py`, `gba_savetest.py` | same hashes as Linux; the SFC corrupted-slot check compared the wrong thing (fixed) |
| PlayStation and PSP | no prebuilt player in the archive. With a portable clang-cl, Ninja, CMake and an MSVC sysroot in a scratch folder, `top prepare` built PS1 in 114 s, FVE in 119 s and NDX v1.2 in 131 s; the PS1 session (title, name entry, opening battle, credits, 9 000 frames) gives picture, audio and cycle logs and WAV identical to Linux; the PSP 3 000-frame sessions (logos, movie skip, title, menu, name entry) give identical picture hashes and WAVs that differ in 4 to 5 of 4.4 million samples by 1 LSB (floating point, as under wine); SDL windows show the title, Enter changes the picture, F11, close exits 0, PS1 60.02 and PSP 59.1 frames per second |

Not tested: a gamepad, a machine without the Visual C++ runtime (since then: see the next section), Visual Studio Build Tools (a clang-cl toolchain was used), a signed-in desktop, loudspeakers (the audio device was opened and fed without underrun; nobody listened). `--stats` read 0.7 to 0.9 % too high on Windows (fixed in snes-core and nds-core, wall-clock pacing was correct).

## Verified on the same Windows machine: PlayStation and PSP from the release layout, no toolchain installed

Archive layout of v0.1.1 with this change (`scripts/package.sh windows`; `bin/` and `runtime/python` of the v0.1.1 archive). Windows 11 10.0.26300 with no cmake, no compiler, no Visual Studio, no Python on the PATH (the archive's embedded Python ran `top`); the machine does carry `vcruntime140.dll` in System32, so absence of the redistributable is shown by the import tables and the loaded-module list, not by removing it.

| Check | Result |
| --- | --- |
| `top doctor --platform ps1` | `needs-download`, offered `top prepare <image> --bootstrap-toolchain` (237 MiB). That consent flag no longer exists: `doctor` says `ready` and that `prepare` downloads the toolchain itself |
| `top prepare` of the PlayStation disc without the flag | refused, wrote nothing (no `%LOCALAPPDATA%\top-recomp`). Since then `prepare` downloads the toolchain by itself |
| `top prepare` (then with `--bootstrap-toolchain`) | downloaded llvm-mingw, CMake and Ninja against their pinned SHA-256 into `%LOCALAPPDATA%\top-recomp\cache\toolchain`; PlayStation disc prepared, 2 min 45 s including the download |
| `top prepare` of the PSP Full Voice Edition ISO (toolchain cached) | prepared in 2 min 41 s |
| Imports of both `top-game.exe` (`llvm-objdump -p`, `tools/toolchain_check.py imports`) | only Windows' own DLLs (kernel32, user32, gdi32, winmm, setupapi, ole32, ...) and the universal C runtime (`api-ms-win-crt-*`); no vcruntime, msvcp, libc++, libgcc, libwinpthread |
| Running PlayStation player: loaded modules, PATH reduced to `C:\Windows\System32` | no `vcruntime140`, `msvcp140` or compiler runtime loaded (`msvcp_win.dll`, a Windows system file, is) |
| PlayStation, 3 000 frames of scripted input, headless, picture/audio/cycle hash log and `.wav` | byte-identical to the Linux build of the same sources (sha256 of `hash.log` and `a.wav` equal) |
| PSP Full Voice Edition, 3 000 frames of scripted input, headless | picture hash of every frame identical to Linux (3 000 lines); the `.wav` differs from Linux in 30 of 4.41 million samples by 1 LSB (floating point: the C runtime's math library is not glibc's) |
| `tools/window_test.ps1` on the console, PlayStation | window 960x720, picture, Enter changes it, F11 and back, close exits 0, 60.02 frames per second over 37.5 s, 39 % of one core |
| `tools/window_test.ps1` on the console, PSP | window 960x544, picture, Enter changes it, F11 and back, close exits 0, 59.13 frames per second over 1 200 frames, 36 % of one core |

The machine was cleaned afterwards (the test folder and `%LOCALAPPDATA%\top-recomp` removed).
The Visual Studio build with `/MT` was not tried on this machine (it has no Visual Studio); on the CI runner (`windows-toolchain`) a probe program built with MSVC and that setting imports only `KERNEL32.dll`, and the portable-toolchain probe runs with a bare PATH. Not tested: Windows 7 and 8 (the universal C runtime is part of Windows 10 and later), ARM64 Windows, the launcher driving a first prepare (it cannot pass the consent flag: run `top prepare <image>` once by hand, then the launcher uses the cached toolchain).

## PSP: generated code against the interpreter, and speed on the Windows machine

Both engines now charge the machine clock the same way (ps2recomp ADR 0007); `tools/psp_equal.py` compares them. Details and the route of each session: `docs/psp.md`.

| Check | Result |
| --- | --- |
| FVE, 151 530 frames of scripted input (new game, Toltus, world map, field battles), generated code against `--interpret` | 0 picture hashes differ, `.wav` byte-identical (445 MB). Before the change 146 368 frames differed |
| NDX v1.2, 184 627 frames (new game, both name entries, Toltus, world map, forest, a forest battle; played, no cheat) | 0 picture hashes differ, `.wav` byte-identical (543 MB) |
| FVE headless, hash of frame 4 000 (title and name entry input), Windows against Linux | equal |
| Windows window, 21 000 frames of input, optimised player: FVE / NDX v1.2 | 54.4 and 54.9 / 48.3 frames per second; 111 to 120 / 266 underruns (32 to 35 s / 84 s of silence). **Not real time on this 2015 CPU in these scenes.** The unoptimised player (what main built with clang-cl until ps2recomp PR 57) was slower still (28 frames per second in a repeat) |

Not tested: a faster Windows CPU; NDX v0.04 past 76 000 frames of play (no battle reached); the soak over a longer play (world map, battles) on Windows.
