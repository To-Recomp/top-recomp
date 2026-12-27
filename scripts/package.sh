#!/usr/bin/env bash
# Builds the release archive of one OS: the code to prepare the game on the player's machine, the prebuilt generic players,
# the docs. NEVER game data or generated code: only files tracked by git are taken (git archive), then the result is checked.
#
#   scripts/package.sh <linux|windows> <version> [--out DIR] [--players DIR] [--snes-core DIR] [--nds-core DIR]
#                      [--ps2recomp DIR] [--overlay DIR] [--imgui TGZ] [--nlohmann-json TXZ] [--python-embed ZIP] [--python-standalone TGZ]
#                      [--sdl3 DIR | --sdl3-src TGZ] [--player-lib DIR]
#
#   --players DIR       holds top-sfc and top-gba (.exe on Windows), built WITHOUT a ROM (interpreter-only, any dump runs);
#                       they go to bin/. Without it the archive has no bundled player and `top prepare` needs a Rust toolchain.
#   --snes-core DIR, --nds-core DIR, --ps2recomp DIR
#                       git checkouts of the engines, packed as engine/<name> (tracked files of HEAD; the Rust engines' tests are left out) so the
#                       player's machine builds without any other download of ours. Their revisions go to engine/REVISIONS.
#   --overlay DIR, --imgui TGZ, --nlohmann-json TXZ
#                       the settings overlay of the PlayStation and PSP players (a git checkout of To-Recomp/overlay, packed as engine/overlay) and the
#                       sources it builds with (the tarballs scripts/fetch-deps.sh downloads, unpacked to engine/imgui and engine/nlohmann_json): the
#                       player's build downloads nothing. Without them the players are built without their in-game menu.
#   --python-embed ZIP  Windows: the python.org embeddable zip, unpacked to runtime/python (top.ps1 uses it first, so the
#                       player needs no Python of their own).
#   --python-standalone TGZ
#                       Linux: the python-build-standalone `install_only_stripped` tarball (its top folder is `python/`), unpacked to
#                       runtime/python (scripts/top uses it first, so the player needs no Python of their own).
#   --sdl3 DIR          Linux: the output of scripts/build-sdl3.sh, packed as sdl3/ (static SDL3 for the PlayStation and PSP players that
#                       `top prepare` builds; every window, sound and graphics library is loaded at run time).
#   --sdl3-src TGZ      Windows: the SDL3 source tarball scripts/fetch-deps.sh downloads, unpacked to sdl3-src/ (the player's build compiles it static).
#   --player-lib DIR    the output of scripts/build-overlay-player.sh (torec_player and LICENSES/), packed as playerlib/: the SFC and GBA players
#                       (prebuilt and built on the player's machine) load it at run time for their window and the settings overlay.
#
# Output: DIR/top-recomp-<version>-<os>-x86_64.(tar.gz|zip) and DIR/SHA256SUMS (default DIR: ./dist). Run from a git checkout
# of top-recomp.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
os="${1:?usage: package.sh <linux|windows> <version> [options]}"
version="${2:?usage: package.sh <linux|windows> <version> [options]}"
shift 2
out="$PWD/dist" players="" snes="" nds="" ps2="" overlay="" imgui="" json="" pyembed="" pystandalone="" sdl3="" sdl3src="" playerlib=""
while [ $# -gt 0 ]; do
    case "$1" in
        --out) out="$(mkdir -p "$2" && cd "$2" && pwd)"; shift 2 ;;
        --players) players="$2"; shift 2 ;;
        --snes-core) snes="$2"; shift 2 ;;
        --nds-core) nds="$2"; shift 2 ;;
        --ps2recomp) ps2="$2"; shift 2 ;;
        --python-embed) pyembed="$2"; shift 2 ;;
        --python-standalone) pystandalone="$2"; shift 2 ;;
        --overlay) overlay="$2"; shift 2 ;;
        --imgui) imgui="$2"; shift 2 ;;
        --nlohmann-json) json="$2"; shift 2 ;;
        --sdl3) sdl3="$2"; shift 2 ;;
        --sdl3-src) sdl3src="$2"; shift 2 ;;
        --player-lib) playerlib="$2"; shift 2 ;;
        *) echo "unknown option $1" >&2; exit 2 ;;
    esac
done
case "$os" in linux|windows) ;; *) echo "OS must be linux or windows" >&2; exit 2 ;; esac
case "$version" in [0-9]*) ;; *) echo "version must start with a digit (1.2.3, 0.1.0-rc.1, 0.0.0-ci.abc1234)" >&2; exit 2 ;; esac
exe=""; [ "$os" = windows ] && exe=".exe"
py="$(command -v python3 || command -v python)"
name="top-recomp-$version-$os-x86_64"
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
root="$stage/$name"
mkdir -p "$root" "$out"

# Tracked files only, minus what the player's archive does not need.
git -C "$here" archive HEAD -- . ':(exclude).github' ':(exclude)tests' ':(exclude)AGENTS.md' ':(exclude)docs/agents' \
    ':(exclude)CODE_OF_CONDUCT.md' ':(exclude)DCO' | tar -x -C "$root"
printf '%s\n' "$version" > "$root/VERSION"
cp "$here/packaging/recomplauncher.json" "$root/recomplauncher.json"
if [ "$os" = windows ]; then
    rm -f "$root/scripts/top"
else
    rm -f "$root/scripts/top.cmd" "$root/scripts/top.ps1"
fi

# Prebuilt generic players (no ROM was configured when they were built: nothing of a game is inside).
if [ -n "$players" ]; then
    mkdir -p "$root/bin"
    for p in top-sfc top-gba; do
        [ -f "$players/$p$exe" ] || { echo "missing $players/$p$exe" >&2; exit 1; }
        cp "$players/$p$exe" "$root/bin/"
    done
fi

# Engine sources, so that the build on the player's machine needs nothing else of ours.
: > "$stage/REVISIONS"
pack_engine() { # name dir [pathspec to leave out]
    [ -n "$2" ] || return 0
    mkdir -p "$root/engine/$1"
    git -C "$2" archive HEAD -- . ':(exclude).github' ${3:+":(exclude)$3"} | tar -x -C "$root/engine/$1"
    echo "$1 $(git -C "$2" rev-parse HEAD)" >> "$stage/REVISIONS"
}
pack_engine snes-core "$snes" tests
pack_engine nds-core "$nds" tests
pack_engine ps2recomp "$ps2"   # its CMakeLists names its tests: they stay
pack_engine overlay "$overlay" tests
# The sources the overlay builds with, as the player's CMake takes them (FETCHCONTENT_SOURCE_DIR_*): never downloaded on the player's machine.
if [ -n "$imgui" ]; then
    mkdir -p "$root/engine/imgui"
    tar --force-local -xzf "$imgui" --strip-components=1 -C "$root/engine/imgui" --exclude='*/examples' --exclude='*/docs' --exclude='*/.github'
    [ -f "$root/engine/imgui/imgui.cpp" ] || { echo "$imgui is not a Dear ImGui source tarball" >&2; exit 1; }
    echo "imgui $(tar --force-local -tzf "$imgui" | sed -n 1p | cut -d/ -f1)" >> "$stage/REVISIONS"
fi
if [ -n "$json" ]; then
    mkdir -p "$root/engine/nlohmann_json"
    tar --force-local -xJf "$json" --strip-components=1 -C "$root/engine/nlohmann_json"
    [ -f "$root/engine/nlohmann_json/CMakeLists.txt" ] || { echo "$json is not the nlohmann/json source tarball (json.tar.xz)" >&2; exit 1; }
    echo "nlohmann_json $(sed -n 's/.*nlohmann_json VERSION \([0-9.]*\).*/\1/p' "$root/engine/nlohmann_json/CMakeLists.txt" | head -1)" >> "$stage/REVISIONS"
fi
if [ -n "$overlay" ] && { [ -z "$imgui" ] || [ -z "$json" ]; }; then
    echo "package.sh: --overlay needs --imgui and --nlohmann-json (the player's build would download them)" >&2
    exit 1
fi
if [ -s "$stage/REVISIONS" ]; then
    mv "$stage/REVISIONS" "$root/engine/REVISIONS"
    # The Rust players find their engines under engine/ instead of the sibling checkouts of a development tree.
    sed -i 's#\.\./\.\./\.\./snes-core/#../engine/snes-core/#' "$root/sfc/Cargo.toml"
    sed -i 's#\.\./\.\./\.\./nds-core/#../engine/nds-core/#' "$root/gba/Cargo.toml"
    # The engines are workspaces of their own.
    sed -i 's#^members = \(.*\)#members = \1\nexclude = ["engine"]#' "$root/Cargo.toml"
fi

if [ -n "$pyembed" ]; then
    mkdir -p "$root/runtime/python"
    "$py" -c 'import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "$pyembed" "$root/runtime/python"
fi

if [ -n "$pystandalone" ]; then
    mkdir -p "$root/runtime"
    tar -xzf "$pystandalone" -C "$root/runtime"
    [ -x "$root/runtime/python/bin/python3" ] || { echo "$pystandalone does not hold python/bin/python3" >&2; exit 1; }
    # Only the interpreter runs on the player's machine: drop headers, manuals, terminfo and the link-time name of libpython.
    rm -rf "$root/runtime/python/include" "$root/runtime/python/share" "$root/runtime/python/lib/pkgconfig"
    rm -f "$root"/runtime/python/lib/libpython*.so
fi
if [ -n "$sdl3" ]; then
    [ -f "$sdl3/lib/libSDL3.a" ] && [ -d "$sdl3/lib/cmake/SDL3" ] || { echo "$sdl3 is not the output of scripts/build-sdl3.sh" >&2; exit 1; }
    mkdir -p "$root/sdl3"
    cp -a "$sdl3/." "$root/sdl3/"
fi
if [ -n "$sdl3src" ]; then
    mkdir -p "$root/sdl3-src"
    tar --force-local -xzf "$sdl3src" --strip-components=1 -C "$root/sdl3-src" --exclude='*/test' --exclude='*/docs' --exclude='*/Xcode' --exclude='*/android-project' \
        --exclude='*/VisualC' --exclude='*/VisualC-GDK' --exclude='*/VisualC-WinRT' --exclude='*/.github'
    [ -f "$root/sdl3-src/CMakeLists.txt" ] || { echo "$sdl3src is not an SDL3 source tarball" >&2; exit 1; }
fi

if [ -n "$playerlib" ]; then
    lib="libtorec_player.so"; [ "$os" = windows ] && lib="torec_player.dll"
    [ -f "$playerlib/$lib" ] && [ -d "$playerlib/LICENSES" ] || { echo "$playerlib is not the output of scripts/build-overlay-player.sh for $os (no $lib or LICENSES/)" >&2; exit 1; }
    mkdir -p "$root/playerlib"
    cp -rL "$playerlib/." "$root/playerlib/"
    chmod 755 "$root/playerlib/$lib"
fi

# Nothing derived from a game may be in the archive: refuse and stop when one name looks like it.
if (cd "$stage" && find "$name" -type f | grep -Ei '\.(iso|bin|cue|img|sfc|smc|gba|dol|rel|pbp|cso|sav|srm|mcd|mcr)$|/generated/|/extracted/|/saves/'); then
    echo "package.sh: game-derived file names in the archive (listed above)" >&2
    exit 1
fi

archive="$out/$name.$([ "$os" = windows ] && echo zip || echo tar.gz)"
rm -f "$archive"
if [ "$os" = windows ]; then
    "$py" - "$stage" "$name" "$archive" <<'PY'
import sys, zipfile
from pathlib import Path
stage, name, archive = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted((stage / name).rglob("*")):
        if p.is_file():
            z.write(p, p.relative_to(stage).as_posix())
PY
else
    # The launcher refuses an archive with any link, symbolic or hard: store every link as a copy of its target.
    tar --dereference --hard-dereference --sort=name --owner=0 --group=0 --numeric-owner -C "$stage" -czf "$archive" "$name"
    links="$(tar -tvzf "$archive" | grep -c '^[lh]' || true)"
    [ "$links" = 0 ] || { echo "package.sh: $links links left in $archive" >&2; exit 1; }
fi
(cd "$out" && sha256sum "$(basename "$archive")" > SHA256SUMS.new && cat SHA256SUMS.new >> SHA256SUMS && rm SHA256SUMS.new)
echo "packaged: $archive"
