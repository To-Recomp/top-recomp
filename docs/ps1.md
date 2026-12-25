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

The patched image carries a different executable (`SLPS_017.70` differs from the retail one in 73 085 bytes) and patched code entries of `DAT/DATA.BIN` (same indexes and load addresses, other bytes), so it has its own generated code: `config/ps1-jp-en-az.cfg` lists the same `packed_overlay` entries as the retail profile and `top prepare` picks it from the image. The patch's libpad only accepts a digital pad (id 0x41), which `ps1rt` answers.

## What was verified

Retail disc, headless, scripted input (`tools/ps1_session.py`), pictures looked at:

- Namco logo, opening movie, title, name entry, the opening battle, the prologue and Toltus, as before.
- **Memory card.** In Toltus the menu entry Save is greyed by the game itself (the field menu disables it unless a flag of the map script, bit 1 of the byte at `0x80088727`, is set; the world map does not grey it). With that flag poked, Save writes one block `BISLPSP01770.TOP.A` on a scratch card (`--memcard-a`), "データをセーブしました" is shown; the same session on a fresh card gives byte-identical card images; saving again over it changes only the play-time bytes and the checksum; a card that `ps1rt` formatted through the game's own Format screen takes the save the same way. Restarting with that card, Continue lists the slot (0:08, Cress and Chester), loads and shows Toltus with the area banner. Without a card the title's Continue cannot be selected and Save says "メモリーカードがありません"; an unformatted card gives "フォーマットされていません", Continue refuses and Save offers the format; a card with a damaged save reports "データが破壊されています".
- **Beyond Toltus** (cheat: `tools/ps1_savepatch.py` sets the map of a scratch save, so the session starts on the world map, maps 1/2/3/5, instead of walking there; the exit of Toltus was not found by scripted walking): world map with its minimap, a random battle against Anacondas (several turns: sword attacks, a skill, healing spells), the result screen and the way back to the world map, and 90 maps loaded one after the other (villages, houses, forest, castle, ship) as a smoke test. The game menu (items, equip, status, Save) opens in all of them.
- **Audio.** The per-frame audio hash is not silence in every 1500-frame window from the title on, in the battle and on the world map, and the windows differ from each other.
- **Generated vs interpreter.** Both engines now charge a whole block when control enters it (`ps2recomp` ADR 0006), so they agree by construction. Retail, 55 000 frames from boot (name entry, opening battle, credits, prologue, Toltus, Chester's name, walking out of Toltus, the forest and world map, several random battles, a save through the memory card): 0 pictures, 0 audio blocks, 0 cycles differ in any frame, and the two memory cards are byte identical. 12 000 frames of the same session: the same. (Before the change: 2 pictures and 3 285 audio blocks over 12 100 frames.) Speed headless, generated code: 55 000 frames in about 56 s without picture hashing (about 1 000 frames per second); the interpreter runs at about 560.
- **Windows.** `top_ps1.exe` cross built with clang-cl against the xwin sysroot (`~/.cache/cargo-xwin`), run under wine: pictures and audio hashes of the 3000-frame title session and of the 12 100-frame world-map and battle session equal the Linux build frame for frame.

## Window, sound and controller (X11 window, `tools/frontend_check.py`, `tools/wav_analyze.py`)

- **Window.** 960x720 by default; resized to 1400x500 and 500x700 the picture keeps its shape (bars). 60.03 frames per second over 31 s (`window closed after 1875 frames (31.23 s, ...)`), exit status 0 when the window is closed by the window manager.
- **Input.** Keyboard (Return x4 skips the movie to the menu, Down/Down/Up moves the cursor NEW GAME, CONTINUE, CUSTOM, CONTINUE) and a virtual Xbox 360 pad (start, down, up reach the game: the pad word seen by the front end changes as pressed; the menu follows).
- **Sound.** Recorded with SDL's disk driver and with `--wav`: movie, title, name entry, opening battle and credits are not silent (per-second RMS -15 to -30 dB in music, peaks -4 dB, no clipping, left/right within 0.4 dB, no dropouts in the movie). The XA soundtrack of the opening movie against `ffmpeg -f psxstr` (adpcm_xa) resampled to 44.1 kHz: correlation 0.989 to 0.999 in 2 s windows over 20 s, constant lag (no drift), gain 0.656 (the game's CD volume). `ps1rt_test_spu` and the other 20 `ps1rt`/`psprt` unit tests pass.
- **English patch (Absolute Zero v1), `RELEASE=ps1-jp-en-az`, window.** The keyboard (digital pad) answers the preference screen (Right, X), then the patch notice and the opening movie play; only that far was looked at.
- **Windows.** `top_ps1.exe` (clang-cl, xwin sysroot, SDL2 static) under wine: 2500 frames of picture, audio, cycle and register hashes and the 1600-frame `.wav` are byte-identical to Linux; in a wine virtual desktop the window shows the opening movie.

## States for scripted sessions (`serve`)

A file save state of generated code would have to hold the native call stack, which it cannot; `top_ps1 --serve SOCKET:FRAME` keeps the process instead. It runs the session up to FRAME, listens on a Unix socket (POSIX hosts), and every client run (`tools/ps1_session.py run --server SOCKET --script ... [--card CARD] [--frames N] [--hash]`) continues from that machine in a forked child, so a state that took a long script to reach (the title, Toltus with control, a dungeon) costs about two seconds instead of a replay from boot. Two runs from one server give identical picture, audio and card hashes. Frame numbers stay absolute and scripted events of FRAME itself and before are not replayed; `--card` swaps the memory card before the continued run (a title server needs a card that holds a save when it starts, otherwise the title greys Continue). `ps1_session.py serve GAME --disc D --script S --socket SOCK --at FRAME` starts one; `run --server SOCK --stop` ends it.

## Verified later (retail JP and English patch, cheats marked)

- **Soak (play + random pad fuzz, started from a cheat card on forest/swamp maps 242 and 246):** 300 000 frames each on the retail disc and the English patch, generated code against `--interpret`: 0 pictures, 0 audio blocks, 0 cycles differ and the cards are byte identical; 80 665 and 63 642 distinct pictures; no hang or crash.
- **Cheat, cards:** a card with a corrupted save block shows "データが破損されています", an all-zero card "メモリーカードがフォーマットされていません" (Continue); saving to slot 3 of card A writes a second file `BISLPSP01770.TOP.C`, and saving with the Slot 2 tab writes card B and leaves card A unchanged.
- **Soft reset:** Start+Select+L1+R1 does nothing in Toltus; the six-button combination Start+Select+L1+L2+R1+R2 returns to the title ("PRESS BUTTON"), as the game itself implements it.
- **Cheat, movies:** the disc holds five STR movies (the offsets and lengths in sectors sit in a table at `0x8004636c` of the executable: 0/19341, 19341/33037, 52378/6737, 59115/8259, 67374/5666). Poking the first pair before the opening movie plays the others; their sound against `ffmpeg -f psxstr` correlates at 0.98 to 0.999 in every window with a constant lag.
- **Soak, English patch, 310 000 frames from a cheat card (`tools/ps1_soak.py`, session `tools/ps1-soak-en.session`):** generated code and `--interpret` run the same session in parallel: 0 pictures, 0 audio blocks and 0 cycle counts differ, the two memory cards are byte identical, 90 840 distinct pictures, 305 577 audio blocks that are not silence; generated 350 s, interpreter 537 s. The contact sheet (a picture every 20 000 frames) was looked at: name entry, Abilities, Strategy, Equipment, Cooking, Formation, the main menu with the play time, a battle with its replacement dialog; it never sat on one screen.
- **Cheat, techniques:** in the English patch the learned-technique list of a character is the byte list at +0x40 of its 0x280-byte record (`0x80086ef8` Cless, `0x80087178` the second member); writing ids 1..24 fills the Abilities screen (Kogahazan, Shukiho, Majin Hienkyaku, ...) and the battle ring menu (Abilities, attack, guard, items) opens and shows the same screen from the HUD. Enemy technique effects (beam, additive-blend explosions) draw correctly.

## English patch route facts (scripted sessions)

- Name entry: cross moves the cursor to Confirm, then circle, circle (as on the retail disc).
- The Save confirmation dialog defaults to **No**: press up before circle.
- Battle result screens: circle every 30 frames advances them; every 60 frames stalls.
- Party stats in RAM (battle): attack is the word at `0x80138e50` and defence the word at `0x80138e54`; `0x80138e3e` is **not** attack. Poking these wins battles (cheat).
- Verified in the English patch on the native generated build: new game to Toltus, Save, a won battle and its result screen, game over then Continue, a save inside a dungeon, power cycle and Continue.

## Cheat recipes (scratch cards and RAM only)

- **Map id.** `tools/ps1_savepatch.py SRC.mcd DST.mcd MAP_ID` writes the map as a 16-bit little-endian value at +0x11d8 and +0x1748 of the save block (it was one byte before, which reached maps 0..255 only). Ids 0..625 are maps; 626 and above load garbage, and the tool refuses them.
- **Forcing a battle.** The encounter code at `0x8008ff00` calls the battle start `0x80092ce8`; the formation id is the halfword at `0x80087ad8` (and `0x80087ada`). Ids 1-51, 95, 103-105, 107 and 108 start a battle. In a session: `poke FRAME 0x80087ad8 ID 2` on a field map, then walk one step. The menu entry Save is enabled on maps where it is greyed by poking bit 1 of the byte at `0x80088727`.

## Windows window mode, release archive v0.1.3 (`ssh win`, `tools/ps1_window.ps1`)

Windows 11, i7-6700K, console desktop through `tools/win_console.ps1`; the archive's own `top prepare --bootstrap-toolchain` built both players (English patch 2 min 40 s, retail 2 min 32 s, toolchain download included in the first). Tools and sessions of this branch were copied on top of the archive's `tools/`.

- **Headless against Linux** (`ps1_window.ps1 -Headless`, sessions `tools/ps1-window-*.session`, 22 000 to 26 000 frames): the picture hash log, the `.wav` and the memory card are byte identical to the Linux build in all four runs of the first version of the sessions, before the preference keys and the picture lines were added to them (English save run, English Continue run, retail save run with the Toltus cheat, retail Continue run). Speed headless 320 to 440 frames per second.
- **Window, English patch, three runs of 22 000 frames** (save run: Continue from a world-map card, walk, menu, Save into slot 2; two Continue runs from that card): 59.96 to 59.98 frames per second over 366.8 s; CPU of the player 98 s, 129 s and 134 s (27 %, 35 %, 36 % of one core; a machine with a power plan of its own, the spread between identical runs was 26 to 56 % in other runs); a real save in the window ("Save data in this location?" Yes, slot 2 shown with 0:07 and both party members); the card changed; the Continue runs list slot 2 and restore the cave field at the same spot, "Continue" screenshot and field picture looked at. Sound recorded with `--wav` in the window: no clipping, left/right within 0.2 dB, 18 short dropouts in one second (72.0 to 73.0 s: the movie to title transition; the headless recording has one there), none elsewhere in 366 s.
- **Window, retail disc, three runs** (26 000 / 22 000 / 22 000 frames): 59.97 to 59.98 frames per second, CPU 94 to 186 s (26 to 47 %). **The scripted route did not reach the save in the window**: the retail sessions are timed to the frame (title at 950, menu entry at 1000), and keys sent in real time arrive some tens of frames off, so the retail window runs stayed in name entry. The retail save and Continue were verified headless only (card changed, Continue restored Toltus, Windows headless identical). The windowed retail runs give frame rate, CPU and sound only (no clipping, no dropouts beyond the movie's).
- **Scripted `--press` in a window is unreliable** (found by a first set of six runs whose English save never happened): the window thread feeds the pad from the keyboard every frame and overwrites what `--press` set (runner comment: "a window feeds the pad itself"); the first runs sat on the preference screen. `ps1_window.ps1 -Keyboard` therefore sends the presses as real key presses (SendInput) on the wall clock. The English preference screen needs Right, circle in the window; cross alone is not enough there (headless, cross at frame 3500 is enough).
- **Sound and underruns:** `top_ps1` has no underrun counter (the SDL callback renders the SPU); the check is the recording above and the wall clock (60.0 frames per second over 366 s, no stalls in the log). Window `.wav` files are not frame exact against the headless ones (the callback decides which samples are recorded), so they are compared by analysis, not by hash.

## Story bosses and movies (attempts, not results)

- **Formation sweep** (`0x80087ad8`, ids 1-51, 95, 103-105, 107, 108, pictures looked at): the names are ordinary enemies, plus Mayer (107), Orcrot (105), Bone Knight (103, 104), Vulture (108). Whether any of them is a story boss was not established.
- **Mayer (107)** with party HP, attack (`0x80138e50`) and defence (`0x80138e54`) poked to 999 every 6 frames for 60 000 frames: Cless's hits stayed at 44 or 45 damage, the battle did not end. The enemy slot at `0x80139704` (word 3000 at +0 and +8) poked to 1 changed nothing visible; the enemy HP field was not found (words that drop monotonically in the battle sit at `0x80178958`/`0x80178960` and `0x80088ab0`/`0x80088b30`; poking them did nothing visible). No result screen was captured for a boss. Attack and defence at those addresses do not raise the damage against Mayer.
- **Movies 2 to 5 through a real script path:** not reached. All 626 maps (savepatch cards) were loaded and scanned for the script opcode word `0x8073` in RAM at 0x80100000-0x801fffff: the word occurs in every map (code and data share its bytes), so the scan cannot tell scripts from noise without the script format, and no map started a movie while loading. The movie table row at `0x800b77e4` stayed 0 for 5000 frames including the opening movie, so it is not a state word of the playing movie.

## Not verified

- A battle with the player choosing spells from the battle menu in the English patch (battles were fought with the default attack), a dungeon beyond the first forest field, and a save inside a town.
- A real DualShock (only a virtual Xbox 360 pad through `/dev/uinput` was used), sound by ear (the sound was recorded and measured, never listened to), a real sound device (SDL's disk audio driver was used), CD-DA, mini-games, a real Windows pad, closing the window right after an in-game save (the close and the two-second flush paths are read from code and the unit-tested `Sio::flush`, not exercised with a save).

## Longer sessions (retail and English patch)

Scripted with `tools/ps1_session.py` (sessions are frame exact: the opening battle and the dialogues are confirmed with **circle**, cancel is cross; on the name entry cross moves the cursor to Confirm, then circle, circle).

- **Retail, no poke.** Boot, name entry, opening battle, credits, prologue, Chester's name entry, walking from the house through the gate of Toltus onto the world map (all by pad input), the world map, a forest field, several random battles (bears, owls, goblins; result screen "11 EXP 20 GALD"), re-entering Toltus from the world map. The menu's Save works **on the world map** without touching `0x80088727` ("データをセーブしました", slot 1, 0:14, Lv 2, 3 encounters, Gald 153); power cycle (a new process on the same card), title, Continue, slot 1, "ロードしてよろしいですか" > Yes: the world map at the same spot, the menu shows the same HP, Gald, encounters. A save point **inside** Toltus does not exist: the game greys Save there by itself (map flag), so the poke documented above remains the only way to save in a town; the world map is where the game allows saving.
- **English patch (Absolute Zero v1).** Preference screen, patch notice, movie, title, name entry (Cless), opening battle ("Come forth, thunder of the gods!"), credits, prologue ("Since then... Over ten years have passed..."), Toltus dialogues (Tristan, Miguel, Chester, Maria), Chester's name entry, the walk out of Toltus, tutorial boxes, world map, forest battles (Owl, Dingo, Chicken), the English menu (Abilities, Equipment, Items, Strategy, Formation, Titles, Cooking, Status, Customize, Save), Save on the world map ("Data was saved."), power cycle, Continue ("Is this the data you wish to load?"): same state restored. Names of the party members are shown as `??????` in the Dhaos battle, as the retail game shows placeholders there. No engine or generator bug was found in this session; the generated code for the patch has 2 invalid words reached (data the analysis took for code).
- **Opening movie, sound against picture** (`tools/ps1_avsync.py`, ffmpeg `-f psxstr` as reference; picture resolution one frame, 16.7 ms): the reference XA sound matches the recording at 0.99 normalised correlation in every 3 s window of the 129 s movie, and starts at the same emulated time (5.1293 s) in all of them: no drift (spread 0.0 ms). The picture is displayed 104.7 ms (median; 72.6 to 133.9 ms) after its last sector against the same delay for the sound, with a drift of 0.2 ms per minute, over 1 850 pictures matched. Against the stream's nominal 15 frames per second the picture falls behind by 69 ms per minute: the disc carries 10.011 sectors per picture (14.98 pictures per second), and the game displays on 4 vertical blanks of a 59.83 Hz 240-line frame (14.96 per second). There was no hardware to compare with: these are the emulator's numbers.
