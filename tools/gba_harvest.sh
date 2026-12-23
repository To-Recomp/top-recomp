#!/bin/bash
# Re-harvest config/gba-eu.cover from interpreter coverage runs of every acceptance script.
#
# usage: tools/gba_harvest.sh PLAYER ROM WORK_DIR
#   PLAYER    `top-gba` binary (any build: --coverage runs interpreted)
#   ROM       the EU dump (AN8P)
#   WORK_DIR  scratch directory (coverage files, scripts, a scratch save and the new cover land here, never next to the ROM)
# Writes WORK_DIR/new.cover: the committed cover file plus what the runs reached (a harvest only adds). Copy it over
# config/gba-eu.cover and rebuild `top-gba`. About 8 minutes: roughly 250 000 emulated frames, one run at a time.
set -euo pipefail
[ $# -eq 3 ] || { sed -n '2,9p' "$0" | cut -c3-; exit 2; }
BIN=$1 ROM=$2 W=$3
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$W"
python3 "$HERE/gba_scripts.py" "$W/scripts"
cov() { # name frames script [extra args]
    local name=$1 frames=$2 script=$3
    shift 3
    echo "coverage: $name ($frames frames)"
    nice -n 19 "$BIN" "$ROM" --headless --frames "$frames" --script "$W/scripts/$script" --coverage "$W/cov-$name.txt" "$@" > /dev/null
}
cov journey 38912 journey.txt
cov story 43924 story.txt
cov newgame 26000 newgame.txt
for n in 1 2 3 4; do
    cov "lang-$n" 12000 "lang-$n.txt"
done
# The journey's save run writes a scratch EEPROM file; Continue loads it.
rm -f "$W/harvest.sav"
nice -n 19 "$BIN" "$ROM" --headless --frames 35100 --script "$W/scripts/save.txt" --save "$W/harvest.sav" > /dev/null
cov continue 10500 continue.txt --save "$W/harvest.sav"
for seed in 7919 15838 23757 12345; do
    cov "random-$seed" 20000 "random-$seed.txt"
done
COVER=$HERE/../config/gba-eu.cover
old=()
[ -f "$COVER" ] && old=("$COVER")
python3 "$HERE/gba_cover.py" merge "${old[@]}" "$W"/cov-*.txt > "$W/new.cover"
python3 "$HERE/gba_cover.py" stats "$W/new.cover"
echo "wrote $W/new.cover"
