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

The committed seeds come from those three scripts plus `random-7919`, `-15838`, `-23757`, `-31676` cut to 6000 frames (for the Sound Mode run: `title.txt` idle for 3000 frames). `random-987654321` was never harvested; it is the out-of-sample check below.

## Verification

`--verify N` runs every instruction a second time on a shadow interpreter (a machine cloned once and stepped in lockstep with the lifted run). After every block it compares the CPU registers and the master clock; after every N-th block all memories and device state (WRAM, SRAM, VRAM/CGRAM/OAM and PPU registers, SPC RAM/DSP/timers/ports, DMA/HDMA, joypads, math unit); at each frame end the frame buffer and audio. The first mismatches are printed with the preceding block addresses and the run fails. The second, independent check is that a lifted run and a `--interp` run end with the same frame-buffer and audio hashes.

Results (these exact runs, release build, seeds as committed; hashes are `fb_hash`/`audio_hash` of `--headless`):

| Script (frames) | interp = lifted | `--verify` | lifted share of executed instructions |
| --- | --- | --- | --- |
| newgame: title, name entry, random name, opening battle (8000; also the first 5000: `f57a8f9130ff95b4`/`dfcc44465521998f`) | `efaa5518e2537177`/`c694a7fddfb2d88e` | 7: 0 mismatches, 6 872 260 full compares | 99.60 % |
| sound: title, Down Down Start, songs, random buttons (6500) | `c61d90f5aa130026`/`6b0a726d90a771cc` | 7: 0 mismatches, 6 019 626 full compares | 99.08 % |
| title: no input, intro, title, attract demo (3000) | `a5247a467f623380`/`e806b71c3181a86d` | 7: 0 mismatches, 2 632 047 full compares | 98.82 % |
| random-987654321, LCG masks every 20 frames, never harvested (20000) | `b0626881baf2be67`/`dbe09d92dd9197ce` | 3 on the first 6000 (`3751b3769b69d41b`/`587ec7cbd199aac4`): 0 mismatches, 12 264 234 full compares | 99.59 % |

The lift: 19 392 blocks, 78 886 instructions, 177 769 code bytes, 13 MB of generated Rust in 103 files (400 blocks per file). `cargo build -p top-sfc` (build script plus rustc, `-j4`, `nice`): 41 s wall, 5.0 GB peak resident (first build including dependencies: 1 min 1 s, 4.2 GB). The interpreted remainder (0.4-1.2 %) is mostly interrupt-cut blocks and MVN/MVP/WAI [INFERENCE: not measured per cause].

Speed: 5000 frames of newgame: 7.1 s lifted, 7.5 s interpreted; 20000 random frames: 38.1 s lifted, 40.1 s interpreted (headless, one core). The gain is small because the machine, not the CPU, dominates: perf sampling of 2000 frames puts `Ppu::render_scanline` at 64 % of the time and the 65816 plus bus at 15.8 % lifted against 18.7 % interpreted. `--verify` costs about 3x.

## Known limits

- Entry points reached only through unseeded indirect jumps run interpreted (correct, slower); re-harvest after playing further.
- A block interrupted by an NMI/IRQ at an inner instruction boundary finishes on the interpreter up to the next block start.
- MVN, MVP, WAI, STP, BRK, COP, WDM always run on the interpreter; code in WRAM is never lifted.
- Seeds are specific to the `sfc-jp` dump; another dump is simply not lifted.
- The first scripted random run (`random-12345`) freezes in a battle spell animation from about frame 4000 to 20000 on the interpreter as well; not investigated (engine or game behaviour unknown).
- Only the NTSC ExHiROM Japanese dump was exercised.
