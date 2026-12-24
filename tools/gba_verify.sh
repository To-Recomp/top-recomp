#!/bin/bash
# Acceptance run of the lifted GBA player: every script runs lifted and with --interp, frame and audio hashes must be
# identical; --verify additionally replays every N-th recompiled block on the interpreter and compares CPU, memory and cycles.
#
# usage: tools/gba_verify.sh PLAYER ROM WORK_DIR [scenarios [NAME] | soaks]
#   scenarios  only the recorded play scenarios (tools/gba_scenarios.py) and their --verify rows, only NAME when given
#   soaks      only the two 330 000 frame soaks: random buttons from a new game, and random buttons from Continue on the strong party's save
#              (lifted against --interp: frame hash, audio hash and the final save file must be equal; no two pictures in a row of those dumped every 30 000 frames may be one flat colour),
#              then --verify on the first 60 000 frames of each. A random new-game soak never saves, its two save columns stay empty.
#   PLAYER    `top-gba` built with the ROM lifted (see `top prepare`)
#   ROM       the EU dump (AN8P)
#   WORK_DIR  scratch directory (scripts, a scratch save, the table), never next to the ROM
#   GBA_BASE_SAVE=FILE (environment) replaces the save the journey script makes: for the Japanese and USA dumps, with a world-map save made by playing them
#             (`soaks` then runs on that ROM; the other rows are the EU dump's recorded scripts and mean nothing there). The strong-party soak then
#             continues from that save as it is (the party edit is the EU layout). GBA_SOAK_STRONG=soak-strong-jp.txt: the Japanese dump's Continue.
# Prints one line per script: frames, hashes, lifted share of CPU cycles and fps of both runs; exits 1 on any mismatch.
set -uo pipefail
[ $# -eq 3 ] || [ "${4:-}" = scenarios ] || [ "${4:-}" = soaks ] || { sed -n '2,17p' "$0" | cut -c3-; exit 2; }
BIN=$1 ROM=$2 W=$3 ONLY=${4:-all} NAME=${5:-}
want() { [ -z "$NAME" ] || [ "$NAME" = "$1" ]; }
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$W"
python3 "$HERE/gba_scripts.py" "$W/scripts"
bad=0
SAVE="$W/verify.sav"
rm -f "$SAVE"
if [ -n "${GBA_BASE_SAVE:-}" ]; then
    cp "$GBA_BASE_SAVE" "$SAVE"  # another region: a world-map save made by playing that ROM (the journey script is the EU dump's)
else
    nice -n 19 "$BIN" "$ROM" --headless --frames 35100 --script "$W/scripts/save.txt" --save "$SAVE" > /dev/null
fi
hash_of() { sed -n 's/^frames=[0-9]* fb_hash=\([0-9a-f]*\) audio_hash=\([0-9a-f]*\)$/\1 \2/p'; }
fps_of() { sed -n 's/.*(\([0-9.]*\) fps).*/\1/p'; }
share_of() { sed -n 's/^lifted: \([0-9.]*\) %.*/\1/p'; }
run() { # name frames script [extra args]
    local name=$1 frames=$2 script=$3
    shift 3
    local lo io
    lo=$(nice -n 19 "$BIN" "$ROM" --headless --frames "$frames" --script "$W/scripts/$script" --stats "$@" 2>&1)
    io=$(nice -n 19 "$BIN" "$ROM" --interp --headless --frames "$frames" --script "$W/scripts/$script" --stats "$@" 2>&1)
    local hl hi
    hl=$(echo "$lo" | hash_of) hi=$(echo "$io" | hash_of)
    local verdict=ok
    [ -n "$hl" ] && [ "$hl" = "$hi" ] || { verdict=MISMATCH; bad=1; }
    printf '%-14s %6s frames  fb/audio %s  lifted %5s %%  %6s fps lifted, %6s fps interp  %s\n' "$name" "$frames" "$hl" "$(echo "$lo" | share_of)" "$(echo "$lo" | fps_of)" "$(echo "$io" | fps_of)" "$verdict"
}
if [ "$ONLY" = all ]; then
run journey 38912 journey.txt
run story 43924 story.txt
run newgame 26000 newgame.txt
for n in 1 2 3 4; do run "lang-$n" 12000 "lang-$n.txt"; done
run save 35100 save.txt
run continue 10500 continue.txt --save "$SAVE"
for seed in 7919 15838 23757 12345 424242; do run "random-$seed" 20000 "random-$seed.txt"; done
run soak 120000 soak.txt
fi
# Recorded play scenarios (tools/gba_scenarios.py): an edited copy of the journey's save, the keys, the pokes of the forced encounters. Lifted and
# interpreted runs start from the same save and must end with the same hashes and the same save file.
scenario() { # name frames
    local name=$1 frames=$2 hl hi sl si verdict=ok
    python3 "$HERE/gba_scenarios.py" save "$name" "$SAVE" "$W/sc-$name.sav"
    local args
    read -ra args < "$HERE/gba-sc-$name.args"
    cp "$W/sc-$name.sav" "$W/sc-$name-l.sav"; cp "$W/sc-$name.sav" "$W/sc-$name-i.sav"
    local lo io
    lo=$(nice -n 19 "$BIN" "$ROM" --headless --frames "$frames" --script "$HERE/gba-sc-$name.txt" "${args[@]}" --save "$W/sc-$name-l.sav" --stats 2>&1)
    io=$(nice -n 19 "$BIN" "$ROM" --interp --headless --frames "$frames" --script "$HERE/gba-sc-$name.txt" "${args[@]}" --save "$W/sc-$name-i.sav" --stats 2>&1)
    hl=$(echo "$lo" | hash_of) hi=$(echo "$io" | hash_of)
    sl=$(sha256sum < "$W/sc-$name-l.sav") si=$(sha256sum < "$W/sc-$name-i.sav")
    [ -n "$hl" ] && [ "$hl" = "$hi" ] && [ "$sl" = "$si" ] || { verdict=MISMATCH; bad=1; }
    printf '%-14s %6s frames  fb/audio %s  save %s  lifted %5s %%  %6s fps lifted, %6s fps interp  %s\n' "$name" "$frames" "$hl" "${sl:0:12}" "$(echo "$lo" | share_of)" "$(echo "$lo" | fps_of)" "$(echo "$io" | fps_of)" "$verdict"
}
if [ "$ONLY" != soaks ]; then
want boss && scenario boss 100000
want gameover && scenario gameover 100000
want saves && scenario saves 100000
want euclid && scenario euclid 100000
fi
if [ "$ONLY" = soaks ]; then
soak() { # name frames script [save-scenario]: both players start from copies of the same save, the saves are compared at the end
    local name=$1 frames=$2 script=$3 sc=${4:-} hl hi sl si verdict=ok lo io
    if [ "$sc" = base ]; then cp "$SAVE" "$W/soak-$name.sav"; elif [ -n "$sc" ]; then python3 "$HERE/gba_scenarios.py" save "$sc" "$SAVE" "$W/soak-$name.sav"; else rm -f "$W/soak-$name.sav"; fi
    [ -f "$W/soak-$name.sav" ] && { cp "$W/soak-$name.sav" "$W/soak-$name-l.sav"; cp "$W/soak-$name.sav" "$W/soak-$name-i.sav"; } || rm -f "$W/soak-$name-l.sav" "$W/soak-$name-i.sav"
    rm -rf "$W/soak-$name-frames"
    lo=$(nice -n 19 "$BIN" "$ROM" --headless --frames "$frames" --script "$W/scripts/$script" --save "$W/soak-$name-l.sav" --dump-every 30000 --dump-dir "$W/soak-$name-frames" --stats 2>&1)
    io=$(nice -n 19 "$BIN" "$ROM" --interp --headless --frames "$frames" --script "$W/scripts/$script" --save "$W/soak-$name-i.sav" --stats 2>&1)
    # the soak must be played, not asleep: no two dumped pictures in a row may be one flat colour (gba_idle.py)
    python3 "$HERE/gba_idle.py" "$W/soak-$name-frames" > "$W/soak-$name-idle.txt" || { verdict=IDLE; bad=1; }
    hl=$(echo "$lo" | hash_of) hi=$(echo "$io" | hash_of)
    sl=$([ -f "$W/soak-$name-l.sav" ] && sha256sum < "$W/soak-$name-l.sav") si=$([ -f "$W/soak-$name-i.sav" ] && sha256sum < "$W/soak-$name-i.sav")
    [ -n "$hl" ] && [ "$hl" = "$hi" ] && [ "$sl" = "$si" ] || { verdict=MISMATCH; bad=1; }
    printf '%-14s %6s frames  fb/audio %s  save %s  lifted %5s %%  %6s fps lifted, %6s fps interp  %s  (%s)\n' "$name" "$frames" "$hl" "${sl:0:12}" "$(echo "$lo" | share_of)" "$(echo "$lo" | fps_of)" "$(echo "$io" | fps_of)" "$verdict" "$(tail -1 "$W/soak-$name-idle.txt")"
}
soak random-300k 330000 soak-300k.txt
# the strong party's edit is the EU dump's RAM layout: another region's soak continues from its own save as it is
soak strong-300k 330000 "${GBA_SOAK_STRONG:-soak-strong.txt}" $([ -n "${GBA_BASE_SAVE:-}" ] && echo base || echo boss)
# --verify on both soak scripts: the first 60 000 frames, every 4001st recompiled block replayed on the interpreter
for spec in "random-300k soak-300k.txt" "strong-300k ${GBA_SOAK_STRONG:-soak-strong.txt}"; do
    read -r name script <<< "$spec"
    vargs=()
    [ -f "$W/soak-$name.sav" ] && { cp "$W/soak-$name.sav" "$W/soak-$name-v.sav"; vargs=(--save "$W/soak-$name-v.sav"); }
    out=$(nice -n 19 "$BIN" "$ROM" --headless --frames 60000 --script "$W/scripts/$script" "${vargs[@]}" --verify 4001 2>&1 | grep '^verify:')
    echo "verify 4001: soak $name (60000 frames) -> $out"
    echo "$out" | grep -q ' 0 mismatches' || bad=1
done
fi
if [ "$ONLY" = all ]; then
# --verify clones and hashes the whole machine per checked block: a few thousand frames at a dense sampling, whole scripts sparsely.
for spec in "newgame 3000 101 newgame.txt" "journey 38912 4001 journey.txt" "story 43924 4001 story.txt" "random-424242 20000 4001 random-424242.txt"; do
    read -r name frames every script <<< "$spec"
    out=$(nice -n 19 "$BIN" "$ROM" --headless --frames "$frames" --script "$W/scripts/$script" --verify "$every" 2>&1 | grep '^verify:')
    echo "verify $every: $name ($frames frames) -> $out"
    echo "$out" | grep -q ' 0 mismatches' || bad=1
done
fi
for spec in "boss 100000 4001" "gameover 100000 4001" "saves 100000 4001" "euclid 100000 4001"; do
    [ "$ONLY" = soaks ] && break
    read -r name frames every <<< "$spec"
    want "$name" || continue
    read -ra args < "$HERE/gba-sc-$name.args"
    cp "$W/sc-$name.sav" "$W/sc-$name-v.sav"
    out=$(nice -n 19 "$BIN" "$ROM" --headless --frames "$frames" --script "$HERE/gba-sc-$name.txt" "${args[@]}" --save "$W/sc-$name-v.sav" --verify "$every" 2>&1 | grep '^verify:')
    echo "verify $every: scenario $name ($frames frames) -> $out"
    echo "$out" | grep -q ' 0 mismatches' || bad=1
done
[ $bad = 0 ] && echo PASS || echo FAIL
exit $bad
