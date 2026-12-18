#!/bin/zsh
# English RST baseline (owner 16:33 UTC): a writer's paragraph edit, same lane as the partition runs.
export BF_LIVEHTML_MIHR_MARKERS=1
export BF_LIVEHTML_PARALLEL_LANGUAGES=1
export BF_LIVEHTML_MIHR_PARTITION=1
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
T=/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test
R=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
M=$E/english/${1:-run1}
mkdir -p $M
$PY -B $R/tools/reduced_manual/fixture.py sync --target $T --production $R > $M/sync.log 2>&1
( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > $M/warm-build.log 2>&1
shasum -a 256 $T/tests/manual/${PAGE:-interface/selecting}.rst > $M/rst-before.sha256
(cd $T && $PY $R/tests/conductor/english_edit.py $T $B $M --page ${PAGE:-interface/selecting} --rounds ${ROUNDS:-10} --workloads $E/partition-auth/workloads-seed.json) > $M/english.out 2>&1
shasum -a 256 -c $M/rst-before.sha256 > $M/rst-status.log 2>&1
(cd $T && shasum -a 256 -c $E/test-po.sha256) > $M/po-final.log 2>&1
echo done > $M.DONE
