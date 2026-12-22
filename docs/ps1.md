# PlayStation: recompiled on ps2recomp's `ps1rt`

Tales of Phantasia (`ps1-jp`, Redump 151) runs as code generated from the player's disc by `ps1-gen` on the runtime `ps1rt` of `ps2recomp` (`main`), the PS1 front end written for Tales of Eternia. This repository only holds what is specific to Phantasia: `config/ps1-jp.cfg`, `config/ps1.toml`, `ps1/` (a three-line `main`) and `tools/top.py` (`scripts/top prepare`). Decision: `docs/adr/0004-ps1-reuses-ps2recomp-ps1rt.md`.

## Use

```
scripts/top prepare "<disc>.cue" [--data DIR]           # DIR defaults to the user data folder (docs/product.md)
scripts/top run "<disc>.cue" [--data DIR]
```

`top prepare` builds `ps1-gen`, generates C++ from `SLPS_017.70` on the disc into the data folder's build tree, builds `top_ps1` and installs it as `<data>/bin/top-game`, then deletes the build tree. It needs cmake, a C++17 compiler and the `ps2recomp` sources (a checkout next to this repository, `PS2RECOMP_DIR`, or `engine/ps2recomp` of a release archive). Nothing is written next to the disc. The image decides the config: the retail disc gets `config/ps1-jp.cfg`, the Absolute Zero English patch `config/ps1-jp-en-az.cfg` (see below). The memory card is `<data>/saves/<profile>.mcd`; by hand: `top_ps1 --disc "<disc>.cue" --memcard-a <card.mcd>`.

The build (`top prepare`) links SDL2 (the system one, else downloaded and built static). `top_ps1` then opens a window of 960x720 (`--scale N`: N times 320x240, `--fullscreen` or F11), keeps the picture 4:3 whatever the window shape, and plays the sound through the default device.

| Input | Keyboard | Controller (SDL game controller, hot plug works) |
| --- | --- | --- |
| D-pad | arrows | D-pad |
| Cross / circle / square / triangle | Z / X / A / S | A / B / X / Y |
| L1 / R1 / L2 / R2 | Q / W / E / R | shoulders / triggers |
| Start / select | Enter / Right Shift or Backspace | Start / Back |
| Sticks, L3, R3 | | sticks, stick buttons |

Esc or the close button ends the game between two frames and writes the memory card; the card file is also written every two seconds, so a killed process loses at most that. The pad answers like a DualShock that powers up in **digital** mode (id 0x41, as on the console): the retail game and the English patch's digital-only libpad both work, and the sticks are only read once the game itself switches the pad to analog (commands 0x43/0x44). There is no key to toggle it: the game decides, like on the console.

Options of the runner (`ps1rt/runner/runner.hpp`): `--frames N`, `--press FRAME:BUTTON[+BUTTON]:HOLD`, `--shot`, `--shot-every N:PREFIX`, `--dump-ram`, `--interpret` (no generated code), `--hash-log PATH` (picture hash, audio hash and cycles per frame), `--wav PATH` (headless: the sound as a 44.1 kHz stereo `.wav`), `--memcard-a PATH`, `--no-window` (headless even when built with SDL2; scripted sessions and `tools/ps1_session.py` use it), `--title`, `--scale`, `--fullscreen`. A window run prints `window closed after N frames (S s, F frames per second)`.

## Measured

`ps2-analyze` on the disc:

| | |
| --- | --- |
| Executable | `SLPS_017.70`, `PS-X EXE`, text `0x80010000` + `0x7c800`, entry `0x80020354` |
| Functions | 1231 (1 entry, 646 call, 63 code pointer, 41 data pointer, 404 sweep, 76 leaf pointer) |
| Reached | 74 589 instructions, 58.5 % of the text (the rest is data) |
| Jump tables / unresolved `jr` / indirect calls | 15 / 75 / 152; invalid words reached: 0 |
| BIOS call stubs | 40 (`A0`/`B0`/`C0`), including the file API (`open`/`read`/`write`/`firstfile`) used for the memory card |
| Disc files | `SLPS_017.70`, `DAT/HEAD.BIN` (5456 B), `DAT/DATA.BIN` (125 MB), `DAT/MOVIE.BIN` (STR movies), `DAT/XAM.BIN` and `DAT/XAS.BIN` (XA audio) |

`DAT/HEAD.BIN` is 1364 little-endian 32-bit byte offsets into `DAT/DATA.BIN` (the last one is the file size). Most entries are compressed; a few are stored raw.

### Overlays: the code in `DAT/DATA.BIN`

There is no overlay file on the disc: the code the executable does not hold is in entries of `DAT/DATA.BIN` (`DAT/HEAD.BIN` lists 1364 words, each `sector << 11 | tail`). An entry is one block with a 9-byte header (type 0/1/3, compressed and expanded size) and an LZSS stream that the game's routine at `0x80023490` expands, or code stored as is. `tools/ps1_unpack.py` (tested in `tests/test_ps1_unpack.py`) expands the entries named by `packed_overlay` lines of `config/ps1-jp.cfg` at prepare time, and `ps1-gen` generates them as overlays; nothing is committed. The game's code slots (found from the loads of a running game and from the call targets of each image): `0x8008e970` the engine (entry 2, loaded once), `0x8008ae00` (the tail of the executable's own text is its initial image, entries 5, 16, 19, 20, 21), `0x800e6008` (entries 3, 6, 8, 668, 1089; 1045 at `0x800e9308`) and `0x801ede00` (17, 18). Slots in different windows are in effect at once; an image is recognised by the hash of its code, so changes to its data do not matter.

On a scripted session (name entry, opening battle, credits, prologue, Toltus, the second name entry) with the full set, all but 28 distinct call targets run as generated code (what remains is the BIOS patch area and functions without a stack-frame prologue, which the interpreter runs). Entry 6 is large and may be mostly data.

## English patch (Absolute Zero v1)

`ticket #3` assumed the patched image carries the same executable. It does not: `SLPS_017.70` differs from the retail one in 73 085 bytes (1566 functions, 2 invalid words reached), so it needs its own generated code (`config/ps1-jp-en-az.cfg`, the `ps1-jp-en-az` profile, picked by `top prepare` from the image). It generates and builds, but the game does not get past start-up: with generated code and with `--interpret` alike it sits in the libgpu vertical-blank wait and never reaches the first CD command, the interrupt handler chain is registered over and over. Cause found later: the patch's libpad only accepts a digital pad (id 0x41) and `ps1rt` answered as an analog DualShock, so the game ran but read no buttons (it was not stalled: the vertical-blank counter advanced). With the DualShock starting in digital mode (ps2recomp ADR/PR 'a DualShock powers up in digital mode') the patched disc plays from the preference screen, patch notice, Namco logo and title to name entry (pictures looked at).

## What was verified

Retail disc, headless, scripted input (`tools/ps1_session.py`), pictures looked at:

- Namco logo, opening movie, title, name entry, the opening battle, the prologue and Toltus, as before.
- **Memory card.** In Toltus the menu entry Save is greyed by the game itself (the field menu disables it unless a flag of the map script, bit 1 of the byte at `0x80088727`, is set; the world map does not grey it). With that flag poked, Save writes one block `BISLPSP01770.TOP.A` on a scratch card (`--memcard-a`), "データをセーブしました" is shown; the same session on a fresh card gives byte-identical card images; saving again over it changes only the play-time bytes and the checksum; a card that `ps1rt` formatted through the game's own Format screen takes the save the same way. Restarting with that card, Continue lists the slot (0:08, Cress and Chester), loads and shows Toltus with the area banner. Without a card the title's Continue cannot be selected and Save says "メモリーカードがありません"; an unformatted card gives "フォーマットされていません", Continue refuses and Save offers the format; a card with a damaged save reports "データが破壊されています".
- **Beyond Toltus** (cheat: `tools/ps1_savepatch.py` sets the map of a scratch save, so the session starts on the world map, maps 1/2/3/5, instead of walking there; the exit of Toltus was not found by scripted walking): world map with its minimap, a random battle against Anacondas (several turns: sword attacks, a skill, healing spells), the result screen and the way back to the world map, and 90 maps loaded one after the other (villages, houses, forest, castle, ship) as a smoke test. The game menu (items, equip, status, Save) opens in all of them.
- **Audio.** The per-frame audio hash is not silence in every 1500-frame window from the title on, in the battle and on the world map, and the windows differ from each other.
- **Generated vs interpreter.** 6000 frames title to name entry (no card): 0 pictures and 0 audio blocks differ. 12 100 frames Continue, world map, battle: 2 pictures differ, but 3285 audio blocks (stretches of a few hundred frames: a device write inside a block lands on the other side of a 2048-cycle tick; see ADR 0003 of `ps2recomp`).
- **Windows.** `top_ps1.exe` cross built with clang-cl against the xwin sysroot (`~/.cache/cargo-xwin`), run under wine: pictures and audio hashes of the 3000-frame title session and of the 12 100-frame world-map and battle session equal the Linux build frame for frame.

## Window, sound and controller (X11 window, `tools/frontend_check.py`, `tools/wav_analyze.py`)

- **Window.** 960x720 by default; resized to 1400x500 and 500x700 the picture keeps its shape (bars). 60.03 frames per second over 31 s (`window closed after 1875 frames (31.23 s, ...)`), exit status 0 when the window is closed by the window manager.
- **Input.** Keyboard (Return x4 skips the movie to the menu, Down/Down/Up moves the cursor NEW GAME, CONTINUE, CUSTOM, CONTINUE) and a virtual Xbox 360 pad (start, down, up reach the game: the pad word seen by the front end changes as pressed; the menu follows).
- **Sound.** Recorded with SDL's disk driver and with `--wav`: movie, title, name entry, opening battle and credits are not silent (per-second RMS -15 to -30 dB in music, peaks -4 dB, no clipping, left/right within 0.4 dB, no dropouts in the movie). The XA soundtrack of the opening movie against `ffmpeg -f psxstr` (adpcm_xa) resampled to 44.1 kHz: correlation 0.989 to 0.999 in 2 s windows over 20 s, constant lag (no drift), gain 0.656 (the game's CD volume). `ps1rt_test_spu` and the other 20 `ps1rt`/`psprt` unit tests pass.
- **English patch (Absolute Zero v1), `RELEASE=ps1-jp-en-az`, window.** The keyboard (digital pad) answers the preference screen (Right, X), then the patch notice and the opening movie play; only that far was looked at.
- **Windows.** `top_ps1.exe` (clang-cl, xwin sysroot, SDL2 static) under wine: 2500 frames of picture, audio, cycle and register hashes and the 1600-frame `.wav` are byte-identical to Linux; in a wine virtual desktop the window shows the opening movie.

## Not verified

- The exit of Toltus on foot, a battle with the player choosing spells from the battle menu, the field after leaving a house by walking, and everything past the first scene transitions that were not loaded from a patched save.
- A real DualShock (only a virtual Xbox 360 pad through `/dev/uinput` was used), sound by ear (the sound was recorded and measured, never listened to), a real sound device (SDL's disk audio driver was used), CD-DA, mini-games, Windows outside wine, closing the window right after an in-game save (the close and the two-second flush paths are read from code and the unit-tested `Sio::flush`, not exercised with a save).
- Exact audio equality between generated code and interpreter once a card is involved (above).
