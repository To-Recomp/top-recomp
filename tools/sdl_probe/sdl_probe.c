/* Prints the drivers compiled into SDL2: "video: x11 wayland ..." and "audio: pulseaudio ...". tools/top.py reads it. */
#define SDL_MAIN_HANDLED
#include <SDL.h>
#include <stdio.h>

int main(void) {
  printf("video:");
  for (int i = 0; i < SDL_GetNumVideoDrivers(); i++) printf(" %s", SDL_GetVideoDriver(i));
  printf("\naudio:");
  for (int i = 0; i < SDL_GetNumAudioDrivers(); i++) printf(" %s", SDL_GetAudioDriver(i));
  printf("\n");
  return 0;
}
