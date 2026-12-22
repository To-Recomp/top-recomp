"""The input-script generators are the contract of the acceptance runs: the frames and masks must not drift."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import gba_scripts  # noqa: E402
import sfc_scripts  # noqa: E402


def parse(text):
    return [tuple(int(x, 16) if i else int(x) for i, x in enumerate(l.split())) for l in text.splitlines()]


class ScriptTests(unittest.TestCase):
    def test_taps_hold_four_frames_and_merge_simultaneous_presses(self):
        self.assertEqual(sfc_scripts.taps([(10, "A"), (10, "B"), (20, "START")]), "10 8080\n14 0\n20 1000\n24 0\n")
        self.assertEqual(gba_scripts.taps([(10, "A"), (10, "B")]), "10 3\n14 0\n")

    def test_lcg_scripts_are_deterministic_and_seed_dependent(self):
        self.assertEqual(sfc_scripts.lcg_script(12345, 2000), sfc_scripts.lcg_script(12345, 2000))
        self.assertNotEqual(sfc_scripts.lcg_script(1, 2000), sfc_scripts.lcg_script(2, 2000))
        self.assertEqual(gba_scripts.lcg_script(7, 2000), gba_scripts.lcg_script(7, 2000))
        for _, mask in parse(gba_scripts.lcg_script(99, 5000)):
            self.assertEqual(mask & ~0x3FF, 0, "GBA keys are 10 bits")

    def test_sfc_save_script_opens_the_menu_walks_to_save_and_picks_slot_one(self):
        with tempfile.TemporaryDirectory() as d:
            old = sys.argv
            sys.argv = ["sfc_scripts.py", d]
            try:
                sfc_scripts.main()
            finally:
                sys.argv = old
            save = dict(parse(open(os.path.join(d, "save.txt")).read()))
            self.assertEqual(save[15000], 0x40)  # X: menu
            self.assertEqual([save[f] for f in (15100, 15130, 15160)], [0x100] * 3)  # Right x3
            self.assertEqual(save[15190], 0x400)  # Down: Save
            self.assertEqual(save[15240], 0x80)  # A: slot 1
            cont = dict(parse(open(os.path.join(d, "continue.txt")).read()))
            self.assertEqual(cont[1000], 0x400)  # Down: Continue
            self.assertEqual(cont[1150], 0x80)

    def test_gba_newgame_presses_start_once_on_the_title_screen(self):
        ev = parse(gba_scripts.taps(gba_scripts.newgame_events()))
        starts = [f for f, m in ev if m & 8]
        self.assertEqual(starts, [9000])


if __name__ == "__main__":
    unittest.main()
