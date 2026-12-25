# SFC release (`sfc-jp`)

The SFC port runs on `snes-core` (sibling repository, `../../snes-core`): the 65C816 interpreter, S-PPU, SPC700 and S-DSP, bus/DMA/timing, and the `snes-lift` recompiler. This repository holds only the game side: `sfc/` (build script and player binary), `config/sfc-jp.seeds`, `tools/sfc_scripts.py`, `tools/sfc_session.py`.

## Build and run

```sh
echo 'sfc_rom = "/path/to/Tales of Phantasia (Japan).sfc"' >> config/local.toml     # or TOP_SFC_ROM=...
CARGO_TARGET_DIR=/var/tmp/top-target nice -n 19 cargo build --release -j4 -p top-sfc
/var/tmp/top-target/release/top-sfc "<rom>.sfc"          # window: arrows, Z=B, X=A, A=Y, S=X, Q=L, W=R, Enter=Start, Right Shift=Select
/var/tmp/top-target/release/top-sfc "<rom>.sfc" --headless --frames 3000 --script keys.txt --dump-every 150 --dump-dir out --wav out.wav
```

The workspace lists the GBA player too, so cargo wants `nds-core` next to `snes-core` (`../../nds-core`, `../../snes-core` from this repository) even for `-p top-sfc`; for a scratch build make a directory with `tales-of-collection/top-recomp` (a worktree) and symlinks `snes-core` and `nds-core` beside `tales-of-collection`.

`build.rs` lifts the player's ROM (`snes-lift` as a library, seeds from `config/sfc-jp.seeds`) into `OUT_DIR`; nothing generated is committed. Without a ROM the build still works and everything runs interpreted. A ROM that differs from the lifted one (another dump, a translation) matches none of the generated blocks (FNV-1a of each 4 KiB ROM page) and runs on the interpreter, so it stays correct. `--interp` forces the interpreter, `TOP_SFC_MAX_BLOCKS=N` lifts only the first N blocks, `TOP_SFC_SEEDS=file` replaces the seeds file. Headless runs never touch a save unless `--save FILE` is given.

`top-sfc` takes the same flags as `snes-run` (`--headless --frames --script --dump-every --dump-from --dump-dir --wav --stats --poke --no-audio --scale --save`) plus `--interp`, `--verify N`, `--coverage FILE`. `--stats` prints how much of the run was lifted. Script format: `frame keys_hex` per line, held until the next line; keys B=8000 Y=4000 Select=2000 Start=1000 Up=0800 Down=0400 Left=0200 Right=0100 A=0080 X=0040 L=0020 R=0010. `tools/sfc_scripts.py DIR` writes the scripts used below (new game to the opening battle, Sound Mode, idle title, seeded random buttons, `field` = control of Cress in Toltus, `save`, `continue`).

## Playing: window, controls, sound, saves

```sh
top-sfc "<rom>.sfc"                       # window, 3x (768x672), sound, keyboard and gamepad
top-sfc "<rom>.sfc" --scale 2 --fullscreen --no-audio --stats
```

| | |
| --- | --- |
| Keyboard | arrows = D-pad, Z = B, X = A, A = Y, S = X, Q = L, W = R, Enter = Start, Right Shift = Select |
| Gamepad (any pad the OS reports: Xbox, PlayStation, Switch, generic evdev/XInput) | D-pad or left stick = D-pad; bottom button = B, right = A, left = Y, top = X; shoulders = L/R; Start/Select |
| Window | F11 or Alt+Enter: fullscreen on/off; resizing scales the picture by the largest whole factor that fits, centred (square pixels, no smoothing); closing the window quits; Tab held = 4x speed (silent) |
| Options | `--scale N` (initial size), `--fullscreen`, `--no-audio`, `--speed X` (1 = real time, 0 = as fast as possible, no sound), `--stats` (every 2 s: fps, longest frame interval, audio queue, underruns), `--save FILE` |
| Save | battery RAM goes to `<rom>.srm` next to the ROM (`Tales of Phantasia (Japan).srm`), written as soon as the game writes it, read at start; `--save FILE` chooses another file |
| Config file | none at run time: everything is a command-line option. `config/local.toml` (`sfc_rom = ...`) only tells the *build* which ROM to lift |

Windows (`top-sfc.exe`) takes the same options; the gamepad goes through XInput/Windows.Gaming.Input (gilrs), sound through WASAPI (cpal).

**Pacing.** The window runs on a timer at the console's 60.0988 Hz (no busy loop: about 15 % of one core while playing on the loaded test machine; there is no vsync switch, the frame time comes from the system clock). The emulated time of a frame is counted in video frames: a long DMA during forced blank spans more than one, and the player waits for all of them, so a title screen that loads graphics does not run ahead of the sound. **Sound.** The emulator makes 32 000 Hz stereo; the sound card runs on its own clock, so the player keeps the queue near 60 ms (about 3.5 frames) by changing the resampling ratio by at most 0.5 % (inaudible) instead of dropping or repeating audio; the queue is pre-filled before the first sample. `--stats` shows the queue and the count of underrun and dropped frames. Total latency is the queue (30-90 ms seen) plus the device period (25 ms on PipeWire).

`--window` opens the window even with `--script`, `--frames`, `--wav` or `--poke`: the script then replaces keyboard and pad, `--frames N` closes the window after N frames, `--wav FILE` records exactly the samples handed to the sound device (equal, byte for byte, to the headless WAV of the same script) and `--save` must be given to touch a save. That makes the window path testable from scripts.

### Window acceptance (`tools/window_test.py`)

`tools/window_test.py sfc PLAYER ROM WORK_DIR` drives the real window of this machine (X11 / XWayland, `WAYLAND_DISPLAY` unset), a virtual Xbox-style pad created through `/dev/uinput`, a PipeWire null sink (the sound never reaches the speakers) and analyses what it captured; `--only window,audio,save,wine`. Results on the Linux desktop (loaded machine, `top-sfc` release, lifted):

- Window: opens at 768x672; 60.101 Hz mean over 10 x 2 s (min 60.07, max 60.13; longest frame interval 22 ms); 16 % of one core; no underrun, no dropped audio; Down/Up by keyboard, by pad D-pad and by pad stick each move the title-menu cursor; resize to 552x478 gives factor 2, F11 gives 3440x1440 (factor 6), F11 again restores; the picture is pixel-identical at each size; closing through the window manager exits with code 0 and no panic.
- Audio (2 900 frames of title, Sound Mode and songs, 48 s): lifted, `--interp` and the window produce the same audio hash and the window's WAV equals the headless WAV; the device capture is 45.7 s, spectrogram correlation 0.969-1.000 against the source per 5 s slice, level ratio 0.998-0.999, dominant frequencies 109, 219, 164, 54 and 2573 Hz in both, no dropout, no click, lag against emulated time stays within 13 ms after the first slice (the queue breathes between 30 and 90 ms).
- Save: the scripted save run (slot 1, "may save" flag poked, see below) in the window writes the 8 KiB `.srm`, closing the window exits 0, a second window run with Continue shows the loaded Toltus field (the picture equals the headless Continue) and leaves the file untouched.
- Windows build under wine: see below.

### Bug found by this test (fixed in `snes-core`)

The first capture showed the audio queue growing without bound (0.6 % more audio than real time): the pacing assumed every `run_frame` is one video frame, but a long DMA in forced blank (the game loads tens of KiB while the screen is off) spans two or three, which the player did not wait for. Pacing now counts the frames of emulated time, and the stream no longer drifts.

## What gets lifted

Only ROM code, in blocks (straight-line runs ending at a control transfer, at most 48 instructions) keyed by address and by the M/X/E state. Jump tables and other indirect transfers cannot be resolved statically, so the entry points behind them are seeds: `config/sfc-jp.seeds` holds `addr e m x` lines, addresses and modes only. Discovery also starts from the ROM's six vectors. Code that is not lifted (indirect-jump targets nobody seeded, WRAM code, MVN/MVP/WAI loops) runs on the interpreter and re-enters lifted code at the next known block.

### Harvesting seeds

```sh
# all coverage runs (interpreter, any build) plus the merge into the committed seeds, in one go:
tools/sfc_harvest.sh /var/tmp/top-target/release/top-sfc "$ROM" /path/to/snes-lift /var/tmp/sfc-harvest   # `snes-lift`: cargo build --release -p snes-lift in snes-core
cp /var/tmp/sfc-harvest/new.seeds config/sfc-jp.seeds   # then rebuild
```

The script runs `newgame`, `sound`, `title`, `field` (24000 frames, town with control), `save` and `continue` (with the save flag poked, see below) and `random-7919/-15838/-23757/-31676/-12345/-987654321` (20000 frames each) with `--coverage` and merges them into the committed seeds with `snes-lift harvest`. By hand it is `top-sfc "$ROM" --headless --frames N --script S --coverage cov.txt` per script and `snes-lift harvest "$ROM" config/sfc-jp.seeds cov-*.txt > new.seeds`.

The committed seeds (6 907) are the earlier 5 406 (the three base scripts plus the five random scripts cut to 6000 frames) plus 1 500 reached by the longer random scripts, the field walk, and the save and continue screens. `random-424242` (20000 frames, never harvested) is the out-of-sample check below.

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

This is a wine check of the engine only (no lifted code in `snes-run`). The real Windows machine is covered in `docs/status.md` (release v0.1.0 on Windows 11).

`top-sfc.exe` (`cargo xwin build --release --target x86_64-pc-windows-msvc -p top-sfc`, the ROM lifted by the host build script) runs under wine in a virtual desktop (`wine explorer /desktop=toptest,768x672 top-sfc.exe "Z:\path\rom.sfc"`): the window opens and renders the intro, title and attract battle, sound reaches the device, and a scripted window run (`--window --script sound.txt --frames 2900 --wav`) writes the same samples as the Linux window (`3ce4d86253bf9751`). `tools/window_test.py sfc top-sfc.exe ROM DIR --only wine` repeats it.

## Known limits

- Entry points reached only through unseeded indirect jumps run interpreted (correct, slower); re-harvest after playing further.
- A block interrupted by an NMI/IRQ at an inner instruction boundary finishes on the interpreter up to the next block start.
- MVN, MVP, WAI, STP, BRK, COP, WDM always run on the interpreter; code in WRAM is never lifted.
- Seeds are specific to the `sfc-jp` dump; another dump is simply not lifted.
- Only the NTSC ExHiROM Japanese dump was exercised.

## Saving and continuing

Save is greyed out away from save points; WRAM `$7E:137E` non-zero enables it (found with `snes-core`'s `probe` example, which pokes every WRAM byte a window of frames reads and reports which pokes change a screen region). This is a cheat to reach the state, not play. `tools/sfc_savetest.py PLAYER ROM WORK_DIR` pokes the flag, saves into slot 1 of a scratch `.srm`, restarts from it, picks Continue and checks: the 8 KiB file has slot data from `$100`; Continue shows the loaded field (Toltus, "トーティスの村") instead of the title; one flipped byte in slot 1 makes the game refuse the slot (checksummed by the game); loading leaves the `.srm` untouched. Lifted and interpreted runs write identical `.srm` files and equal frame hashes. Headless runs write the `.srm` once at the end (and only with `--save`); the window writes it whenever it changes and at exit.

## Speed after the PPU work

`snes-ppu` renders BG rows per 8-pixel run, skips empty layers and disabled windows, composites whole layers and builds the subscreen only where color math applies; a fuzz test compares it with the old per-pixel renderer (kept as a test oracle) on 3000 random scenes, and all hashes above are unchanged. CPU time of the same headless runs, before / after (loaded machine, noisy): newgame 8000 frames 13.0 s / 7.7 s, sound 6500 frames 14.6 s / 5.7 s, title 3000 frames 5.9 s / 3.0 s, random-12345 8000 frames 17.9 s / 8.5 s. About 20 % of what remains in headless runs is the frame hash itself. With the 6 907 seeds (22 550 blocks, 92 052 instructions) hashes still equal `--interp` on newgame, sound, title, random-12345/-987654321 (20000), field (24000), save, continue and the out-of-sample random-424242 (`1d3df1aa174e9c04`/`c09a5422c53731c5`, 98.91 % lifted); `--verify` finds 0 mismatches on all of them (7 to 17 million full compares each). Lifted share: 98.7 to 99.6 %.

Windows: `snes-run.exe` and `top-sfc.exe` (`cargo xwin build`) under wine give the Linux hashes (`0dd2c6b8b0bda887`/`35598703d8b95288`, 1100 frames of newgame).

## Play test (Linux, `snes-core` session tool; levels, warps and the save flag are cheats, not play)

Facts found by diffing WRAM around menus, battles and saves (JP dump; addresses are `$7E:` offsets):

| What | Where |
| --- | --- |
| Party member *i* (0 Cress, 1 Chester, 2.. later members; the slots of members who have not joined hold a placeholder name) | record base `b = $6A00 + $100*i`: max HP words at `b+$CC` and `b+$CE`, HP at `b+$D0`, three TP words after it, level byte `b+$D8`, EXP (24 bit) at `b+$11A`, name (game text encoding, `$FF` ends it) at `b+$11D`. The 8 KiB save slot is a byte image of these records (names, HP/TP, stats). During a battle `$6A00..$6DFF` is also scratch for the fight: read the records on the field or in the menu |
| Gald | `$14B3` (24 bit) |
| Steps to the next world-map encounter | `$143C` (decremented every 4 frames walking; the encounter table is at ROM `$CB20B5`; encounter cells on map `$400`: x 16..79, y 80..175). Poking 1 makes the next step start a fight |
| "May save here" | `$137E` |
| Map change | trigger object at `$2190`: map number word `$21A1`, destination tile x/y `$21A4`/`$21A5`; stand on a door and hold Up (loads about 150 frames later). Maps `$000..$3FF` are towns, houses, shops, dungeons and cutscene rooms (`$00E` the Mint-joins message, `$048` the prologue battle against Dhaos, `$00A`/`$00C`/`$02F` shops, `$03x-$04x` caves); `$400..$403` are the world map (Mode 7) |

Cheat levers that run the game's own code: poking a member's EXP (for example `$6B1A..` = `00 20 00`) before a victory gives all level-ups in one fight (Cress and Chester reached LO 16, HP 1133 and 1078, TP 167); poking the step counter starts fights; poking the map word warps.

What was exercised, lifted and interpreted (`top-sfc` and `--interp`), all with equal frame-buffer and audio hashes:

| Scenario (from a save state; 100 000 frames of seeded random buttons, Start excluded except in `field`) | hashes (`fb`/`audio`) | lifted share |
| --- | --- | --- |
| field: Toltus with control of Cress (menus, shops reachable) | `e24b37eafe108703`/`e3489a77b232d7e8` | 99.07 % |
| world: world map, a fight forced every 400 frames by poking `$143C` (30 000 frames in, the run was at the name entry of a new game after a wipe-out) | `13b391dc3b14cc4a`/`379321d66d378459` | 98.73 % |
| battle: Cress and Chester at LO 16 against a bird (ring menu, attack, items, victory) | `cd6bd0dca00d3a02`/`4b7419498f74dbc8` | 98.00 % |
| dungeon: cave map `$03D` | `8e9f5f1bc50bd306`/`28dfbd11c78314f8` | 99.03 % |
| dhaos: the prologue battle (Mint, Arche, Klarth cast spells; God Breath window effect) | `889cff11857e85fc`/`b2247a506396e4a8` | 98.98 % |

A save state written after 3000 frames by a lifted run and by an `--interp` run is byte for byte the same file (519 632 bytes battle, 519 628 field), and loading either in either mode gives the same hashes for the next 3000 frames. `tools/sfc_savetest.py` passes with the real ROM (save with the flag poked, Continue shows Toltus, a corrupted slot is refused, the `.srm` stays untouched). A shop (`道具屋` map `$02F`, walking to the counter by key presses) opens its buy list; buying a gummy changes gald 100 to 40 and the item count 2 to 3. A soft reset (`snes-core` session `reset`) shows the Namco logo, the quote and the title again.

Display setups seen at frame ends in these scenarios (about 60 distinct): BG mode 0 (title, menus), mode 1 with and without the BG3 priority bit (field, battle, Sound Mode), mode 7 (world map, with colour math and window-masked sub screens), colour math from 0x13 to 0x84 (add, subtract, half, fixed colour), windows with logic 55/55 (the spell flash). SETINI (hi-res, interlace, overscan, pseudo hi-res) stayed 0 and the mosaic register stayed 0 in everything played, so those paths were not exercised.

Sound Mode: Down Down Start from the title; the top row holds the transport icons (play is the left one, A starts), R and L pick the next and previous of the 64 songs. Each song was recorded for 240 s from its start: no sample reaches the clip limit (largest peak 15 668 of 32 767), song 1 ends after 145 s, song 22 after 74 s, songs 43, 44 and 61 are 7 s jingles, all other songs loop. A finished song is exact silence (1 and 22) or a constant residue of at most 16 LSB (43, 44, 46, 61). Against an external reference renderer run locally from `.spc` snapshots taken mid-song (not part of this repository), the loudness envelopes of the 12 songs checked line up at lag 0 (20 ms resolution, correlation 0.75 to 0.98: no tempo drift over 38 s) with a constant level ratio of 1.32 to 1.38 that comes from the reference's output gain. About half of the snapshots restart silent in both renderers (notes held at the snapshot are only re-keyed by the song's next key-on), so those songs were not compared.

### Casters, techniques, bosses, inn, save points (found by play; cheats are named)

`tools/sfc_session.py` drives snes-core's `session` example (the interpreter with a command prompt: `cargo build --release -p snes-frontend --examples` in `snes-core`) and writes save states that `top-sfc --load-state` runs lifted and `--interp`: `sfc_session.py scenario NAME --session BIN --rom ROM --out DIR [--lock FILE]`, NAME = `field` (played from power-on by the `field` script, no cheat), `world` (map change by warp: cheat), `casters` (Mint and Arche added by the game's own join routine, techniques and spells flagged learned: cheat), `boss` (casters, EXP poked so the party is at level 43, then a chosen enemy group: cheats), `inn` (warp into the Euclid inn: cheat), `save` (world map, where the game enables Save itself), `ending` (from Toltus to the first frame of the staff roll: see "The ending" below). Save states, pictures and dumps derive from the game: keep them out of git. Tests: `tests/test_sfc_session.py` (stand-in session, no game data).

| What | Where |
| --- | --- |
| Party record *i* | `$6A91 + $100*i`: byte `+1` is the character id (1 Cress, 2 Mint, 3 Arche, 4 Chester; non-zero = in the party; the menu and the fight show a slot only then). Routine `$C8:898F` (JSL, id in direct page `$20`, X = record address) fills a record: `session call 8898F x=<record>` runs it between frames and restores the CPU. Mint was added at level 2, Arche at level 12 this way |
| Cress's techniques | learned by level: routine `$C1:71B5`, the (level, technique) table at `$C1:77EE`, flags `$7091 + technique - 1` (1 = learned). Mint's branch table at `$C1:780B` sets spell flags at `$7096 + slot*$20 + index` |
| Skill screen | the right panel (names and costs) fills only after a slot is picked (S/L, slash/thrust); with the party at level 43 the list shows. Earlier notes ("tech list blank at level 16", "Mint joins by story script only") were wrong: the list needs the pick, and a record can be filled by cheat |
| Boss fights | the enemy group word `$03C0` is set at `$CA:8869` on the world-map encounter path (`session break N CA8869`, poke the word, `run`): group `$2F` Golem/Lilith/Demitel, `$CA` Alraune/Volt, `$B0` Dhaos with two Evil Lords, `$145` Basilisk King. A level-43 party won against `$2F`, was wiped out by `$CA` (game over screen) |
| Inn | Euclid (map `$01E`) 10 gald, heals; Toltus inn (`$00B`) is only an errand |
| Saving | Save is enabled without a poke only on the world map (`$400..$403`, flag `$137E` bit 4); slot 1 written there, a new process with Continue returns to the world map |
| Map warp | trigger object `$7E2190`: map word `$21A1`, destination x/y `$21A4`/`$21A5` |

Soaks from the new states (100 000 frames of seeded random buttons without Start, `--load-state`, lifted against `--interp`; frame and audio hashes equal in all three):

| State | hashes (`fb`/`audio`) | lifted share |
| --- | --- | --- |
| casters: fight on the world map, Cress, Chester, Mint, Arche | `9a336430297fc803`/`ad2687b0328dd307` | 98.49 % |
| boss: Golem/Lilith/Demitel with a level-43 party | `71e8a20ee8311b18`/`a54a877f8ca8084a` | 96.64 % |
| inn: Euclid inn | `156d0c8c009104c9`/`736c445cc66585af` | 98.97 % |

`--verify 1000` over 20 000 frames of each state: 0 mismatches (about 120 million blocks on the shadow interpreter each). A save state written after 3000 frames by a lifted run and by an `--interp` run is the same file (519 632 bytes casters, 519 656 boss, 519 628 inn); loading either in either mode gives equal hashes for the next 3000 frames. The same state replayed on Windows (`top-sfc.exe`, lifted and `--interp`) gives the Linux hashes (casters `faa2cb63b6aff6e2`/`4b0fe717b8144b21`, boss `46fdcb6c9790197a`/`f95666fe5fab1fa1`). `tools/window_test.ps1` on the Windows console (no Python there: the input scripts come from `tools/sfc_scripts.py` run elsewhere and are put in `WorkDir\scripts`): all checks pass (60.10 frames per second over 28 s, 29 % of one core, no underrun, window samples equal the headless ones, save and Continue).

Spell, summon and boss effects (captions seen: Pico Hammer, Stone Wall, Fire Wall, Fire Storm, Meteor Storm, Raise Dead, Thunder Blade, a petrify beam; fights against Dhaos with two Evil Lords, Alraune/Volt, Basilisk King, Golem/Lilith/Demitel and the random-fight casters; 80 frames sampled every 26 frames per fight, looked at as contact sheets): background fades, HDMA-style gradients, window flashes and colour-math overlays showed no visible fault at that scale. There is no reference renderer, so this is an eyeball check of 5 x 80 pictures, not a pixel comparison. `session regwatch` (steps instruction by instruction, sees CPU and HDMA writes) over about 1 100 frames of each of those five fights saw MOSAIC `$00` and SETINI `$00` only; with the earlier fights that is about 17 fights without MOSAIC or SETINI, which says nothing about the rest of the game (not scanned: the story scenes, the ending).

Not reached by play: the story after the Toltus opening (every later state was reached by warp and poke). Corrected below: fights against `$B0` were won, `$145` was not, and there are no dungeon save points.

Not reached in this test pass (the casters section above covers the rest): the end of the game, any story event after the Toltus opening that was not warped to. (Dungeon save points do not exist, see the next section.)

### The ending (reached by game events and key presses; the flags and the warp are cheats)

**Tools (all committed).** `snes-core`'s `session` has `pcs N [BANK]` (addresses of the instructions that ran), `callrts ADDR` and `call ADDR` (the game's own routine with `a= x= y= d= b= p=`; RTS or RTL convention) and `scripttrace N` (every command of the event-script interpreter: frame, script offset, opcode, argument bytes, offset after). `tools/sfc_events.py` reads the script of the map in a save state and lists the entry table, finds byte strings, and prints the chain of commands that leads from the map's init script (or one event) to an offset: command lengths come from the game itself (it runs each command handler on a scratch checkpoint). `tools/sfc_session.py scenario ending` plays the route below.

**The script language** (decoded from `$C4:0000`, dispatch table `$C4:2E5E`; arguments of a map's script are read at `$7E:BFA0 + Y`, Y in `$13BE`). A map's script is `word base, word 0`, entries `02, event id, word offset`, `ff`, then code at `base`; jump targets are words plus `base`. `$04` jump, `$05` call, `$06` return, `$07 then else conditions... ff` (conditions compare operands; `80 ii` is byte variable `ii` at `$7E:9D4B + ii`, `c0 ii` / `c1 ii` is byte / word number `ii` of the pointer table at `$C4:2DEF`), `$0F 00 nn` native scene `nn` (table `$C4:9A4D`), `$15` battle, `$24 f4 mapL mapH x y` map change, `$31`/`$32`/`$33` set / clear / test story flag `nn` (bit `nn % 8` of `$7E:14C3 + nn / 8`), `$21`/`$22` trigger tile / rectangle with an event id. Events start through `$C6:DD11` (`$20` = event id), by stepping on a trigger or by another script.

**Why the staff roll starts.** The world map's init script (`$0199`) copies variable `$19` (`$7E:1469`) to variable `$60`, clears it and switches on it; value 3 leads to `$0306` and then `$030D` scene `$2E`, `$0313` scene `$3A`, the ending scene (`$C4:938E`), which starts object `$52` (`$C4:960F`) with BG mode 5 and the credits text from ROM bank `$C8` (this last link is from the earlier trace of `$C4:938E`; I saw its result, the roll, not its code). Variable `$19` becomes 3 at the end of a scene in the shared script of maps `$002`/`$003` (offset `$0ECE`, reached through the call at `$01D5` when variable `$3C` is 3). The script tells the two maps apart by the map number (`$7E:1380`): only map `$003` takes that branch, and only when story flag `$55` is set (it is tested at `$019A`). Map `$003` is entered from the world map by event 6, which loads map `$002` unless flag `$C0` is set.

**The route of `scenario ending`.** Cheats: flag `$C0` (the game sets it in the script of map `$002`, offset `$10B9`) and flag `$55` (set by Toltus event `$89`, map `$004` offset `$03FB`), byte variable `$3C` = 3, the warp to the world map `$0401` one tile above the trigger, and `$7E:14A5` = `$0401` (the world script branches on this word, not on the map number; the era words `$0400` to `$0403` register different triggers: `$0401` has event 6 on the single tile (47, 153), `$0402` on a rectangle from (47, 153), `$0400` puts event 50 on that tile and `$0403` has no event there). Played: one step down onto the tile (the game itself loads map `$003`), then A presses through the Yggdrasil scene in map `$003` and the world-map scene. Pictures looked at, in order: the ruined world map, the great tree with a dialogue box, a diamond-shaped wipe, the seed glowing and a white flash, a blue sky with the seed rising, a starfield, the first credits page (`Cless Albein TAKESHI KUSAO`, `Mint Adnade SATOMI KOHROGI`), then the whole roll to `Created by 1995 WOLF TEAM`, `Produced by namco`. The roll lasts about 12 100 frames with no button pressed (the second one below: 12 160 with A pressed every 76 frames, so A does not skip it). After it: the bridge (map `$012`) with the party saying farewell (the box text "時間の剣はよろしくお願いします。", "それじゃあ、お元気で……。", "クラースさん……。"), then more farewell scenes. Because variable `$3C` stays 3 (cheat) the game enters map `$003` again and plays the seed scene and a second roll; after that map `$012` once more and the closing picture: members of the party on a white winged horse with the word "Fin" (`bgmode=14`), which stays. With `$3C` set to `$FF` after the first roll the farewells go on through maps `$036`, `$0B7`, `$001`, `$02A`, `$1DB` and then stop in map `$003` (no scene for that value); I did not follow that to a closing picture, so whether the real game shows the roll once or twice is **not known**.

**The last boss.** Map `$191` (the throne room) registers rectangle trigger event `$F3` (x 6 to 12, y 16) unless story flag `$B6` is set; walking down from the entry steps on it: Dhaos's speech, then the fight group `$B0` (Dhaos and two Evil Lords, `$03BF` = `$10`). The script sets `$B6` after the win, runs scene `$12` and changes to map `$082` (a stone corridor; 400 more A presses changed nothing, so the party stands there in control). Walking in with Cress and Chester at their opening levels is a wipe-out ("全滅した"). With all four members at level 99 (EXP poked: cheat) and the party healed before every round the fight ended after 1 500 rounds of Cress mashing attack (the same group started from the world map with `force_battle` ended after 1 425). A party with Mint at level 78 and Arche at 12 did not finish in 40 000 rounds. What I did **not** find: the script path from map `$082` through the story to Toltus event `$89`, map `$002` and the Yggdrasil scenes, so it is not shown that this boss is the last thing before flags `$55`/`$C0` and variable `$3C` become what the ending needs.

### Story maps, bosses to their end, long soaks (Linux and Windows; every state below was reached by cheat unless it says otherwise)

`tools/sfc_session.py tour MAPS` (warp from Toltus: cheat) saves a state and a picture inside each listed map; the map's own entry script runs, so cutscene maps play their scene. `scenario party99` is the casters scenario with EXP poked twice so all four members are level 99 (HP 9 999; cheat), `fight(god=True)` / `heal_party()` refill HP and TP before every round (cheat). `tools/sfc_scripts.py` also writes `sound-all.txt` (Sound Mode, all 64 songs of 4 600 frames each, 296 000 frames).

- **Maps.** Warping into every map number from `$000` to `$3FF` and `$404`-`$5FF` and looking at each picture: `$000`-`$220` are the game's places (towns, shops, caves, Moria, the Dhaos castle, the ninja village, the cutscene rooms; `$00E` Mint joins, `$011` the ruined village, `$048` Dhaos in the prologue, `$080` starts the prologue story chain that ends in Toltus), `$400`-`$403` the world map in four palettes, everything else loads random ROM bytes as a map (noise, not game content). Map `$0E`, `$11`, `$48`, `$6A`, `$80`, `$83` show their messages and scenes correctly; the story chain of `$80` was followed for 80 000 frames (prologue battle, "そして十数年の月日が流れ……", Toltus).
- **World map travel (no warp after the world map was reached; party and "no encounters" by cheat).** Walking from the world map into the castle town of Euclid (`ユークリッド城`) works: the Mode 7 view scrolls and rotates, the town loads with its title banner.
- **Saving.** Flag `$137E` bit 4 (the menu's Save) was read after loading each of the 545 places, and set only on the four world maps; no town, house, cave, tower or castle sets it. **There are no dungeon save points in this game; the earlier note about "real dungeon save points" was wrong** (the flag was poked in the field to test the save menu, which the game itself only offers on the world map). Saving with four level-99 members in slot 1 (menu: slot shows play time 00:09 and the party), power cycle, Continue: the world map returns with all four at level 99.
- **Bosses to their end** (party99, godmode, Cress mashing attack; pictures looked at; the victory screens were passed by the same button mashing): Golem/Lilith/Demitel (`$2F`), Golem (`$13`), Sylph (`$24`), Ares/Jamil (`$31`), Evil Lord (`$99`), Alraune/Volt (`$CA`, "プロテクトリングを手に入れた！" and back to the map) and Dhaos with two Evil Lords (`$B0`, about 1 700 rounds, "ルーンボトルを手に入れた！", back to the map) were won. The Basilisk King (`$145`) was **not** beaten in four tries (**corrected in "Shops, items, Basilisk King" below: that party was not all level 99, and the fight is won with a real one**): its petrify beam ("石化光線") turns the whole party to stone, the game shows "全滅した" and the game over scene ("その後、彼らの行方を知る者は誰もいなかった"), then the title (that path, party wiped to title, works). Poking the two status bytes that change during the beam did not undo it.
- **Equivalence soaks, lifted against `--interp`** (equal frame-buffer and audio hashes in all): Sound Mode through all 64 songs, 296 000 frames, `ff204343844938c0`/`39f111845c883247` (99.98 % lifted; WAV files byte for byte equal); 300 000 frames of seeded random buttons from the level-99 world map, `fa1ecd1e5f122bf9`/`08b496f3d532b550`; and 25 000 frames of random buttons from each of 26 story maps (`$0E $11 $18 $1A $22 $25 $2B $48 $49 $6A $7C $80 $83 $91 $B1 $EB $140 $154 $164 $192 $1B3 $1D0 $1DA $1DB $1DC $1F2`; lifted share 93.5 % at `$192` (Dhaos castle) to 99.1 %: the seeds were harvested on the opening, so these rooms run more on the interpreter, correct but slower).
- **Sound Mode, every track.** All 64 songs start (A) and none is silent; no sample reaches the clip limit (peak 722 to 15 108; song 17 is quiet, peak 722); songs 43, 44 and 61 are 5-second jingles; song 22 ends at 72 s; all others play the whole 74-second window. The titles on the screen count 2, 3, ... 64 in order. This is the same picture as the earlier 240-second recording. **`.spc` snapshots of Sound Mode do not keep playing**: both this crate's renderer and libgme (ffmpeg's `libgme` demuxer) render silence after about two seconds from a snapshot taken during a song, while the live machine plays on (20 s of live audio is steady at a mean level of about 800). [INFERENCE] The Sound Mode driver needs the main CPU's per-frame port traffic that a snapshot cannot hold; both renderers agree, so this is not a DSP difference. A comparison against a reference renderer for all 64 songs therefore needs a different way of snapshotting and was not done here.
- **Interlace, hi-res, mosaic.** SETINI and MOSAIC register values were read at every frame end over all of the above (mode 1, mode 1 with BG3 priority, mode 7 only) and, instruction by instruction (`regwatch`), over a battle entry, a boss fight, a map change and the Dhaos prologue scene: always `00`. The one frame with SETINI bit 0 set happened in a map number that does not exist. [INFERENCE] The game does not use these modes.
- **Ending and credits: reached (see "The ending" below).** The earlier note here (no map number from `$000` to `$5FF` starts the staff roll when entered alone) is true but was the wrong test: the ending is chosen by story flags that the map scripts read, not by a map.
- **Story beyond Toltus by real play: not done** (see "Shops, items, Basilisk King" below for what was tried by presses after a warp).
- **Windows (release 0.1.3 `top-sfc.exe`, interpreter, Windows 11 console session, scratch folder removed afterwards).** Headless: Sound Mode 296 000 frames equals Linux (`ff204343844938c0`/`39f111845c883247`, 562 s, 527 fps); the 300 000-frame random soak from the level-99 world map equals Linux (`fa1ecd1e5f122bf9`/`08b496f3d532b550`); the Dhaos castle (`$192`) and `$1DB` states after 25 000 frames equal Linux (`1b3604ed56b13bea`/`3836215d0bf20234`, `d079d729da8a1a8d`/`978d36704115f6a3`). `tools/window_test.ps1 -System sfc` through `win_console.ps1`: ALL PASS (768x672 window, 60.096 frames per second over 28 s, 31 % of one core, WASAPI 48 kHz without underrun, keyboard moves the menu cursor, resize factor 2, F11 factor 4 on 1920x1080, close exits 0, window samples equal headless samples, save and Continue).

### Shops, items, Basilisk King (Linux, `snes-core` session; every state was reached by warp, gald and item pokes are cheats)

`tools/sfc_session.py scenario shop` writes a state at the Euclid general-store counter with the menu open (warp to map `$020`, 3 000 gald poked, walked to the keeper by key presses). What was done by key presses from there and in the other shops (warps put Cress at the map's tile 8,8, which for the weapon shop `$02E` is behind the counter: `8,20` is the customer side):

| Shop (map) | Seen and done |
| --- | --- |
| Euclid general store `$020` (雑貨屋『テンプ』, "道具屋" menu: かう / うる / みせをでる) | Buy list: Apple Gummy 60, Orange Gummy 200, Panacea Bottle 105 ("毒、マヒ、石化のステータス回復"), Flare Bottle 150. Bought 1 Apple Gummy and 2 Panacea (3 000 gald to 2 730), sold 1 Apple Gummy (+30) and 1 Panacea (+52, so sell = half): the gald word `$14B3`, the shop's own totals and the item screen ("アップルグミ 2", "パナシーアボトル 1") agree at each step; the "ありがとう" line follows |
| Euclid armor shop `$01F` (防具屋) | 7 items (Leather Armor 120, Chain Mail 900, Leather Helm 600, Leather Glove 150, Wood Shield 50, Round Shield 300, Jet Boots 210); bought Jet Boots (5 000 to 4 790), sold them back (+105); the sell list shows the bag's other items |
| Belladam weapon and armor shop `$02E` (武器、防具屋) | 13 items (Long Sword 140 ... Fine Sabre 700, Rapier 180, Verdun, Battle Axe, Chain/Ring Mail, Leather Helm, Iron Salet, Leather Glove, Round Shield, Amber Cloak 610); green arrows beside what a member can use better. Bought a Fine Sabre (5 000 to 4 300), equipped it through そうび (Cress: attack 15 to 35 in the preview, then the slot shows ファインサーベル) |
| Euclid inn `$01E` | Walk to the counter, 10 gald ("お泊まりっすね。一晩10ガルドになりやすぜ" yes by default), "ごゆっくり！" and a night scene: gald 100 to 90, both members' HP 7 to full (144/144, 101/101) |
| Euclid `$01D` | Not a shop: the keepers' menu never opens; a scripted scene runs (a pet from the general store runs in, "もう！また雑貨屋のペットね！"). Cress's name in dialogue boxes, "ウレヨレヨハ" in every picture of this pass, is the random name chosen by the `newgame` script, not a text bug |

Frames of these steps were looked at in this pass (not committed). No shop of the present-day Euclid or Belladam sells an accessory that guards against a status ailment.

**Item bag.** The bag is 160 slots: item id bytes at `$7E:8969 + n` and count bytes at `$7E:8AA9 + n` (found by buying known quantities and searching WRAM for them; ids seen: `$EE` Flare Bottle, `$F1` Panacea, `$F2` Apple Gummy, `$F3` Orange Gummy, `$16` Emerald Ring, `$17` Protect Ring, `$27` Stone Check). Count bits 0-6 are the quantity; bit 7 marks the item as identified (without it a weapon shows as "?SWORD" in the menu). The menu sorts by category, new items are shown at the front. `SfcSession.add_item(id, n)` / `item_count(id)` read and write it (a cheat; unit-tested against a stand-in).

**Basilisk King, corrected.** The earlier note (beaten in none of four tries, beam wipes the party) was made with a party in which Mint was level 78 and Arche level 12: `scenario party99` ran one level-up fight, and a member far below the cap only reaches 99 on a second. The scenario now runs it twice (all four at 99, HP 9 999 / 9 117, checked). With that party, godmode and Cress mashing attack, the Basilisk King pair (`$145`, "バシリスクキング2") was **won**, both without any accessory and with a Stone Check (`ストーンチェック`, "石化を防止するお守り", `$27`, which a fan item list (mj-phantasian.net) gives as a reward of the 3rd Euclid tournament, a Mandrake drop and a future-Alvanista shop item, not checked here; here it came from `add_item` and was equipped in slot そのた2 through the menu). The result screen shows "3000EXP", "12000ガルド", "バシリスクうろこを手に入れた！" and the map returns. In the runs with the ring the "石化光線" caption was not in any of my samples (a picture every 8 to 30 rounds); without it the caption was seen twice and the party was not wiped. So **I cannot say the ring changed anything**; the failure of the earlier tries is not reproduced and I did not re-run the weak party. The Protect Ring of the Alraune fight is a physical-attack guard ("敵の物理攻撃を無効化。破壊確率99%"), not a status cure; the Emerald Ring halves TP costs.

**Story by presses (not completed).** From a warp to `$00D` the scene plays by A presses: a guard ("よし、入れ。" / "もたもたするな！" / "おとなしくしていた方が長生きできるぜ。"), Cress "ちくしょう！！", and control of Cress (with Chester) in a cell block; I walked it and waited 1 800 frames with A presses and no event followed (the trigger of Mint's arrival, which ends in map `$00E`'s "ミントが仲間に加わりました。", was not found). A warp to the Euclid city map `$017` at tile 8,8 shows a corner of the town with no scene. No flag was set: the party and gald are untouched except where named above. Reaching Mint and Morrison's house by walking from the real route (Toltus, world map, Euclid) was not done in this pass.

**Sound Mode reference check: skipped.** Replaying the CPU-side port writes into snes-core's own SPC would reuse the engine under test, so it could show determinism but not correctness; no other SNES emulator or SPC player that accepts port traffic is installed here (libgme and this crate's renderer play snapshots without it and go silent after about two seconds, see above), and the compare script in `snes-core` only compares renders of snapshots. The existing evidence (live audio equal lifted and interpreted, equal to the Windows run, the envelope comparison against a snapshot renderer over the first seconds) stands; no new song comparison was made.

### The prison map `$00D`: what gates Mint (traced and played; the entry by warp is a cheat)

Method: `session scripttrace` over the map's script, the game's own parsing of it (`tools/sfc_events.py`'s decoder run on a copy of the machine), and key presses. Cheats, all declared: the warp into `$00D` (so the map's own arrival scene ran, but the arrest that leads there was not played), and `poke` of the player's position (`$7E:2141..43` x, `$2144..46` y, 24 bit, 512 units per pixel) to test where an A press starts an event. Nothing else was poked: no story flag or variable.

**Corrections.** The earlier note "waited 1 800 frames with A presses and no event followed" is explained: the cell is closed, and the only event in it is a spot in the wall, so waiting or pressing A anywhere else does nothing. `$00D` is Cress's cell, not a corridor where Mint arrives. The earlier note that `$00E` is reached by a scripted arrival is true only at the end of this chain.

**Where Mint is in the story.** Cress is thrown into a cell (map `$00D`, arrival scene, flag `$59`), Mint is in the next cell, and the two talk through a hole in the wall; she is not in the party until map `$00E`'s "ミントが仲間に加わりました。" (the party stayed Cress and Chester in everything below).

**The chain as played** (script offsets of map `$00D`, byte variables `$7E:9D4B + n`):

1. After the arrival scene Cress stands in the cell at about (96, 216) pixels with control. The cell interior is x 24..136, y 176..216; the barred door in the lower wall never opens from inside.
2. Stand at x 84..94 (not 96), y 172..176 facing up and press A (event 0, offset `$0199`): "この穴からじゃ出られない……". The first time it sets variable `$66` = 1 and word `$67` = 600; the map's idle loop (`$0044`) counts it down once per frame (observed: 317 after 120 frames, 0 after 600).
3. At 0 the loop sets `$66` = 2 and shows message 1. Pressing A at the same spot now starts scene 02 (offset `$0458`): a voice ("手を、こちらへ差し伸べて下さい……あなたの助けになりたいのです。" / "それを壁にかざして……あなたならきっと") and Cress: "……とにかくイヤリングをかざしてみよう。" Afterwards a dark hole is open in the wall at that spot.
4. Walking up through the hole (x 88, from y 176 to y 112) leads into the next cell (about x 72, y 112). Pressing A at the figure hanging on the left of it ("Press A facing left at x 68..72") gives "剣を抜くことができます。抜きますか？" (はい/いいえ) and "ロングソードを手に入れました。" — that figure is a skeleton with a sword, not Mint.
5. Not reached: variable `$61` stayed 0 in the whole run; it becomes 1 at the end of scene 02 (offset `$04e4`), 2 at offset `$03c7` (event 5, offset `$036e`, scene at `$0389`), and with `$61` = 2 the script registers the trigger tile (29, 21) (event 82, offset `$0444`), which is the map change to `$00E`. Event 5 is talk to object 5 (about x 216, y 138 in the corridor); its message 9 is all it does while `$61` = 0. So the gate to Mint is: the wall hole must be open (steps 2 and 3, which need the 600-frame wait), then the scene `$02`/`$03c7` chain must run to its end, then the tile (29, 21) must be stepped on. I did not get past step 4, so which of the later events needs the earring (an item named イヤリング, which the party did not have: the script text says "hold it against the wall") and where it comes from is not established.

**What is not established (never tested):** how the game puts the party into `$00D`. No script of any of the 555 maps loaded (`$000`..`$22F`) contains a map change to `$00D` (searched for `24 f4 0d 00` and `24 01 0d 00`, and for assignments of `$000D` to a word variable); the only writer of the door object's map word in ROM is the `$24` command handler (`$C4:0EE4`). The entry is therefore either a native scene (`0f 00 nn`, table `$C4:9A4D`) or a map change that takes its map from a variable. The Euclid castle maps `$22`..`$29` (script shared with Euclid `$017`) hold a native scene 1 on event `$92` (tiles (6..7, 13..15) and (4..5, 24..26) of map `$24`); running it by position poke showed an attendant walking in and nothing else. The idle loop of that script only starts the tournament scenes (story flags `$117`..`$11D`), not an arrest.

**Real play reached, no cheat except where named:** Toltus (map `$004`) walked from the field start to the south gate (Tristan: "どこへ行くんじゃ？", Chester: "南の森に猪を狩りにね。"), the world map, the south forest (map `$001`, event 82 boar scene, event 83, the big tree and a fight against the boar, variable `$60` 0 -> 1 -> 2), then (with the exit by position poke) the world map and the ruined village (map `$011`, Chester: "オレ……家を見てくる！", doors to maps `$013`/`$014`, Cress's burnt house with an upper floor). The rest of the ruined village (flag `$05` unlocks its exit, set by the scene at offset `$04f8`), Euclid and the arrest were not played. Random fights on the way were won by A presses at level 1-2.

**Tooling note (corrected).** The hang after running `live_decoder` on a live session was **not reproduced**: with the old decoder (`mark`, `callrts` on the live machine, `back`) on the Toltus field state, a 72-step walk afterwards ended in a save state byte for byte equal to the same walk from the state saved before decoding and to the same walk in a new process loaded from it (hash `a04a48b909dd3f6d`, CPU `c2:0a2b`). I found no side effect that survives `back` (`fork` clones everything), so the cause of that one hang is **unknown**; likely a `callrts` that ran on the live machine without the `back` (an error path or a direct `call`), where I/O reads (`$4210`, `$4016`) and wild writes are real. The decoder no longer runs anything on the live machine: `snes-core` got `Snes::probe_long`/`probe_rts` (the routine runs on a throwaway fork), session commands `probe`/`probert`, and `Snes::peek` (ROM/WRAM/SRAM read, no register read); `sfc_events.py` uses `probert`. Tests in `snes-core` (`probe_runs_the_routine_on_a_copy...`, `peek_reads_no_register...`) compare full save states before and after (To-Recomp/snes-core PR #15: open, blocked by the required check `signoff`, which no longer runs on pull requests).

**Sound Mode reference check: none available, not done.** No SNES emulator or player is installed (searched `PATH`, the file system and the RetroDECK flatpak for snes9x, bsnes, Mesen, higan, ares and libretro cores: none), so no reference comparison of Sound Mode was made; nothing was installed.

### The hunt in the south forest, played to the ruined village (Linux; cheats named)

Played from the Toltus control state by key presses; cheats, all only for navigation or survival: `$143C` poked high before each walk (no random fights; the world step counter also counts forest steps), party HP poked full every round of the boar fight, and a breadth-first search over save states to find the walkable path (not a game cheat). No story flag or variable was poked.

- Toltus `$004` south gate (Tristan, Chester), world map `$400`, walk right from the tile south of Toltus into the forest `$001` (entry at about x 8, y 60).
- Forest script (`$001`): event `$82` (tiles 7..9, 20) is the first boar sighting and sets variable `$60` = 1; event `$83` (tile 21, 56..58) sets `$60` = 2 (Chester: "あ！猪だ！" and a short scene); a west exit `$80` at x 0, y 6..8. Neither is the end: event `$81` is a trigger on tiles x 47..55, y 23 (pixels x 376..440, y 184), at the east end of the forest, reached by a winding path (about 87 steps of 8 frames from (148, 342)). Stepping on it plays the search scene at the big tree (Chester "こっちにはいなかった。そっちは？"), then a fight against ボア and three ボアチルド. **Losing it is a game over** ("全滅した", then "その後、彼らの行方を知る者は誰もいなかった……", the title and the name entry; the unwinnable-looking fight is won with the HP poke, Chester dies at 100 HP without it). After the win the script sets story flags `$00` and `$01` and the stage word `$145C` (`c0 13`) = `$0121`.
- Then the exit west (x 8, y 58) to the world map `$400` and one step up into Toltus's tile loads map `$011`, the ruined village (frame seen: Cress and Chester, "そ、そんな……"). **Correction:** the earlier note that the exit was done "by position poke" skipped event `$81`; walking the real route works as above. Walking into Toltus *before* event `$81` loads the normal village `$004` (seen).
- State at the ruined village: party Cress and Chester, no earring, era word `$14A5` = `$0400`.

**Mint gating on `$00D`, what was established this pass.** Never reached by play (the budget ended at the ruined village): the earring (not found; the houses `$013`/`$014` and Euclid were not played), the arrest and the entry to `$00D`. Static findings over the scripts of all 560 maps `$000`..`$22F` (WRAM dumps after a warp into each; the buffer keeps stale bytes after a short script, so a hit in a map's buffer is only a lead): no `$24` map change has `$000D` as a literal or variable operand, no script assigns the era word `$14A5` (word number `$21`) except maps `$129`..`$132` and `$228`, and `$24 c1 21 ...` (map = era word) is how towns return to the world map. In the ROM, `LDA/LDX/LDY #$000D` followed within ten bytes by a store to `$21A1`/`$1380` does not occur; the native-scene code at `$C4:9xxx` stores map 2 and values `$35`/`$0D` into `$1380`/`$132E..$1338` (the ritual-room scene). The entry to `$00D` is therefore not a plain map-change command: remaining candidates are a native scene (table `$C4:9A4D`) or a destination taken from a table. Remaining condition for Mint, from the earlier trace, unchanged: variable `$61` = 2 (set at offset `$03c7` of `$00D`'s script after scene `$02` ran, which needs the 600-frame wall-hole wait) and a step on tile (29, 21).

**Never tested:** Euclid, the arrest, the earring's source, Mint joining by play.
