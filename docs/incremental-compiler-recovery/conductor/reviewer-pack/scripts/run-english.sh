#!/bin/zsh
# English RST baseline (owner 16:33 UTC): a writer's paragraph edit, same lane as the partition runs.
export BF_LIVEHTML_MIHR_MARKERS=1
export BF_LIVEHTML_PARALLEL_LANGUAGES=1
export BF_LIVEHTML_MIHR_PARTITION=1
export BF_LIVEHTML_MIHR_ENGLISH=${ENGLISH:-0}
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
T=/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test
R=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
M=$E/english/${1:-run1}
mkdir -p $M
$PY -B $R/tools/reduced_manual/fixture.py sync --target $T --production $R > $M/sync.log 2>&1
( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 $PY -B tools/launcher.py build --build-root ${BUILD:-build/tests} --langs en,vi,fr --jobs auto --local ) > $M/warm-build.log 2>&1
find $T/${BUILD:-build/tests}/.doctrees/en $T/${BUILD:-build/tests}/.doctrees/vi $T/${BUILD:-build/tests}/.doctrees/fr -maxdepth 1 -name '.english-edit-*' > $M/stages-before.txt 2>&1
shasum -a 256 $T/tests/manual/${PAGE:-interface/selecting}.rst ${SECOND:+$T/tests/manual/$SECOND.rst} > $M/rst-before.sha256
# Every run ends with the original source restored (the last save). Its English
# page and search index must then equal the native warm build's, byte for byte.
(cd $T/${BUILD:-build/tests}/en && shasum -a 256 ${PAGE:-interface/selecting}.html ${SECOND:+$SECOND.html} searchindex.js) > $M/en-native.sha256
cp $T/${BUILD:-build/tests}/en/searchindex.js $M/searchindex.native.js
# The translations too: page, Sphinx's index and the PO-built Find index.
for L in vi fr; do (cd $T/${BUILD:-build/tests}/$L && shasum -a 256 ${PAGE:-interface/selecting}.html ${SECOND:+$SECOND.html} searchindex.js searchindex.pkl.gz) > $M/$L-native.sha256; done
(cd $T && $PY $R/tests/conductor/english_edit.py $T $B $M --page ${PAGE:-interface/selecting} ${SECOND:+--second=$SECOND} ${INTERRUPT:+--interrupt} ${RESTART:+--restart-kill} ${NONAUTH:+--non-authoritative} ${POAFTER:+--po-after} ${KILLFIND:+--kill-before-find=$KILLFIND} --rounds ${ROUNDS:-10} --pause ${PAUSE:-1} --build-root=${BUILD:-build/tests} ${BASEWAIT:+--baseline-wait=$BASEWAIT} --workloads $E/partition-auth/workloads-seed.json) > $M/english.out 2>&1
shasum -a 256 -c $M/rst-before.sha256 > $M/rst-status.log 2>&1
(cd $T/${BUILD:-build/tests}/en && shasum -a 256 -c $M/en-native.sha256) > $M/en-final.log 2>&1
cp $T/${BUILD:-build/tests}/en/searchindex.js $M/searchindex.final.js
for L in vi fr; do (cd $T/${BUILD:-build/tests}/$L && shasum -a 256 -c $M/$L-native.sha256) > $M/$L-final.log 2>&1; done
# The derived REPEAT catalogue: it must describe the environment's records, and
# the closing build, which reads nothing, must leave it untouched (same inode,
# mtime and bytes).
for L in vi fr; do stat -f '%i %m %z' $T/${BUILD:-build/tests}/$L/repeatable.po; shasum -a 256 $T/${BUILD:-build/tests}/$L/repeatable.po; done > $M/repeat-po-before.txt 2>&1
$PY -B $R/docs/incremental-compiler-recovery/conductor/reviewer-pack/scripts/repeat-po-current.py $R $T/${BUILD:-build/tests} > $M/repeat-po-final.log 2>&1
# A native build afterwards must find nothing to read again, in any language.
( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 $PY -B tools/launcher.py build --build-root ${BUILD:-build/tests} --langs en,vi,fr --jobs 1 --local ) > $M/after-build.log 2>&1
(cd $T && shasum -a 256 -c $E/test-po.sha256) > $M/po-final.log 2>&1
for L in vi fr; do stat -f '%i %m %z' $T/${BUILD:-build/tests}/$L/repeatable.po; shasum -a 256 $T/${BUILD:-build/tests}/$L/repeatable.po; done > $M/repeat-po-after.txt 2>&1
cmp -s $M/repeat-po-before.txt $M/repeat-po-after.txt && echo "repeatable.po kept by the closing build: OK" > $M/repeat-po-kept.log || echo "repeatable.po kept by the closing build: FAILED" > $M/repeat-po-kept.log
find $T/${BUILD:-build/tests}/.doctrees/en $T/${BUILD:-build/tests}/.doctrees/vi $T/${BUILD:-build/tests}/.doctrees/fr -maxdepth 1 -name '.english-edit-*' > $M/stages-after.txt 2>&1
echo done > $M.DONE
