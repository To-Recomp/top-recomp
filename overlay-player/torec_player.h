/* SPDX-License-Identifier: GPL-3.0-only
 *
 * torec_player: the window of the Rust players (top-sfc, top-gba). One SDL3 window with an OpenGL 3.3 context that shows
 * the console's picture, reads the keyboard and the pads through the bindings of settings.toml, and carries the shared
 * settings overlay (To-Recomp/overlay). Loaded at run time (dlopen / LoadLibrary) by the players; everything here is C so
 * that nothing but this header is shared with them.
 *
 * All calls come from one thread, the one that opens the player.
 */
#ifndef TOREC_PLAYER_H
#define TOREC_PLAYER_H

#include <stddef.h>
#include <stdint.h>

/* The library exports exactly these calls (the build defines TOREC_PLAYER_BUILD); the players look them up by name. */
#if defined(TOREC_PLAYER_BUILD) && defined(_WIN32)
#define TOREC_API __declspec(dllexport)
#elif defined(TOREC_PLAYER_BUILD)
#define TOREC_API __attribute__((visibility("default")))
#else
#define TOREC_API
#endif

#ifdef __cplusplus
extern "C" {
#endif

/* Bumped with every change of the structures or the calls below; a player refuses a library of another version. */
#define TOREC_PLAYER_ABI 2

/* The console's buttons by position (a console ignores the ones it lacks): the bits of TorecPoll.actions, and the names of
 * the keys of [keys] and [pad] in settings.toml (up, down, left, right, south, east, west, north, l1, r1, l2, r2, start,
 * select). */
enum {
    TOREC_UP = 1u << 0,
    TOREC_DOWN = 1u << 1,
    TOREC_LEFT = 1u << 2,
    TOREC_RIGHT = 1u << 3,
    TOREC_SOUTH = 1u << 4,
    TOREC_EAST = 1u << 5,
    TOREC_WEST = 1u << 6,
    TOREC_NORTH = 1u << 7,
    TOREC_L1 = 1u << 8,
    TOREC_R1 = 1u << 9,
    TOREC_L2 = 1u << 10,
    TOREC_R2 = 1u << 11,
    TOREC_START = 1u << 12,
    TOREC_SELECT = 1u << 13
};

typedef struct TorecPlayerConfig {
    uint32_t abi;               /* TOREC_PLAYER_ABI */
    const char* title;          /* window title */
    int32_t width, height;      /* the picture's size: the window is that times the scale */
    const char* manifest;       /* the game's recomplauncher.json; NULL = no overlay (the built-in defaults apply) */
    const char* data_dir;       /* {data}: where settings.toml lives; NULL = none */
    int32_t scale;              /* command-line override of video/scale; 0 = the setting */
    int32_t fullscreen;         /* command-line override of video/fullscreen: -1 = the setting, 0 or 1 */
} TorecPlayerConfig;

typedef struct TorecPoll {
    uint32_t actions;  /* TOREC_* held now; 0 while the overlay is open */
    int32_t quit;      /* the window was closed or Quit chosen in the overlay */
    int32_t fast;      /* the fast-forward key (Tab) is held */
    int32_t overlay;   /* the overlay is open */
    float volume;      /* audio/volume, 0..1 */
    uint32_t audio_generation;  /* changes when the player picked another sound output (audio/device): call torec_player_audio_open again */
} TorecPoll;

typedef struct TorecPlayer TorecPlayer;

/* NULL with a message in `error` when there is no window (no display, no OpenGL 3.3). */
TOREC_API TorecPlayer* torec_player_open(const TorecPlayerConfig* config, char* error, size_t error_size);
TOREC_API void torec_player_close(TorecPlayer* player);
/* Serves the window's events and reads the devices. */
TOREC_API void torec_player_poll(TorecPlayer* player, TorecPoll* out);
/* Shows a picture of width x height pixels (0x00RRGGBB, rows from the top) with the overlay over it, and swaps. */
TOREC_API void torec_player_present(TorecPlayer* player, const uint32_t* pixels, int32_t width, int32_t height);
/* Sound. The output named by audio/device (the system's default when empty or gone) is opened by torec_player_audio_open, paused, as
 * 32-bit float stereo at the device's own rate, which it returns (0: no sound output; the player plays without sound). Another call
 * closes the stream before it opens the next one, so that nothing runs the callback any more when it returns. torec_player_audio_start
 * then sets the callback and starts the stream: from SDL's audio thread, `callback(user, out, frames)` fills `out` with `frames`
 * stereo frames (interleaved L R). The stream ends with torec_player_close. */
typedef void (*TorecAudioCallback)(void* user, float* out, int32_t frames);
TOREC_API int32_t torec_player_audio_open(TorecPlayer* player);
TOREC_API void torec_player_audio_start(TorecPlayer* player, TorecAudioCallback callback, void* user);
TOREC_API uint32_t torec_player_abi(void);

#ifdef __cplusplus
}
#endif
#endif
