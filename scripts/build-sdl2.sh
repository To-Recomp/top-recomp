#!/usr/bin/env bash
# Builds the SDL2 that the Linux release archive carries in sdl2/ (headers, libSDL2.a, cmake package), for the PlayStation and PSP
# players that `top prepare` builds on the player's machine.
#
#   scripts/build-sdl2.sh <prefix>
#
# SDL2 is linked statically and loads every window, sound and gamepad library at run time (dlopen): X11 and Wayland (with
# libdecor), PulseAudio, PipeWire and ALSA, KMS/DRM, libudev. So the player needs no -devel package and no SDL2 package, and one
# build runs on any desktop. The libraries needed to BUILD it (headers only matter here) are listed in the release workflow;
# a backend whose header was missing would be left out silently by SDL's configure, so this script refuses that.
set -euo pipefail
version=2.32.10
sha256=5f5993c530f084535c65a6879e9b26ad441169b3e25d789d83287040a9ca5165
prefix="$(mkdir -p "${1:?usage: build-sdl2.sh <prefix>}" && cd "$1" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

curl -sSfL -o "$work/sdl2.tar.gz" "https://github.com/libsdl-org/SDL/releases/download/release-$version/SDL2-$version.tar.gz"
echo "$sha256  $work/sdl2.tar.gz" | sha256sum -c -
tar xzf "$work/sdl2.tar.gz" -C "$work"
src="$work/SDL2-$version"

cmake -S "$src" -B "$work/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$prefix" -DCMAKE_INSTALL_LIBDIR=lib \
    -DSDL_STATIC=ON -DSDL_SHARED=OFF -DSDL_TEST=OFF -DSDL_INSTALL_TESTS=OFF -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
    -DSDL_X11=ON -DSDL_X11_SHARED=ON -DSDL_WAYLAND=ON -DSDL_WAYLAND_SHARED=ON -DSDL_WAYLAND_LIBDECOR=ON -DSDL_WAYLAND_LIBDECOR_SHARED=ON \
    -DSDL_PULSEAUDIO=ON -DSDL_PULSEAUDIO_SHARED=ON -DSDL_PIPEWIRE=ON -DSDL_PIPEWIRE_SHARED=ON -DSDL_ALSA=ON -DSDL_ALSA_SHARED=ON \
    -DSDL_KMSDRM=ON -DSDL_KMSDRM_SHARED=ON -DSDL_RPATH=OFF
# Every backend must be there and loaded with dlopen (the generated config header says so).
cfg="$work/build/include/SDL2/SDL_config.h"
[ -f "$cfg" ] || cfg="$(find "$work/build" -name SDL_config.h | head -1)"
for d in VIDEO_DRIVER_X11_DYNAMIC VIDEO_DRIVER_WAYLAND_DYNAMIC VIDEO_DRIVER_WAYLAND_DYNAMIC_LIBDECOR AUDIO_DRIVER_PULSEAUDIO_DYNAMIC \
         AUDIO_DRIVER_PIPEWIRE_DYNAMIC AUDIO_DRIVER_ALSA_DYNAMIC; do
    grep -Eq "^#define SDL_$d " "$cfg" || { echo "build-sdl2.sh: SDL_$d is not enabled (a -dev package is missing on this machine)" >&2; exit 1; }
done
cmake --build "$work/build" -j"$(nproc)"
cmake --install "$work/build"
# What a static, relocatable cmake package needs; the rest (sdl2-config, pkg-config, aclocal) is not read by anything.
rm -rf "$prefix/bin" "$prefix/share/aclocal" "$prefix/lib/pkgconfig"
echo "$version" > "$prefix/VERSION"
