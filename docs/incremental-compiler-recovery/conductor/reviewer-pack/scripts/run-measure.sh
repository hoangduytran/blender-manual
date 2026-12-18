#!/bin/zsh
# Owner 17:19 UTC: the separate measurements (same lane as run 8, 12 rounds, soak only).
export BF_LIVEHTML_MIHR_MARKERS=1
export BF_LIVEHTML_PARALLEL_LANGUAGES=1
export BF_LIVEHTML_MIHR_PARTITION=1
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
M=$E/partition-auth/${1:-measure1}
mkdir -p $M
/bin/zsh $E/run-smoke.sh $M/smoke --rounds 12 --idle 10 --pause 1 --page files/blend/open_save,interface/selecting,interface/undo_redo --per-page 2 --workloads $E/partition-auth/workloads-seed.json --refuse-page interface/undo_redo
echo done > $M.DONE
