// SPDX-License-Identifier: GPL-3.0-or-later
// Tales of Phantasia (PSP, Full Voice Edition): runs the code generated from the player's disc (generated/psp-*, see scripts/prepare-psp.sh) on psprt.
#include "game.hpp"
#include "runner.hpp"

int main(int argc, char** argv) { return psprt::run_game(argc, argv, game::register_game); }
