# Settings and the in-game menu

The PlayStation and PSP players have a settings menu over the game: **F1** on the keyboard, the **Guide** button of a gamepad. It is the shared
[To-Recomp overlay](https://github.com/To-Recomp/overlay): a navigation on the left (Video, Audio, Controls, Language, Help, Restart, Quit), one page
of cards on the right. Up / Down move between rows, Left / Right change a value, Enter or A act, Esc or B close, Page Up / Down or LB / RB switch page;
the mouse works too. While it is open the game keeps running and sees a controller at rest. The game's saves are never touched by it.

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
| `[keys]` | `up down left right south east west north l1 r1 l2 r2 start select` | SDL key names joined by `\|` | below | one or two keys per control |
| `[pad]` | the same | pad input names joined by `\|` | below | one or two inputs per control |

The controls are **positions**, the same list for every console, and a console ignores the ones it lacks: south, east, west and north are the four
face buttons (PlayStation and PSP: cross, circle, square, triangle; Super Famicom: B, A, Y, X; Game Boy Advance: B, A), `l1` / `r1` the shoulder
buttons, `l2` / `r2` the PlayStation's triggers. Default keys: arrows, `south` Z, `east` X, `west` A, `north` S, `l1` Q, `r1` W, `l2` E, `r2` R, `start`
Return, `select` Right Shift or Backspace. Default pad: D-pad or left stick for the four directions, `south` A, `east` B, `west` X, `north` Y, `l1` LB,
`r1` RB, `l2` LT, `r2` RT, `start` Start, `select` Back. Pad names: `A B X Y LB RB LT RT Start Back L3 R3`, `D-pad Up/Down/Left/Right`,
`Left Stick Up/Down/Left/Right`, `Right Stick ...`, the paddles; `Cross Circle Square Triangle` read as `A B X Y`. An empty string means "not bound".
The sticks themselves (analog) and the PlayStation's L3 / R3 are not rebindable. F1 (menu), F9 (change disc, PlayStation), F11 (full screen) and
Escape (quit) are reserved; Guide opens the menu.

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
