#!/bin/zsh
# Owner 16:36 UTC point 6: count every open of a translator catalogue during a soak, with its caller.
# Same lane as partition-auth run 7, 8 rounds; the probe only records (sitecustomize chained to the interpreter's own).
export BF_LIVEHTML_MIHR_MARKERS=1
export BF_LIVEHTML_PARALLEL_LANGUAGES=1
export BF_LIVEHTML_MIHR_PARTITION=1
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
M=$E/po-reads/${1:-run1}
mkdir -p $M
export PYTHONPATH=$E/po-reads/probe
export BF_PO_READ_PROBE_LOG=$M/po-opens.jsonl
/bin/zsh $E/run-smoke.sh $M/smoke --rounds 8 --idle 10 --pause 1 --page files/blend/open_save,interface/selecting,interface/undo_redo --per-page 2 --workloads $E/partition-auth/workloads-seed.json --refuse-page interface/undo_redo
echo done > $M.DONE
