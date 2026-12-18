#!/bin/zsh
# P49: no catalogue copy with private Git; snapshot-file monitor.
export BF_LIVEHTML_MIHR_MARKERS=1
export BF_LIVEHTML_PARALLEL_LANGUAGES=1
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
M=$E/mihr-repo/live12
T=/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test
R=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
PAGES=files/blend/open_save,interface/selecting,interface/undo_redo
cd $R
C=$T/build/tests/.translation_cache
# Record whether each full catalogue copy exists, every 2 s, for the whole run.
( while [ ! -f $E/mihr-repo/live12.DONE ]; do print "$(date -u +%H:%M:%S) vi=$([ -e $C/vi.po.snapshot ] && echo 1 || echo 0) fr=$([ -e $C/fr.po.snapshot ] && echo 1 || echo 0)"; /bin/sleep 2; done ) > $M/snapshot-monitor.log 2>&1 &
MONITOR=$!
cleanup() { kill $MONITOR 2>/dev/null; }
trap cleanup EXIT
/bin/zsh $E/run-smoke.sh $M/smoke --rounds 30 --idle 10 --pause 1 --page $PAGES --per-page 2 --workloads $M/workloads-seed.json
(cd $T && $PY $R/tests/conductor/oracle_check.py $T $B $M/oracle-bound --page $PAGES --per-page 2 --workloads $M/workloads-seed.json > $M/oracle-bound.out 2>&1)
(cd $T && $PY $R/tests/conductor/oracle_check.py $T $B $M/oracle-marker --page $PAGES --per-page 2 --workloads $M/workloads-seed.json --marker "l'essai -- ..." > $M/oracle-marker.out 2>&1)
(cd $T && shasum -a 256 -c $E/test-po.sha256) > $M/po-final.log 2>&1
echo done > $E/mihr-repo/live12.DONE
