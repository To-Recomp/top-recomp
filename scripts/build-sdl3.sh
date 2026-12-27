#!/usr/bin/env bash
# Builds the SDL3 that the Linux release archive carries in sdl3/ (headers, libSDL3.a, cmake package), for the PlayStation and PSP players that
# `top prepare` builds on the player's machine.
#
#   scripts/build-sdl3.sh <prefix>
#
# SDL3 is linked statically and loads every window, sound and gamepad library at run time (dlopen): X11 and Wayland (with
# libdecor), PulseAudio, PipeWire and ALSA, KMS/DRM, libudev, and the OpenGL and EGL libraries of the graphics driver. So the player needs no -devel
# package and no SDL3 package, and one build runs on any desktop. The libraries needed to BUILD it (headers only matter here) are listed in the release
# workflow; a backend whose header was missing would be left out silently by SDL's configure, so this script refuses that.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
prefix="$(mkdir -p "${1:?usage: build-sdl3.sh <prefix>}" && cd "$1" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

"$here/fetch-deps.sh" "$work/dl" >/dev/null
tar xzf "$work/dl/sdl3.tar.gz" -C "$work"
src="$(echo "$work"/SDL3-*)"
version="${src##*SDL3-}"

cmake -S "$src" -B "$work/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$prefix" -DCMAKE_INSTALL_LIBDIR=lib \
    -DSDL_STATIC=ON -DSDL_SHARED=OFF -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF -DSDL_INSTALL_TESTS=OFF -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
    -DSDL_DEPS_SHARED=ON -DSDL_X11=ON -DSDL_WAYLAND=ON -DSDL_WAYLAND_LIBDECOR=ON -DSDL_PULSEAUDIO=ON -DSDL_PIPEWIRE=ON -DSDL_ALSA=ON -DSDL_KMSDRM=ON \
    -DSDL_RPATH=OFF
# Every backend must be there and loaded with dlopen (the generated config header says so).
cfg="$(find "$work/build" -name SDL_build_config.h | head -1)"
[ -n "$cfg" ] || { echo "build-sdl3.sh: no generated SDL_build_config.h" >&2; exit 1; }
for d in VIDEO_DRIVER_X11_DYNAMIC VIDEO_DRIVER_WAYLAND_DYNAMIC VIDEO_DRIVER_WAYLAND_DYNAMIC_LIBDECOR AUDIO_DRIVER_PULSEAUDIO_DYNAMIC \
         AUDIO_DRIVER_PIPEWIRE_DYNAMIC AUDIO_DRIVER_ALSA_DYNAMIC; do
    grep -Eq "^#define SDL_$d " "$cfg" || { echo "build-sdl3.sh: SDL_$d is not enabled (a -dev package is missing on this machine)" >&2; exit 1; }
done
for d in VIDEO_OPENGL_EGL VIDEO_OPENGL_GLX VIDEO_OPENGL; do
    grep -Eq "^#define SDL_$d 1" "$cfg" || { echo "build-sdl3.sh: SDL_$d is not enabled (a -dev package is missing on this machine)" >&2; exit 1; }
done
cmake --build "$work/build" -j"$(nproc)"
cmake --install "$work/build"
# What a static, relocatable cmake package needs; the rest (pkg-config, man pages) is not read by anything.
rm -rf "$prefix/bin" "$prefix/share" "$prefix/lib/pkgconfig"
echo "$version" > "$prefix/VERSION"
cp "$src/LICENSE.txt" "$prefix/LICENSE-SDL3.txt"
