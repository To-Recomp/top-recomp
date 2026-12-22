// SPDX-License-Identifier: GPL-3.0-or-later
// Tales of Phantasia (PlayStation): runs the code generated from the player's disc (generated/ps1-*, see `top prepare`) on ps1rt.
#include "game.hpp"
#include "runner.hpp"

int main(int argc, char** argv) { return ps1rt::run_game(argc, argv, game::register_game, "Tales of Phantasia"); }
