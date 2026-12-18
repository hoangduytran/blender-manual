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
( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > $M/warm-build.log 2>&1
find $T/build/tests/.doctrees/en -maxdepth 1 -name '.english-edit-*' > $M/stages-before.txt 2>&1
shasum -a 256 $T/tests/manual/${PAGE:-interface/selecting}.rst ${SECOND:+$T/tests/manual/$SECOND.rst} > $M/rst-before.sha256
# Every run ends with the original source restored (the last save). Its English
# page and search index must then equal the native warm build's, byte for byte.
(cd $T/build/tests/en && shasum -a 256 ${PAGE:-interface/selecting}.html ${SECOND:+$SECOND.html} searchindex.js) > $M/en-native.sha256
cp $T/build/tests/en/searchindex.js $M/searchindex.native.js
(cd $T && $PY $R/tests/conductor/english_edit.py $T $B $M --page ${PAGE:-interface/selecting} ${SECOND:+--second=$SECOND} ${INTERRUPT:+--interrupt} ${RESTART:+--restart-kill} --rounds ${ROUNDS:-10} --pause ${PAUSE:-1} --workloads $E/partition-auth/workloads-seed.json) > $M/english.out 2>&1
shasum -a 256 -c $M/rst-before.sha256 > $M/rst-status.log 2>&1
(cd $T/build/tests/en && shasum -a 256 -c $M/en-native.sha256) > $M/en-final.log 2>&1
cp $T/build/tests/en/searchindex.js $M/searchindex.final.js
# A native build afterwards must find nothing to read again for English.
( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 $PY -B tools/launcher.py build --build-root build/tests --langs en --jobs 1 --local ) > $M/after-build.log 2>&1
(cd $T && shasum -a 256 -c $E/test-po.sha256) > $M/po-final.log 2>&1
find $T/build/tests/.doctrees/en -maxdepth 1 -name '.english-edit-*' > $M/stages-after.txt 2>&1
echo done > $M.DONE
