# GBA release (`gba-eu`, AN8P)

The GBA port runs on the Game Boy Advance engine of `nds-core` (branch `gba`): the ARM7TDMI interpreter shared with the DS ARM7, a GBA bus (memory map, IRQ, timers, DMA, EEPROM/SRAM saves), PPU, APU, BIOS HLE, and the `nds-lift` lifter with a GBA target. This repository holds only the game side: `gba/` (build script and player binary), `config/`.

## Build and run

```sh
echo 'gba_rom = "/path/to/Tales of Phantasia (Europe) (En,Fr,De,Es,It).gba"' > config/local.toml   # or TOP_GBA_ROM=...
CARGO_TARGET_DIR=/var/tmp/top-target nice -n 19 cargo build --release -j4
/var/tmp/top-target/release/top-gba "<rom>.gba"                       # window: arrows, Z=A, X=B, A=L, S=R, Enter=Start, Backspace=Select
/var/tmp/top-target/release/top-gba "<rom>.gba" --headless --frames 3000 --script keys.txt --dump-every 150 --dump-dir out --wav out.wav
```

`build.rs` lifts the player's ROM (`nds-lift gba-gen`'s generator, as a library) into `OUT_DIR`; nothing generated is committed. Without a ROM the build still works and everything runs on the interpreter. A ROM that differs from the one lifted (other dump, translation) misses every key (FNV-1a of each 4 KiB ROM page) and runs on the interpreter, so it is still correct. `--interp` forces the interpreter. `TOP_GBA_MAX_BLOCKS=N` lifts only the first N blocks.

Input script: one `frame keys_hex` per line (hardware key bits: A=1 B=2 Select=4 Start=8 Right=0x10 Left=0x20 Up=0x40 Down=0x80 R=0x100 L=0x200); the mask holds until the next line.

## Verification

`--verify N` runs every N-th recompiled block twice, once as lifted code and once on the interpreter from a clone of the same CPU and bus, and compares registers, CPSR, RAM, video memory, device state and the cycle counter. Any difference fails the run.

## Status

See the issue tracker. State at the time of writing is in the commit message of the last `docs:` commit; the limits below are the ones known now.

## Known limits

- Audio mixer balance (PSG against Direct Sound) comes from memory, not measured against hardware.
- Timing is approximate: ROM waitstates follow WAITCNT's first-access setting only (no prefetch buffer, no sequential-access distinction for ROM), so games run faster than on hardware in ROM-bound code.
- The CPU slice is bounded by video events and timer overflows; IRQs are taken between instructions in the interpreter and between blocks (up to 64 instructions) in lifted code, so lifted and interpreted runs are not frame-for-frame identical.
- Saving needs a save point: the field menu (Select) has Skill, Equip, Items, Strat, Form, Title, Cooking, Status, Custom, Sleep; Sleep is the GBA stop mode, not a save, and its Save entry is greyed away from save points. The flag behind it was not found yet, so the EEPROM save was not tested through the game.
- Headless runs touch a save only with `--save`; `--poke FRAME:ADDR:VAL` writes work RAM, `--coverage FILE` records executed ROM runs (`tools/gba_scripts.py` writes the input scripts). `nds_lift::gen::Options::only` lifts only blocks whose entry a coverage run executed; the build.rs hook (`TOP_GBA_COVER`) exists but no cover file is committed yet, so the build lifts nothing by default.
- `gba-run.exe` under wine gives the Linux hashes (`0dcd8111c918a47e`/`b17112c1f1561455`, 3000 frames).
- Flash saves are not implemented (SRAM and EEPROM are); AN8P uses EEPROM.
- Code copied to RAM at run time is not lifted (interpreter).
- The full lift is 494 139 blocks, about 149 MB of Rust; `rustc` peaked near 30 GB of memory and took 7 minutes. A player-side prepare step needs the lifted code split or trimmed first.
