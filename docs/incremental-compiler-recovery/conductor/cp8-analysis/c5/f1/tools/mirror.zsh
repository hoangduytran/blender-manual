#!/bin/zsh
# Refresh the auditor's mirror (git-ignored R/tests/project_files/f1/) from F1's records. Copies only; never deletes.
set -u
F=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/f1
M=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tests/project_files/f1
mkdir -p $M/nc $M/tools $M/q
cd $F/wt && git add -N tests/livehtml/test_shutdown_signals.py tools/livehtml/shutdown_signals.py && git diff > $F/patch.patch && git diff --name-status > $F/files.txt
shasum -a 256 $F/patch.patch | awk '{print $1}' > $F/patch.sha256
for f in architecture-review.md pre-commit-review.md commit-message.txt patch.patch patch.sha256 files.txt qualification.md latency.md move-proof.txt move-watcher.diff.txt after-move-fixes.diff.txt; do
  [[ -e $F/$f ]] && cp -p $F/$f $M/$f
done
cp -p $F/nc/*.txt $M/nc/ 2>/dev/null
cp -p $F/tools/*.py $F/tools/*.zsh $M/tools/
[[ -d $F/q/cells ]] && rsync -a --exclude 'original.po' --exclude 'private-*' $F/q/cells $M/q/
cp -p $F/q/*.txt $M/q/ 2>/dev/null
echo "mirrored $(date +%T) patch $(cat $F/patch.sha256)"
