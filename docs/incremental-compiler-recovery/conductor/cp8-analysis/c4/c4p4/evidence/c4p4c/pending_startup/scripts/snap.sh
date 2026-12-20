#!/bin/zsh
# snapfx.sh LABEL: read-only snapshot of the fresh fx store (refs, reachable commits) and receipts.
W=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p4/work/item2/fx2
G=$(ls -d $W/private/*/mihr.git); O=$W/snaps/$1; mkdir -p $O
git --git-dir=$G for-each-ref --format='%(objectname) %(refname)' | sort -k2 > $O/refs.txt
git --git-dir=$G rev-list --all | sort > $O/commits.txt
for l in vi fr; do cp $W/rm3/build/tests/.translation_cache/$l.compile-receipt.json $O/; done
echo "$1 refs=$(wc -l < $O/refs.txt) pins=$(grep -c /pin- $O/refs.txt) vi_pins=$(grep -c /vi/pin- $O/refs.txt) commits=$(wc -l < $O/commits.txt)"
