# PlayStation Portable: recompiled on ps2recomp's `psprt`

Tales of Phantasia, Full Voice Edition (`psp-jp-fve`, Redump 33038, ULJS-00079 / ULJS-19016) runs as code generated from the player's disc by `psp-gen` on the runtime `psprt` of `ps2recomp` (branch `feat/psp-top`). This repository only holds what is specific to the game: `config/psp-jp-fve.cfg`, `config/psp.toml`, `psp/` (a three-line `main`) and `scripts/prepare-psp.sh`. Decision: `docs/adr/0005-psp-engine-psprt.md`.

## Use

```
scripts/prepare-psp.sh "<disc>.iso" [build-dir]        # build-dir defaults to /var/tmp/top-psp-build
<build-dir>/game-psp-jp-fve/top_psp --disc "<disc>.iso" --ms-root <dir>
```

`prepare-psp.sh` builds `psp-gen`, reads `PSP_GAME/SYSDIR/BOOT.BIN` out of the ISO in place, generates C++ into `generated/psp-jp-fve/` (gitignored) and builds `top_psp`. It needs a `ps2recomp` checkout next to this repository (`PS2RECOMP_DIR` overrides), cmake and a C++17 compiler. Nothing is extracted or written next to the disc; at run time the game reads its files from the same image (`disc0:` / `umd0:`). `--ms-root` is a host directory that stands for the memory stick (`ms0:`): save data lives in `<dir>/PSP/SAVEDATA`.

Headless options of the runner (`psprt/runner/runner.hpp`): `--frames N`, `--press FRAME:BUTTON[+BUTTON]:HOLD` (`select start up right down left l r triangle circle cross square`), `--shot PATH`, `--shot-every N:PREFIX`, `--dump-ram PATH`, `--interpret` (no generated code), `--hash-log` (frame number and picture hash per frame on stdout), `--module-file FILE` (a plain module outside the image). Environment: `PSPRT_STATS=1` (GE command counts, HLE call counts, thread states at exit), `PSPRT_TRACE_HLE=1` with `PSPRT_TRACE_FROM=<frame>` (every kernel call with its return address), `PSPRT_TRACE_IO=1`, `PSPRT_GE_TRACE=<frame>` (every GE primitive). There is no window front end yet: the runner is headless only.

## Measured

`ps2-analyze psp` on the disc's `BOOT.BIN`:

| | |
| --- | --- |
| Module | PRX (`e_type 0xffa0`), name `TOP`, SDK version `0x02000010`, one `PT_LOAD` (file `0x424020`, memory `0x1592f80`, RWX), 24 sections, entry 0 (relocatable), `module_start` `+0` and `module_stop` `+0x32c` |
| Relocations | 56 K in `.rel.text` (`R_MIPS_26` 18 175, `HI16` 18 756, `LO16` 18 936: 198 `LO16` share the `HI16` of an earlier one) and `.rel.data` (`R_MIPS_32` 5163); no other type |
| Text | `0x141b68` bytes at `0x08804000` (330 330 words); the import stubs are its last `0x570` bytes |
| Functions | 4299 by the analysis (1 entry, 2911 call, 64 code pointer, 713 data pointer, 109 sweep, 501 leaf pointer); 4249 generated |
| Reached | 329 674 instructions: 99.8 % of `.text`; invalid words reached: 0; jump tables resolved 117, unresolved `jr` 1, indirect calls 75 |
| Instructions | integer MIPS32 with `seh` 4911, `seb` 478, `ext` 202, `movn` 43, `movz` 29, `max` 25, `min` 18, `ins` 6, `clz` 2; FPU single precision; **VFPU: only `lv.q` (40), `sv.q` (8), `vtfm4.q` (8), `vrcp.s` (8), `vscl.q` (8)**; one `cache`; 28 `break` (assertion points) |
| Imports | 174 functions in 20 libraries, all named by the NID database: ThreadManForUser 25, sceMpeg 27, sceSasCore 21, IoFileMgrForUser 16, sceAtrac3plus 12, sceAudio 9, sceGe_user 8, sceUtility 8, ModuleMgrForUser 7, sceDisplay 6, sceUmdUser 6, SysMemUserForUser 6, UtilsForUser 6, InterruptManager 3, StdioForUser 3, sceCtrl 3, sceSuspendForUser 3, Kernel_Library 2, LoadExecForUser 2, scePower 1 |
| Not imported | `sceRtc`, `sceGu` (the game builds GE lists itself), `sceCtrlSetSamplingCycle`, `sceKernelSleepThread` |
| Disc | `PSP_GAME/USRDIR/{ARC,BTL,DATA,FIELD,MODULES,NMAP,...}` (1361 files), `MODULES/{AUDIOCODEC,LIBATRAC3PLUS,MPEG,MPEGBASE,SC_SASCORE,VIDEOCODEC}.PRX` (firmware modules the game loads itself), `UMD_DATA.BIN` |

The code never reads a file name from the image that is not in `USRDIR`; the game keeps its data in large pack files (`DATA/top.pbd`, `bgm_d.d`, `SV.PAK` ...) it opens at start-up and streams from.

## How it runs

- **Generated code and interpreter** share `ops.hpp`; the interpreter is the fallback for any address without generated code and the reference of the differential check. `Cpu` holds the integer, FPU and VFPU registers of one guest thread; memory is a flat 64 MiB RAM (cached, uncached and kernel views alias), 2 MiB VRAM and the scratchpad.
- **Kernel HLE** (`psprt/src/hle_*.cpp`): threads, semaphores, event flags, callbacks, delays, system memory blocks, modules (the media PRX files load without a file), interrupt handlers (the vblank sub-interrupt), `sceIo*` (disc image and memory stick, asynchronous calls complete at once), `sceDisplay` (frame buffer, vblank wait), `sceCtrl`, `sceAudio` (buffers pace the thread), `sceUtility` (message dialog answers "yes"; save data loads and saves in `--ms-root`), `sceUmd`, `scePower`.
- **GE**: `psprt/src/ge.cpp`, a software rasteriser. Display lists are interpreted when they are queued (until their stall address), the finish and signal callbacks run in interrupt context. Implemented: through-mode and transformed vertices (world, view, projection, viewport), points, lines, triangles, strips, fans, sprites; textures in 5650/5551/4444/8888 and CLUT4/8/16/32 (swizzled or not, nearest and bilinear), texture functions, alpha blending, alpha test, colour test, stencil test and operations, depth test, scissor, clear mode, DXT1/3/5 textures, mipmaps (level by texels per pixel or constant, nearest and linear between levels), fog, lighting (4 lights, ambient/diffuse/specular, primary or separate specular colour, materials), logic ops, block transfer, call/return/jump and stall addresses. Not implemented: bezier/spline and morphing.
- **Time**: 111 instructions of the machine clock per microsecond of guest time; vblank every 16 683 us; when every thread waits the clock jumps to the next event.

## What boots

Scripted input only (`--press`), headless, generated code; every line is a picture looked at in the frame dumps:

| Frame (approx.) | Screen |
| --- | --- |
| 0 - 600 | Bandai Namco Games logo, namco logo, NAMCO TALES STUDIO LTD. |
| 800 - 1000 | black: the opening movie (`sceMpeg`) is not implemented, the game skips it |
| 1000 - 1700 | title screen ("TALES OF PHANTASIA", "PRESS BUTTON", the animated forest) |
| 1800 - 2000 | main menu: NEW GAME, CONTINUE, CUSTOM, SOUND MODE |
| 2000 - 3300 | name entry (名前入力) with the default name クレス |
| 3400 - 3700 | confirmation ("これでよろしいですか?") |
| 3700 - 5400 | the opening battle against Dhaos: the party moves, attacks, the enemy casts spells; the battle ends |
| 5500 - 9500 | the time-travel animation with the voice cast credits |
| 9500 - 15000 | prologue scenes (the temple, the party) and the first dialogues |
| 15000 on | **the first walkable map** (Toltus): the town with Amy's dialogue ("お兄ちゃん、クレスさんに渡したいものがあるって伝えてほしいんだけど"), then the party's name entry |

Input used: `start` at 1700, `circle` at 2000, `up` at 3300 (the hand cursor goes to けってい), `circle` at 3400 and 3700, then `circle` for 6 frames every 80 frames from 4300.

## Differential check

The generated code and the interpreter (`--interpret`) give identical picture hashes for the first 1000 frames (logos, no input). The synthetic end-to-end program (`psp_e2e`, built from `tests/e2e_psp_program.cpp`: two threads, a semaphore, delays, the Allegrex extras, FPU, VFPU) gives the same memory in both and the values worked out by hand.

## Not verified / known gaps

- **Sound.** ATRAC3+ (BGM and voices: `sceAtrac*`) parses the container and decodes to silence, the SAS voice engine (`sceSas*`, sound effects) is a stub that mixes silence, `sceAudio` only paces the threads. By ear nothing was heard. The loops they sit in (the sound thread's streaming of `SV.PAK`) run.
- **Movies.** `sceMpeg*` return an error code; the opening movie is skipped, other movies are not tried.
- **Graphics.** The field map draws every sprite twice (alpha test EQUAL 0 with colour test NOTEQUAL 0, then GREATER 0); the colour test is what keeps transparent texels from being painted black, and it is implemented. Specular lighting, fog and mipmaps are covered by unit tests only (the game does not use them in the scenes reached). No host GPU: output is the frame dump (PNG, hash). Speed headless: roughly 100 frames per second including the heavy battle and field scenes.
- **Save data.** Implemented for the `sceUtilitySavedata` load/save modes the game uses (files under `--ms-root`); not exercised: the game's first save point is after the first map.
- **Windows and other hosts.** Not built or run (no toolchain here); the code uses `std::thread`, `std::filesystem` and no POSIX calls.
- **Narikiri Dungeon X** (`psp-jp-ndx`): not attempted.
