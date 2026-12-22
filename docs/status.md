# Status of a release

`status` in `dumps.toml` is one word per release (platform and region or edition). It describes what a player gets from the
image they own, measured on the maintainer's own images, never promised.

| Status | Meaning |
| --- | --- |
| `planned` | Nothing runs. Analysis may exist. |
| `alpha` | Boots from the player's image and plays a stretch (at least title, name entry and the opening battle), with known gaps listed in the platform's document. Saves may be unproven. Nothing is promised past the stretch that was seen. |
| `beta` | Plays from the new game to the ending without a known blocker; saves, sound and controls verified on Linux and Windows. |
| `stable` | `beta` plus a full playthrough by someone other than the maintainer and no open blocker. |

The launcher's catalog (`To-Recomp/catalog`) has its own vocabulary: a console is `planned`, `in-progress` or `playable` (with a
`maturity` of `alpha`, `beta` or `stable`) and only a `playable` console can be installed. A release is `playable` in the
catalog once a published archive of this repository prepares and runs it; until the first release exists, every console is
`in-progress` there even where `dumps.toml` says `alpha`.

Per image, `top identify` also says whether the file is **known** (its SHA-1 is in `dumps.toml`). An image that carries the
game's header but is not listed (another dump, a fan patch) is reported as `unsupported`: `top prepare` refuses it without
`--force`, and nothing guarantees it works. Where the release has a status, it applies to the listed images only.
