#!/bin/zsh
set -u
export BF_LIVEHTML_MIHR_MARKERS=1 BF_LIVEHTML_PARALLEL_LANGUAGES=1 BF_LIVEHTML_MIHR_PARTITION=1
for c in $@; do
  for l in vi fr; do
    if [[ $l == vi ]]; then P=addons/node_wrangler,animation/markers,files/linked_libraries/library_overrides,files/blend/open_save,scene_layout/scene/properties,interface/undo_redo,animation/actions,interface/selecting,addons/rigify/rig_features,scene_layout/collections/collections,addons/scene_gltf2,animation/armatures/bones/editing/bone_roll,addons/rigify/metarigs,interface/controls/nodes/types/layout/frame,modeling/curves/selecting,render/cameras,addons/rigify/basics,addons/rigify/index,addons/ui_translations,addons/vr_scene_inspection,animation/armatures/bones/editing/introduction,animation/armatures/bones/properties/bendy_bones,animation/armatures/properties/display,editors/preferences/addons,getting_started/configuration/hardware,modeling/curves_new/selecting,render/cycles/baking; else P=addons/rigify/basics,editors/nla/tracks; fi
    out=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p4/work/item1/runs/all-$c-$l
    [[ -e $out/oracle-report.json ]] && continue
    echo "$(date -u +%T) start $c $l"
    ( cd /private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p4/work/item1/rm_$c && /Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3 /private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p4/evidence/item1/gate_oracle.py /private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p4/work/item1/wt_$c/tests/conductor /private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p4/work/item1/rm_$c /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench $out --lang $l --page $P --per-page 1000 --workloads /private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p4/evidence/item1/workloads_gate_all.json ) > /private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p4/work/item1/runs/all-$c-$l.out 2>&1
    echo "$(date -u +%T) end $c $l rc=$?"
  done
done
