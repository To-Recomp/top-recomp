# Settings and the in-game menu

The PlayStation and PSP players have a settings menu over the game: **F1** on the keyboard, the **Guide** button of a gamepad. It is the shared
[To-Recomp overlay](https://github.com/To-Recomp/overlay): a navigation on the left (Video, Audio, Controls, Language, Help, Restart, Quit), one page
of cards on the right. Up / Down move between rows, Left / Right change a value, Enter or A act, Esc or B close, Page Up / Down or LB / RB switch page;
the mouse works too. While it is open the game sees a controller at rest and, with `pause_in_menu` (the default; Super Famicom and Game Boy Advance players), stands still. The game's saves are never touched by it.

What it shows comes from `recomplauncher.json` of the release (`packaging/recomplauncher.json`: the `config` and `settings` parts, the same list the
To-Recomp launcher shows in its Settings screens, with French texts in `l10n`). `top run` gives the player the manifest (`TOREC_MANIFEST`) and the data
folder (`RECOMPLAUNCHER_DATA`); both are environment variables, so a player started by hand finds them the same way. Without a manifest the player has no
menu and still reads `settings.toml`.

## `settings.toml`

In the data folder, written in place by the menu and the launcher (comments and unknown keys are kept). Missing file or key: the default.

| Table | Key | Values | Default | |
| --- | --- | --- | --- | --- |
| `[video]` | `fullscreen` | `true`, `false` | `false` | also F11 |
| | `scale` | whole number 1 to 6 | `3` | the window is the picture's size times this: 960x720 for the PlayStation, 1440x816 for the PSP |
| | `filter` | `"nearest"`, `"linear"` | `"nearest"` | how the picture is scaled to the window |
| | `stats` | `"off"`, `"fps"`, `"detailed"` | `"off"` | frame rate over the game, drawn by the menu's library |
| `[audio]` | `volume` | 0 to 1 | `1` | the loudness: the gain is its square |
| | `device` | a playback device name | `""` | empty = the system's |
| `[overlay]` | `language` | `"en"`, `"fr"` | `"en"` | the language of the menu |
| `[emulation]` | `speed` | `1`, `2`, `4` | `1` | how fast the game runs all the time; the sound follows up to 2x (higher pitch) and is muted at 4x |
| | `pause_in_menu` | `true`, `false` | `true` | the game and its sound stand still while the menu is open |
| | `state_slot` | 1 to 4 | `1` | the slot of "Save state" / "Load state" and of the state controls |
| `[video]` | `resolution` | whole number 1 to 4 | `1` | internal resolution: the picture is drawn at this many times its size where the console's picture has detail to add |
| | `aspect` | `"original"`, `"wide"` | `"original"` | `"wide"`: 16:9 instead of the console's proportions where the scene allows (see below) |
| `[game]` | `language` | `""`, `"en"`, `"de"`, `"fr"`, `"it"`, `"es"` | `""` | the language of the game itself: empty lets the game decide (its own start-up menu, then the saved one); only the European Game Boy Advance game has it |
| `[keys]` | `up down left right south east west north l1 r1 l2 r2 start select fast_forward state_save state_load` | SDL key names joined by `\|` | below | one or two keys per control |
| `[pad]` | the same | pad input names joined by `\|` | below | one or two inputs per control; `fast_forward`, `state_save` and `state_load` default to Tab, F5 and F7 on the keyboard and to nothing on the pad |

The controls are **positions**, the same list for every console, and a console ignores the ones it lacks: south, east, west and north are the four
face buttons (PlayStation and PSP: cross, circle, square, triangle; Super Famicom: B, A, Y, X; Game Boy Advance: B, A), `l1` / `r1` the shoulder
buttons, `l2` / `r2` the PlayStation's triggers. Default keys: arrows, `south` Z, `east` X, `west` A, `north` S, `l1` Q, `r1` W, `l2` E, `r2` R, `start`
Return, `select` Right Shift or Backspace. Default pad: D-pad or left stick for the four directions, `south` A, `east` B, `west` X, `north` Y, `l1` LB,
`r1` RB, `l2` LT, `r2` RT, `start` Start, `select` Back. Pad names: `A B X Y LB RB LT RT Start Back L3 R3`, `D-pad Up/Down/Left/Right`,
`Left Stick Up/Down/Left/Right`, `Right Stick ...`, the paddles; `Cross Circle Square Triangle` read as `A B X Y`. An empty string means "not bound".
The sticks themselves (analog) and the PlayStation's L3 / R3 are not rebindable. F1 (menu), F9 (change disc, PlayStation), F11 (full screen) and
Escape (quit) are reserved; Guide opens the menu.

## Features per console

What a console cannot honour is not shown in the menu (the player tells the menu what it can do), so a row never does nothing.

| Feature | Super Famicom | Game Boy Advance | PlayStation | PSP |
| --- | --- | --- | --- | --- |
| Speed 1x / 2x / 4x, fast-forward control (held: 4x) | yes | yes | yes | yes |
| Pause while the menu is open | yes | yes | yes | yes |
| Save states (four slots, `<data>/states/slot<N>.state`; PlayStation `ps1-slot<N>.state`, PSP `psp-slot<N>.state`) | yes | yes | yes | yes |
| Internal resolution 1x to 4x | the Mode 7 world map | the affine world map | every scene (the GPU is a software rasteriser) | every scene (the GE is a software rasteriser) |
| Wide picture (16:9) | the Mode 7 world map | the affine world map | no | no |
| Game language | no | European game | no | no |

**Speed.** The held `fast_forward` control runs the game at 4x for as long as it is held (the menu closed); the setting `speed` is the speed all the time (the control still gives 4x). Sound follows the speed up to 2x (the queue and its resampling follow, so the pitch rises and nothing crackles or piles up); at 4x it is muted. `--speed X` of the players (tests) wins over the setting.

**Pause.** While the menu is open with `pause_in_menu` on, no emulated frame runs, the sound queue is emptied (silence, not a loop of the last samples) and the picture stays with the menu over it; closing the menu goes on from the same frame. The in-game time, the frame counter and the sound all stand still.

**Save states.** The overlay's Quick saves page has "Save state" and "Load state" for the slot of `state_slot`, with the date the slot was written; the controls `state_save` (F5) and `state_load` (F7) do the same with the menu closed, and a short line over the picture says how it went. A state is the whole machine: processor, every memory and device, the sound in flight and the backup memory. It never touches the game's own save file (`.srm`, `.sav`): saving a state writes only `<data>/states/`; loading one puts the state's backup memory in the running machine, and the save file changes only when the game next saves. A state made by another game or another version of the player is refused with a message, the machine untouched. States run on the recompiled code and on the interpreter alike and survive a restart of the player.

**Picture quality.** The consoles' pictures are drawn by tile layers and sprites that hold nothing finer than their own pixels and nothing beyond their own edges, so a larger or wider picture only has something to show where the game draws a *scaled plane*: the Super Famicom's Mode 7 and the Game Boy Advance's affine background. In Tales of Phantasia that is the world map. There `resolution` samples the plane `N x N` times per pixel (the map's texels stay square pixels, the edges of the zoomed plane get finer) and `aspect = "wide"` shows the plane beyond the screen's left and right edges (398 columns on the Super Famicom, 284 on the Game Boy Advance, 16:9) with the sprites and the map overlay where the game puts them. Every other scene (towns, houses, caves, battles, menus) is the console's own picture, repeated `N` times and centred between black bars when wide: the game's tile maps are exactly one screen wide (checked on the field maps: a 256 x 256 plane scrolled with wrap-around on the Super Famicom), so nothing exists beside them without changing the game's own scrolling code, which is game-specific patching this project does not do.

**PlayStation and PSP.** Fast-forward and pause stop the machine between two frames; the sound follows the speed (each output sample is the average of `speed` of the game's, so the pitch rises and the queue neither crackles nor piles up, also at 4x) and is silent while paused. The PlayStation's save state is the machine at a block entry of the program (registers, RAM, scratchpad, GPU, SPU, CD-ROM, MDEC, controller port, the BIOS variables): a state is loaded in the interpreter, which agrees with the generated code instruction for instruction, and the code it calls runs as generated code again (ps2recomp ADR 0012). It holds no memory card contents: loading never takes back a save the player made since. It is taken at the next safe moment (not inside a BIOS call), at most a few frames later; with the menu open the game runs on for those frames and pauses again. The internal resolution draws every primitive a second time into a copy of the picture with `N x N` the pixels (the PlayStation's VRAM copy, the PSP's copy of the shown frame buffer and its depth buffer); what the program reads and times is the 1x picture, so the game, its sound and its saves do not depend on the setting. The PSP state parks each of the game's threads where it stopped (at a block, or inside the HLE call that blocked it) and a save is refused while a movie plays (a load is not) (ps2recomp ADR 0013); like the PlayStation's it is taken at the next safe moment and never holds the memory stick's files. A wide picture is not offered: Tales of Phantasia on the PlayStation draws a 2D tile map in a 256 or 320 pixel view and submits about one tile column beyond it, and the PSP's own picture is 16:9.

## Precedence and applying

The command line wins over `settings.toml`, which wins over the default: `top run --scale 2 --fullscreen` is for that run, until the player changes the
setting in the menu. The player reads the file again once a second and after each change the menu makes (the launcher may edit it while the game runs):
the window size, full screen, filter, volume, sound device and bindings apply while the game runs. A value of the wrong type or out of range is reported
on stderr and left at its default.

Restart (in the menu) starts the player again with the same arguments after the memory card or memory stick is written; Quit ends the game the same way
closing the window does.

## Testing

the `window_overlay.sh` test of `ps2recomp` drives the menu with a game controller made through `/dev/uinput`: Guide opens it, a button does not reach the game
while it is open, a slider written to `settings.toml` is applied at once and survives a restart. `PS2RT_WINDOW_SHOT=DIR` writes the window, menu included,
as `DIR/shot-N.ppm` each time a file `DIR/shot` appears.
