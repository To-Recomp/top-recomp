# PlayStation Portable: recompiled on ps2recomp's `psprt`

Tales of Phantasia, Full Voice Edition (`psp-jp-fve`, Redump 33038, ULJS-00079 / ULJS-19016) runs as code generated from the player's disc by `psp-gen` on the runtime `psprt` of `ps2recomp` (`main`). This repository only holds what is specific to the game: `config/psp-jp-fve.cfg`, `config/psp.toml`, `psp/` (a three-line `main`) and `tools/top.py` (`scripts/top prepare`). Decision: `docs/adr/0005-psp-engine-psprt.md`.

## Use

```
scripts/top prepare "<disc>.iso" [--data DIR]           # DIR defaults to the user data folder (docs/product.md)
scripts/top run "<disc>.iso" [--data DIR]
```

`top prepare` builds `psp-gen`, reads `PSP_GAME/SYSDIR/BOOT.BIN` out of the ISO in place, generates C++ into the data folder's build tree and builds `top_psp`, installed as `<data>/bin/top-game` (the build tree is deleted afterwards). It needs a `ps2recomp` checkout next to this repository (`PS2RECOMP_DIR` overrides, or `engine/ps2recomp` of a release archive), cmake and a C++17 compiler. The image decides the config (`config/<profile>.cfg`); the retail Narikiri Dungeon X needs `--module-file <decrypted EBOOT.BIN>`. The memory stick folder is `<data>/saves/<profile>-memstick`; by hand: `top_psp --disc "<disc>.iso" --ms-root <dir>`. Nothing is extracted or written next to the disc; at run time the game reads its files from the same image (`disc0:` / `umd0:`). `--ms-root` is a host directory that stands for the memory stick (`ms0:`): save data lives in `<dir>/PSP/SAVEDATA`.

Headless options of the runner (`psprt/runner/runner.hpp`): `--frames N`, `--press FRAME:BUTTON[+BUTTON]:HOLD` (`select start up right down left l r triangle circle cross square`), `--shot PATH`, `--shot-every N:PREFIX`, `--dump-ram PATH`, `--interpret` (no generated code), `--hash-log` (frame number and picture hash per frame on stdout), `--module-file FILE` (a plain module outside the image). Environment: `PSPRT_STATS=1` (GE command counts, HLE call counts, thread states at exit), `PSPRT_TRACE_HLE=1` with `PSPRT_TRACE_FROM=<frame>` (every kernel call with its return address), `PSPRT_TRACE_IO=1`, `PSPRT_GE_TRACE=<frame>` (every GE primitive). `--wav PATH` writes everything the game plays as a 44.1 kHz stereo `.wav` (virtual time).

With SDL2 (linked by `top prepare`: the system SDL2, else downloaded and built static) a window of 960x544 opens unless `--frames` or `--no-window` is given (`--window` forces it): `--scale N` (N times 480x272), `--fullscreen` or F11, `--title`. Keys: arrows, Z cross, X circle, A square, S triangle, Q/W L/R, Enter start, Right Shift select; any SDL game controller (hot plug works): D-pad, A/B/X/Y = cross/circle/square/triangle, shoulders, Start/Back, left stick. Esc or the close button ends the game. The run prints `ran S s, N frames (F frames per second)`.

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
| 15000 - 21000 | the first walkable map (Toltus) as a cut-scene: Amy's dialogue, Chester, Miguel and Maria's scenes, then the party's name entry (Chester, default スター) |
| 22000 - 23500 | name confirmed, "トーティスの村", Cless's house (interior and back), the village with the dialogue of Tristan and the Cless/Chester walk |
| 23500 - 36000 | free walking in Toltus (direction presses, map scrolling, doors, a green tutorial window), the shops, the exit to the 3D world map with the minimap, the menu (`triangle`: 特技 装備 アイテム ... ロード, party HP/TP, play time) |
| 38000 - 42500 | random encounter on the world map (swirl transition), a battle of several turns (attacks, a spell, a knocked-out party member), the victory screen (EXP, GALD, GRADE) and back to the world map |

Input used: `start` at 1700, `circle` at 2000 (title), `up` at 3300 and `circle` at 3400 (the menu shows NEW GAME at ~2800; name entry from ~3450), then in the name entry `cross` at 3700 (cursor back to the name row), `up` 3800 (to けってい), `circle` 3900 and `circle` 4050 on the confirmation; the opening battle against Dhaos runs from ~4400 (checked in the frame dumps of this build), then `circle` for 6 frames every 80 frames. The older script (`circle` at 3700 and every 80 frames from 4300) only types characters into the name entry.

## Differential check

**Correction.** The line that stood here, "identical picture hashes for the first 1000 frames", was true only for logos without input and hid a divergence: generated code and `--interpret` charged the machine clock differently (the generated code at function entries and backward branches, the interpreter per instruction), so they switched threads and delivered the vblank at different instructions. On a replay of 151 530 frames of FVE (new game, Toltus, world map, field battles) 146 368 frames differed, from frame 72 on. Both engines now charge a whole block when control lands at its start (ps2recomp ADR 0007, the same model as the PlayStation's). The synthetic end-to-end program (`psp_e2e`: two threads, a semaphore, delays, the Allegrex extras, FPU, VFPU, loops, calls, jump targets inside blocks) gives the same memory **and the same clock** in both and the values worked out by hand; `psprt_test_interp` pins the charge of a hand-counted program.

Measured with `tools/psp_equal.py` (generated code and `--interpret` on the same scripted input, picture hash of every frame and the `.wav` byte for byte; the same script is the regression check after any change of the code generator or of the interpreter):

| Game | Input | Frames | Picture hashes that differ | Sound |
|---|---|---|---|---|
| FVE (JP) | new game, Toltus, 3D world map, field battles; cheats at the end (party, techniques) | 151 530 | 0 | byte-identical (445 MB) |
| NDX v1.2 (EN) | new game, both name entries, prologue, Toltus, world map, the forest south of Toltus and one forest battle (**play, no cheat**) | 184 627 | 0 | byte-identical (543 MB) |

Cost of the model, measured on FVE (Release, `-O3`): the generated code has 12 times as many `tick` calls (106 274 instead of 8 752), the generated C++ is 11 % larger (21.1 MB instead of 19.1 MB) and its object code 61 % larger (18.0 MB instead of 11.2 MB). Speed: 10 000 frames from boot with the same input took 86.0 s before and 87.6 s after as generated code (98.5 s with `--interpret`); the time is mostly the GE.

## Not verified / known gaps

- **Sound.** ATRAC3plus (`sceAtrac*`, `sceMpegAtracDecode`), SAS and `sceAudio` are implemented (BGM, movie soundtracks, effects). Not listened to by ear; recorded and measured only (below).
- **Movies.** `sceMpeg` decodes the PSMF movies (picture and sound).
- **Graphics.** The field map draws every sprite twice (alpha test EQUAL 0 with colour test NOTEQUAL 0, then GREATER 0); the colour test is what keeps transparent texels from being painted black, and it is implemented. Correction of an earlier claim: FVE does use lighting, fog and stencil test (the 3D world map; `PSPRT_STATS=1` prints `ge feature` counts: FVE title to world map, forest and field battles, 51 720 frames: fog 952 k, lighting 954 k and stencil test 14.3 M primitives; NDX v1.2 to the second name entry: fog 3.9 k, lighting 13 k, stencil 11 M). Bezier and spline patches, DXT textures, morphing, skinning and indexed vertices were never hit in those scenes. The world map pictures look plausible; there is no reference renderer to compare with. No host GPU: output is the frame dump (PNG, hash). Speed headless: roughly 100 frames per second including the heavy battle and field scenes.
- **Save data.** Implemented for the `sceUtilitySavedata` load/save modes the game uses (files under `--ms-root`); not exercised: the game's first save point is after the first map.
- **Windows.** `top_psp.exe` built with clang-cl and run under wine only (see above).
- **Narikiri Dungeon X** (`psp-jp-ndx*`): see the next section.

## Window, sound and controller (X11 window, `tools/frontend_check.py`, `tools/wav_analyze.py`)

- **Window.** 960x544; resized to 1400x500 and 500x700 the 16:9 picture keeps its shape. 59.3 to 59.7 frames per second in 36 to 55 s runs on a machine with load 20 (one run at load 23 reached 58.2 and the sound device ran dry: about 70 ms of sound is now queued before the device starts). Closing the window ends the run cleanly (status 0).
- **Sound bug found and fixed (ps2recomp PR 35).** The movies were silent: the game decodes the soundtrack with `sceMpegAtracDecode`, puts it in the SAS buffer and calls `__sceSasCoreWithMix`, which `psprt` handled as `__sceSasCore` and overwrote. Now movie sound, BGM (title, credits, battle) and effects are in the recordings: FVE opening movie from 13 s, title BGM, opening battle at -12 dB RMS (5 samples in 100 000 clipped), left/right within 0.6 dB. The dominant frequency per second of the PSP movie equals that of the PS1 XA recording of the same music.
- **ATRAC3plus against FFmpeg.** `SONG1.AT3` (2 min 7 s) and `SONG4.AT3` of the FVE image decoded by `psprt` and by `ffmpeg` (`atrac3p`): maximum difference 1 LSB, 99.89 % of the samples identical, SNR 107 dB and 101 dB.
- **Input.** Keyboard: Return skips the FVE and NDX movies to the title. Virtual Xbox 360 pad (`/dev/uinput`, SDL reports `X360 Controller`): on the Narikiri Dungeon X v1.2 title, circle opens the menu and down, down, up moves the cursor.
- **Narikiri Dungeon X v1.2.** Movie sound from 13 s, same measurements, no clipping, balance 0.4 dB. Two SAS imports were missing (`__sceSasGetAllEnvelopeHeights`, `__sceSasGetOutputmode`): implemented.
- **Windows.** `top_psp.exe` (clang-cl, SDL2 static) under wine: 1300 frames including the movie, picture hashes identical to Linux; the `.wav` differs in 53 of 1.9 million samples by 1 LSB (floating point in the ATRAC3plus decoder). In a wine virtual desktop the window shows the movie.
- **A/V sync.** The sound is produced in the machine's virtual time, so it cannot drift against the picture; the movie's first sound is at frame 792, its picture starts changing at about 740. Only that coarse check was made. Not done: listening, a real controller or sound device.

## Narikiri Dungeon X (`psp-jp-ndx`)

Different game, same engine route. Which images can run:

| Image | Module | Status |
| --- | --- | --- |
| prototype `v0.04` | `EBOOT.BIN`, plain relocatable PRX (`TOP_NARIKIRI_DUNGEON_R`) | the `psp-jp-ndx-v004` profile (picked from the image by `top prepare`): generates and boots: logos, its opening movie, the title "Tales of Phantasia X / Narikiri Dungeon" (PRESS BUTTON), then a 3D forest field with a first dialogue ("Little Fairy") around frame 4400 with scripted `start` at 2700 and `circle` presses; the former null call of `nuSound2Thread:Atrac3` was a `psprt` bug (a thread that ended lost its stack, and a restarted thread ran on memory the next `sceKernelCreateThread` reused; fixed: stacks live until `sceKernelDeleteThread`). With the fix and `start` at 2700 plus `circle` every ~45 frames: forest dialogue, church with Norn, title and credits, the Ethos house field with dialogue, and walking in the 3D field (frames up to 22500 looked at) |
| English translations v1.1 and v1.2 (Life Bottle Productions) | `EBOOT.BIN`, plain relocatable PRX (`TOP`), different code in v1.1 and v1.2 | the `psp-jp-ndx-en` profile (picked from the image by `top prepare`): boots through the opening movie, title, menu, name entry, the opening battle, the time-travel credits animation and the prologue to the first walkable map (Toltus), with dialogue; see below |
| retail ULJS-00293 v1.01, PSN image | `EBOOT.BIN` is `~PSP` encrypted, `BOOT.BIN` is zero-filled | never read. The player must supply the decrypted `EBOOT.BIN` made with a third-party tool on their own machine (for example the "dump decrypted EBOOT.BIN" function of PPSSPP or a PRX decrypter on a modded PSP) and run `scripts/top prepare --module-file <file> <disc>.iso` then `top_psp --disc <disc>.iso --module-file <file>`. Not tested here: no decrypted retail file was available |

The translations are the retail program patched by an `xdelta`; their `EBOOT.BIN` is relocatable, so `psp-gen` and `psprt` needed no new module format. Their patch code lives in `julian.dat`, which the game loads at run time into RAM (jumps from `.text` into `0x090c....`): that code runs in the interpreter, not in generated code.

Measured with `en12` (v1.2), headless, generated code, scripted input (all looked at in frame dumps):

| Frame (approx.) | Screen |
| --- | --- |
| 0 - 800 | logos (Bandai Namco, namco, Namco Tales Studio, Life Bottle Productions) |
| 800 - 8400 | the opening movie `movie/top_op.pmf`: video decoded, audio decoded (needs the sceMpeg stack of `psprt` main) |
| from 8400 | the game waits for a button: **START at frame ~8700 skips to the title** (the game does not leave the movie loop by itself in this run; it does leave it on any button) |
| ~8850 - 9350 | title "Tales of Phantasia Cross Edition", PRESS BUTTON; `circle` at 9050, the menu fades in at ~9300 |
| 9350 - 9800 | menu: NEW GAME, CONTINUE, CUSTOMIZE, SOUND MODE. The cursor starts on CONTINUE and **needs four `down` presses to reach NEW GAME** (the list wraps; `up` at the first press is ignored); CONTINUE opens the savedata list, finds nothing and returns to the title |
| 9800 - 10200 | name entry (Cless); `up` moves to the confirm field, `circle`, then the "Is this okay?" confirmation |
| 10200 - 10500 | the opening battle against Dhaos with subtitles |
| 10500 - 16500 | the time-travel animation with the cast credits (the blue vortex is right: Tales of Phantasia Full Voice Edition draws the same blue vortex with the same GE state family, 640 additive sprites per frame into a 5551 offscreen buffer, grey vertex colours, blue from the texture palette), then the prologue scenes (the temple) |
| 16500 - 17500 | first walkable map (Toltus town) with dialogue; later a second name entry |

Input used: `start` 8700, `circle` 9050, `down` 9500/9560/9620/9680, `circle` 9780, `up` 10100, `circle` 10150 and 10250, then `circle` every 70 frames. Pressing `start` at frame ~900 instead of 8700 skips the movie (the rest of the script shifts by about 7800 frames; each run is then ~5 minutes for 22000 frames). Further, in that shifted timeline: second name entry (Chester) at ~21600, then `cross`, `up`, `circle`, `circle` confirm; free walking in Toltus from ~22600; the south gate (the arch in the bottom wall) starts Tristan's dialogue and a green tutorial window (`circle` to page), then the 3D world map. `triangle` opens the menu (Artes ... Save, Load, Delete): **Save is greyed in the town and enabled on the world map**; 9 `down` then `circle` saves at once into `<ms-root>/PSP/SAVEDATA/ULJS00293-P00` (`SAVEDATA.BIN`, `PARAM.TXT`); a new run with that `--ms-root` shows CONTINUE (cursor already on it, `circle`) and loads the world map at the saved spot. Walking on the world map gives a random encounter (an action battle with several turns, KO, HP bars) that renders correctly.

The post-battle black screen of earlier runs (a null object passed to the map loader) was a recompiler bug: the translation's hook `j 0x090c654c` leaves its caller's frame 16 bytes low and relies on the caller's epilogue running twice (`jr ra` to a return address read from a stale stack slot). Generated code returned to its host caller whatever `ra` held; it now compares `ra` with its entry value and continues in the interpreter until the code returns to the original address (`psprt` PR "generated code follows a rewritten return address", test `psp_e2e` double return). Debug tools written for this: `PSPRT_BACKTRACE=1`, `PSPRT_BLOCK_RING=1` (code generated with `psp-gen --trace-blocks`), `PSPRT_WATCH=0xADDR[:LEN]` with `PSPRT_WATCH_FROM=<frame>`. Checked again with `psprt` main: the name-entry header ("Name Entry / Confirm / Random / Default") is drawn completely now (the GE colour-test and alpha-test fixes). The time-travel animation is a saturated blue vortex with white flashes; its draws use texture function "replace", additive-style blending with fixed colours 0x808080 and a colour test "not equal" on the destination; no evidence was found that this is wrong, and no side-by-side with the Full Voice Edition could be made (its input script no longer matches). `--interpret` of the translation used to overflow the host stack: returns through a rewritten `ra` (the hook above) left one nested interpreter frame each; fixed in `psprt` (frames are unwound), together with import tail calls and the per-thread interrupt mask; `--interpret` now runs 16000 frames of the scripted flow. Per-frame picture hashes of both modes differ by a frame here and there (the generated code charges the clock per block, the interpreter per instruction), the sequence of distinct pictures matches up to frame ~5300 of the flow (first difference at frame 613 is a one-frame repeat). Not tried: saving and CONTINUE after a save, the first dungeon of the translation.


## Checked in the last pass (headless, scripted input, generated code; a window run on Linux)

- **NDX v1.2: Toltus to the world map, save, Continue.** From the second name entry (Chester) the walk south through the village (bridge, plaza, then the arch in the bottom wall) triggers Tristan's dialogue and the green "skit" tutorial, then the 3D world map. Save from the field menu (`triangle`, 9 `down`, `circle`) writes `PSP/SAVEDATA/ULJS00293-P00` (8 KiB `SAVEDATA.BIN`, `PARAM.TXT`); a new run on that memory stick shows CONTINUE and loads the world map (about 2000 frames in). The Continue sequence needs two `circle` presses on the title (the first only opens the menu).
- **NDX v1.2: the first dungeon (forest south of Toltus), a fight inside it, Save.** Blind scripted walking on the 3D world map failed (the camera hides the player behind terrain). Played live instead: an SDL window on X11 driven with `xdotool` key presses and window screenshots (no poke, no cheat). From the loaded world map, Down walks over the pass and onto the dark forest tile; the screen changes to the 2D forest (Cless, then a Chester dialogue). Walking on, a random encounter starts (swirl, forest battle background, Cless and Chester against small flying enemies); it ends on the result screen (EXP, GALD, GRADE) and back in the forest; the field menu then shows Gald 106 and Encounters 1. **Save is greyed in the forest** (the game does not allow it there, as in the town; it is enabled on the world map), and no save point was found, so **save and Continue inside a dungeon: never tested**. Note: in a window run `--press` is overridden by the keyboard state each frame; use the keyboard (Return start, X circle, Z cross, S triangle, arrows).
- **NDX v0.04, "stuck on a dialogue line": game behaviour, not an engine bug.** The game polls `sceCtrlReadBufferPositive(buf, 1)` every second vblank and takes the latest sample (PPSSPP's `sceCtrl` does the same). `circle` held for 1 frame is missed (tried with phases 3000 and 3035); held 2, 3, 6 or 20 frames, the dialogue advances. Tapping with 1 frame never reaches the game; use a hold of at least 2 frames in `--press`. (`psprt` returns the current state for every sample of a `count > 1` read instead of the history: no game here uses it.)
- **FVE battle voices.** The voices are RIFF ATRAC3plus clips in `SV.PAK`, loaded per line and decoded with `sceAtrac*`. In the opening battle five clips (offsets 0x120000, 0x148000, 0x128000, 0x130000, 0x150000) were found in the recording by cross-correlation with the same clips decoded by `ffmpeg`: peak at the expected time, gain 0.82 (two clips panned: 0.8 left, 0.4 right), correlation 0.6 to 0.74 (the BGM is mixed under them, so a perfect match is not expected). Battle level -13 dB RMS, 0.02 % of samples clipped. Not listened to.
- **Sound "dropouts" in `wav_analyze.py` are not underruns.** The 21 zero runs per 0.6 s in the name entry are the game's own typed-character arpeggio (42 key-on/key-off pairs of short SAS notes): the tool counts any 5 ms run of zeros.
- **Real sound device.** `top_psp` prints at exit `sound: N underruns, X ms of silence after the start, Y ms dropped`. X11 window, PipeWire null sink, no `nice`, machine load about 20 (other work still running, 16 cores), 2700 frames each: FVE (logos, movie, title) 45.3 s, 59.6 frames per second, **0 underruns**; NDX v1.2 (logos, movie) 45.5 s, 59.3 frames per second, **0 underruns, 0 ms silence**. Under load 55 (`nice 5`) an NDX run had 18 underruns in 40 s (1.9 s of silence). A later 381 s window run left unattended while screenshots were taken had 122 underruns and 75 s of silence with 238 s dropped (the producer ran ahead of the device): cause not found (PipeWire null sink state or host contention), not reproduced under the controlled runs. The interactive 246 s NDX window run (dungeon, screenshots taken by `import` every second or two) had 9 underruns, 9.4 s of silence, 9.0 s dropped. Not measured on Windows.
- **Interpreted code in generated mode.** A `j`/`jr` to an import stub from interpreted code (the translation's patch code) ran the stub's bytes instead of the HLE function; fixed with a test (ps2recomp PR 48).

## Interactive headless play, sound pacing (this pass)

- **`top_psp --control`** (`psprt/include/psprt/control.hpp`): one command per line on stdin (`run N`, `press BUTTONS HOLD`, `shot`, `peek`, `poke`, `dump`, `hash`, `stats`, `quit`), one answer per line. `tools/psp_session.py` drives it from Python (`replay_args()` turns a session into `--press`/`--poke` arguments for a plain run, e.g. `--interpret` comparisons).
- **Sound underruns/drops: cause found and fixed (ps2recomp PR).** The window runner slept to a wall clock with `next += period` (a stall of the game thread was paid back by running flat out, the sound made meanwhile was thrown away) and the sound callback shared a mutex with the picture upload. Measured on Linux (SIGSTOP stalls of 2, 3 and 1 s in a 60 s FVE window run): old 5569 ms of sound dropped, new 0 dropped, 0 underruns; on Windows 11 (`ssh win`, clang-cl build): old 5669 ms dropped and 1 underrun, new 0 dropped (2 underruns of 70 ms at the start while the target queue grew from 60 to 100 ms). The device clock now paces the game through a lock-free queue (`pcm_queue.hpp`; model test `psprt_test_pcm_queue`). A 380 s unscripted FVE window run with a screenshot every 1.5 s gave 0 underruns with the old code too: the 122 underruns of the earlier run were not reproduced, the stall mechanism above is the demonstrated cause, not proven to be the one of that run. `tools/psp_soak.py` / `psp_soak.ps1` repeat the measurements.
- **Reached by play (no cheat), FVE:** new game to the first name entry, opening battle, time-travel credits, prologue, Toltus (random walk found the south gate, Tristan, tutorial), 3D world map, a forest, field battles with victory, field menu (特技 装備 アイテム 作戦 隊列 称号 料理 ステータス カスタム セーブ ロード), Save on the world map (writes `ULJS00079-00`). NDX v1.2: to the second name entry (frame 21 780 with `start` at 900). Not done: Continue loading (the title menu timing was still being probed), a dungeon with a save, shops, movies other than the opening, NDX v0.04 beyond 76 000 frames of play (no battle reached), in-dungeon save poke. No cheats were used.

## Checked in the second pass (GE against the hardware equations, dungeons, Save)

- **GE fog, lighting, stencil** were compared with PPSSPP's software renderer (its equations are checked against a PSP) and fixed in ps2recomp PR 54, each with a hand-computed test: the frame buffer alpha is the stencil and only the stencil operations write it; 5551/4444/565 stencil semantics; fog from the view z with the hardware's 8 bit factor; lights (attenuation with a non-positive denominator, spot cone axis, specular at N.L = 0, powered diffuse, lit alpha times scene ambient alpha). FVE world map before/after: about 500 pixels differ by at most 9 levels; the first 9000 frames of a new game differ in 6 frames.
- **FVE**: Continue from a save on the world map; walking found the forest dungeon and a random battle (voices not listened to); the inn and the Toltus general store are story scenes at this point of the game. In NDX v1.2 the same walk reaches the forest from Toltus. **Save is greyed by the game in towns and dungeons** (FVE verified); the flag that does it was not found (RAM diffs and `psp_session.ring` block rings did not isolate it), so Save inside a dungeon was not tested.
- `PspSession.ring()`, `only_in()`, `entered_from()` (code built with `psp-gen --trace-blocks`, `PSPRT_BLOCK_RING=1`) compare the basic blocks two scenes run.

## Checked in the third pass (block clock, generated code against the interpreter, Windows soak)

- **Generated code against `--interpret`: see "Differential check" above.** FVE 151 530 frames and NDX v1.2 184 627 frames (new game to a forest battle, played without cheat) give 0 different picture hashes and byte-identical `.wav` files. `tools/psp_equal.py` runs the comparison (`--wrap "flock /var/tmp/heavy.lock nice -n19"` to queue it; the replay is `{"frames": N, "args": [...]}`, `PspSession.replay_args()` makes the arguments); its test uses a stand-in program, no game data.
- **NDX v1.2 route (play, no cheat), frames of a session started at `start` 900:** title at 1 880 (`up`, `circle`), name entry at 3 900 (`cross`, `up`, `circle`, `circle` confirm; `circle` typed into the name field before that), `circle` every 80 frames to the opening scenes and Toltus (22 000), the second name entry at 25 400, free walking after about 26 600, the 3D world map after a random walk (70 000), the forest south of Toltus by walking `down` (fog stops growing in the GE counters), the Chester "boar" scene and a random encounter (swirl, forest background, Cless and Chester against small enemies) at 181 100, back in the forest after the result screens (184 100). A random walk on the world map can take a long time; `PspSession.stats()["triangles"]` per frame (about 8 in the 2D forest, above 150 in a battle) and `["fog"]` (grows on the 3D map only) tell the scenes apart without looking.
- **Windows soak.** `tools/psp_soak.ps1 -PressFile` takes one `FRAME:BUTTONS:HOLD` per line (here the first 21 000 frames of the two sessions above: title, name entries, opening battle, prologue and Toltus for NDX, to the opening battle for FVE), 21 000 frames in a window with the real sound device, Windows 11 (i7-6700K, `ssh win`, clang-cl cross build with the xwin sysroot, SDL2 static):

  | Run | Wall | Frames per second | Underruns | Silence after the start |
  |---|---|---|---|---|
  | FVE, `psprt` compiled with `/Od` (the state of main), first run | 350.9 s | 59.85 | 2 | 144 ms |
  | FVE, `/Od`, repeated an hour later | 744.5 s | 28.2 | 393 | 394 s |
  | NDX v1.2, `/Od` | not finished after 1 100 s (the script's limit) | below 19 | not read | not read |
  | FVE, optimised (ps2recomp PR 57) | 385.8 s and 382.2 s | 54.4 and 54.9 | 120 and 111 | 35.4 s and 31.8 s |
  | NDX v1.2, optimised | 434.6 s | 48.3 | 266 | 84.0 s |

  Cause found: clang-cl sets CMake's `MSVC`, so the `/Od` meant for the CL.exe crash applied to clang-cl builds and the GE rasteriser and the interpreter ran unoptimised. Fixed in ps2recomp PR 57 (3.3 times faster headless on the same machine: FVE 4 000 frames 175.9 s before, 52.6 s after; NDX 3 000 frames 188.7 s before, 54.9 s after; identical picture hashes before and after, and the hash of frame 4 000 equals the Linux build's). Correction: the "59 frames per second" of the Windows window runs and the soak numbers of the earlier passes came from the unoptimised build, and the first run's speed was not reproduced: the same unoptimised binary ran at 28 frames per second an hour later. The reason was not found (the CPU clock read 1.9 GHz when idle and 4.0 GHz after a run; Defender's process had used 3 000 s of CPU in total), so single runs on this machine are not comparable with each other.
  **Limit: on this machine (2015 CPU) the optimised player does not keep up with real time in the title, name entry and opening battle of either game** (about 55 and 48 frames per second; the game thread overruns the video frame in 36 % and 84 % of the frames; the sound queue then runs dry: 111 to 266 underruns, 32 to 84 s of silence in 380 to 430 s). The same 4 000 FVE frames take 27.9 s on the Linux build (machine shared with other jobs) and 52.6 s on this Windows machine headless. A faster CPU was not tried.

## Real-time work on the Windows machine (fourth pass)

- **Soak routes.** `tools/psp-soak-fve.press` and `tools/psp-soak-ndx.press` are the inputs of the 21 000-frame soak runs (one `FRAME:BUTTONS:HOLD` per line; input only). FVE: `start` 1700, `circle` 2000, `up` 3300, `circle` 3400, `cross` 3700, `up` 3800, `circle` 3900 and 4050, then `circle` held 6 frames every 80 frames from 4400 (opening battle, credits, Toltus). NDX v1.2: `start` 900, `circle` 1250, `down` 1700 1760 1820 1880, `circle` 1980, `up` 2300, `circle` 2350 and 2450, then `circle` held 6 frames every 70 frames from 2520. `psp_soak.py --press-file FILE` and `psp_soak.ps1 -PressFile FILE` take them; `psp_soak.ps1 -Env "PSPRT_GE_THREADS=0,PSPRT_PROFILE=1"` sets environment variables for the player only; the summary also lists the video frames of the first underruns and slow frames.
- **Where the time goes (FVE, Toltus field screen, about 26 ms per frame on the 6700K, `PSPRT_PROFILE=1`).** Sprites about 16 ms (many small tile sprites: per-pixel work), display-list interpretation about 6 ms, triangles 1.8 ms.
- **`-ffp-contract=off`.** GCC fuses `a + b * c` into an FMA on a CPU that has it; the GE rasteriser's float arithmetic then differs by one ulp from a build without FMA, and a sprite texel row moved (the Linux CI runner against the developer machine). `psprt` and its tests, and with it the generated game code, are compiled with `-ffp-contract=off` (ps2recomp PR 59, 60).
- **Slow frames on the Windows machine: the CPU clock, not the rasteriser (ps2recomp PR 61).** Per-frame stage times (`PSPRT_PROFILE=1 PSPRT_PROFILE_FRAMES=file.csv`) of a Windows run against the same frames on Linux showed frames of 5 ms taking 30 ms, and the CPU clock sampled at 800 MHz to 3.9 GHz: a core that sleeps half of every video frame in the pacing wait is clocked down. The pacing wait now spins on Windows with 4 or more hardware threads (`PSPRT_SPIN_WAIT=0` turns it off). Same machine, FVE soak route, 21 000 frames, windowed, real sound device: before 205 to 449 frames over 16.7 ms (longest 26 to 41 ms), 0 to 5 underruns; after 0 frames over 16.7 ms, longest 16.4 ms, mean 3.8 ms, 0 underruns (one run each of the final code; not a median of three).
- **Rasteriser (PR 61), output unchanged:** SIMD (SSE2) row kernel for the plain composite, division-free exact `mul255`, texel columns of scaled sprites once per sprite, stencil-test sprites and triangles without depth test/fog/logic op through the row compositor. FVE and NDX v1.2, 21 000 frames, picture hashes and WAV identical to main with 0, 2 and 4 worker threads and with `PSPRT_GE_SCALAR=1`. Linux per-frame cost, whole FVE route: sprites 1.61 to 0.96 ms, triangles 0.95 to 0.63 ms.
- **Real prepare flow on Windows** (release layout from `scripts/package.sh`, embeddable Python, `top prepare --bootstrap-toolchain`, llvm-mingw clang): FVE prepared in 176 s with `-O3 -DNDEBUG -ffp-contract=off` on both the game code and `psprt`. LTO and `-march` were not evaluated.

## Final verification pass: floating point exposure, Windows against Linux, generated code against the interpreter

**Corrections first.** (1) The earlier statements that the Windows `.wav` "differs from Linux in 30 / 53 of millions of samples by 1 LSB (floating point: the C runtime's math library is not glibc's)" described a real defect: the ATRAC3plus window and gain tables, the GE's light and mip-level arithmetic and the VFPU's `sin`/`cos`/`exp2`/`log2` came from the C library, which rounds differently on Windows. They no longer do (ps2recomp PR 62, ADR 0008); the numbers below are byte-identical. (2) The PlayStation MDEC colour conversion (`ps1rt`) was never compiled with `-ffp-contract=off`: on a build for a CPU with FMA 16 of the 262 144 chroma pairs a macroblock can carry gave another colour. No shipped player was affected (the portable flows target baseline x86-64), but the exposure was real; fixed and tested.

**Audit (ps2recomp PR 62).** Every float or double that reaches a picture, a sound or game state in `ps1rt` and `psprt`:

| Where | Exposure | Now |
| --- | --- | --- |
| MDEC colour conversion, IDCT table | float products and sum (FMA); table from `cos` | products read from tables so no sum has a product to fuse with; literal IDCT table |
| SPU, GPU, GTE, CD-ROM (`ps1rt`) | integer | unchanged; hashed by `ps1rt_test_fp_golden` |
| GE rasteriser, lighting, fog, mip level | float (FMA), `pow`, `log2` | `-ffp-contract=off`; `detmath` instead of the C library |
| VFPU, FPU ops (also inlined in the generated game code) | float (FMA), `sin cos exp2 log2 asin` | same |
| ATRAC3plus (IMDCT, gain control, tones, polyphase filter, tables) | float (FMA), `sin cos exp2 pow` | same |
| H.264, SAS, mixer, sceMpeg, PSMF | integer | unchanged; H.264 has fixed-hash streams |
| Frame pacing, profile, runner | `double` of wall-clock times | no effect on output |

`-ffp-contract=off` is a PUBLIC option of `ps1rt` and `psprt`, so it reaches the game code through `target_link_libraries`; `psp/CMakeLists.txt` and `ps1/CMakeLists.txt` here stop the configuration against an engine without it, and `-ffast-math` and friends in `CMAKE_CXX_FLAGS` stop the engine's. `top prepare` passes nothing extra: the flag comes from the engine target. Checked by configuring the game-code build against the generated FVE and PS1 code (Linux, gcc): the compile line of a game source carries `-O3 -ffp-contract=off`. Not covered: the PS2 runtime (`ps2rt`).

The regression test is fixed hashes of synthetic work (`ps1rt_test_fp_golden`: every MDEC chroma pair, random MDEC streams, SPU voices with reverb; `psprt_test_fp_golden`: detmath, ATRAC3plus channel units, VFPU; the GE sweep `psprt_test_ge_golden`, the lighting sweep of `psprt_test_ge_raster`, the H.264 streams). ps2recomp CI runs the whole suite in a default build and with `-march=x86-64-v3 -mfma` (gcc and clang). With the contraction flag removed, the FMA build fails the ATRAC3plus, VFPU, GE and (with the old code) MDEC hashes; with it, all pass.

**Windows against Linux, headless (`tools/hashlog.ps1`; picture hash of every frame and the `.wav`).** Windows 11 (i7-6700K, `ssh win`), two players per game: the one the real flow builds (release layout of `scripts/package.sh` with the python.org embeddable Python, `top prepare --bootstrap-toolchain`, llvm-mingw clang, SDL2 static; FVE 171 s, NDX v1.2 182 s) and a clang-cl cross build (xwin sysroot). Linux: the player of `top prepare` on Linux (gcc). Input: `tools/psp-soak-fve.press`, `tools/psp-soak-ndx.press` (title, name entries, opening battle, credits, prologue, Toltus) and `tools/ps1-soak.press` (retail PlayStation: movie skip, name entry, opening battle, credits, prologue, Toltus; no cheats, no pokes).

| Game | Frames | Windows llvm-mingw | Windows clang-cl | Against Linux |
| --- | --- | --- | --- | --- |
| FVE | 4 000 and 21 000 | hash log and `.wav` | hash log and `.wav` | all 8 files identical (the 21 000-frame `.wav` is 61.8 MB) |
| NDX v1.2 | 4 000 and 21 000 | same | same | identical |
| PS1 retail | 4 000 and 22 000 | same, memory card included | same | identical |

Nothing differed, so nothing was fixed in this part. The 4 000-frame logs are the whole run (frame 4 000 is the last line); the 21 000-frame runs are the replays.

**Generated code against `--interpret`, after the performance work (`tools/psp_equal.py`, same press files, 21 000 frames each): FVE and NDX v1.2: 0 picture hashes differ, `.wav` byte-identical (61.8 MB each).** Both routes contain the opening battle against Dhaos. These are 21 000 frames, not the 151 530 and 184 627 of the earlier route, which was not kept as a file.

## Final pass, part 2: Windows soaks of the real prepare-flow player, the pacing spin, LTO and `-march`

Machine: Windows 11, i7-6700K (4 cores, 8 threads), `ssh win`, the console desktop through `tools/win_console.ps1`, active power plan "Atlas" (an aggressive custom plan). Players built by the real flow (release layout, embeddable Python, `top prepare --bootstrap-toolchain`, llvm-mingw; the flag `-O3 -ffp-contract=off` is on the compile line of a game source, read with `ninja -t commands`). 21 000 frames (PS1 22 000) in a window with the real sound device, `tools/psp_soak.ps1` with the press files. **The machine is shared with other jobs (a build of another project ran on it part of the time): every number here is a single machine state, not a guarantee.**

| Run (3 each) | frames per second | underruns (silence) | game-thread frames over 16.7 ms (longest) | CPU of one core | CPU clock samples under 2 GHz |
| --- | --- | --- | --- | --- | --- |
| FVE | 59.89, 59.90, 59.90 (median 59.90) | 0, 1 (23 ms), 0 | 93, 153, 150 (median 150; 41 to 52 ms) | 31, 64, 63 % | 149, 40, 27 of ~170 |
| NDX v1.2 | 59.89 ×3 | 2 (46 ms), 1 (36 ms), 1 (25 ms) (median 1) | 260, 299, 266 (median 266; 58 to 74 ms) | 59, 60, 59 % | 30, 25, 35 |
| PS1 retail | 60.00 ×3 | not reported by `top_ps1` | not reported | 31, 31, 40 % | 28, 28, 33 |

All real time; no silence beyond the start; 0.7 % (FVE) and 1.3 % (NDX) of the frames take longer than a video frame, the sound queue absorbs them.

**Pacing spin (ps2recomp PR 63).** The spin-wait of PR 61 kept a core busy for the whole wait. One FVE run each:

| Pacing | CPU of one core | frames over 16.7 ms | underruns | clock under 2 GHz |
| --- | --- | --- | --- | --- |
| spin the whole wait (before) | 121 % | 2 | 0 | 1 of 173 |
| last 1.5 ms (new default, `PSPRT_SPIN_US`) | 61 % | 95 | 0 | 28 of 171 |
| last 4 ms | 60 % | 36 | 1 | 13 of 172 |
| no spin (`PSPRT_SPIN_WAIT=0`) | 64 % | 206 | 0 | 55 of 171 (median 2.9 GHz) |

So the old spin cost a second core and bought 0 instead of 95 to 150 slow frames; both are real time, so the default is bounded (the owner's request) and `PSPRT_SPIN_US=50000` restores the old behaviour.

**CPU clock and power plans (FVE, 21 000 frames, one run each).** Balanced: 59.90 fps, 1 underrun (9 ms), 92 slow frames (bounded) / 0 underruns, 2 slow frames and 121 % CPU (full spin). **Power saver: the clock stays at 800 to 1 000 MHz whatever the spin: 50.6 fps (bounded) and 51.3 fps (full), 227 and 209 underruns, 63 s and 58 s of silence in 415 s, 16 000 slow frames. Not real time**: on this 2015 CPU a laptop on its power-saver plan, or any machine pinned to a fifth of its clock, cannot run the game. A newer or low-power CPU at its normal clock was not tried.

**LTO and `-march=x86-64-v2` (FVE, llvm-mingw, game code and engine, `-j4`).** Neither is used: speed gain under 10 % and the shared machine could not time the builds reliably (109 s base, 149 s v2, 164 s ThinLTO, 110 s both). Headless 21 000 frames: base 81.8 s; v2 126.3 s and ThinLTO 95.9 s (measured while another job ran, so not a speed-up; no variant was faster than the base in any run). Picture hashes and `.wav` of all measured variants equal the base's. The generated code is big and branchy, and v2 only adds SSE4.2/POPCNT. Defaults kept; `-march=native` was not tried (never).

## Gap pass: movies, FVE shop and battle, debug room cheats (`PspGaps2`)

Every line says whether a cheat was used. Confirmed by the owner: none.

- **Correction (speed).** An older note gives about 115 frames per second headless with the GE as the cost. `--control` sessions without a picture to rasterise ran 21 000 frames in about 30 s (about 700 frames per second); 115 only fits runs that rasterise every picture.
- **Movies against FFmpeg (`psp-movie-audio --y4m`, ps2recomp PR 79).** All five PMF files (the same five on every NDX image): TOP_OP 3864 pictures, TOP_ED 6616, EV_A 1333, EV_B 1634, EV_C 1117. Video decoded by `psprt` is bit-identical to FFmpeg's for all five (no missing pictures, no time stamps going backwards). Audio: at most 1 LSB apart, 99.89 to 99.97 % of samples identical, SNR 104.6 to 107.4 dB.
- **Movies through the game's own `sceMpeg` path (FVE, headless, cheat).** The movie path string in RAM (`DATA/MOVIE/TOP_OP.PMF` at `0x0896dd58`) was rewritten every second frame from boot to TOP_ED, TOP_EV_A, TOP_EV_B and TOP_EV_C; the game's opening routine then opened that file (`PSPRT_TRACE_IO`) and played it. Frames looked at: EV_A (dragons over a plain), EV_B (a ring, a shrine, dragons), EV_C (a town, a light, a ruined town), TOP_ED (a narrow picture strip on black: the FFmpeg frame is the same, the credits text is the game's overlay and does not appear because the credits routine was not run). Sound is present from the first movie frame to the end in all four recordings (about -16 to -28 dB per second). TOP_OP played at boot without any cheat, frames looked at (logos, Mint, forest, title, then the film). Not done: reaching them by a story event or the NDX event pads.
- **FVE shop (no cheat).** Toltus weapon shop 「武器屋『ティーゼル』」 (door at the east end of the plaza). Menu 買う 売る 装備 店を出る with Gald 100. Buying a Long Sword (140) gave 「ガルドが足りません」; buying セルフボウ・S (50) left Gald 50 and one in stock; selling an Apple Gel (30 shown, 25 for the bow) raised Gald from 50 to 80 and the count from 2 to 1. Save from the world map menu (10th entry) wrote `ULJS00079-00`; Continue loaded the world map.
- **FVE battle (cheat: `fve_party`, `fve_unlock_all`, Gald/TP pokes).** Techniques are assigned in the field menu: 特技, character, then on the 4-direction slots: `circle` in the slot column opens the list, `circle` on a technique assigns it to the slot the hand is on (the slot labels show only for the slot with the hand). In battle `cross` used slot 1 (banner 鳳凰天駆, flames), `cross` plus `down` the lower slot (banner 秋沙雨); `triangle` opens the pause menu, `circle` attacks. A chain 鳳凰天駆 then 秋沙雨 at 14 to 40 frames apart showed both banners but **no ougi banner** (奥義・鳳凰千裂破 is "鳳凰天駆 and 秋沙雨 combined" by its description): the ougi cast was **not confirmed**. The AI party members cast long spells (Black Hole, Big Bang) that freeze Cless; set their TP to 0 (`RECORDS + 0xa0*(id-1) + 6`) to fight alone.
- **FVE battle sound.** A 526 s recording (world map, battles, menus) is non-silent every second but the movie/boot start and one menu second, peaks at 0 dB on spells. Voice timing against events and a reference were **not** checked (PPSSPP is not installed).
- **NDX v1.2 debug room (cheat, `tools/psp_cheats.py`).** `ndx_debug_room_writes()` holds the halfword `0x09089AAC` = 5 (next map = Debug Room) and the byte `0x0908A0A4` = 1 (Full Debug Mode); walking through a door while they are written loads the Debug Map. Green MAP pads warp, blue EVENT pads (five by five, four events each, `circle` on a pad opens the list after about 90 frames) start events, an orange room has SHOP pads, `L` opens STAGE / GROUP (a debug battle starter). Seen: the room, the pads, the event list "Arsia 1 (Past)" to "4".
- **Not done in this pass:** NDX first dungeon to the boss, shop and dungeon save with Continue; v1.1 EN boot; v0.04 beyond 76 000 frames; Windows window runs.
