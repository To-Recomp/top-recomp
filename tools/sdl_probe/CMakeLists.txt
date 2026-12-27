cmake_minimum_required(VERSION 3.20)
# Lists the video and audio drivers of the SDL2 that find_package finds (the one the PlayStation and PSP players link). `top prepare` runs it
# before the long build and refuses an SDL2 with no real driver. Linux only; it needs no display and opens no device.
project(sdl_probe LANGUAGES C)
find_package(SDL2 CONFIG REQUIRED)
add_executable(sdl_probe sdl_probe.c)
if(TARGET SDL2::SDL2)
  target_link_libraries(sdl_probe PRIVATE SDL2::SDL2)
elseif(TARGET SDL2::SDL2-static)
  target_link_libraries(sdl_probe PRIVATE SDL2::SDL2-static)
else()
  target_link_libraries(sdl_probe PRIVATE SDL2-static)
endif()
