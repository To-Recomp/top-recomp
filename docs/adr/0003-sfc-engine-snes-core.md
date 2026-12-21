# 0003: the SFC engine is `snes-core`, lifted blocks bound to the dump and verified against the interpreter

Status: accepted (M0)

## Context

The SFC release needs a 65C816 recompiler, an S-PPU, SPC700 and S-DSP. `snes-core` (the owner's workspace, written clean-room from hardware documentation: nesdev wiki, Fullsnes, WDC manuals; `snesrecomp` and other emulators' sources are not consulted) provides a cycle-exact interpreter, the PPU, the audio chip, the machine, and the lifter `snes-lift`.

## Decision

- Like the GBA player (ADR 0002), `sfc/` depends on `snes-core` by relative path (`../../../snes-core/crates/*`) and its `build.rs` calls `snes-lift` as a library on the player's ROM. The generated Rust goes to `OUT_DIR` only.
- Per-game facts are the seeds file `config/sfc-jp.seeds` (addresses and modes only, no game bytes), harvested from scripted interpreter runs with `--coverage` because jump tables and indirect jumps cannot be resolved statically.
- Blocks are keyed by `(24-bit address as executed, e/m/x)` and bound to the dump by FNV-1a of each 4 KiB ROM page; another dump misses every block and runs on the interpreter.
- Lifted code calls the interpreter's own instruction bodies (`Cpu::exec_lifted`, fixed M/X, program bytes supplied by the generated code and charged through `Bus::fetch`), so timing, bus traffic and flags are shared code, not a second implementation. Differential checking (`--verify N`, shadow interpreter in lockstep) and equality of frame-buffer and audio hashes against `--interp` are the acceptance criteria, not eyeballing.
- Nothing is lifted from WRAM; MVN/MVP/WAI/STP/BRK/COP/WDM stay on the interpreter.

## Consequences

- Building needs the sibling `snes-core` checkout; without a ROM the build produces an interpreter-only player.
- The lifted player is bit-identical to the interpreter but only slightly faster (the PPU dominates, see `docs/sfc.md`); the point of this port is the recompilation pipeline and its verifiability, and the headroom appears once the PPU is optimised.
- New game states need new seeds: play, harvest, rebuild.
