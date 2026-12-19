#!/bin/zsh
# Owner 17:19 UTC: the separate measurements (same lane as run 8, 12 rounds, soak only).
export BF_LIVEHTML_MIHR_MARKERS=1
export BF_LIVEHTML_PARALLEL_LANGUAGES=1
export BF_LIVEHTML_MIHR_PARTITION=1
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
M=$E/partition-auth/${1:-measure1}
mkdir -p $M
# The Reduced Manual runs its own copy of tools/: bring the checkout's over first.
/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3 -B /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tools/reduced_manual/fixture.py sync --target /Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test --production /Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual > $M/sync.log 2>&1 || exit 1
/bin/zsh $E/run-smoke.sh $M/smoke --rounds 12 --idle 10 --pause 1 --page files/blend/open_save,interface/selecting,interface/undo_redo --per-page 2 --workloads $E/partition-auth/workloads-seed.json --refuse-page interface/undo_redo
echo done > $M.DONE
