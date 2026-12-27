#!/usr/bin/env bash
# Builds torec_player, the window of the SFC and GBA players with the settings overlay (overlay-player/), into <out>: the library
# (libtorec_player.so, or torec_player.dll on Windows) and LICENSES/. The release archive carries it as playerlib/: the Rust players
# load it at run time, so the player's machine needs no C++ toolchain, no SDL3 and no download.
#
#   scripts/build-overlay-player.sh <out> [--overlay DIR] [--sdl3 PREFIX] [--no-static-cxx]
#
#   --overlay DIR   the To-Recomp/overlay checkout (default: ../overlay next to this repository, as in a development tree and in CI)
#   --sdl3 PREFIX   an installed static SDL3 to link (a CMake prefix); without it SDL3 is downloaded and built (release-3.2.28)
#   --no-static-cxx Linux: link libstdc++ dynamically (a machine without libstdc++.a; the result is for this machine only)
# The libraries SDL3 needs to be BUILT with its X11, Wayland, audio and gamepad backends (all loaded at run time) are the ones the
# release workflow installs.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
out="$(mkdir -p "${1:?usage: build-overlay-player.sh <out> [--overlay DIR] [--sdl3 PREFIX]}" && cd "$1" && pwd)"
shift
overlay="$here/../overlay" sdl3="" static=ON
while [ $# -gt 0 ]; do
    case "$1" in
        --overlay) overlay="$(cd "$2" && pwd)"; shift 2 ;;
        --sdl3) sdl3="$(cd "$2" && pwd)"; shift 2 ;;
        --no-static-cxx) static=OFF; shift ;;
        *) echo "unknown option $1" >&2; exit 2 ;;
    esac
done
[ -f "$overlay/CMakeLists.txt" ] || { echo "no overlay checkout at $overlay (--overlay DIR)" >&2; exit 1; }
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
args=(-DCMAKE_BUILD_TYPE=Release "-DTOREC_OVERLAY_DIR=$overlay" "-DTOREC_PLAYER_STATIC_CXX=$static")
if [ -n "$sdl3" ]; then args+=("-DCMAKE_PREFIX_PATH=$sdl3"); else args+=(-DTOREC_FETCH_SDL3=ON); fi
cmake -S "$here/overlay-player" -B "$work/build" "${args[@]}"
cmake --build "$work/build" --target torec_player --config Release -j"$(nproc 2>/dev/null || echo 4)"
cmake --install "$work/build" --config Release --prefix "$out"
ls "$out" "$out/LICENSES"
