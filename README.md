# top-recomp

to-recomp/top-recomp

Static recompilation of Tales of Phantasia (Super Famicom 1995, PlayStation 1998, Game Boy Advance 2003, PlayStation Portable 2006). One repository, four CPU targets: 65816, R3000A, ARM7TDMI and Allegrex. The game is prepared once from your own dump, then runs without it. Known dumps and their status: `dumps.toml`. Per-platform findings and the order of work: `docs/platforms.md`. Decisions: `docs/adr/`.

Status: M0. GBA (Europe) boots and plays on the new GBA engine, interpreted and lifted (`docs/gba.md`). SFC (Japan) boots and plays on `snes-core` from the title through name entry and the opening battle, plus Sound Mode, interpreted and lifted (`docs/sfc.md`). PS1 (Japan) runs on the `ps1rt` runtime of `ps2recomp` from the logo through the opening movie, name entry and the opening battle to the first walkable map (`docs/ps1.md`). PSP (Full Voice Edition, Japan) runs on the `psprt` runtime of `ps2recomp` from the logos through the title, name entry, the opening battle and the prologue to the first walkable map, headless and silent (`docs/psp.md`).

## Tools

- `gba/`: `top-gba`, the GBA player. Lifts the blocks named by `config/gba-eu.cover` from the player's ROM at build time (`build.rs`, `scripts/prepare-gba.sh`), runs them, `--verify N` checks recompiled blocks against the interpreter, `--coverage FILE` harvests the cover file (`tools/gba_harvest.sh`). `tools/gba_scripts.py` writes the input scripts, `tools/gba_verify.sh` the lifted-against-interpreted acceptance run, `tools/gba_savetest.py` the EEPROM save and Continue test.
- `sfc/`: `top-sfc`, the SFC player. Lifts the player's ROM at build time (`build.rs`, seeds in `config/sfc-jp.seeds`), runs it, `--verify N` checks recompiled blocks against the interpreter, `--coverage FILE` harvests seeds. `tools/sfc_scripts.py` writes the input scripts.
- `tools/dump_identify.py dumps.toml <file-or-folder>...`: reads the header of a ROM or disc image (SNES, GBA, PS1, PSP), hashes it and matches it against `dumps.toml`. Read-only. `python3 -m pytest tests`.

Not affiliated with or endorsed by Bandai Namco Entertainment, Sony Interactive Entertainment, Nintendo or any game publisher or developer. This project contains no game files; you bring your own copy of the game.

## AI assistance

This project is developed with the help of AI coding assistants (large language models). A large part of the code, tests, documentation and issues is written by AI agents; the maintainer directs the work and reviews it. The result can still contain mistakes: check what matters to you before relying on it. Generated code is under the same licence as the rest of the repository.

License: GPL v3 (`LICENSE`). Contributions: `CONTRIBUTING.md`.
