cmake_minimum_required(VERSION 3.20)
# Lists the video and audio drivers of the SDL3 that find_package finds (the one the PlayStation and PSP players link). `top prepare` runs it
# before the long build and refuses an SDL3 with no real driver. Linux only; it needs no display and opens no device.
project(sdl_probe LANGUAGES C)
find_package(SDL3 CONFIG REQUIRED)
add_executable(sdl_probe sdl_probe.c)
if(TARGET SDL3::SDL3)
  target_link_libraries(sdl_probe PRIVATE SDL3::SDL3)
elseif(TARGET SDL3::SDL3-static)
  target_link_libraries(sdl_probe PRIVATE SDL3::SDL3-static)
else()
  target_link_libraries(sdl_probe PRIVATE SDL3::SDL3-shared)
endif()
