#!/bin/bash
# Re-harvest config/gba-eu.cover from interpreter coverage runs of every acceptance script.
#
# usage: tools/gba_harvest.sh PLAYER ROM WORK_DIR
#   PLAYER    `top-gba` binary (any build: --coverage runs interpreted)
#   ROM       the EU dump (AN8P)
#   WORK_DIR  scratch directory (coverage files, scripts, a scratch save and the new cover land here, never next to the ROM)
# Writes WORK_DIR/new.cover: the committed cover file plus what the runs reached (a harvest only adds). Copy it over
# config/gba-eu.cover and rebuild `top-gba`. About 8 minutes: roughly 250 000 emulated frames, one run at a time.
#   GBA_BASE_SAVE=FILE (environment)  Continue loads this world-map save instead of the one the journey script writes (Japanese and USA dumps: a save made by playing them)
#   GBA_CONTINUE=continue-jp.txt (environment) the Japanese dump's slower title for that Continue run
#   GBA_JOURNEY=journey-jp.txt GBA_JOURNEY_FRAMES=30572 (environment) that region's recorded run instead of the EU journey, story, newgame and language scripts
#   GBA_SOAK_STRONG=soak-strong-jp.txt GBA_SOAK_FRAMES=60000 (environment) also harvest the first frames of that soak (random play from the save)
#   GBA_BASE_COVER=FILE (environment) the cover file the harvest grows; empty starts from nothing (another region: the EU addresses mean nothing there).
#                                     Build with TOP_GBA_ROM=ROM TOP_GBA_COVER=WORK_DIR/new.cover to lift that dump.
set -euo pipefail
[ $# -eq 3 ] || { sed -n '2,16p' "$0" | cut -c3-; exit 2; }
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
if [ -n "${GBA_JOURNEY:-}" ]; then
    # another region: its own recorded run (the EU journey, story and language scripts are timed for AN8P)
    cov journey "${GBA_JOURNEY_FRAMES:?GBA_JOURNEY needs GBA_JOURNEY_FRAMES}" "$GBA_JOURNEY"
else
    cov journey 38912 journey.txt
    cov story 43924 story.txt
    cov newgame 26000 newgame.txt
    for n in 1 2 3 4; do
        cov "lang-$n" 12000 "lang-$n.txt"
    done
fi
# The journey's save run writes a scratch EEPROM file; Continue loads it.
rm -f "$W/harvest.sav"
if [ -n "${GBA_BASE_SAVE:-}" ]; then
    cp "$GBA_BASE_SAVE" "$W/harvest.sav"
else
    nice -n 19 "$BIN" "$ROM" --headless --frames 35100 --script "$W/scripts/save.txt" --save "$W/harvest.sav" > /dev/null
fi
cov continue 12000 "${GBA_CONTINUE:-continue.txt}" --save "$W/harvest.sav"
for seed in 7919 15838 23757 12345; do
    cov "random-$seed" 20000 "random-$seed.txt"
done
if [ -n "${GBA_SOAK_STRONG:-}" ]; then
    cp "$W/harvest.sav" "$W/harvest-soak.sav"
    cov soak "${GBA_SOAK_FRAMES:-60000}" "$GBA_SOAK_STRONG" --save "$W/harvest-soak.sav"
fi
COVER=${GBA_BASE_COVER-$HERE/../config/gba-eu.cover}
old=()
[ -n "$COVER" ] && [ -f "$COVER" ] && old=("$COVER")
python3 "$HERE/gba_cover.py" merge "${old[@]}" "$W"/cov-*.txt > "$W/new.cover"
python3 "$HERE/gba_cover.py" stats "$W/new.cover"
echo "wrote $W/new.cover"
