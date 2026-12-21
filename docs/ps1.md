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

### Overlays: resident code recompiled, the rest interpreted

There is **no overlay file** on the disc as on Eternia: the code the executable does not hold is inside compressed entries of `DATA.BIN`, loaded by the game's own routines. With the interpreter fallback traced (`PS1RT_TRACE_INTERP=1`) the first 16 000 frames of a new game call code that is not generated in three places: low RAM near `0x80002000` (written at start-up), `0x8008e000..0x800b8000` (loaded once at start-up; its contents do not change afterwards) and `0x800e6000..0x80134000` (replaced while the game runs). The first two are resident for the whole session. They run in the `ps1rt` interpreter, which is complete for the R3000A and a different code path from the generated one; the whole session runs at roughly 1000 frames per second headless, so there is no pressing reason to recompile them. [INFERENCE: the third range holds the code of several scenes (field, battle, menu); it was not enumerated.]

Recompiling them needs those images out of `DATA.BIN`: either the game's decompressor reimplemented from the executable, or an image captured from a headless run of the player's own game at prepare time. Neither was done.

## English patch (Absolute Zero v1)

`ticket #3` assumed the patched image carries the same executable. It does not: `SLPS_017.70` differs from the retail one in 73 085 bytes (1566 functions, 2 invalid words reached), so it needs its own generated code (`config/ps1-jp-en-az.cfg`, `RELEASE=ps1-jp-en-az`). It generates and builds, but the game does not get past start-up: with generated code and with `--interpret` alike it sits in the libgpu vertical-blank wait and never reaches the first CD command, the interrupt handler chain is registered over and over. Not investigated further: a hardware or BIOS-HLE difference with the patched start-up, not a generator problem.

## What was verified

See the issue #3 comment for commands and results. In short: the retail disc plays from the Namco logo through the opening movie (MDEC), title, name entry, the opening battle, the credits, the prologue cut-scenes and the first walkable map (Toltus) with scripted input only; the generated code and the interpreter give identical pictures and audio hashes on the title-to-name-entry-to-confirmation session; Continue with an empty memory card reports no data.

## Not verified

- Saving: the menu entry is greyed out in Toltus (it works on the world map [INFERENCE]), so no save was written and read back.
- The generated code charges cycles at function entries and backward branches only (ADR 0002 of `ps2recomp`), so on forward paths it counts fewer than the interpreter and runs somewhat ahead of it in emulated time. Frame-for-frame equality therefore only holds while the game waits on input (the stable pictures of the check above); the opening battle and later animations diverge in timing between the two.
- Sound by ear, XA streaming of the voices (the audio hash only shows determinism), CD-DA, the mini-games, the world map, battles beyond the prologue, Windows (no toolchain here), the window front end (no SDL2).
