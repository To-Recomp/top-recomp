#!/usr/bin/env python3
"""Save and continue acceptance test for the SFC player (needs the player binary and the player's ROM; cheats are used).

usage: sfc_savetest.py PLAYER ROM WORK_DIR

PLAYER is `top-sfc` or `snes-run`, ROM the JP dump, WORK_DIR a scratch directory (never next to the ROM). The game
greys out Save away from save points; the test pokes the "may save" flag (WRAM $7E:137E, found with
`snes-frontend`'s `probe` example) before opening the menu, saves into slot 1 of a scratch .srm, then restarts from
that .srm and picks Continue. Checks:
  1. the save run writes a non-empty 8 KiB .srm whose slot 1 area ($100..) holds data;
  2. Continue from it reaches a different screen than Continue without a save (the loaded field);
  3. one flipped byte in slot 1 makes the game refuse the slot (the run ends on the same screen as without a save);
  4. loading does not touch the .srm.
Prints PASS or FAIL; frame dumps of each run are left in WORK_DIR for a look.
"""
import hashlib
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sfc_scripts  # noqa: E402


def run(player, rom, args, dump_dir):
    cmd = [player, rom, "--headless", "--dump-dir", dump_dir] + args
    out = subprocess.run(cmd, check=True, capture_output=True, text=True)
    m = re.search(r"fb_hash=(\w+)", out.stdout)
    if not m:
        sys.exit(f"no hash in output of {' '.join(cmd)}:\n{out.stdout}{out.stderr}")
    return m.group(1)


def last_frame(dump_dir):
    """SHA-256 of the last PNG the run dumped: the screen it ended on (`fb_hash` covers the whole run)."""
    last = sorted(f for f in os.listdir(dump_dir) if f.endswith(".png"))[-1]
    return hashlib.sha256(open(os.path.join(dump_dir, last), "rb").read()).hexdigest()[:16]


def main():
    if len(sys.argv) != 4 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    player, rom, work = sys.argv[1:]
    os.makedirs(work, exist_ok=True)
    scripts = os.path.join(work, "scripts")
    sys.argv = ["sfc_scripts.py", scripts]
    sfc_scripts.main()
    srm = os.path.join(work, "slot1.srm")
    if os.path.exists(srm):
        os.remove(srm)

    run(player, rom, ["--frames", "15600", "--script", f"{scripts}/save.txt", "--poke", "14990:137e:1", "--save", srm,
                      "--dump-every", "15600"], os.path.join(work, "save-run"))
    data = open(srm, "rb").read()
    ok = len(data) == 8192 and any(data[0x100:0x1B7])
    print(f"1. save run wrote {len(data)} bytes, slot 1 area {'has data' if ok else 'EMPTY'}: {'ok' if ok else 'FAIL'}")
    before = hashlib.sha256(data).hexdigest()

    cont = ["--frames", "2000", "--script", f"{scripts}/continue.txt", "--dump-every", "2000"]
    loaded = run(player, rom, cont + ["--save", srm], os.path.join(work, "continue-run"))
    empty = run(player, rom, cont + ["--save", os.path.join(work, "none.srm")], os.path.join(work, "continue-empty"))
    ok2 = loaded != empty
    print(f"2. Continue with the save {loaded}, without {empty}: {'ok, different screens' if ok2 else 'FAIL, same screen'}")

    bad = bytearray(data)
    bad[0x120] ^= 0xFF
    bad_path = os.path.join(work, "bad.srm")
    open(bad_path, "wb").write(bad)
    run(player, rom, cont + ["--save", bad_path], os.path.join(work, "continue-bad"))
    refused = last_frame(os.path.join(work, "continue-bad"))
    ok3 = refused == last_frame(os.path.join(work, "continue-empty"))
    print(f"3. Continue with a corrupted slot {refused}: {'ok, refused like an empty save' if ok3 else 'FAIL, the slot was accepted'}")

    ok4 = hashlib.sha256(open(srm, "rb").read()).hexdigest() == before
    print(f"4. loading left the .srm untouched: {'ok' if ok4 else 'FAIL'}")
    print("PASS" if ok and ok2 and ok3 and ok4 else "FAIL")
    sys.exit(0 if ok and ok2 and ok3 and ok4 else 1)


if __name__ == "__main__":
    main()
