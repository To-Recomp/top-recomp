#!/usr/bin/env bash
# Generates the C++ of the PlayStation release (ps1-jp) from the player's own disc image (never committed or distributed) and builds the game.
#   [RELEASE=ps1-jp|ps1-jp-en-az] scripts/prepare-ps1.sh <disc .cue> [build-dir]
# RELEASE names the config (config/<RELEASE>.cfg): ps1-jp is the retail disc (Redump 151), ps1-jp-en-az the Absolute Zero English patch of it.
# Output goes to generated/<release> (gitignored) and the build dir; nothing is written next to the disc.
# Needs a ps2recomp checkout (main) next to this repository (PS2RECOMP_DIR overrides), cmake, python3 and a C++17 compiler.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
disc="${1:?usage: prepare-ps1.sh <disc .cue> [build-dir]}"
build="${2:-/var/tmp/top-ps1-build}"
ps2recomp="${PS2RECOMP_DIR:-$here/../ps2recomp}"
release="${RELEASE:-ps1-jp}"
config="$here/config/$release.cfg"
out="$here/generated/$release"
[ -f "$config" ] || { echo "unknown RELEASE '$release'" >&2; exit 2; }
[ -f "$disc" ] || { echo "no such disc image: $disc" >&2; exit 2; }

# 1. the generator
cmake -S "$ps2recomp" -B "$build/tools" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF >/dev/null
nice -n 19 cmake --build "$build/tools" -j4 --target ps1-gen
# 2. the code, from the disc: the packed overlays of DAT/DATA.BIN are expanded first (tools/ps1_unpack.py), then everything is generated
rm -rf "$out" "$build/unpacked-$release"
python3 "$here/tools/ps1_unpack.py" "$disc" "$config" "$build/unpacked-$release"
"$build/tools/ps1-gen" - "$out" --iso "$disc" --config "$build/unpacked-$release/ps1-gen.cfg" --namespace game --stats
# 3. the game
cmake -S "$here/ps1" -B "$build/game-$release" -DGENERATED_DIR="$out" -DPS2RECOMP_DIR="$ps2recomp" -DCMAKE_BUILD_TYPE=Release
nice -n 19 cmake --build "$build/game-$release" -j4 --target top_ps1
echo "built: $build/game-$release/top_ps1 --disc \"$disc\""
