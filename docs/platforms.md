# Platforms and findings

Inventory of the owner's library (`/mnt/library/games/Tales of/Phantasia/`), checked with `tools/dump_identify.py`. Hashes: `dumps.toml`.

| Release | Input | Verified against | CPU | Executable on disc |
| --- | --- | --- | --- | --- |
| `sfc-jp` | `.sfc`, 6 MiB, no copier header | No-Intro (SHA-1 matches the `nointro.txt` next to it) | 65816 | the ROM; header at `0xffc0`, title `TALES OF PHANTASIA`, map mode `0x35` (ExHiROM), chipset `0x02` (ROM+RAM+battery, no coprocessor), 8 KiB SRAM, checksum valid |
| `ps1-jp` | `.cue` + `.bin`, Mode 2/2352, 612 778 320 B | Redump 151 | R3000A | `SLPS_017.70`, `PS-X EXE`, volume `TALESOFPHANTASIA`; same image for SLPS-01770 and the Best SLPS-91210 |
| `gba-eu` | `.gba`, 16 MiB | No-Intro | ARM7TDMI | the ROM; serial `AN8P`, header checksum valid, five languages. JP and US GBA releases are not in the library |
| `psp-jp-fve` | `.iso`, 507 183 104 B | Redump 33038 | Allegrex | `PSP_GAME/SYSDIR/BOOT.BIN`: **plain relocatable PRX** (see below); `EBOOT.BIN` is `~PSP` encrypted |
| `psp-jp-ndx` | five images | Redump 80516 for the retail one; the others unverified | Allegrex | different game (Narikiri Dungeon X); retail `EBOOT.BIN` `~PSP`, `BOOT.BIN` zero-filled; the prototype `v0.04` and the two fan translations (`T+Eng v1.1`, `English v1.2`, both 337 MiB, built from the v1.01 disc) carry a plain ELF `EBOOT.BIN`; the `(PSP) (PSN)` image is encrypted like the retail disc |

The PS1 English translation (Absolute Zero v1, `b0ededcf...`) is a patched Redump 151 image and belongs to `ps1-jp`, but its `SLPS_017.70` is not the retail executable (73 085 bytes differ), so it needs its own generated code (`docs/ps1.md`).

## PSP Full Voice Edition: `BOOT.BIN`

ELF32 little-endian, `e_machine` 8 (MIPS), `e_type` `0xffa0` (PSP PRX), flags `0x10a23001`, entry 0 (relocatable), one `PT_LOAD` (file `0x424020`, memory `0x1592f80`, RWX), 24 sections including `.text` (`0x141b68` bytes), `.rel.text`, `.rel.data`, `.sceStub.text`, `.lib.stub`, `.rodata.sceModuleInfo`, `.rodata.sceNid`. That gives the recompiler what the other targets lack: **relocations** (code pointers are marked, so function discovery does not have to guess) and **imported kernel function NIDs** (the HLE surface the runtime must provide, named). Sections carry no symbols. [INFERENCE: `BOOT.BIN` is the same program as the encrypted `EBOOT.BIN` — sizes differ by 338 bytes — not yet compared once decrypted.]

## Order of work

1. **GBA** (`gba-eu`): the smallest and best-documented hardware; no copy protection or coprocessor. Needs: ARM/Thumb discovery with interworking, BIOS HLE (SWI), the PPU, DMA, timers, four sound channels plus Direct Sound. Reference: mGBA.
2. **SFC** (`sfc-jp`): no coprocessor, so no S-DD1/SA-1 to port; the game's own compression runs as ordinary 65816. Needs the 65816 front end with M/X-flag width tracking (the hard part of static 65816 recompilation), SPC700+DSP audio (run the SPC700 program as is) and the PPU. References: hardware documentation (nesdev wiki, Fullsnes), never emulator or `snesrecomp` source (clean room, `CONTEXT.md`).
3. **PS1** (`ps1-jp`): the R3000A shares its decoder with `ps2recomp`. Reuses the PS1 front end and runtime of `ps2recomp` (ADR 0004). The code the executable does not hold lives in compressed entries of `DAT/DATA.BIN`, not in overlay files. Reference: hardware documentation (psx-spx).
4. **PSP** (`psp-jp-fve`): Allegrex (MIPS32 + VFPU), PRX relocation, `sce*` NID HLE (display, ctrl, audio, io, utility), GE command lists on the host GPU. Reference: PPSSPP. `psp-jp-ndx` follows once the Full Voice Edition boots, since both use the same SDK.

Narikiri Dungeon X is not in the Phantasia scope of the catalog; it is tracked here only so it is identified, never mistaken for Phantasia. State and how to run it: `docs/psp.md`.

## State

- `gba-eu`: engine written and the game boots and plays from the language screen through the opening battle on the interpreter and on lifted code, see `docs/gba.md`.
- `sfc-jp`: engine written (`snes-core`) and the game boots and plays from the intro through the title, name entry and the opening battle, and Sound Mode, interpreted and lifted, see `docs/sfc.md`.
- `ps1-jp`: generated from `SLPS_017.70` and run on `ps1rt`; the game plays from the Namco logo through the opening movie, title, name entry, the opening battle and the prologue to the first walkable map, generated and interpreted, see `docs/ps1.md`. The English patch does not boot yet.
- `psp-jp-fve`: generated from `BOOT.BIN` and run on `psprt` (ADR 0005); logos, title, name entry, opening battle, prologue and the first walkable map seen in frame dumps; no sound, no movies, no window, see `docs/psp.md`.
- `psp-jp-ndx`: the English translations (plain PRX `EBOOT.BIN`) play from the opening movie through name entry, the opening battle and the prologue to the first walkable map; the v0.04 prototype reaches a 3D field; retail needs a player-supplied decrypted `EBOOT.BIN`; see `docs/psp.md`.
- Other releases: identification only.
