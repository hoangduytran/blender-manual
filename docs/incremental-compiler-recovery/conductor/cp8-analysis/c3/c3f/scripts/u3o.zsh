#!/bin/zsh
# Review N4: an oracle on the rollback (u3 analogue) on the memx copy rmx. First C3f code writes the
# receipts and pins (a soak, as u2), then 70e7c3016 code with BF_LIVEHTML_MIHR_MARKERS unset (the old
# default, paragraph table) runs oracle_check over them. cleanup() as in memx.zsh.
set -u
C=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c3f
X=$C/phase2/memx
T=$X/rmx
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
H=$C/wt2/tests/conductor
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
WBONE=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/workloads-bone_positioning-baseline.json
child=
restore_pristine() {
    local lang
    for lang in vi fr; do
        cmp -s $C/pristine/$lang/blender_manual.po $T/tests/locale/$lang/LC_MESSAGES/blender_manual.po ||
            cp -p $C/pristine/$lang/blender_manual.po $T/tests/locale/$lang/LC_MESSAGES/blender_manual.po
    done
    cmp -s $C/pristine/selecting.rst $T/tests/manual/interface/selecting.rst ||
        cp -p $C/pristine/selecting.rst $T/tests/manual/interface/selecting.rst
}
cleanup() { restore_pristine; }
trap 'cleanup; exit 130' INT TERM
trap cleanup EXIT
unset BF_LIVEHTML_MIHR_MARKERS
export BF_LIVEHTML_PARALLEL_LANGUAGES=1 BF_LIVEHTML_MIHR_PARTITION=1
step() {   # step ID CODE KIND
    local id=$1 code=$2 kind=$3 out=$X/u3o/$1
    mkdir -p $out/private
    $PY -B $code/tools/reduced_manual/fixture.py sync --target $T --production $code > $out/sync.log 2>&1
    echo "sync rc=$?" >> $out/sync.log
    echo "$(date -u +%H:%M:%S) start $id load=$(sysctl -n vm.loadavg)" | tee -a $X/u3o.log
    ( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 \
        $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > $out/warm-build.log 2>&1
    local cmd
    if [[ $kind == soak ]]; then
        cmd=($PY $H/soak.py $T $B $out --build-root build/tests --locale-dir tests/locale --idle 3 --pause 1
             --rounds 6 --page addons/rigify/bone_positioning --per-page 2 --workloads $WBONE)
    else
        cmd=($PY $H/oracle_check.py $T $B $out --build-root build/tests --locale-dir tests/locale
             --page addons/rigify/bone_positioning --per-page 2 --workloads $WBONE)
    fi
    print -r -- "cd $T && (code ${code:t}, BF_LIVEHTML_MIHR_MARKERS unset) ${(j: :)${(q-)cmd}}" > $out/command.txt
    ( cd $T && exec $PY -c 'import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execv(sys.argv[1], sys.argv[1:])' $cmd ) > $out/harness.out 2>&1
    local rc=$?
    mkdir -p $out/receipts-after
    cp -p $T/build/tests/.translation_cache/*.compile-receipt.json $out/receipts-after/ 2>/dev/null
    (cd $T && shasum -a 256 -c $C/po.sha256) > $out/po-final.log 2>&1
    restore_pristine
    echo "rc=$rc" > $out/DONE
    echo "$(date -u +%H:%M:%S) end $id rc=$rc load=$(sysctl -n vm.loadavg)" | tee -a $X/u3o.log
}
step 1-c3f-soak $C/wt2 soak
step 2-base-oracle $C/phase2/rebase/base70 oracle
