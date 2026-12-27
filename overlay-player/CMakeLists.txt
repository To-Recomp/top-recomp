# SPDX-License-Identifier: GPL-3.0-only
#
# torec_player: the window of the Rust players (top-sfc, top-gba) with the settings overlay, as one shared library with a C
# interface (torec_player.h) that the players load at run time. SDL3, Dear ImGui and the overlay are linked statically inside it,
# so the library needs nothing from the machine but its window system and OpenGL, and a Rust build needs no C++ toolchain: the
# release archive carries it prebuilt (scripts/build-overlay-player.sh).
#
#   cmake -S overlay-player -B build -DTOREC_OVERLAY_DIR=../overlay [-DTOREC_FETCH_SDL3=ON | -DCMAKE_PREFIX_PATH=<SDL3 prefix>]
cmake_minimum_required(VERSION 3.20)
project(torec_player LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(CMAKE_CXX_VISIBILITY_PRESET hidden)
set(CMAKE_C_VISIBILITY_PRESET hidden)
set(CMAKE_VISIBILITY_INLINES_HIDDEN ON)
if(MSVC)
    set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
endif()

set(TOREC_OVERLAY_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../overlay" CACHE PATH "The To-Recomp/overlay checkout")
set(TOREC_OVERLAY_TESTS OFF CACHE BOOL "" FORCE)
set(TOREC_OVERLAY_UI ON CACHE BOOL "" FORCE)
add_subdirectory(${TOREC_OVERLAY_DIR} overlay EXCLUDE_FROM_ALL)

add_library(torec_player SHARED src/player.cpp)
target_compile_definitions(torec_player PRIVATE TOREC_PLAYER_BUILD)
target_include_directories(torec_player PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(torec_player PRIVATE torecomp_overlay)
set_target_properties(torec_player PROPERTIES OUTPUT_NAME torec_player)
if(UNIX)
    # Only the C interface leaves the library. The release build also carries the C++ runtime inside it (the player's machine
    # may have none); a development machine without libstdc++.a configures with -DTOREC_PLAYER_STATIC_CXX=OFF.
    option(TOREC_PLAYER_STATIC_CXX "Link libstdc++ and libgcc statically" ON)
    target_link_options(torec_player PRIVATE -Wl,--exclude-libs,ALL)
    if(TOREC_PLAYER_STATIC_CXX)
        target_link_options(torec_player PRIVATE -static-libstdc++ -static-libgcc)
    endif()
endif()

# `cmake --install --prefix DIR`: the library and the licences of what is inside it (SDL3 zlib, Dear ImGui MIT, nlohmann/json MIT,
# the overlay's fonts OFL and icons ISC), as the archive carries them.
install(TARGETS torec_player RUNTIME DESTINATION . LIBRARY DESTINATION .)
install(FILES ${TOREC_OVERLAY_DIR}/LICENSE DESTINATION LICENSES RENAME overlay-LICENSE)
install(FILES ${TOREC_OVERLAY_DIR}/src/ui/assets/OFL.txt DESTINATION LICENSES RENAME OverlaySans-OFL.txt)
install(FILES ${TOREC_OVERLAY_DIR}/src/ui/assets/LICENSE-lucide.txt DESTINATION LICENSES RENAME Lucide-LICENSE.txt)
if(TOREC_IMGUI_LICENSE)
    install(FILES ${TOREC_IMGUI_LICENSE} DESTINATION LICENSES RENAME imgui-LICENSE.txt)
endif()
include(FetchContent)
foreach(dep SDL3 nlohmann_json)
    string(TOLOWER ${dep} dep_lower)
    FetchContent_GetProperties(${dep_lower})
    if(${dep_lower}_POPULATED)
        file(GLOB found ${${dep_lower}_SOURCE_DIR}/LICENSE.txt ${${dep_lower}_SOURCE_DIR}/LICENSE.MIT)
        foreach(f ${found})
            get_filename_component(name ${f} NAME)
            install(FILES ${f} DESTINATION LICENSES RENAME ${dep}-${name})
        endforeach()
    endif()
endforeach()
if(NOT TARGET SDL3-static AND DEFINED SDL3_DIR)
    # An installed SDL3: its licence sits under share/licenses/SDL3 of the prefix.
    file(GLOB sdl_license ${SDL3_DIR}/../../../share/licenses/SDL3/LICENSE.txt)
    foreach(f ${sdl_license})
        install(FILES ${f} DESTINATION LICENSES RENAME SDL3-LICENSE.txt)
    endforeach()
endif()
