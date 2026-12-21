# Tales of Phantasia recomp

## Language

- **Release**: one platform and one region or edition of the game (`sfc-jp`, `ps1-jp`, `gba-eu`, `psp-jp-fve`); the unit the launcher installs. Listed in `dumps.toml`.
- **Dump**: a file the player owns that holds a release: `retail` (Redump/No-Intro verified) or `translation` (a fan-patched image of a retail one).
- **Port**: Phantasia has been re-implemented four times, not re-released. The SFC original, the PS1 port, the GBA port and the PSP Full Voice Edition share story and data design, not code. Treat each as its own program.
- **Narikiri Dungeon X** (PSP, `ULJS-00293`): a different game, a dungeon-crawler spin-off with the Phantasia cast. It sits in the owner's Phantasia folder and in `dumps.toml` (`psp-jp-ndx`) but is not the PSP port of Phantasia; do not merge their analysis.
- **Executable kind**: what the game's main program is on disc: plain ELF, `PS-X EXE`, ROM image, or `~PSP` (encrypted; see `docs/adr/0001`).

## Rules

- Nothing derived from a game is committed: no ROM, no executable, no disassembly, no extracted data. Hashes in `dumps.toml` are the only game-related facts.
- No decryption code or keys (collection rule). A `~PSP` executable is never decrypted here.
- Do not read or derive from PolyForm Noncommercial projects (snesrecomp) for the 65816 recompiler.
