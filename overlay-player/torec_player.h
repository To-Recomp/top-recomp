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
#define TOREC_PLAYER_ABI 3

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

/* What the player can honour, TorecPlayerConfig.caps: the overlay hides the rows of the others (a row is never dead). */
enum {
    TOREC_CAP_SPEED = 1u << 0,       /* [emulation] speed and the fast_forward control */
    TOREC_CAP_PAUSE = 1u << 1,       /* [emulation] pause_in_menu: the player freezes frames and sound when TorecPoll.paused */
    TOREC_CAP_STATES = 1u << 2,      /* save states: the player acts on TorecPoll.state_op; needs data_dir */
    TOREC_CAP_RESOLUTION = 1u << 3,  /* [video] resolution 1..4 */
    TOREC_CAP_WIDESCREEN = 1u << 4,  /* [video] aspect "wide" */
    TOREC_CAP_LANGUAGE = 1u << 5     /* [game] language */
};

/* TorecPoll.state_op */
enum { TOREC_STATE_NONE = 0, TOREC_STATE_SAVE = 1, TOREC_STATE_LOAD = 2 };

typedef struct TorecPlayerConfig {
    uint32_t abi;               /* TOREC_PLAYER_ABI */
    const char* title;          /* window title */
    int32_t width, height;      /* the picture's size: the window is that times the scale */
    const char* manifest;       /* the game's recomplauncher.json; NULL = no overlay (the built-in defaults apply) */
    const char* data_dir;       /* {data}: where settings.toml lives; NULL = none */
    int32_t scale;              /* command-line override of video/scale; 0 = the setting */
    int32_t fullscreen;         /* command-line override of video/fullscreen: -1 = the setting, 0 or 1 */
    uint32_t caps;              /* TOREC_CAP_* */
} TorecPlayerConfig;

typedef struct TorecPoll {
    uint32_t actions;  /* TOREC_* held now; 0 while the overlay is open */
    int32_t quit;      /* the window was closed or Quit chosen in the overlay */
    int32_t fast;      /* the fast_forward control (keys/fast_forward, pad/fast_forward; Tab by default) is held, the overlay being closed */
    int32_t overlay;   /* the overlay is open */
    float volume;      /* audio/volume, 0..1 */
    uint32_t audio_generation;  /* changes when the player picked another sound output (audio/device): call torec_player_audio_open again */
    int32_t paused;     /* the overlay is open and [emulation] pause_in_menu is on (TOREC_CAP_PAUSE): run no frame, make no sound */
    int32_t speed;      /* [emulation] speed: 1, 2 or 4 (TOREC_CAP_SPEED) */
    int32_t resolution; /* [video] resolution, 1..4 (TOREC_CAP_RESOLUTION) */
    int32_t wide;       /* [video] aspect is "wide" (TOREC_CAP_WIDESCREEN) */
    int32_t state_op;   /* TOREC_STATE_*: the player is asked once (the overlay's Save / Load state, or the state_save / state_load control) */
    int32_t state_slot; /* [emulation] state_slot, 1..4: the slot state_op acts on; the files are <data_dir>/states/slot<N>.state */
    int32_t ui_french;  /* the overlay's language is French: the texts of torec_player_notify */
    char language[8];   /* [game] language: "" (the game decides), "en", "de", "fr", "it", "es" (TOREC_CAP_LANGUAGE) */
} TorecPoll;

typedef struct TorecPlayer TorecPlayer;

/* NULL with a message in `error` when there is no window (no display, no OpenGL 3.3). */
TOREC_API TorecPlayer* torec_player_open(const TorecPlayerConfig* config, char* error, size_t error_size);
TOREC_API void torec_player_close(TorecPlayer* player);
/* Serves the window's events and reads the devices. */
TOREC_API void torec_player_poll(TorecPlayer* player, TorecPoll* out);
/* Shows a picture of width x height pixels (0x00RRGGBB, rows from the top) with the overlay over it, and swaps. logical_width x
 * logical_height is the size of the picture at one pixel per console pixel (the config's size, or wider for the wide aspect): the
 * window is that times the scale and a nearest picture is shown at a whole multiple of it, whatever the picture's own size
 * (a picture of 2x the logical size is an internal resolution of 2). */
TOREC_API void torec_player_present(TorecPlayer* player, const uint32_t* pixels, int32_t width, int32_t height, int32_t logical_width,
                                    int32_t logical_height);
/* Tells the player a thing in the overlay's language: the outcome of a state_op. Shown in the overlay's notice line when it is open,
 * else as a toast over the picture. `error` != 0: drawn as an error. */
TOREC_API void torec_player_notify(TorecPlayer* player, const char* message, int32_t error);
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
