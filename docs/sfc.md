# SFC release (`sfc-jp`)

The SFC port runs on `snes-core` (sibling repository, `../../snes-core`): the 65C816 interpreter, S-PPU, SPC700 and S-DSP, bus/DMA/timing, and the `snes-lift` recompiler. This repository holds only the game side: `sfc/` (build script and player binary), `config/sfc-jp.seeds`, `tools/sfc_scripts.py`.

## Build and run

```sh
echo 'sfc_rom = "/path/to/Tales of Phantasia (Japan).sfc"' >> config/local.toml     # or TOP_SFC_ROM=...
CARGO_TARGET_DIR=/var/tmp/top-target nice -n 19 cargo build --release -j4 -p top-sfc
/var/tmp/top-target/release/top-sfc "<rom>.sfc"          # window: arrows, Z=B, X=A, A=Y, S=X, Q=L, W=R, Enter=Start, Right Shift=Select
/var/tmp/top-target/release/top-sfc "<rom>.sfc" --headless --frames 3000 --script keys.txt --dump-every 150 --dump-dir out --wav out.wav
```

`build.rs` lifts the player's ROM (`snes-lift` as a library, seeds from `config/sfc-jp.seeds`) into `OUT_DIR`; nothing generated is committed. Without a ROM the build still works and everything runs interpreted. A ROM that differs from the lifted one (another dump, a translation) matches none of the generated blocks (FNV-1a of each 4 KiB ROM page) and runs on the interpreter, so it stays correct. `--interp` forces the interpreter, `TOP_SFC_MAX_BLOCKS=N` lifts only the first N blocks, `TOP_SFC_SEEDS=file` replaces the seeds file. Headless runs never touch a save unless `--save FILE` is given.

`top-sfc` takes the same flags as `snes-run` (`--headless --frames --script --dump-every --dump-from --dump-dir --wav --stats --poke --no-audio --scale --save`) plus `--interp`, `--verify N`, `--coverage FILE`. `--stats` prints how much of the run was lifted. Script format: `frame keys_hex` per line, held until the next line; keys B=8000 Y=4000 Select=2000 Start=1000 Up=0800 Down=0400 Left=0200 Right=0100 A=0080 X=0040 L=0020 R=0010. `tools/sfc_scripts.py DIR` writes the scripts used below (new game to the opening battle, Sound Mode, idle title, seeded random buttons).

## What gets lifted

Only ROM code, in blocks (straight-line runs ending at a control transfer, at most 48 instructions) keyed by address and by the M/X/E state. Jump tables and other indirect transfers cannot be resolved statically, so the entry points behind them are seeds: `config/sfc-jp.seeds` holds `addr e m x` lines, addresses and modes only. Discovery also starts from the ROM's six vectors. Code that is not lifted (indirect-jump targets nobody seeded, WRAM code, MVN/MVP/WAI loops) runs on the interpreter and re-enters lifted code at the next known block.

### Harvesting seeds

```sh
# 1. interpreter runs that record every executed instruction start (any build, `--coverage` runs interpreted)
python3 tools/sfc_scripts.py /var/tmp/sfc-scripts
top-sfc "$ROM" --headless --frames 8000 --script /var/tmp/sfc-scripts/newgame.txt --coverage cov-newgame.txt
top-sfc "$ROM" --headless --frames 6500 --script /var/tmp/sfc-scripts/sound.txt   --coverage cov-sound.txt
top-sfc "$ROM" --headless --frames 3000 --script /var/tmp/sfc-scripts/title.txt   --coverage cov-title.txt
# 2. add the entry points discovery does not reach (cargo run in the snes-core workspace)
snes-lift harvest "$ROM" config/sfc-jp.seeds cov-*.txt > new.seeds && mv new.seeds config/sfc-jp.seeds
# 3. rebuild
```

The committed seeds (5 406) come from those three scripts plus `random-7919`, `-15838`, `-23757`, `-31676` and `-12345`, each cut to 6000 frames, harvested from an empty seeds file. `random-987654321` was never harvested; it is the out-of-sample check below.

## Verification

`--verify N` runs every instruction a second time on a shadow interpreter (a machine cloned once and stepped in lockstep with the lifted run). After every block it compares the CPU registers and the master clock; after every N-th block all memories and device state (WRAM, SRAM, VRAM/CGRAM/OAM and PPU registers, SPC RAM/DSP/timers/ports, DMA/HDMA, joypads, math unit); at each frame end the frame buffer and audio. The first mismatches are printed with the preceding block addresses and the run fails. The second, independent check is that a lifted run and a `--interp` run end with the same frame-buffer and audio hashes.

Results (these exact runs, release build, current `snes-core` with the time-stamped SPC port accesses and the VRAM read-prefetch fix, seeds as committed; hashes are `fb_hash`/`audio_hash` of `--headless`):

| Script (frames) | interp = lifted | `--verify` | lifted share of executed instructions |
| --- | --- | --- | --- |
| newgame: title, name entry, random name, opening battle (8000) | `efaa5518e2537177`/`5e5efdd4e8c9a7f3` | 7: 0 mismatches, 6 872 257 full compares | 99.60 % |
| sound: title, Down Down Start, songs, random buttons (6500) | `164d94d216a180e2`/`137ab3f6c216ff38` | 7: 0 mismatches, 6 023 088 full compares | 99.08 % |
| title: no input, intro, title, attract demo (3000) | `a5247a467f623380`/`e9c96a294754ff1e` | 7: 0 mismatches, 2 632 078 full compares | 98.82 % |
| random-12345, LCG masks every 20 frames (20000) | `c865d4252e53417f`/`fc3cbdf071dd930c` | 3 on the first 6000 (`ff1a5cd13da4ff82`/`afdacfd1f278b5ae`, equal to `--interp` at 6000): 0 mismatches, 11 326 086 full compares | 98.06 % |
| random-987654321, never harvested (20000) | `75760d2d9eefe237`/`73948e55819ffee8` | 3 on the first 6000 (`3751b3769b69d41b`/`556dccc4808633de`): 0 mismatches, 12 264 194 full compares | 98.58 % |

`random-12345` plays on: PNG dumps every 2000 frames show the opening battle (2000), the ritual cutscene (4000, 6000), a house dialogue (8000), a black transition (10000), a town dialogue with Chester (12000), the item menu (14000) and the status menu (16000, 18000). At 20000 a town map renders cleanly (an earlier PPU VRAM read-prefetch bug had corrupted its tiles from about frame 19600). Before the SPC time-stamping fix this script froze from frame 4000 because the SPC had died.

The lift: 19 423 blocks, 78 998 instructions, 178 021 code bytes, 13 MB of generated Rust in 50 files (400 blocks per file). `cargo build -p top-sfc` (build script plus rustc, `-j4`, `nice`, dependencies already built): 60 s wall, 5.0 GB peak resident. The interpreted remainder (0.9-1.9 %) is mostly interrupt-cut blocks and MVN/MVP/WAI [INFERENCE: not measured per cause].

Speed (headless, one core, lifted / interpreted): newgame 8000 frames 10.9 s / 11.2 s; sound 11.8 s / 12.2 s; title 5.0 s / 4.8 s; random-987654321 20000 frames 41.0 s / 39.4 s; random-12345 41.7 s / 41.9 s. No measurable gain: the machine, not the CPU, dominates (an earlier perf sampling of 2000 frames put `Ppu::render_scanline` at 64 % of the time and the 65816 plus bus at about 16-19 %). `--verify` costs about 3x.

## Windows smoke (wine)

`snes-run.exe` cross-built with `cargo xwin build --release --target x86_64-pc-windows-msvc -p snes-frontend` (in the `snes-core` workspace) runs under wine and gives the Linux hashes:

```sh
wine snes-run.exe "<rom>.sfc" --headless --frames 1100 --script newgame.txt
# frames=1100 fb_hash=0dd2c6b8b0bda887 audio_hash=35598703d8b95288  (same from Linux snes-run, top-sfc lifted)
```

This is a wine check of the engine only (no lifted code in `snes-run`). The real Windows machine `win` was offline and has not been tested.

## Known limits

- Entry points reached only through unseeded indirect jumps run interpreted (correct, slower); re-harvest after playing further.
- A block interrupted by an NMI/IRQ at an inner instruction boundary finishes on the interpreter up to the next block start.
- MVN, MVP, WAI, STP, BRK, COP, WDM always run on the interpreter; code in WRAM is never lifted.
- Seeds are specific to the `sfc-jp` dump; another dump is simply not lifted.
- Only the NTSC ExHiROM Japanese dump was exercised.
