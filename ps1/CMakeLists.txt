cmake_minimum_required(VERSION 3.20)
project(top_ps1 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release)
endif()

# ps2recomp (the To-Recomp checkout) provides ps1rt, the runner and ps1-gen.
set(PS2RECOMP_DIR "${CMAKE_SOURCE_DIR}/../../ps2recomp" CACHE PATH "Path to the ps2recomp checkout")
# Code generated from the player's own disc by scripts/prepare-ps1.sh (never committed): the library `game_recomp`.
set(GENERATED_DIR "${CMAKE_SOURCE_DIR}/../generated/ps1-jp" CACHE PATH "Output of ps1-gen")
if(NOT EXISTS "${GENERATED_DIR}/CMakeLists.txt")
  message(FATAL_ERROR "No generated code in ${GENERATED_DIR}. Run scripts/prepare-ps1.sh first.")
endif()

add_subdirectory(${PS2RECOMP_DIR} ps2recomp EXCLUDE_FROM_ALL)
add_subdirectory(${GENERATED_DIR} game)

add_executable(top_ps1 src/main.cpp)
target_include_directories(top_ps1 PRIVATE ${GENERATED_DIR})
target_link_libraries(top_ps1 PRIVATE game_recomp ps1rt_runner)
