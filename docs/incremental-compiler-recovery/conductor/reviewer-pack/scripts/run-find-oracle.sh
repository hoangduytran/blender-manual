#!/bin/zsh
# Served Find against the conventional build (authoritative MIHR lane, as live13).
export BF_LIVEHTML_MIHR_MARKERS=1
export BF_LIVEHTML_PARALLEL_LANGUAGES=1
T=/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test
R=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
PAGES=files/blend/open_save,interface/selecting,interface/undo_redo
cd $T && /Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3 $R/tests/conductor/oracle_check.py $T $B /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/mihr-repo/live13/oracle-find --page $PAGES --per-page 2 --workloads /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/mihr-repo/live13/workloads-seed.json > /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/mihr-repo/live13/oracle-find.out 2>&1
echo done > /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/mihr-repo/live13/oracle-find.DONE
