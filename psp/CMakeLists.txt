cmake_minimum_required(VERSION 3.20)
# Windows: the player links the C and C++ runtimes statically (MSVC /MT; MinGW-w64 -static below), so it runs on a machine
# that has no Visual C++ redistributable and no compiler DLLs. This must precede project(); it reaches ps2recomp, SDL3 and the settings overlay too.
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
project(top_psp LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release)
endif()

# ps2recomp (the To-Recomp checkout) provides psprt, the runner and psp-gen.
set(PS2RECOMP_DIR "${CMAKE_SOURCE_DIR}/../../ps2recomp" CACHE PATH "Path to the ps2recomp checkout")
# Code generated from the player's own disc by `top prepare` (never committed): the library `game_recomp`.
set(GENERATED_DIR "${CMAKE_SOURCE_DIR}/../generated/psp-jp-fve" CACHE PATH "Output of psp-gen")
if(NOT EXISTS "${GENERATED_DIR}/CMakeLists.txt")
  message(FATAL_ERROR "No generated code in ${GENERATED_DIR}. Run `top prepare` first.")
endif()

add_subdirectory(${PS2RECOMP_DIR} ps2recomp EXCLUDE_FROM_ALL)
add_subdirectory(${GENERATED_DIR} game)

# The picture and the sound must not depend on the CPU the game code is compiled for: psprt carries -ffp-contract=off as a PUBLIC compile option, which reaches
# the generated game code (its inline floating point operations) through the link below. An engine checkout without it would give a player whose output
# differs from the others', so refuse it.
get_target_property(PLAYER_FP_OPTIONS psprt INTERFACE_COMPILE_OPTIONS)
if(NOT PLAYER_FP_OPTIONS MATCHES "ffp-contract=off")
  message(FATAL_ERROR "psprt in ${PS2RECOMP_DIR} does not compile with -ffp-contract=off: use a ps2recomp checkout of this release (docs/adr/0008 of ps2recomp)")
endif()

add_executable(top_psp src/main.cpp)
target_include_directories(top_psp PRIVATE ${GENERATED_DIR})
target_link_libraries(top_psp PRIVATE game_recomp psprt_runner)
if(MINGW)
  target_link_options(top_psp PRIVATE -static)
endif()
