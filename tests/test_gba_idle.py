"""gba_idle tells the white screen of a sleeping game from a picture with content."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import gba_idle  # noqa: E402


try:
    from PIL import Image
except ImportError:
    Image = None


@unittest.skipUnless(Image, "needs Pillow")
class IdleTests(unittest.TestCase):
    def test_flat_picture_is_idle_and_content_is_not(self):
        with tempfile.TemporaryDirectory() as d:
            Image.new("RGB", (240, 160), "white").save(os.path.join(d, "frame_001.png"))
            busy = Image.new("RGB", (240, 160), "white")
            busy.putpixel((3, 4), (10, 20, 30))
            busy.save(os.path.join(d, "frame_002.png"))
            counts, idle = gba_idle.check(d)
            self.assertEqual(counts, [("frame_001.png", 1), ("frame_002.png", 2)])
            self.assertEqual(idle, [])  # one flat picture: a fade between maps
            self.assertEqual(gba_idle.check(d, 3)[1], ["frame_001.png", "frame_002.png"])
            Image.new("RGB", (240, 160), "white").save(os.path.join(d, "frame_003.png"))
            Image.new("RGB", (240, 160), "white").save(os.path.join(d, "frame_004.png"))
            self.assertEqual(gba_idle.check(d)[1], ["frame_003.png", "frame_004.png"])  # two in a row: asleep


if __name__ == "__main__":
    unittest.main()
