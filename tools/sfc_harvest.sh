#!/bin/bash
# Re-harvest config/sfc-jp.seeds from interpreter coverage runs of every acceptance script.
#
# usage: tools/sfc_harvest.sh TOP_SFC ROM SNES_LIFT WORK_DIR
#   TOP_SFC    player binary (any build: --coverage runs interpreted)
#   ROM        the JP dump
#   SNES_LIFT  `snes-lift` binary of the snes-core workspace (cargo build --release -p snes-lift)
#   WORK_DIR   scratch directory (coverage files and the new seeds land here, never next to the ROM)
# Writes WORK_DIR/new.seeds (the committed seeds plus what the runs reached); copy it over config/sfc-jp.seeds and
# rebuild. Takes several minutes.
set -euo pipefail
[ $# -eq 4 ] || { sed -n '2,9p' "$0" | cut -c3-; exit 2; }
BIN=$1 ROM=$2 LIFT=$3 W=$4
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$W"
python3 "$HERE/sfc_scripts.py" "$W/scripts"
cov() { # name frames script [extra args]
    local name=$1 frames=$2 script=$3
    shift 3
    echo "coverage: $name ($frames frames)"
    "$BIN" "$ROM" --headless --frames "$frames" --script "$W/scripts/$script" --coverage "$W/cov-$name.txt" "$@" > /dev/null
}
cov newgame 8000 newgame.txt
cov sound 6500 sound.txt
cov title 3000 title.txt
cov field 24000 field.txt
# Save and Continue need the "may save" flag (WRAM $7E:137E) poked and a scratch save file.
cov save 15600 save.txt --poke 14990:137e:1 --save "$W/harvest.srm"
cov continue 2000 continue.txt --save "$W/harvest.srm"
for seed in 7919 15838 23757 31676 12345 987654321; do
    cov "random-$seed" 20000 "random-$seed.txt"
done
"$LIFT" harvest "$ROM" "$HERE/../config/sfc-jp.seeds" "$W"/cov-*.txt > "$W/new.seeds"
echo "wrote $W/new.seeds ($(wc -l < "$W/new.seeds") seeds)"
