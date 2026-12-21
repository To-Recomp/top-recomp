# 0004: the PS1 port reuses the `ps1rt` runtime of `ps2recomp`

Status: accepted (M0)

## Context

ADR 0001 planned the R3000A front end as an extension of `ps2recomp`. That work exists on its branch `feat/ps1-front-end` (open PR #1 of To-Recomp/ps2recomp): decoder, PS-X EXE loader, disc reader, `ps1-gen`, and the runtime `ps1rt` (bus, DMA, GTE, GPU, SPU, CD-ROM with XA, MDEC, pads, memory cards, BIOS HLE, interpreter, dispatcher, runner). It was written for Tales of Eternia (`toe-recomp`).

## Decision

1. Phantasia does not get a second PS1 recompiler. `ps1/` links `ps1rt_runner` and the library `ps1-gen` generates; `scripts/prepare-ps1.sh` and `config/*.cfg` mirror `toe-recomp`.
2. Per-game facts stay here (`config/ps1.toml`, `config/ps1-jp.cfg`); `ps2recomp` receives only game-independent changes. Phantasia needed two: a generator fix (a branch in the delay slot of another, found in data taken for code) and runner options (`--interpret`, `--hash-log`, `--title`), with a regression test in its end-to-end program. They live on the branch `fix/ps1-from-phantasia`, based on `feat/ps1-front-end` at `39d447b`, not pushed.
3. The branch `feat/ps1-front-end` is shared with the Eternia work; changes to it go through its owner. Until the PR merges, this repository builds against a checkout of that branch (`PS2RECOMP_DIR`).
4. Code that the executable does not contain (it sits in compressed entries of `DAT/DATA.BIN`) runs in the `ps1rt` interpreter, which the dispatcher falls back to for any address without generated code.

## Consequences

- The port reached the first walkable map on the first run of the generated code, and costs little to maintain: fixes to GPU, SPU, CD and BIOS HLE for Eternia benefit Phantasia and the other way round.
- Both games share the risk of the same `ps1rt` bugs; a regression in `ps2recomp` shows up here. The differential check (`--interpret` against generated code, `--hash-log`) is the guard.
- The code in the unrecompiled ranges is not accelerated and not covered by the generator's checks; speed is not a problem (about 1000 frames per second headless). Recompiling it needs the game's decompressor or a prepare-time capture (`docs/ps1.md`).
- The generated code's cycle accounting is coarser than the interpreter's, so timing-dependent sequences cannot be compared frame by frame.
