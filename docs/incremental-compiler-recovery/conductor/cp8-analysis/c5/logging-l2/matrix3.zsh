#!/bin/zsh
# CP8 C5 logging L2 qualification on disposable Reduced Manual copies (Reduced Manual only; indicative timings,
# shared machine). Third series, after the rebase on 943da929a (C5 L3/L3b): rm-base <- base3 (943da929a), rm <- wt3 (L2 + fix 1).
# (synced from $S/cp8/logimpl/wt). Harness: tests/conductor of the L2 worktree (unchanged by L2).
# cleanup(): stops the foreground harness and restores the pristine catalogues. Nothing outside $Q is written.
set -u
L=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/logimpl
Q=$L/q
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
H=$L/wt3/tests/conductor
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
FILTER=${1:-*}
T=
unset BF_LIVEHTML_MIHR_MARKERS BF_VERBOSE
restore_pristine() {
    [[ -n $T ]] || return 0
    local lang
    for lang in vi fr; do
        cmp -s $Q/pristine/$lang/blender_manual.po $T/tests/locale/$lang/LC_MESSAGES/blender_manual.po || {
            echo "cleanup: restoring $lang catalogue in $T" >&2
            cp -p $Q/pristine/$lang/blender_manual.po $T/tests/locale/$lang/LC_MESSAGES/blender_manual.po
        }
    done
}
trap 'restore_pristine; exit 130' INT TERM
trap restore_pristine EXIT
WBONE=$E/workloads-bone_positioning-baseline.json
WMULTI=$E/cp2-multidoc/workloads-3pages-baseline.json
WSEED=$E/partition-auth/workloads-seed.json
MULTI=addons/rigify/bone_positioning,addons/rigify/rig_types/limbs,animation/armatures/bones/editing/bone_roll
PAGES3=files/blend/open_save,interface/selecting,interface/undo_redo
SOAKOPTS=(--build-root build/tests --locale-dir tests/locale --idle 3 --pause 1)
row() {   # row ID TREE KIND GIT [VERBOSE] -- args
    local id=$1 tree=$2 kind=$3 git=$4 verbose=$5; shift 5
    [[ $id == ${~FILTER} ]] || return 0
    T=$Q/$tree
    local out=$Q/runs3/$id
    [[ -e $out/DONE ]] && { echo "skip $id"; return 0; }
    mkdir -p $out
    local gitopt=()
    [[ $git == nonauth ]] && gitopt=(--non-authoritative)
    [[ $git == native ]] && gitopt=(--native)
    export BF_LIVEHTML_PARALLEL_LANGUAGES=1 BF_LIVEHTML_MIHR_PARTITION=1
    [[ $verbose == 1 ]] && export BF_VERBOSE=1 || unset BF_VERBOSE
    [[ $id == trace-* ]] && export PYTHONTRACEMALLOC=25 || unset PYTHONTRACEMALLOC
    local started=$(date +%s)
    echo "$(date -u +%H:%M:%S) start $id tree=$tree load=$(sysctl -n vm.loadavg)" | tee -a $Q/matrix.log
    ( cd $T && env -u PYTHONTRACEMALLOC BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 \
        $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > $out/warm-build.log 2>&1
    local cmd
    case $kind in
        soak) cmd=($PY $H/soak.py $T $B $out $SOAKOPTS "$@" $gitopt) ;;
        interrupt) cmd=($PY $H/partition_interrupt.py $T $B $out "$@" $gitopt) ;;
    esac
    print -r -- "cd $T && BF_VERBOSE=${BF_VERBOSE:-} PYTHONTRACEMALLOC=${PYTHONTRACEMALLOC:-} ${(j: :)${(q-)cmd}}" > $out/command.txt
    ( cd $T && exec $PY -c 'import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execv(sys.argv[1], sys.argv[1:])' $cmd ) > $out/harness.out 2>&1
    local rc=$?
    (cd $T && shasum -a 256 -c $L/../c3f/po.sha256) > $out/po-final.log 2>&1
    restore_pristine 2> $out/restore.log
    echo "rc=$rc seconds=$(( $(date +%s) - started ))" > $out/DONE
    echo "$(date -u +%H:%M:%S) end $id rc=$rc load=$(sysctl -n vm.loadavg)" | tee -a $Q/matrix.log
    unset BF_VERBOSE PYTHONTRACEMALLOC
}
sync_code() {   # sync_code TREE PRODUCTION LABEL
    $PY -B $2/tools/reduced_manual/fixture.py sync --target $Q/$1 --production $2 > $Q/sync-$1-$3.log 2>&1
    echo "sync rc=$?" >> $Q/sync-$1-$3.log
    echo "$(date -u +%H:%M:%S) sync $1 <- $3: $(tail -1 $Q/sync-$1-$3.log)" | tee -a $Q/matrix.log
}
verify_current() {   # both copies must hold exactly the current code, or nothing runs
    local t src
    for t src in rm-base $L/base3 rm $L/wt3; do
        for d in tools build_files; do
            diff -rq -x __pycache__ $src/$d $Q/$t/$d > $Q/verify-$t-$d.txt 2>&1 || { echo "verify: $t/$d differs from $src" | tee -a $Q/matrix.log; exit 3; }
        done
        echo "$(date -u +%H:%M:%S) verify: $t tools/ and build_files/ equal $src" | tee -a $Q/matrix.log
    done
}
[[ -e $Q/synced3 ]] || { sync_code rm-base $L/base3 l3b-head; sync_code rm $L/wt3 l2-on-l3b; verify_current; touch $Q/synced3; }
for rep in 1 2 3; do
    row lat-base-$rep rm-base soak auth 0 --rounds 20 --page addons/rigify/bone_positioning --per-page 1 --workloads $WBONE
    row lat-l2-$rep rm soak auth 0 --rounds 20 --page addons/rigify/bone_positioning --per-page 1 --workloads $WBONE
done
row l2-nonauth rm soak nonauth 0 --rounds 10 --page addons/rigify/bone_positioning --per-page 1 --workloads $WBONE
row l2-native rm soak native 0 --rounds 10 --page addons/rigify/bone_positioning --per-page 1 --workloads $WBONE
row l2-verbose rm soak auth 1 --rounds 5 --page addons/rigify/bone_positioning --per-page 1 --workloads $WBONE
row base-verbose rm-base soak auth 1 --rounds 5 --page addons/rigify/bone_positioning --per-page 1 --workloads $WBONE
row l2-multidoc rm soak auth 0 --rounds 10 --page $MULTI --per-page 2 --workloads $WMULTI
row l2-interrupt rm interrupt auth 0 --page $PAGES3 --workloads $WSEED --refuse-page interface/undo_redo
echo "$(date -u +%H:%M:%S) matrix finished" | tee -a $Q/matrix.log
