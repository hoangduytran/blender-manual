#!/bin/zsh
# CP8 C3f phase-2 qualification on disposable Reduced Manual copies (Reduced Manual only).
#   $Q/rmq  : copy of the phase-1 Reduced Manual ($C/rm), implementation synced from the C3f worktree
#   $Q/rmu  : second copy, for upgrade (f75f32827 code, paragraph table) -> C3f -> rollback (f75f32827)
# Harnesses: tests/conductor of the C3f worktree (soak, english_edit, partition_interrupt, oracle_check,
# maintenance_interrupt). BF_LIVEHTML_MIHR_MARKERS is never set by this driver.
#   matrix-p2.zsh [FILTER]
# cleanup(): stops the foreground harness and restores the pristine catalogues and interface/selecting.rst
# of the copy in use. Nothing outside $Q is written; nothing is deleted; no pin is deleted.
set -u
zmodload zsh/datetime
C=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c3f
Q=$C/phase2/q
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
W=$C/wt
H=$W/tests/conductor
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
FILTER=${1:-*}
T=$Q/rmq
child=
unset BF_LIVEHTML_MIHR_MARKERS

restore_pristine() {
    local lang
    for lang in vi fr; do
        cmp -s $C/pristine/$lang/blender_manual.po $T/tests/locale/$lang/LC_MESSAGES/blender_manual.po || {
            echo "cleanup: restoring $lang catalogue in $T" >&2
            cp -p $C/pristine/$lang/blender_manual.po $T/tests/locale/$lang/LC_MESSAGES/blender_manual.po
        }
    done
    cmp -s $C/pristine/selecting.rst $T/tests/manual/interface/selecting.rst || {
        echo "cleanup: restoring interface/selecting.rst in $T" >&2
        cp -p $C/pristine/selecting.rst $T/tests/manual/interface/selecting.rst
    }
}
cleanup() {
    if [[ -n $child ]] && /bin/kill -0 $child 2>/dev/null; then
        /bin/kill -INT $child 2>/dev/null; wait $child 2>/dev/null
    fi
    child=
    restore_pristine
}
trap 'cleanup; exit 130' INT TERM
trap cleanup EXIT

PAGES3=files/blend/open_save,interface/selecting,interface/undo_redo
REFUSE=interface/undo_redo
WSEED=$E/partition-auth/workloads-seed.json
WBONE=$E/workloads-bone_positioning-baseline.json
WMULTI=$E/cp2-multidoc/workloads-3pages-baseline.json
WSHARED=$E/cp2-shared/workloads-shared.json
MULTI=addons/rigify/bone_positioning,addons/rigify/rig_types/limbs,animation/armatures/bones/editing/bone_roll
SHARED=modeling/curves/selecting,modeling/curves_new/selecting
WMARK=$C/workloads-marker-top3.json
MARK=glossary/index,addons/rigify/rig_features,render/cycles/baking
WEVICT=$C/workloads-evicted.json
SOAKOPTS=(--build-root build/tests --locale-dir tests/locale --idle 3 --pause 1)

# Resident memory sampler: every 0.5 s, pid/ppid/rss/command of python processes of $T.
sample_memory() {
    local out=$1
    while true; do
        /bin/ps -ax -o pid=,ppid=,rss=,command= | grep -F "$T" | grep -v grep | sed "s/^/$EPOCHREALTIME /" >> $out
        /bin/sleep 0.5
    done
}

row() {
    local name=$1 kind=$2 git=$3
    shift 3
    local id=$name-$git
    [[ $id == ${~FILTER} ]] || return 0
    local out=$Q/runs/$id
    [[ -e $out/DONE ]] && { echo "skip $id (done)"; return 0; }
    mkdir -p $out/private
    local gitopt=()
    [[ $git == nonauth ]] && gitopt=(--non-authoritative)
    [[ $git == native ]] && gitopt=(--native)
    export BF_LIVEHTML_PARALLEL_LANGUAGES=1 BF_LIVEHTML_MIHR_PARTITION=1
    local started=$(date +%s)
    echo "$(date -u +%H:%M:%S) start $id T=${T:t} load=$(sysctl -n vm.loadavg)" | tee -a $Q/matrix.log
    ( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 \
        $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > $out/warm-build.log 2>&1
    local cmd
    case $kind in
        soak) cmd=($PY $H/soak.py $T $B $out $SOAKOPTS "$@" $gitopt) ;;
        english) cmd=($PY $H/english_edit.py $T $B $out --build-root build/tests --workloads $WSEED "$@" $gitopt) ;;
        interrupt) cmd=($PY $H/partition_interrupt.py $T $B $out --page $PAGES3 --workloads $WSEED "$@" $gitopt) ;;
        oracle) cmd=($PY $H/oracle_check.py $T $B $out --build-root build/tests --locale-dir tests/locale "$@" $gitopt) ;;
    esac
    print -r -- "cd $T && BF_LIVEHTML_PARALLEL_LANGUAGES=1 BF_LIVEHTML_MIHR_PARTITION=1 ${(j: :)${(q-)cmd}}" > $out/command.txt
    sample_memory $out/memory.txt &
    local sampler=$!
    ( cd $T && exec $PY -c 'import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execv(sys.argv[1], sys.argv[1:])' $cmd ) > $out/harness.out 2>&1
    local rc=$?
    /bin/kill $sampler 2>/dev/null; wait $sampler 2>/dev/null
    if [[ $name == c10-soak ]]; then
        $PY $H/maintenance_interrupt.py $out/private $out/receipts-before-rollback $out/maintenance \
            $(cat $out/last-pins.txt 2>/dev/null) > $out/maintenance.out 2>&1
        echo "maintenance rc=$?" >> $out/maintenance.out
    fi
    (cd $T && shasum -a 256 -c $C/po.sha256) > $out/po-final.log 2>&1
    restore_pristine 2> $out/restore.log
    echo "rc=$rc seconds=$(( $(date +%s) - started ))" > $out/DONE
    echo "$(date -u +%H:%M:%S) end $id rc=$rc load=$(sysctl -n vm.loadavg)" | tee -a $Q/matrix.log
}

sync_code() {   # sync_code TARGET PRODUCTION LABEL
    echo "$(date -u +%H:%M:%S) sync ${1:t} <- $3" | tee -a $Q/matrix.log
    $PY -B $2/tools/reduced_manual/fixture.py sync --target $1 --production $2 > $Q/sync-${1:t}-$3.log 2>&1
    echo "sync rc=$?" >> $Q/sync-${1:t}-$3.log
}

if [[ ${PHASE:-main} == main ]]; then
    T=$Q/rmq
    row c1-one-message soak auth --rounds 10 --page addons/rigify/bone_positioning --per-page 1 --workloads $WBONE
    row c2-several-messages soak auth --rounds 10 --page addons/rigify/bone_positioning --per-page 5 --workloads $WBONE
    row c3-several-documents soak auth --rounds 10 --page $MULTI --per-page 2 --workloads $WMULTI
    row c4-shared-messages soak auth --rounds 10 --page $SHARED --per-page 2 --workloads $WSHARED
    row c1-one-message soak nonauth --rounds 10 --page addons/rigify/bone_positioning --per-page 1 --workloads $WBONE
    row c3-several-documents soak nonauth --rounds 10 --page $MULTI --per-page 2 --workloads $WMULTI
    row c5-rst-only english auth --page interface/selecting --rounds 5 --pause 1
    row c5-mixed english auth --page interface/selecting --rounds 3 --pause 1 --po-after
    row c6-evicted soak auth --rounds 20 --page glossary/index --per-page 1 --workloads $WEVICT
    row c6-cold-rotate-large soak auth --rounds 30 --page $MARK --rotate 1 --per-page 1 --workloads $WMARK
    row c7-fallback-mixed soak auth --rounds 10 --page $PAGES3 --per-page 2 --workloads $WSEED --refuse-page $REFUSE
    row c7-fallback-mixed soak nonauth --rounds 10 --page $PAGES3 --per-page 2 --workloads $WSEED --refuse-page $REFUSE
    row c8-interrupt interrupt auth --refuse-page $REFUSE
    row c9-oracle-seed oracle auth --page $PAGES3 --per-page 2 --workloads $WSEED --refuse-page $REFUSE
    row c9-oracle-marked oracle auth --page $MARK --per-page 2 --workloads $WMARK
    row c9-oracle-evicted oracle auth --page glossary/index --per-page 2 --workloads $WEVICT
    row c10-soak soak auth --rounds 40 --page $PAGES3 --per-page 2 --workloads $WSEED --idle 10
    row c11-native soak native --rounds 20 --page addons/rigify/bone_positioning --per-page 1 --workloads $WBONE
    echo "$(date -u +%H:%M:%S) main finished" | tee -a $Q/matrix.log
fi
if [[ ${PHASE:-main} == latency ]]; then
    T=$Q/rmq
    for rep in 1 2 3 4; do
        row lat$rep soak auth --rounds 40 --page addons/rigify/bone_positioning --per-page 1 --workloads $WBONE
    done
    echo "$(date -u +%H:%M:%S) latency finished" | tee -a $Q/matrix.log
fi
if [[ ${PHASE:-main} == upgrade ]]; then
    T=$Q/rmu
    # u1: f75f32827 code, BF_LIVEHTML_MIHR_MARKERS unset (the old default: paragraph table) -> table receipts and pins.
    [[ -e $Q/runs/u1-table-auth/DONE ]] || sync_code $T $Q/../base f75f32827
    row u1-table soak auth --rounds 6 --page addons/rigify/bone_positioning --per-page 2 --workloads $WBONE
    # u2: upgrade to C3f; the same page and catalogues, receipts and pins from u1.
    [[ -e $Q/runs/u2-upgrade-auth/DONE ]] || { mkdir -p $Q/runs/u2-receipts-in; cp -p $T/build/tests/.translation_cache/*.compile-receipt.json $Q/runs/u2-receipts-in/; sync_code $T $W c3f; }
    row u2-upgrade soak auth --rounds 6 --page addons/rigify/bone_positioning --per-page 2 --workloads $WBONE
    row u2-upgrade-oracle oracle auth --page addons/rigify/bone_positioning --per-page 2 --workloads $WBONE
    # u3: rollback to f75f32827 (paragraph table again) over the C3f receipts and pins.
    [[ -e $Q/runs/u3-rollback-auth/DONE ]] || { mkdir -p $Q/runs/u3-receipts-in; cp -p $T/build/tests/.translation_cache/*.compile-receipt.json $Q/runs/u3-receipts-in/; sync_code $T $Q/../base f75f32827; }
    row u3-rollback soak auth --rounds 6 --page addons/rigify/bone_positioning --per-page 2 --workloads $WBONE
    # u4: forward again to C3f (re-upgrade after rollback).
    [[ -e $Q/runs/u4-reupgrade-auth/DONE ]] || sync_code $T $W c3f
    row u4-reupgrade soak auth --rounds 6 --page addons/rigify/bone_positioning --per-page 2 --workloads $WBONE
    echo "$(date -u +%H:%M:%S) upgrade finished" | tee -a $Q/matrix.log
fi
if [[ ${PHASE:-main} == extra ]]; then
    T=$Q/rmq
    # C3 F1 (harness gap): a shared message is checked on one page per row (4a, 4b), plus an oracle (9c).
    row c4a-shared-first soak auth --rounds 10 --page modeling/curves/selecting --per-page 3 --workloads $WSHARED
    row c4b-shared-second soak auth --rounds 10 --page modeling/curves_new/selecting --per-page 3 --workloads $C/../c3q/workloads-shared-via-curves_new.json
    row c9c-oracle-shared oracle auth --page modeling/curves/selecting --per-page 2 --workloads $WSHARED
    echo "$(date -u +%H:%M:%S) extra finished" | tee -a $Q/matrix.log
fi
