#!/bin/zsh
# Matched native lane: the same 3-page, 2-message workload as live3..live9, MIHR and environment Git off.
export BF_LIVEHTML_PARALLEL_LANGUAGES=1
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
M=$E/mihr-repo/native3
T=/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test
R=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
PAGES=files/blend/open_save,interface/selecting,interface/undo_redo
cd $R
/bin/zsh $E/run-smoke.sh $M/smoke --rounds 30 --idle 10 --pause 1 --page $PAGES --per-page 2 --workloads $M/workloads-seed.json --native
(cd $T && shasum -a 256 -c $E/test-po.sha256) > $M/po-final.log 2>&1
echo done > $E/mihr-repo/native3.DONE
