#!/bin/zsh
# Per-document fallback increment 2, repeated (review of f5a0fcf30): lanes on and
# off alternate twice (on-a, off-a, on-b, off-b); watcher logs kept; the oracle
# now compares Find and counts partitioned rounds.
export BF_LIVEHTML_MIHR_MARKERS=1
export BF_LIVEHTML_PARALLEL_LANGUAGES=1
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
T=/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test
R=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
PAGES=files/blend/open_save,interface/selecting,interface/undo_redo
REFUSE=interface/undo_redo
W=$E/partition3/workloads-seed.json
cd $R
for run in on-a off-a on-b off-b; do
  lane=${run%-*}
  M=$E/partition3/$run
  mkdir -p $M
  export BF_LIVEHTML_MIHR_PARTITION=$([ $lane = on ] && echo 1 || echo 0)
  /bin/zsh $E/run-smoke.sh $M/smoke --rounds 30 --idle 10 --pause 1 --page $PAGES --per-page 2 --workloads $W --non-authoritative --refuse-page $REFUSE
  (cd $T && $PY $R/tests/conductor/oracle_check.py $T $B $M/oracle --page $PAGES --per-page 2 --workloads $W --non-authoritative --refuse-page $REFUSE > $M/oracle.out 2>&1)
  (cd $T && shasum -a 256 -c $E/test-po.sha256) > $M/po-final.log 2>&1
done
echo done > $E/partition3.DONE
