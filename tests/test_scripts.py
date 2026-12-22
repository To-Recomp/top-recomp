"""The input-script generators are the contract of the acceptance runs: the frames and masks must not drift."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import gba_cover  # noqa: E402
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

    def test_gba_journey_is_a_valid_script_and_the_save_script_is_its_prefix(self):
        journey = parse(gba_scripts.journey_lines())
        frames = [f for f, _ in journey]
        self.assertEqual(frames, sorted(set(frames)), "strictly increasing frames")
        self.assertTrue(all(m & ~0x3FF == 0 for _, m in journey), "GBA keys are 10 bits")
        self.assertLess(frames[-1], gba_scripts.JOURNEY_FRAMES)
        save = parse(gba_scripts.journey_lines(gba_scripts.SAVE_DONE_FRAME))
        self.assertEqual(save, journey[: len(save)])
        self.assertLessEqual(save[-1][0], gba_scripts.SAVE_DONE_FRAME)
        self.assertLess(save[-1][0], journey[len(save)][0])

    def test_gba_continue_script_starts_once_and_loads_data_one(self):
        ev = dict(parse(gba_scripts.taps(gba_scripts.continue_events())))
        self.assertEqual(ev[9000], 8)  # Start on the title screen
        self.assertEqual([ev[f] for f in (9100, 9200, 9300, 9320)], [1, 1, 0x40, 1])  # Continue, Data 1, Yes


class CoverTests(unittest.TestCase):
    def merge(self, *texts):
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as d:
            paths = []
            for i, t in enumerate(texts):
                paths.append(os.path.join(d, f"{i}.txt"))
                open(paths[-1], "w").write(t)
            old, out = sys.argv, io.StringIO()
            sys.argv = ["gba_cover.py", "merge"] + paths
            try:
                with contextlib.redirect_stdout(out):
                    gba_cover.main()
            finally:
                sys.argv = old
            return out.getvalue().splitlines()[1:]  # without the header comment

    def test_merge_unions_overlapping_and_adjacent_runs_and_sorts_arm_before_thumb(self):
        lines = self.merge("08000100 08000108 t\n08000000 08000008 a\n", "08000108 0800010c t # overlap\n0800010e 08000110 t\n")
        self.assertEqual(lines, ["08000000 08000008 a", "08000100 08000110 t"])

    def test_merge_is_idempotent_and_order_independent(self):
        a, b = "08000000 0800000c a\n08000200 08000210 t\n", "08000010 08000014 a\n08000212 08000212 t\n"
        once = self.merge(a, b)
        self.assertEqual(once, self.merge(b, a))
        self.assertEqual(once, self.merge("\n".join(once), a))
        self.assertEqual(once, ["08000000 08000014 a", "08000200 08000212 t"])


if __name__ == "__main__":
    unittest.main()
