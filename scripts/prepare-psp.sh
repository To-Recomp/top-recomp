#!/usr/bin/env bash
# Generates the C++ of a PSP release from the player's own UMD image (never committed or distributed) and builds the game.
#   [RELEASE=psp-jp-fve] scripts/prepare-psp.sh <disc .iso> [build-dir]
# RELEASE: psp-jp-fve (Tales of Phantasia, Full Voice Edition, default), psp-jp-ndx-v004 (Narikiri Dungeon X, pre-release v0.04 image),
#          psp-jp-ndx-en (Narikiri Dungeon X English translation v1.1 / v1.2), psp-jp-ndx (Narikiri Dungeon X retail, see below).
# MODULE_FILE=<file>: take the module from a plain file instead of the image. Needed for the retail Narikiri Dungeon X (psp-jp-ndx) whose
# EBOOT.BIN is ~PSP encrypted: the player supplies the decrypted EBOOT.BIN (made with a third-party tool, never by this repository); the
# image is then still the one the game reads its data from, and top_psp gets `--module-file` too.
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
module_file="${MODULE_FILE:-}"
[ -z "$module_file" ] || [ -f "$module_file" ] || { echo "no such MODULE_FILE: $module_file" >&2; exit 2; }
if [ "$release" = psp-jp-ndx ] && [ -z "$module_file" ]; then
  echo "psp-jp-ndx (retail) needs MODULE_FILE=<decrypted EBOOT.BIN>: the disc's EBOOT.BIN is ~PSP encrypted (docs/psp.md)" >&2; exit 2
fi

# 1. the generator
cmake -S "$ps2recomp" -B "$build/tools" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DPS2RT_WITH_SDL=OFF >/dev/null
nice -n 19 cmake --build "$build/tools" -j4 --target psp-gen
# 2. the code, from the disc
rm -rf "$out"
if [ -n "$module_file" ]; then
  "$build/tools/psp-gen" "$module_file" "$out" --namespace game --stats | head -1
else
  "$build/tools/psp-gen" - "$out" --iso "$disc" --config "$config" --namespace game --stats | head -1
fi
# 3. the game
cmake -S "$here/psp" -B "$build/game-$release" -DGENERATED_DIR="$out" -DPS2RECOMP_DIR="$ps2recomp" -DCMAKE_BUILD_TYPE=Release
nice -n 19 cmake --build "$build/game-$release" -j4 --target top_psp
echo "built: $build/game-$release/top_psp --disc \"$disc\"${module_file:+ --module-file \"$module_file\"}"
