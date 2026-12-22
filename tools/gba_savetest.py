#!/usr/bin/env python3
"""Save and continue acceptance test for the GBA player (needs the player binary and the player's ROM; no cheats).

usage: gba_savetest.py PLAYER ROM WORK_DIR

PLAYER is `top-gba` or `gba-run`, ROM the EU dump, WORK_DIR a scratch directory (never next to the ROM). The script is
the recorded journey cut after its save: new game, Toltus, out onto the world map (the field menu offers Save there,
in the village it offers Sleep), Select > Save > Data 1 > Yes into a scratch EEPROM file. A second run restarts from
that file and picks Continue, Data 1, Yes. Checks:
  1. the save run writes an 8 KiB file (64 Kbit chip, size detected from the game's first EEPROM DMA) that holds data
     and is identical on a second identical run (the layout is byte-stable);
  2. Continue with the file reaches a different screen than the same keys without a save (the loaded field);
  3. loading leaves the file untouched;
  4. one flipped byte inside Data 1 makes the game refuse the slot (its "may be corrupt" message instead of the loaded
     field: the frame differs from the loaded one).
Prints PASS or FAIL; frame dumps of each run are left in WORK_DIR for a look.
"""
import hashlib
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gba_scripts  # noqa: E402


def run(player, rom, args, dump_dir):
    cmd = [player, rom, "--headless", "--dump-dir", dump_dir] + args
    out = subprocess.run(cmd, check=True, capture_output=True, text=True)
    m = re.search(r"fb_hash=(\w+)", out.stdout)
    if not m:
        sys.exit(f"no hash in output of {' '.join(cmd)}:\n{out.stdout}{out.stderr}")
    return m.group(1)


def main():
    if len(sys.argv) != 4 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    player, rom, work = sys.argv[1:]
    os.makedirs(work, exist_ok=True)
    scripts = os.path.join(work, "scripts")
    sys.argv = ["gba_scripts.py", scripts]
    gba_scripts.main()
    sav = os.path.join(work, "slot1.sav")
    sav2 = os.path.join(work, "slot1-again.sav")
    for p in (sav, sav2):
        if os.path.exists(p):
            os.remove(p)

    n = str(gba_scripts.SAVE_DONE_FRAME + 100)
    save = ["--frames", n, "--script", f"{scripts}/save.txt"]
    saved = run(player, rom, save + ["--save", sav, "--dump-every", n], os.path.join(work, "save-run"))
    data = open(sav, "rb").read()
    blocks = sum(data[i:i + 8] != b"\xff" * 8 for i in range(0, len(data), 8))
    ok1 = len(data) == 8192 and blocks > 100
    run(player, rom, save + ["--save", sav2], os.path.join(work, "save-run-2"))
    ok1 = ok1 and open(sav2, "rb").read() == data
    print(f"1. save run {saved}: wrote {len(data)} bytes, {blocks} non-erased 8-byte blocks, identical on a second run: {'ok' if ok1 else 'FAIL'}")
    before = hashlib.sha256(data).hexdigest()

    cont = ["--frames", "10500", "--script", f"{scripts}/continue.txt", "--dump-every", "10500"]
    loaded = run(player, rom, cont + ["--save", sav], os.path.join(work, "continue-run"))
    empty = run(player, rom, cont + ["--save", os.path.join(work, "none.sav")], os.path.join(work, "continue-empty"))
    ok2 = loaded != empty
    print(f"2. Continue with the save {loaded}, without {empty}: {'ok, different screens' if ok2 else 'FAIL, same screen'}")

    ok3 = hashlib.sha256(open(sav, "rb").read()).hexdigest() == before
    print(f"3. loading left the file untouched: {'ok' if ok3 else 'FAIL'}")

    # Corrupt one byte in the middle of Data 1's area (the first 2 KiB of the chip hold its first part).
    bad = bytearray(data)
    bad[0x100] ^= 0xFF
    bad_path = os.path.join(work, "bad.sav")
    open(bad_path, "wb").write(bad)
    refused = run(player, rom, cont + ["--save", bad_path], os.path.join(work, "continue-bad"))
    ok4 = refused != loaded
    print(f"4. Continue with a corrupted slot {refused}: {'ok, not the loaded field (see continue-bad)' if ok4 else 'FAIL, the slot was accepted'}")
    good = ok1 and ok2 and ok3 and ok4
    print("PASS" if good else "FAIL")
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
