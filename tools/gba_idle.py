#!/usr/bin/env python3
"""Tells an idle soak from a played one: `gba_idle.py DIR [MIN_COLOURS]` reads the PNGs `top-gba --dump-every` wrote and prints, per picture, how
many colours it has and whether it is a single flat colour (the white screen of a game asleep in BIOS Stop). Exit 1 when two pictures in a row have
fewer than MIN_COLOURS (default 2) colours, or when DIR holds none: a game that is asleep or stuck stays flat, while a black picture between two maps
(the fade of a door) is one sample of a played soak, seen in 3 of 11 pictures of a Japanese one."""
import os
import sys



def colours(path):
    from PIL import Image  # Pillow: only the soak acceptance run needs it

    with Image.open(path) as im:
        return len(im.convert("RGB").getcolors(im.width * im.height))


def check(directory, minimum=2):
    """[(name, colours)] of the pictures in `directory`, in frame order, and the names with fewer than `minimum` colours that have such a neighbour."""
    names = sorted(n for n in os.listdir(directory) if n.endswith(".png"))
    counts = [(n, colours(os.path.join(directory, n))) for n in names]
    flat = [c < minimum for _, c in counts]
    return counts, [n for i, (n, _) in enumerate(counts) if flat[i] and ((i > 0 and flat[i - 1]) or (i + 1 < len(flat) and flat[i + 1]))]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        sys.exit(__doc__)
    counts, idle = check(argv[0], int(argv[1]) if len(argv) > 1 else 2)
    for n, c in counts:
        print(f"{n}: {c} colours{'  IDLE' if n in idle else ''}")
    flat = sum(1 for _, c in counts if c < (int(argv[1]) if len(argv) > 1 else 2))
    print(f"idle: {len(idle)} of {len(counts)} pictures ({flat} flat)")
    sys.exit(1 if idle or not counts else 0)


if __name__ == "__main__":
    main()
