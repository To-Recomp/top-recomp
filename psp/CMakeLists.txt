cmake_minimum_required(VERSION 3.20)
project(top_psp LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release)
endif()

# ps2recomp (the To-Recomp checkout) provides psprt, the runner and psp-gen.
set(PS2RECOMP_DIR "${CMAKE_SOURCE_DIR}/../../ps2recomp" CACHE PATH "Path to the ps2recomp checkout")
# Code generated from the player's own disc by scripts/prepare-psp.sh (never committed): the library `game_recomp`.
set(GENERATED_DIR "${CMAKE_SOURCE_DIR}/../generated/psp-jp-fve" CACHE PATH "Output of psp-gen")
if(NOT EXISTS "${GENERATED_DIR}/CMakeLists.txt")
  message(FATAL_ERROR "No generated code in ${GENERATED_DIR}. Run scripts/prepare-psp.sh first.")
endif()

add_subdirectory(${PS2RECOMP_DIR} ps2recomp EXCLUDE_FROM_ALL)
add_subdirectory(${GENERATED_DIR} game)

add_executable(top_psp src/main.cpp)
target_include_directories(top_psp PRIVATE ${GENERATED_DIR})
target_link_libraries(top_psp PRIVATE game_recomp psprt_runner)
