#!/usr/bin/env bash
# Generates the C++ of the PSP release (psp-jp-fve) from the player's own UMD image (never committed or distributed) and builds the game.
#   [RELEASE=psp-jp-fve] scripts/prepare-psp.sh <disc .iso | directory holding PSP_GAME/> [build-dir]
# The image is read in place (the module is taken out of the ISO 9660 image into memory); nothing is extracted or written next to the disc. A
# directory is accepted too: it is packed into a scratch ISO-less layout by reading PSP_GAME/SYSDIR/BOOT.BIN from it.
# Output goes to generated/<release> (gitignored) and the build dir.
# Needs a ps2recomp checkout (branch feat/psp-front-end or later) next to this repository (PS2RECOMP_DIR overrides), cmake and a C++17 compiler.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
disc="${1:?usage: prepare-psp.sh <disc .iso> [build-dir]}"
build="${2:-/var/tmp/top-psp-build}"
ps2recomp="${PS2RECOMP_DIR:-$here/../ps2recomp}"
release="${RELEASE:-psp-jp-fve}"
config="$here/config/$release.cfg"
out="$here/generated/$release"
[ -f "$config" ] || { echo "unknown RELEASE '$release'" >&2; exit 2; }
[ -e "$disc" ] || { echo "no such disc image: $disc" >&2; exit 2; }
[ -f "$disc" ] || { echo "psp-gen reads an .iso image; got a directory: $disc" >&2; exit 2; }

# 1. the generator
cmake -S "$ps2recomp" -B "$build/tools" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DPS2RT_WITH_SDL=OFF >/dev/null
nice -n 19 cmake --build "$build/tools" -j4 --target psp-gen
# 2. the code, from the disc
rm -rf "$out"
"$build/tools/psp-gen" - "$out" --iso "$disc" --config "$config" --namespace game --stats | head -1
# 3. the game
cmake -S "$here/psp" -B "$build/game-$release" -DGENERATED_DIR="$out" -DPS2RECOMP_DIR="$ps2recomp" -DCMAKE_BUILD_TYPE=Release
nice -n 19 cmake --build "$build/game-$release" -j4 --target top_psp
echo "built: $build/game-$release/top_psp --disc \"$disc\""
