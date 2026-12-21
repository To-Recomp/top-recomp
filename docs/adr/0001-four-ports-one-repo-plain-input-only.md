# 0001: four ports in one repository; plain input only

Status: accepted (M0)

## Context

The owner's library has Tales of Phantasia on Super Famicom, PlayStation, Game Boy Advance and PSP. The four share a name, not code, and need four different CPU front ends. The PSP retail `EBOOT.BIN` is `~PSP` encrypted; the collection forbids decryption code and keys.

## Decision

1. One game repository, `top-recomp`, one `[[release]]` per port in `dumps.toml`. Shared runtime pieces (disc reading, hashing, audio/video back ends, overlay) come from `common` and `overlay`; nothing game-agnostic is written here.
2. Each CPU front end is a project-agnostic tool in the collection, not in this repository: 65816 in `tools/` (clean-room, see `CONTEXT.md`), R3000A by extending `ps2recomp` (MIPS decoder, jump-table and function discovery), ARM7TDMI/Thumb in `tools/` (no recompiler for it exists in the collection yet), Allegrex by extending `ps2recomp` as well. Per-game facts (entry points, overlays, hooks) live in config files here.
3. PSP input is plain only. The Full Voice Edition disc already carries a plain ELF as `PSP_GAME/SYSDIR/BOOT.BIN`; `prepare` uses it. An image that only has `~PSP` executables is refused with a message naming what to supply (decrypted `EBOOT.BIN`/ELF, produced with third-party tools on the player's machine). The fan translations of Narikiri Dungeon X ship a plain ELF `EBOOT.BIN` already.
4. Release order, easiest CPU/hardware first: GBA, SFC, PS1, PSP. Each ships on its own once green; the catalog entry flips per platform.

## Consequences

- No PSP user is blocked by the encryption rule for the Full Voice Edition, since `BOOT.BIN` is plain.
- The 65816 and ARM front ends are new work that other games (any SNES/GBA title in the collection) reuse; they must not hard-code Phantasia.
- `ps2recomp` becomes a multi-ISA MIPS front end; its name stays until the rename is worth its churn.
