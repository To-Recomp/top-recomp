# PlayStation: recompiled on ps2recomp's `ps1rt`

Tales of Phantasia (`ps1-jp`, Redump 151) runs as code generated from the player's disc by `ps1-gen` on the runtime `ps1rt` of `ps2recomp` (branch `feat/ps1-front-end`), the PS1 front end written for Tales of Eternia. This repository only holds what is specific to Phantasia: `config/ps1-jp.cfg`, `config/ps1.toml`, `ps1/` (a three-line `main`) and `scripts/prepare-ps1.sh`. Decision: `docs/adr/0004-ps1-reuses-ps2recomp-ps1rt.md`.

## Use

```
scripts/prepare-ps1.sh "<disc>.cue" [build-dir]        # build-dir defaults to /var/tmp/top-ps1-build
<build-dir>/game-ps1-jp/top_ps1 --disc "<disc>.cue" --memcard-a <card.mcd>
```

`prepare-ps1.sh` builds `ps1-gen`, generates C++ from `SLPS_017.70` on the disc into `generated/ps1-jp/` (gitignored) and builds `top_ps1`. It needs a `ps2recomp` checkout next to this repository (`PS2RECOMP_DIR` overrides). Nothing is written next to the disc. `RELEASE=ps1-jp-en-az` selects the English patch's config (see below).

Headless options of the runner (`ps1rt/runner/runner.hpp`): `--frames N`, `--press FRAME:BUTTON[+BUTTON]:HOLD`, `--shot`, `--shot-every N:PREFIX`, `--dump-ram`, `--interpret` (no generated code), `--hash-log PATH` (picture hash, audio hash and cycles per frame), `--memcard-a PATH`. With SDL2 at build time a window opens instead.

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

`ticket #3` assumed the patched image carries the same executable. It does not: `SLPS_017.70` differs from the retail one in 73 085 bytes (1566 functions, 2 invalid words reached), so it needs its own generated code (`config/ps1-jp-en-az.cfg`, `RELEASE=ps1-jp-en-az`). It generates and builds, but the game does not get past start-up: with generated code and with `--interpret` alike it sits in the libgpu vertical-blank wait and never reaches the first CD command, the interrupt handler chain is registered over and over. Cause found later: the patch's libpad only accepts a digital pad (id 0x41) and `ps1rt` answered as an analog DualShock, so the game ran but read no buttons (it was not stalled: the vertical-blank counter advanced). With the DualShock starting in digital mode (ps2recomp ADR/PR 'a DualShock powers up in digital mode') the patched disc plays from the preference screen, patch notice, Namco logo and title to name entry (pictures looked at).

## What was verified

See the issue #3 comment for commands and results. In short: the retail disc plays from the Namco logo through the opening movie (MDEC), title, name entry, the opening battle, the credits, the prologue cut-scenes and the first walkable map (Toltus) with scripted input only; the generated code and the interpreter give identical pictures and audio hashes on the title-to-name-entry-to-confirmation session; Continue with an empty memory card reports no data.

## Not verified

- Not done in this pass: the English patch stall (it sits with interrupts disabled, `SR.IEc = 0`, in a loop after the SPU upload, with a vertical-blank interrupt pending; not investigated further), a real save and load, and a Windows executable (no cross toolchain was looked for). Earlier note: saving: the menu entry is greyed out in Toltus (it works on the world map [INFERENCE]), so no save was written and read back.
- The generated code charges cycles at function entries and backward branches only (ADR 0002 of `ps2recomp`), so on forward paths it counts fewer than the interpreter and runs somewhat ahead of it in emulated time. Frame-for-frame equality therefore only holds while the game waits on input (the stable pictures of the check above); the opening battle and later animations diverge in timing between the two.
- Sound by ear, XA streaming of the voices (the audio hash only shows determinism), CD-DA, the mini-games, the world map, battles beyond the prologue, Windows (no toolchain here), the window front end (no SDL2).


## Sessions

`tools/ps1_session.py` runs scripted headless sessions (press/mash/random/poke/shot directives), builds contact sheets and compares hash logs. Memory-card save/load on the retail disc is not verified: the menu's Save entry is disabled in Toltus (the cursor skips it) and its enabling flag was not located; the game's card code (file API on `bu00:` through B0 0x32..0x43) is resident in the executable at 0x8001a000..0x8001c600 and the save screen is the overlay at entry 3 plus the engine's 0x800ac000 range.
