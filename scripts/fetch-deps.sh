#!/usr/bin/env bash
# Downloads the third-party sources the release archive carries for the PlayStation and PSP players (pinned, SHA-256 checked), so that `top prepare`
# downloads nothing on the player's machine: SDL3 (the window, the sound and the controllers), Dear ImGui and nlohmann/json (the settings overlay).
#
#   scripts/fetch-deps.sh <dir>        writes <dir>/sdl3.tar.gz, <dir>/imgui.tar.gz and <dir>/json.tar.xz
#
# These pins are the only place the versions are written: scripts/build-sdl3.sh and the release workflow read the files this makes.
set -euo pipefail
dir="$(mkdir -p "${1:?usage: fetch-deps.sh <dir>}" && cd "$1" && pwd)"
fetch() { # file url sha256
    if [ -f "$dir/$1" ] && echo "$3  $dir/$1" | sha256sum -c - >/dev/null 2>&1; then return 0; fi
    curl -sSfL --retry 3 -o "$dir/$1" "$2"
    echo "$3  $dir/$1" | sha256sum -c -
}
fetch sdl3.tar.gz  https://github.com/libsdl-org/SDL/releases/download/release-3.2.28/SDL3-3.2.28.tar.gz           1330671214d146f8aeb1ed399fc3e081873cdb38b5189d1f8bb6ab15bbc04211
fetch imgui.tar.gz https://github.com/ocornut/imgui/archive/refs/tags/v1.92.5.tar.gz                              0eb50fe9aeba1a51f96b5843c7f630a32ed2e9362d693c61b87e4fa870cf826d
fetch json.tar.xz  https://github.com/nlohmann/json/releases/download/v3.11.3/json.tar.xz                         d6c65aca6b1ed68e7a182f4757257b107ae403032760ed6ef121c9d55e81757d
