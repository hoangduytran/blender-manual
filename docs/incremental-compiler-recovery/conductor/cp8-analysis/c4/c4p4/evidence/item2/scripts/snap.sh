#!/bin/zsh
# snap.sh LABEL: record the environment Git store refs, reachable commit count and receipts (read-only).
W=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p4/work/item2
G=$W/private/rm-b03b32f9af1a58fa/mihr.git
O=$W/snaps/$1; mkdir -p $O
git --git-dir=$G for-each-ref --format='%(objectname) %(refname)' | sort -k2 > $O/refs.txt
git --git-dir=$G rev-list --all | sort > $O/commits.txt
for l in vi fr; do cp $W/rm/build/tests/.translation_cache/$l.compile-receipt.json $O/; done
echo "$1 refs=$(wc -l < $O/refs.txt) pins=$(grep -c /pin- $O/refs.txt) commits=$(wc -l < $O/commits.txt)"
