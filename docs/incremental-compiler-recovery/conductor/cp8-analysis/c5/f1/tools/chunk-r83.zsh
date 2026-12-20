#!/bin/zsh
# Round 83 re-runs (one lock ticket): the cells whose shutdown path the review fixes touch (S2: startup; N1: the
# bounded MIHR close, most exercised by the Git and repeated-signal cells) and N6's live compile-child cells.
set -u
F=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/f1; S=/private/tmp/claude-501/s/796286061145/scratchpad/cp8
MATRIX_LOCKED=1 $S/run-locked.sh build $F/q/chunks/r83.txt env MATRIX_LOCKED=1 $F/tools/matrix.zsh 'rm-(startup-*|git-*|rendering-sigint-repeat|compilation-*-rejected)' > /dev/null 2>&1
echo "$(date +%T) r83 chunk finished" >> $F/q/matrix.log.txt
