#!/bin/zsh
# CP8 C3 qualification matrix on a disposable Reduced Manual ($Q/rm, prepared from a
# detached worktree of HEAD 93572d837). Runs the tests/conductor harnesses of that
# worktree, sequentially, markers off and on, authoritative Git and --non-authoritative.
#
#   matrix.zsh [FILTER]      FILTER: run only rows whose name matches this glob
#
# cleanup(): on exit or signal (after the foreground harness, whose own cleanup() restores
# the catalogues and RST, has returned), verify the catalogues and the edited RST against
# the pristine copies and put the pristine bytes back if they differ. To stop a run, send
# SIGINT to the harness process (or Ctrl-C the process group).
# Nothing outside $Q is written; nothing is deleted.
set -u
Q=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c3q
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
T=$Q/rm
W=$Q/wt
H=$W/tests/conductor
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
FILTER=${1:-*}
child=

restore_pristine() {
    local lang
    for lang in vi fr; do
        cmp -s $Q/pristine/$lang/blender_manual.po $T/tests/locale/$lang/LC_MESSAGES/blender_manual.po || {
            echo "cleanup: restoring $lang catalogue" >&2
            cp -p $Q/pristine/$lang/blender_manual.po $T/tests/locale/$lang/LC_MESSAGES/blender_manual.po
        }
    done
    cmp -s $Q/pristine/selecting.rst $T/tests/manual/interface/selecting.rst || {
        echo "cleanup: restoring interface/selecting.rst" >&2
        cp -p $Q/pristine/selecting.rst $T/tests/manual/interface/selecting.rst
    }
}

cleanup() {
    if [[ -n $child ]] && /bin/kill -0 $child 2>/dev/null; then
        /bin/kill -INT $child 2>/dev/null
        wait $child 2>/dev/null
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
SOAKOPTS=(--build-root build/tests --locale-dir tests/locale --idle 3 --pause 1)

# row NAME KIND MARKERS GIT harness-args...
row() {
    local name=$1 kind=$2 markers=$3 git=$4
    shift 4
    local id=$name-m$markers-$git
    [[ $id == ${~FILTER} ]] || return 0
    local out=$Q/runs/$id
    [[ -e $out/DONE ]] && { echo "skip $id (done)"; return 0; }
    mkdir -p $out/private
    local gitopt=()
    [[ $git == nonauth ]] && gitopt=(--non-authoritative)
    export BF_LIVEHTML_MIHR_MARKERS=$markers BF_LIVEHTML_PARALLEL_LANGUAGES=1 BF_LIVEHTML_MIHR_PARTITION=1
    local started=$(date +%s)
    echo "$(date -u +%H:%M:%S) start $id" | tee -a $Q/matrix.log
    # As run-smoke.sh: a one-shot managed build with the MIHR and fast-path flags re-anchors the root.
    ( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 \
        $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > $out/warm-build.log 2>&1
    local cmd
    case $kind in
        soak) cmd=($PY $H/soak.py $T $B $out $SOAKOPTS "$@" $gitopt) ;;
        english) cmd=($PY $H/english_edit.py $T $B $out --build-root build/tests --workloads $WSEED "$@" $gitopt) ;;
        interrupt) cmd=($PY $H/partition_interrupt.py $T $B $out --page $PAGES3 --refuse-page $REFUSE --workloads $WSEED "$@" $gitopt) ;;
        oracleargs) cmd=($PY $H/oracle_check.py $T $B $out --per-page 2 "$@" $gitopt) ;;
        oracle) cmd=($PY $H/oracle_check.py $T $B $out --page $PAGES3 --per-page 2 --workloads $WSEED --refuse-page $REFUSE "$@" $gitopt) ;;
    esac
    print -r -- "cd $T && BF_LIVEHTML_MIHR_MARKERS=$markers BF_LIVEHTML_PARALLEL_LANGUAGES=1 BF_LIVEHTML_MIHR_PARTITION=1 ${(j: :)${(q-)cmd}}" > $out/command.txt
    # Foreground on purpose: a non-interactive shell starts background jobs with SIGINT
    # ignored, which LiveHTML inherits, so the harness's SIGINT stop would hang (attempt 1).
    # SIGINT is also reset to its default before exec, in case this driver itself was
    # started with it ignored.
    ( cd $T && exec $PY -c 'import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execv(sys.argv[1], sys.argv[1:])' $cmd ) > $out/harness.out 2>&1
    local rc=$?
    if [[ $kind == soak && $name == c10-soak ]]; then
        $PY $H/maintenance_interrupt.py $out/private $out/receipts-before-rollback $out/maintenance \
            $(cat $out/last-pins.txt 2>/dev/null) > $out/maintenance.out 2>&1
        echo "maintenance rc=$?" >> $out/maintenance.out
    fi
    (cd $T && shasum -a 256 -c $Q/po.sha256) > $out/po-final.log 2>&1
    (cd $T && shasum -a 256 -c $Q/rst.sha256) > $out/rst-final.log 2>&1
    restore_pristine 2> $out/restore.log
    echo "rc=$rc seconds=$(( $(date +%s) - started ))" > $out/DONE
    echo "$(date -u +%H:%M:%S) end $id rc=$rc" | tee -a $Q/matrix.log
}

# Shared messages (case 4), harness gap workaround: soak.py counts a token only for the
# messages a page's own workload group lists, so a shared message edited through one page
# fails the check on the other page (c4-shared-messages-*). Each variant below lists one
# of the two pages: the edit changes both, the harness checks the listed one.
WSHARED2=$Q/workloads-shared-via-curves_new.json
for m in 0 1; do
    for g in auth nonauth; do
        row c4a-shared-curves soak $m $g --rounds 10 --page modeling/curves/selecting --per-page 3 --workloads $WSHARED
        row c4b-shared-curves_new soak $m $g --rounds 10 --page modeling/curves_new/selecting --per-page 3 --workloads $WSHARED2
        # Equivalence of a direct (non-partial) publication: no refused page.
        row c9b-oracle-multidoc oracleargs $m $g --page $MULTI --workloads $WMULTI
        row c9c-oracle-shared oracleargs $m $g --page modeling/curves/selecting --workloads $WSHARED
    done
done
echo "$(date -u +%H:%M:%S) matrix2 finished" | tee -a $Q/matrix.log
