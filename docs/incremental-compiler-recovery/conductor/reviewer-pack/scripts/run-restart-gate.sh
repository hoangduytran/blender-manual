#!/bin/zsh
# Restart-gate negative control (owner 17:19 UTC): after a kill that leaves z pending, restart (without
# synchronized serving) while Vietnamese rendering cannot complete; guard on (the code as committed)
# against guard off (render_settled forced to True in the disposable fixture copy only).
export BF_LIVEHTML_MIHR_MARKERS=1
export BF_LIVEHTML_PARALLEL_LANGUAGES=1
export BF_LIVEHTML_MIHR_PARTITION=1
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
T=/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test
R=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
M=$E/restart-gate/${1:-run1}
mkdir -p $M
for lane in guard-on guard-off; do
  $PY -B $R/tools/reduced_manual/fixture.py sync --target $T --production $R > $M/$lane-sync.log 2>&1
  if [ $lane = guard-off ]; then
    $PY - $T/tools/livehtml/serving.py <<'PYEOF'
import sys
p = sys.argv[1]; s = open(p).read()
a = 'def render_settled(config, language):\n'
i = s.index(a); j = s.index('"""', s.index('"""', i) + 3) + 3
j = s.index('\n', j) + 1
open(p, 'w').write(s[:j] + '    return True  # NEGATIVE CONTROL (fixture copy only)\n' + s[j:])
PYEOF
    grep -c "NEGATIVE CONTROL" $T/tools/livehtml/serving.py > $M/$lane-patched.txt
  fi
  ( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > $M/$lane-warm-build.log 2>&1
  (cd $T && $PY $R/tests/conductor/partition_interrupt.py $T $B $M/$lane --page files/blend/open_save,interface/selecting,interface/undo_redo --refuse-page interface/undo_redo --workloads $E/partition-interrupt/workloads-seed.json --non-authoritative --restart-unsynchronized --restart-fault $E/restart-gate/fault ${=RESTART_ENV} --points eligible_acknowledged) > $M/$lane.out 2>&1
done
$PY -B $R/tools/reduced_manual/fixture.py sync --target $T --production $R > $M/final-sync.log 2>&1
grep -c "NEGATIVE CONTROL" $T/tools/livehtml/serving.py > $M/final-patched.txt
(cd $T && shasum -a 256 -c $E/test-po.sha256) > $M/po-final.log 2>&1
echo done > $M.DONE
