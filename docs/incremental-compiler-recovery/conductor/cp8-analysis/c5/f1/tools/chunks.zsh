#!/bin/zsh
# Runs the matrix in a few chunks, each inside ONE run-locked.sh build call (one ticket per chunk instead of one per
# cell; each chunk holds the lock for a few minutes). Cells already DONE are skipped.
set -u
F=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/f1; S=/private/tmp/claude-501/s/796286061145/scratchpad/cp8
mkdir -p $F/q/chunks
for chunk in 'rm-(startup|socket|idle)-*' 'rm-compilation-*' 'rm-rendering-*' 'rm-(publication|git|maintenance)-*' 'rm-base-*'; do
  MATRIX_LOCKED=1 $S/run-locked.sh build $F/q/chunks/${chunk//[^a-z-]/_}.txt env MATRIX_LOCKED=1 $F/tools/matrix.zsh "$chunk" > /dev/null 2>&1
done
echo "$(date +%T) chunks finished" >> $F/q/matrix.log.txt
