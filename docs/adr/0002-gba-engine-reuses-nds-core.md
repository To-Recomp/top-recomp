# 0002: the GBA engine reuses `nds-core`'s ARM7 interpreter and lifter

Status: accepted (M0)

## Context

ADR 0001 planned a new ARM front end. `nds-core` (the owner's DS engine for the Zelda recomps) already has an ARMv4T ARM+Thumb interpreter generic over a `Mem` trait, whose IRQ entry matches the GBA BIOS (handler pointer at `0x03007FFC`, reached through the `0x0380FFFC` mirror), and a lifter whose generated blocks are generic over `Mem`.

## Decision

- The GBA machine is a new crate `gba` in the `nds-core` workspace (plus `gba-ppu`, `gba-apu`, `gba-frontend`), not a fork. The CPU gets two additive hooks: `Cpu::new_gba()` selects the GBA SWI table (`nds::hle::gba`), `Cpu::block_done`/`branch_fetch` support lifted blocks outside the DS `Cpu::run`.
- `nds-lift` gets a GBA target (`gen::Target::GBA`, `generate_gba`): one ARMv4T image at `0x08000000`, bus type `gba::Bus`, and exact taken-branch fetch charging (the DS target keeps its older timing).
- Code is keyed by `(pc, FNV-1a of the 4 KiB ROM page)`: the hash binds generated code to the dump it came from; any other dump falls back to the interpreter.
- Correctness of lifted code is proven differentially (`--verify`), not by frame hashes.

## Consequences

- The GBA engine lives in `To-Recomp/nds-core` (moved from the owner's account), branch `gba`. `top-recomp` still depends on it by relative path (`../../../nds-core`), so building needs that sibling checkout. CI needs either a checkout step for `nds-core` (private repo, token) or a git dependency once the branch is merged.
- Other GBA games reuse everything; per-game facts stay in the game repository.

## Update: coverage-driven lift, exact lifted code, cover file committed

- Lifting every discovered block (494 139) needs about 30 GB in `rustc`. `top-gba` lifts only blocks whose entry address a scripted interpreter run executed; `config/gba-eu.cover` (runs of instruction addresses, no game bytes) is committed like the SFC seeds (ADR 0003): addresses and modes are per-game facts, not game data. A harvest (`tools/gba_harvest.sh`) only adds to it.
- Lifted GBA blocks return between two instructions whenever the interpreter would leave its loop or take an interrupt (`Mem::must_yield`), so lifted and interpreted runs have identical frame and audio hashes (`docs/gba.md`). This replaces the earlier "IRQs between blocks" approximation.
- EEPROM request prefixes are `11` (read) and `10` (write); chip size comes from the first request's DMA length.
