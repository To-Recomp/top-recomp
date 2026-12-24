# GBA release (`gba-eu`, AN8P)

The GBA port runs on the Game Boy Advance engine of `nds-core`: the ARM7TDMI interpreter shared with the DS ARM7, a GBA bus (memory map, IRQ, timers, DMA, EEPROM/SRAM saves), PPU, APU, BIOS HLE, and the `nds-lift` lifter with a GBA target. This repository holds only the game side: `gba/` (build script and player binary), `config/`.

## Build and run

Player: `scripts/top prepare <rom.gba>` builds `top-gba` with the blocks named by `config/gba-eu.cover` lifted from your ROM (without a Rust toolchain it installs the bundled interpreter-only player), `scripts/top run <rom.gba>` plays it with the save in the data folder (`docs/product.md`). By hand:

```sh
TOP_GBA_ROM="/path/to/Tales of Phantasia (Europe) (En,Fr,De,Es,It).gba" CARGO_TARGET_DIR=/var/tmp/top-target nice -n 19 cargo build --release -j4 -p top-gba
# or: echo 'gba_rom = "/path/to/....gba"' > config/local.toml
/var/tmp/top-target/release/top-gba "<rom>.gba"                       # window: arrows, Z=A, X=B, A=L, S=R, Enter=Start, Backspace=Select; saves to <rom>.sav
/var/tmp/top-target/release/top-gba "<rom>.gba" --headless --frames 3000 --script keys.txt --dump-every 150 --dump-dir out --wav out.wav --stats
```

`build.rs` lifts the player's ROM (`nds-lift`'s GBA generator, as a library) into `OUT_DIR`; nothing generated is committed. Which blocks: only those whose entry address a scripted interpreter run executed (`config/gba-eu.cover`, `TOP_GBA_COVER=file` replaces it, `TOP_GBA_COVER=all` lifts every discovered block: 494 139 blocks, 149 MB of Rust, about 30 GB of memory in `rustc`, not something to do). Without a ROM, or with a ROM that differs from the one lifted (other dump, translation: every 4 KiB ROM page is keyed by its FNV-1a hash), the build still works and the player runs on the interpreter, so it stays correct. `--interp` forces the interpreter. `TOP_GBA_MAX_BLOCKS=N` lifts only the first N blocks. `--stats` prints fps and how much of the run was lifted.

Input script: one `frame keys_hex` per line (hardware key bits: A=1 B=2 Select=4 Start=8 Right=0x10 Left=0x20 Up=0x40 Down=0x80 R=0x100 L=0x200); the mask holds until the next line, `#` starts a comment. `tools/gba_scripts.py DIR` writes the scripts used below.

## Playing: window, controls, sound, saves

```sh
top-gba "<rom>.gba"                       # window, 4x (960x640), sound, keyboard and gamepad
top-gba "<rom>.gba" --scale 3 --fullscreen --no-audio --stats
```

| | |
| --- | --- |
| Keyboard | arrows = D-pad, Z = A, X = B, A = L, S = R, Enter = Start, Backspace or Right Shift = Select |
| Gamepad (any pad the OS reports: Xbox, PlayStation, Switch, generic evdev/XInput) | D-pad or left stick = D-pad; right button = A, bottom = B; shoulders = L/R; Start/Select |
| Window | F11 or Alt+Enter: fullscreen on/off; resizing scales the picture by the largest whole factor that fits, centred (no smoothing); closing the window quits; Tab held = 4x speed (silent) |
| Options | `--scale N` (initial size), `--fullscreen`, `--no-audio`, `--speed X` (1 = real time, 0 = as fast as possible, no sound), `--stats` (every 2 s: fps, longest frame interval, audio queue, underruns), `--save FILE`, `--interp` |
| Save | the EEPROM goes to `<rom>.sav` next to the ROM (`Tales of Phantasia (Europe) (En,Fr,De,Es,It).sav`), 8 KiB, written within the frame the game writes it, read at start; `--save FILE` chooses another file |
| Config file | none at run time: everything is a command-line option. `config/local.toml` (`gba_rom = ...`) or `TOP_GBA_ROM` only tell the *build* which ROM to lift |

Windows (`top-gba.exe`) takes the same options; the gamepad goes through XInput/Windows.Gaming.Input (gilrs), sound through WASAPI (cpal).

**Pacing and sound.** A timer at 59.7275 Hz (16 777 216 / 280 896), no busy loop (about 15 % of one core while playing on the loaded test machine; no vsync switch). The APU makes 32 768 Hz stereo, 548.6 samples a frame (checked: 548.57 over 3 000 frames); the player keeps the queue near 60 ms by changing the resampling ratio by at most 0.5 % instead of dropping or repeating audio, and pre-fills it before the first sample. `--stats` shows queue, underruns and dropped frames; latency = queue (30-90 ms seen) + device period (25 ms on PipeWire).

`--window` opens the window even with `--script`, `--frames`, `--wav` or `--poke`: the script replaces keyboard and pad, `--frames N` closes the window after N frames, `--wav FILE` records exactly the samples handed to the sound device (equal to the headless WAV of the same script), `--save` must be given to touch a save. `--window` excludes `--headless`, `--coverage`, `--hash-log`, `--slice-log`, `--verify`.

### Window acceptance (`tools/window_test.py`)

`tools/window_test.py gba PLAYER ROM WORK_DIR` (X11 / XWayland, a virtual Xbox-style pad through `/dev/uinput`, a PipeWire null sink; `--only window,audio,save,wine`). Results on the Linux desktop (loaded machine, `top-gba` release, lifted):

- Window: opens at 960x640; 59.722 Hz mean over 10 x 2 s (min 59.67, max 59.82); 16 % of one core; no underrun, no dropped audio; Down/Up by keyboard, by pad D-pad and by pad stick each move the language-menu cursor; resize to 520x350 gives factor 2, F11 gives 3440x1440 (factor 9), F11 again restores; the picture is pixel-identical at each size; closing exits 0, no panic.
- Audio (2 400 frames of language menu, intro and its music, 40 s): lifted, `--interp` and the window give the same audio hash and the window's WAV equals the headless WAV; the device capture has spectrogram correlation 0.996-0.999 per 5 s slice against the source, level ratio 0.999-1.000, dominant frequencies 110, 239, 1316, 330 and 220 Hz in both, no dropout, no click, lag against emulated time within 2 ms.
- Save: the scripted journey in the window (35 112 frames at unlimited speed) saves Data 1 into the 8 KiB `.sav`, closing the window exits 0, a second window run picks Continue and shows the loaded world map (equal to the headless Continue), file untouched.
- Windows build under wine: see below.

## The cover file

`config/gba-eu.cover` holds runs of executed instruction addresses (`first last a|t`, ARM or Thumb, hex; ROM and IWRAM) and `ram ADDR LEN ROMADDR` windows: addresses only, no game bytes. It is committed, like the SFC seeds (`config/sfc-jp.seeds`, ADR 0003), and is specific to the `gba-eu` dump. It can only name code the harvest scripts reached; everything else runs on the interpreter.

```sh
tools/gba_harvest.sh /var/tmp/top-target/release/top-gba "<rom>.gba" /var/tmp/gba-harvest   # about 6 minutes, never writes next to the ROM
cp /var/tmp/gba-harvest/new.cover config/gba-eu.cover                                       # the union of the committed file and what the runs reached; then rebuild
scripts/top prepare --harvest "<rom>.gba"                                                  # both steps and the rebuild in one go (development tree, Linux)
```

The harvest runs the scripts of `tools/gba_scripts.py` with `--coverage` (interpreter, any build): `journey` (the recorded play below), `newgame`, `lang-1..4` (the other four languages), `continue` (loads the journey's save) and `random-7919/-15838/-23757/-12345` (seeded random buttons). `tools/gba_cover.py merge` takes the union; the file is sorted and deterministic, a harvest only adds.

`tools/gba-journey.txt` is a recorded input script (keys only, 38 912 frames, played on the interpreter and replayed frame-exactly): new game, Toltus, out through the south gate onto the world map, a tour of every field-menu entry, three random encounters (Bugbears and Owls, fought with attack, semi-auto, the item ring and random keys), an Apple Gel from the item menu and a save at the world map.

## Lifted code is exact, not approximate

Lifted blocks return between two instructions when the interpreter would leave its inner loop (end of the CPU slice, halt request) or take an interrupt (`Mem::must_yield`; also between the two halfwords of a Thumb `bl`), so slice ends, interrupt entry, timers, DMA, video and audio happen at the same instruction and cycle as on the interpreter. The remainder of a block that returned early runs on the interpreter until the next lifted entry. Consequence: frame and audio hashes of a lifted run equal the `--interp` run, on every script.

`tools/gba_verify.sh PLAYER ROM WORK_DIR` runs the table below (lifted against `--interp`, hashes must be equal) and `--verify N` on top. `--verify N` replays every N-th recompiled block on the interpreter from a clone of the same CPU and bus and compares registers, CPSR, RAM, video memory, device state and the cycle counter. `--hash-log FILE` (one line of frame and audio hash per frame) and `--slice-log FILE` (cycle count, pc and CPSR at every CPU slice) find the first point where two runs part ways.

Results (release build, `config/gba-eu.cover` as committed, 10 809 lifted blocks; the `fb/audio` hashes are those of the whole run, identical lifted and interpreted):

| script | frames | fb hash | audio hash | lifted share of CPU cycles | fps lifted / `--interp` |
| --- | --- | --- | --- | --- | --- |
| journey | 38 912 | `f907b514900c22cf` | `53838f4aa8dcab65` | 79.0 % | 843 / 674 |
| newgame | 26 000 | `607554d84a5c336d` | `f0e1a20f7cf6913d` | 76.9 % | 776 / 748 |
| lang-1 (Deutsch) | 12 000 | `92be770c417821ec` | `24101e9e26bd12d5` | 76.6 % | 957 / 815 |
| lang-2 (Francais) | 12 000 | `30d4154fb2ea7f24` | `e1389c0b5f3cb00d` | 76.6 % | 851 / 731 |
| lang-3 (Italiano) | 12 000 | `3acfae28b53dfea7` | `aa52218aa95a3a7b` | 76.6 % | 932 / 788 |
| lang-4 (Espanol) | 12 000 | `7b179240a40c42f1` | `d6c439e2e3c6371d` | 76.6 % | 827 / 737 |
| save | 35 100 | `4c891633eb5f210f` | `58825a29a78f4efd` | 77.6 % | 838 / 704 |
| continue (with that save) | 10 500 | `83ea4c810e9d2946` | `76b6f543623f7d49` | 69.7 % | 971 / 877 |
| random-7919 | 20 000 | `bd1f9c80f019fd30` | `7b62f19393fa0933` | 78.4 % | 773 / 663 |
| random-15838 | 20 000 | `871734d34b7b008f` | `88aa77c9531ef495` | 78.6 % | 803 / 706 |
| random-23757 | 20 000 | `bc0583cd9a956e15` | `b06deb1cb4e2cd9f` | 78.4 % | 836 / 741 |
| random-12345 | 20 000 | `8af38357f0a38228` | `d49d5fa8cbb20e15` | 78.0 % | 863 / 764 |
| random-424242 (never harvested) | 20 000 | `2dccc367661a3b0f` | `e00adb21742d3d13` | 78.1 % | 887 / 767 |

`--verify`: newgame 3 000 frames every 101st block (133 302 blocks checked), 0 mismatches. The numbers are from a loaded machine (other jobs ran), so fps varies by about 10 %; the game needs 59.7.

The game copies routines from the ROM into IWRAM (`0x0300001C..0x030001A8` and `0x03004308..0x03004678`, hot in every frame, probably the sound mixer) and runs them there. They are lifted too: the cover file carries `ram ADDR LEN ROMADDR` lines, the lifter reads the routine from the ROM, keys its blocks by the hash of the window, and the machine hashes the IWRAM window again after any store into it (`nds-core` docs/GBA.md), so changed code would simply run on the interpreter. With the committed cover 94 % of CPU cycles are lifted (was 79 %); the table above is unchanged (same hashes). The soak row is 120 000 frames of seeded random buttons, `story` is `tools/gba-story.txt` (below), `--verify` on `story`: 288 237 blocks checked, 0 mismatches.

## Play sessions (`tools/gba_session.py`)

`top-gba --repl` reads commands on stdin (run N frames with keys, picture, peek/poke work RAM, in-memory snapshots, audio, backup file, power cycle). `tools/gba_session.py` drives it from a session file or from Python, records the keys and exports them as an input script (`Session.script`), which replays frame-exactly with `--script`. `tools/gba-story.txt` was made that way: the journey to its save, then from the world map into the South Forest (down through the gap south of Toltus), the Wild Boar scene and fights against Giant Bees and Bugbears (43 924 frames). Cheats used while exploring (not in the script): none reach the script; HP pokes (`0x03000A78` Cress, `0x03000D08` Chester; the character id is the first word of each 0x2xx block) only revived HP, not the KO status.

Checked by playing: all five boot-menu languages (text, accents, intro quote, localized enemy names), soft reset (A+B+Start+Select returns to the health screen), a power cycle (`reset` keeps the EEPROM) followed by Continue > Data 1 > Yes loading the world map, the South Forest field, forest battles. Direct Sound: DMA1 feeds FIFO A from timer 0, SOUNDCNT_H `0x030E`, SOUNDBIAS `0x4200` (the game is mono: left equals right in the recordings; 651 s of the journey: RMS -25.5 dBFS, peak -5.2 dBFS, no clipping). Not reached: later story, other bosses.

## Cheats and warps (`tools/gba_cheat.py`)

A save slot is a byte image of work RAM: the EEPROM keeps every 8-byte block reversed, the slot starts with `TALESOFPHANTASIA`, a u16 checksum at 0x12 (byte sum of 0x20..0xFF8) and holds IWRAM `0x16B8..0x19E0` at slot 0x28, `0x19E8..0x19FC` at 0x350 and `0xA60..0x1680` at 0x378 (checked byte for byte). `gba_cheat.py` edits those windows in a save file (`edit`, checksum recomputed) or in a running session (`cheat ...` directive of `gba_session.py`, `live`), and `boot()` takes an edited save through Continue. Found by playing and diffing RAM (not from code); verified in the game:

| what | where |
| --- | --- |
| mode | `0x03000A28` u32: 0x0C field, 0x0D world map, 0x0E battle |
| characters | 8 records of 0xA4 bytes from `0x03000A60` (Cress, Mint, Arche, Klarth, Chester, Suzu, two placeholders): level u16 +2, exp u32 +4, exp to next u32 +8, name +0xC, max HP +0x14, HP +0x18, max TP +0x1A, TP +0x1E, status +0x4A (0x08 = KO) |
| gald | u32 `0x03000F94` and `0x030016CC` |
| items | one nibble per item id from `0x03000F9C` (even id low nibble), seen bits from `0x030014AC`; 119 = Apple Gel |
| world position | u32 x, y at `0x030019E8`; read at load only: edit a save and Continue (a live poke moves nothing on screen) |
| random encounters | `0x03001524` u16 step countdown (confirmed by the write watch and a forced battle): 16 less per step in a field, 12 on the world map, re-rolled when it is 0 at the start of a step, counted only while the byte `0x02004F4C` is set; at 0 the game picks a group from the area's table (`0x082B2878` + 0x30 x area, area u32 at `0x030016E0`: 16 u16 group ids, then 16 byte weights summing to 100) and runs the encounter routine (opcode 0x1A of the game's task stack, handler `0x080057DC`) |
| techniques | character +0x50: the ids of the techniques learned, one byte each in learning order, 0 ends the list (a real level-up appends; `tech WHO ID...` writes it, also in a save: it lies in the saved window). Skill menu names: Cress 1 Demon Fang (level 2), 2 Swallow Dance (level 5), 3 Lightning Tiger Blade, 4 Sword Rain, 5 Tiger Blade; Chester 0x25 Hell Pyre, 0x26 Ice Fang, 0x27 Thunder Blitz. A poked id appears in the menu at once (Demon Fang and Swallow Dance on a level-1 Cress, checked) |
| skill slots | character +0x74: four bytes, the technique ids on the D-pad slots of the Skill screen (0 empty), found by diffing the record after assigning Tiger Blade and Sword Rain in the menu; `skill WHO ID...`. Cast in battle with direction + A (the direction order was not mapped; each slot casts) |
| equipment | character +0x3C: seven u16 item ids in the Equip screen order (weapon, body, shield, head, arm, accessory 1, 2), Cress starts with 162 Long Sword and 253 Leather Armor; `equip WHO ID...`. Poking one shows at once in the Equip screen (187 Excalibur checked). Item ids are the order of the name table at ROM `0x347409` (English): 0 .. 119 Apple Gel, 120-161 gels, bottles, tools, 162 Long Sword .. 187 Excalibur, 208 Short Bow .. 219 Berserker Bow, 221 Rod .., 253 Leather Armor .. 264 Golden Armor, 276 Wooden Shield .. 284 Star Shield, 287 Leather Helm .. 293 Golden Helm, 307 Leather Gloves .. 312 Star Gloves, 319 charms, 343 gems, 356 rings. The bag counts at `0x03000F9C` hold items and foods only: weapons given there do not reach the Equip list (checked: "You have no items that can be equipped") |
| battle stats | character +0x20..+0x3A, twelve u16 (Status screen page 2: STR, SZE, AGI, LCK, SLA, THR, DEF, ACC, EVA); Cress at level 1 / level 40: 10 / 68 at +0x20, 51 at +0x28; `stats WHO N` sets all twelve. The game's own level 40 hits Hell Master for 10-47 damage; with 900 every hit does 300-500 |
| battle copy | the battle copies the records when it starts: party HP twice, first member at `0x020221D4` and `0x020230B8` (poke both), TP `0x020221E4` and `0x0202334C`; enemy HP (Hell Master 7880 at start) `0x02022FE0`, its maximum next to it |
| encounter routine | state u32 `0x03001C04`: 0 = start (sound), 1-2 = swirl (80 frames), 3 = builds the battle from the arguments u32 `0x03001BF8` (enemy group id) and `0x03001BFC` (terrain) and sets the mode to 0x0E; the group lands in u16 `0x03001522` |

Forced battles: `battle [GROUP]` in a session file (`gba_cheat.start_battle`) sets the countdown to 1, walks until the encounter routine runs, and, with GROUP, writes the id into `0x03001BF8` before state 3 builds the battle; the id is any entry of the game's enemy-group table (checked in the South Forest: 0 Red Roper, 1 Boar and Baby Boar, 2 Giant Bees, 3 Owls, 5 Dhaos, 40 Harpy, 100 Lizardman and Orcrot). Found with the write watch of the player's `--repl` (`watch ADDR [LEN]`, `unwatch`: the storing instruction of every write into work RAM; the machine runs on the interpreter while a watch is set and its results do not change): the mode word `0x03000A28` is written by `0x080023C4` (the "set mode" helper) from `0x080058FA`, the end of the encounter routine.

Battle and bosses (played with `battle GROUP`, South Forest / world map, cheats as noted). Controls: Select opens the ring (pick a character, then Skill / equipment / items), Start toggles semi-auto, A attacks, a technique assigned to a D-pad direction in the Skill screen (A on a slot, pick from the list) is cast with direction + A (Cress's Demon Fang cost 2 TP, damage numbers and the technique banner shown). The battle copies HP/TP/stats from the character records when it starts: poke them before the encounter, not during it. Enemy groups seen: 0 Red Roper, 1 Boar + Baby Boar, 2 Giant Bees, 3 Owls, 5 Dhaos, 38 Hell Master, 48 Meia, 49 Ares + Jahmir, 84 Maxwell, 24-143 ordinary groups (Skeleton, Ghoul, Harpy, Ogre, Gargoyle, Basilisk, Brigand, Dark Mage ...). Results with a party levelled by real battles (`exp WHO 1` + a won group-2 battle, 6 s per level): Red Roper beaten at level 40 (exp +425, back on the map), lost at level 1 and 17; Hell Master, Meia, Ares + Jahmir and Maxwell lost at level 17; at level 40 Meia, Ares + Jahmir and Maxwell lost, Hell Master undecided after 500 attack presses. Losing both fighters shows "No one ever saw them again..." on the field (stays until a button is pressed; what follows was not followed). Writing a status bit into character +0x4A before a battle shows an effect on the sprites for some bits (0x08 = KO verified; 0x02, 0x04 and others change the sprite, names not decoded). Toltus: entered by the warp, the house at the south gate ("Goalie") has a shopkeeper who only talks (an Apple is given once); no shop menu, inn or cooking menu was reached; the field menu's status box shows gald, play time and the encounter count.

**Boss fights won and lost** (`tools/gba_scenarios.py boss` / `gameover`, played with cheats; the party is Cress and Chester). Hell Master (38), Meia (48), Ares + Jahmir (49) and Maxwell (84) are won with the cheated stats (level 40 of the game\'s own growth, 9999 HP, stat words 900, Excalibur / Berserker Bow, golden armor; 110 rounds of attack and technique presses for Hell Master): the battle ends, "N EXP N GALD" and the party pose show, level-ups and "New Skill" boxes wait for A, drops are listed (Ares + Jahmir: Lavender, Verbena, Black Onyx), and the world map follows in the same place. Techniques cost TP (the four D-pad slots each cast; the other fighter casts on its own in semi-auto), an Apple Gel from the battle ring (Select, right to Items, A, A, A, A on the HP panel row) restored a character poked down to 2000 HP and used up one gel. Without the cheats Cress and Chester at level 1 die against Maxwell within about 800 frames: the screen fades, "No one ever sees them again..." shows over the world map with the fallen party, A leads to the title screen (logo, Start, Continue) and Continue > Data 1 loads the last save as before. Not explained: why the game\'s own level 40 (stat words 8 to 151) is far too weak for these four; it is how the growth table plays here, and was not compared with hardware.

Scenarios `tools/gba-sc-boss.txt` and `tools/gba-sc-gameover.txt` (100 000 frames each; `.args` hold the `--poke` arguments of the forced encounters; the save is the journey\'s with the cheats of `gba_scenarios.py list`): lifted and `--interp` agree on frame, audio and the final save: boss fb `1ac46736d51a350f`, audio `d76249b92759de49` (93.8 % of CPU cycles lifted), gameover fb `97ed79c048260bc3`, audio `9def0521ca111a19` (94.1 %); `--verify 4001`: 587 383 and 266 174 blocks checked, 0 mismatches. Scenario `euclid` (`tools/gba-sc-euclid.txt`, 100 000 frames, recorded with `gba_scenarios.py record euclid`: the inn, Tenbu, Sacred Knight, Marrion and a house in turn, then seeded random play in the town): lifted and `--interp` agree on frame, audio and the final save: fb `721ee957a95f1c99`, audio `0aa0cace96c65661` (94.1 % of CPU cycles lifted, 710 / 787 fps lifted / interpreted); `--verify 4001`: 692 259 blocks checked, 0 mismatches. `tools/gba_verify.sh PLAYER ROM DIR scenarios [NAME]` runs only these. The routes between the doors are key runs found on the town grid (`ROUTES`) and walked with position feedback (`follow`), so a villager in the way delays the walk instead of derailing it.

Verified by play: a save edited to level 12, 500 HP, 5000 gald, "next 1" loads with those values; the world position (736, 2400) walks into the Village of Toltus, (720, 2448) into the South Forest; `exp WHO 1` + a won battle gives the game's own level-up (`grow()`). Not decoded: technique flags (character +0x4F..0x52 change at level-ups), story flags, item names, the field position, how maps are chosen (the exit tables are scripts: 8-byte entries at `0x02004F5C`, count at `0x02004F60`). Not tried: Data 2 layout (slot 2 assumed at 0x1000).

**Engine bug found by playing: Sleep.** Field menu > Sleep > Yes shows "press SELECT and the L and R Buttons" and calls BIOS Stop with KEYCNT = 0x8304 (AND, interrupt-enable bit clear). Stop was treated as Halt, which waits for an enabled interrupt, so the game never woke. Stop now wakes on the KEYCNT key condition only (nds-core).

Scenario `tools/gba-sc-toltus.txt` (100 000 frames, edited save as its header says): lifted and `--interp` agree: fb `b9b26232a7847fb6`, audio `61d322ed38c46dfb`, final save identical, 91.7 % of CPU cycles lifted.

## Towns, shops, cooking and maps (played, then decoded)

Played with cheats noted (`world X Y` is a save edit, then Continue):

- **Toltus weapon shop ("Diesel")**: Buy, Sell, Equip and Exit work (a Long Sword bought, 3000 -> 2860 gald; sold back, 2930: the sell price is half). The Toltus inn answers "You can't go in there." (gated by the story); the grocer gives an apple and afterwards only chats; Toltus has no item shop.
- **Euclid** works (played with `tools/gba_scenarios.py euclid`, cheats: the save edit `world 544 1632` with Up to enter, 3000 gald, Cress at 40 HP / 5 TP, Chester knocked out; the doors, the shopping and the talking are play). The town map is a grid of doors found by walking it cell by cell (8 pixels; the field position is two u16 at `0x030019E0`, 2 pixels a frame, and a live poke does not move the player: position edits go through a save). West exit (48, 484) leads to the world map; the castle door (336, 80, up) was not entered; the house at (704, 96) (up) holds a girl and a dog; the two "unnamed houses" at (80, 912) and (80, 885) are one door (a boy: traveling entertainers).
  - **Euclid Inn**: 10 gald a night restores everybody to full HP and TP and revives knocked-out members (Chester 0 HP, KO -> 300/100, status 0); with 5 gald the proprietor says "Sir, you don't have enough money." and nothing changes. The bedroom's exit is a gap at x = 96 (y about 200..296), then the inn's south exit.
  - **Tenbu** (item shop, door (608, 821) from the left or (624, 832) up): Apple Gel 60, Orange Gel 200, Pn. Btl 350, Lf. Btl 300 gald; selling pays half; Equip opens the equipment screen.
  - **Sacred Knight** (door (528, 680) from the left): the armor counter sells Leather Armor 120, Chain Mail 900, Wooden Shield 50, Round Shield 300, Leather Helm 600, Leather Gloves 150; at the weapon counter the owner is asleep until several A presses ("Excuuuuse me!!!"): Saber 200, Rapier 180, Short Bow 50, Longbow 200. Buying, selling (half) and Equip from the shop work.
  - **Marrion** (food, door (464, 480) up; a scene plays on entering): Chicken 40, Beef 64, Pork 56, Egg 20, Bread 20, Rice 32, Seaweed 16, Cabbage 40 gald; the Sell list never shows food.
- **Cooking** (field menu): 1 of 25 recipes known; Hamburger consumed Bread and Pork, "Restored 10 +0% of HP". Item ids: Chicken 105, Beef 106, Egg 112, Bread 114, Rice 115, Cheese 109, Apple Gel 119 (the foods 80-119 were given by cheat).

Map data (read from the ROM, not from code): the map table at `0x082ADE04` has five language variants per map. Groups: 0 Toltus, 10 Euclid, 11 Euclid Inn, 12 Tristan, 16 Venezia, 19 Hamel Temple, 23 Alvanista Castle, 28 Midgard, 36 Volt's Cave, 41 Ymir, 44 Cave of Ice, 45 Dwarven Temple. A map is a header (size, title offset, count), 8-byte events, then its script. Town door triggers sit in the field script as `(x1,y1,x2,y2)` tile rectangles followed by `40 46` (Toltus: six doors, matching the walked cells). The world-map script is at `0x08C79218` (header `0x08C78EDC`, a per-frame script); its entry triggers are `x y id` + `40 49` (a tile) or `x1 y1 x2 y2 id` + `40 4a` (a rectangle), about 100 of them. Tile entrances seen: Toltus (45,147)-(48,149), Venezia City (34,33)-(37,36) (stand at (35,37), walk up), Euclid (33,98)-(36,101) (stand at (34,102), walk up); (46,79) is a spot beside a walled town, not an entrance; (82,148) is the forest road. The warp arguments of these scripts are not fully decoded.

`watch ADDR [LEN]` exists only in `nds-core` main builds; older player binaries lack it.

## Saving

The field menu (Select) lists Skill, Equip, Items, Strat, Form, Title (the earned titles), Cooking, Status, Custom and, last, **Sleep** (a stop-mode "suspend") in towns and dungeons or **Save** on the world map (IWRAM `0x03000A28` holds the map kind: `0x0C` in a village, `0x0D` on the world map; poking `1` in a village also shows Save). Save > Data 1 / Data 2 > Yes writes the 64 Kbit serial EEPROM: 8 KiB, 509 of its 1 024 8-byte blocks are written (the slot area `0..0x1000` and a signature in the last block). Continue on the title screen lists the slots with their play time, asks "Are you sure you want to load this data?" and puts Cress back where he saved; a slot with a changed byte is refused ("The saved file could not be loaded and may be corrupt").

**Data 1, Data 2, overwrite, soft reset (played, `tools/gba_scenarios.py saves`).** Data 2 is slot 2 at EEPROM offset `0x1000`, the same layout as Data 1 (signature `TALESOFPHANTASIA`, checksum u16 at slot `0x12` = byte sum of `0x20..0xFF8`, the windows of the cheat table; `gba_cheat.py show SAVE --slot 2` reads it, 4 018 bytes differ from an empty slot). Slot-specific bytes seen: the play time u32 at slot `0xE24` in frames (25 146 = "0:06" on the list, hours:minutes) and the last 8 bytes (`0xFF8`): Data 1 holds `END`, Data 2 holds `TOPSLOT` plus one letter (B after one write, A after another). Save > Data 2 on an empty slot asks "Are you sure you want to save data?", on a used one "Are you sure you want to overwrite data?" (the question starts on No: Up = Yes), then "Saving data. Do not power off or remove the Game Pak." and "Data successfully saved."; B leaves the list and the menu (the scenario presses it four times). Both lists (Save in the field menu, Continue on the title screen) open on the slot saved last, which the save itself remembers, and the field menu opens on the entry used last (Save). There is no delete: Select, Start, B, L and R do nothing on the Load list. Played: Data 2 written next to Data 1 (gald 100), Data 1 overwritten with 4321 gald, a soft reset (A+B+Start+Select) and Continue > Data 2 gave 100 gald, Continue > Data 1 gave 4321 (the live value was 55 in between); each slot was read back from the EEPROM image with a valid checksum. An edited save (any `gba_cheat.py edit`, checksum recomputed) loads through Continue like a played one, and after a game over (above) Continue loads the last save. Scenario `tools/gba-sc-saves.txt` (100 000 frames): lifted and `--interp` agree, fb `5f3d1d8ba0934604`, audio `482f3eecec5a256f`, final save identical (93.8 % lifted); `--verify 4001`: 457 879 blocks, 0 mismatches. **Power cycle (played in `--repl`, cheats: heal, world position, gald 100):** Save > Data 2 (gald 100), 4321 gald saved to Data 1, a live value of 55, then `reset` (the player's power cycle: the machine restarts, the EEPROM is kept), health screen, title, Continue > Data 2 > Yes: the world map with 100 gald (the live 55 and the state of the session are gone, the saved slot is what loads). **No delete or erase option exists:** the title menu has New Game, Continue and Custom only; the Load list has Data 1 and Data 2 (each with the party's HP/TP, level and play time) and an empty panel, and Select, Start, L, R and B do nothing there; the Custom screen (message speed, window frame and color, volume, display type, battle rank, button configuration, encounters, targets, skill display, language) has no erase entry either; a slot can only be overwritten.

`tools/gba_savetest.py PLAYER ROM WORK_DIR` plays the journey up to its save without cheats, saves into a scratch `.sav`, restarts from it and picks Continue, and checks: an 8 KiB file with data that is identical on a second run, a different screen than Continue without a save (the loaded world map), the file untouched by loading, a corrupted slot refused. Result: PASS (1. 8192 bytes, 509 written blocks, identical on a second run; 2. Continue with the save `83ea4c810e9d2946`, without `eb9b6df3d4899c9e`; 3. file untouched; 4. corrupted slot `e7cb087f4fc2780c`, not the loaded field).

Chip size is learned like on hardware from the first request the game sends: DMA3 lengths 9/73 halfwords mean 6 address bits (512 B), 17/81 mean 14 (8 KiB); AN8P asks for 17 first. Bug found by this test and fixed in `nds-core`: the request prefix was swapped (`11` is a read request, `10` a write request), so reads were taken for writes and the game hung on "Saving data".

## Known limits

- Audio mixer balance (PSG against Direct Sound) comes from memory, not measured against hardware.
- Timing is approximate: ROM waitstates follow WAITCNT's first-access setting only (no prefetch buffer, no sequential-access distinction for ROM), so games run faster than on hardware in ROM-bound code.
- Hardware catches up at the end of a CPU slice (at most 256 cycles, ending at every video event and timer overflow): a timer counter read inside a slice can be up to 256 cycles stale.
- Headless runs touch a save only with `--save`; `--poke FRAME:ADDR:VAL` writes work RAM (cheating to reach states), `--coverage FILE` records executed ROM runs.
- Flash saves are not implemented (SRAM and EEPROM are); AN8P uses EEPROM. ROMs larger than 16 MiB would need the EEPROM window narrowed to the top of the ROM space.
- Code copied to RAM is lifted only for the windows listed in the cover file and only while the RAM holds the lifted bytes.

## Build cost and Windows

Lifting the committed cover (10 809 blocks, 7 MB of Rust): `cargo build --release -j4 -p top-gba` from a clean target directory takes about 1 minute of wall time with a warm dependency cache (49 s for the Windows cross build) and `rustc` peaks at 3.1 GB (`/usr/bin/time -v`).

`top-gba.exe` (`cargo xwin build --release --target x86_64-pc-windows-msvc -p top-gba`, the ROM lifted by the host build script) under wine, headless, 6 000 frames of the journey: `fb_hash=6f4b162b6d712b1f audio_hash=25372fd5f620c953`, the Linux hashes (lifted and `--interp`). A real Windows 11 machine was tested with release v0.1.0 (`docs/status.md`); a real pad on Windows was not.

The window under wine (`wine explorer /desktop=toptest,960x640 top-gba.exe "Z:\path\rom.gba"`): the language menu renders, and a scripted window run (`--window --script newgame.txt --frames 2400 --wav`) writes the same samples as the Linux window (`8f5b88fe1d9cb4c4`) with the sound reaching the device. `tools/window_test.py gba top-gba.exe ROM DIR --only wine` repeats it.

## Japan and USA (`gba-jp`, `gba-us`)

The other two releases (AN8J and AN8E, 8 MiB each, `dumps.toml`) run on the interpreter of the same player: the lifted blocks are bound to the AN8P pages by hash, so they match nothing (`lifted: 0.0 %`). Seen with `scripts/top prepare` (the bundled interpreter-only player) and `scripts/top run ... -- --headless --script random-7919.txt` (`tools/gba_scripts.py`), 12 000 frames each, one picture every 3 000 frames: the Japanese ROM goes from the Nintendo logo and the prologue battle to the Toltus intro dialogue; the USA ROM from the health and safety screen and the "A dozen or so years passed..." card to the Toltus dialogue with Maria. Not tried further: saves, the other menus, the title screen by hand. The two files are the maintainer's; their hashes are not checked against a database.
