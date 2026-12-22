#!/usr/bin/env bash
# Builds the GBA player (top-gba) with the blocks `config/gba-eu.cover` names lifted from the player's own ROM; nothing
# generated is committed or distributed.
#   scripts/prepare-gba.sh <rom.gba> [target-dir]
#   scripts/prepare-gba.sh --harvest <rom.gba> [target-dir] [work-dir]
# The ROM is the Europe dump (AN8P, 16 MiB; other dumps build but run interpreted: see docs/gba.md). target-dir
# defaults to /var/tmp/top-gba-target, work-dir to /var/tmp/top-gba-harvest.
# --harvest first runs the scripted coverage runs (about 8 minutes, tools/gba_harvest.sh) with the built player,
# writes the union with the committed cover file to config/gba-eu.cover and rebuilds, so a player who plays further
# (or has another dump of the same game) can grow their own lifted set.
# Needs a Rust toolchain and the `nds-core` checkout (branch `gba`) two levels above this repository (see ADR 0002);
# lifting the committed cover takes a few minutes and about 7 GB of memory in rustc.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
harvest=0
if [ "${1:-}" = "--harvest" ]; then
    harvest=1
    shift
fi
rom="${1:?usage: prepare-gba.sh [--harvest] <rom.gba> [target-dir] [work-dir]}"
target="${2:-/var/tmp/top-gba-target}"
work="${3:-/var/tmp/top-gba-harvest}"
[ -f "$rom" ] || { echo "no such ROM: $rom" >&2; exit 2; }
[ -d "$here/../../nds-core/crates/nds-lift" ] || { echo "nds-core (branch gba) not found at $here/../../nds-core" >&2; exit 2; }
size=$(stat -c %s "$rom")
code=$(dd if="$rom" bs=1 skip=$((0xAC)) count=4 2>/dev/null | tr -d '\0')
[ "$size" = 16777216 ] && [ "$code" = "AN8P" ] || echo "warning: $rom is not the AN8P dump (16 MiB, game code '$code'): blocks of the Europe dump will not match and the player runs interpreted" >&2

build() {
    TOP_GBA_ROM="$rom" CARGO_TARGET_DIR="$target" nice -n 19 cargo build --release -j4 -p top-gba --manifest-path "$here/Cargo.toml"
}
echo "building top-gba (lifting the blocks named by config/gba-eu.cover from $rom)"
build
bin="$target/release/top-gba"
if [ "$harvest" = 1 ]; then
    "$here/tools/gba_harvest.sh" "$bin" "$rom" "$work"
    cp "$work/new.cover" "$here/config/gba-eu.cover"
    echo "rebuilding with the grown cover file"
    build
fi
echo "built: $bin"
echo "play:      $bin \"$rom\"       (arrows, Z=A, X=B, A=L, S=R, Enter=Start, Backspace=Select; saves next to the ROM as .sav)"
echo "lifted share of a short run:"
"$bin" "$rom" --headless --frames 3000 --stats 2>&1 | grep -E "fps|lifted"
