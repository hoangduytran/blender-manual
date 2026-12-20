#!/bin/zsh
# C3f launcher-RSS isolation (coordinator item 3): the same soak (the upgrade rows' workload) on ONE
# disposable copy ($X/rmx, an APFS clone of q/rmu), alternating the code under test:
#   B = 70e7c3016 code, BF_LIVEHTML_MIHR_MARKERS unset (paragraph table, the old default)
#   M = 70e7c3016 code, BF_LIVEHTML_MIHR_MARKERS=1     (markers before C3f)
#   C = the rebased C3f worktree wt2                    (markers, no switch)
# Memory: /bin/ps every 0.25 s (RSS; no claim about disk I/O). Nothing outside $X is written.
# cleanup(): stops the foreground harness and restores the pristine catalogues and selecting.rst.
#   memx.zsh ORDER   (e.g. "B C M B C M B C M")
set -u
zmodload zsh/datetime
C=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c3f
X=$C/phase2/memx
T=$X/rmx
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
H=$C/wt2/tests/conductor
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
WBONE=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/workloads-bone_positioning-baseline.json
declare -A CODE=(B $C/phase2/rebase/base70 M $C/phase2/rebase/base70 C $C/wt2)
child=
current=

restore_pristine() {
    local lang
    for lang in vi fr; do
        cmp -s $C/pristine/$lang/blender_manual.po $T/tests/locale/$lang/LC_MESSAGES/blender_manual.po ||
            cp -p $C/pristine/$lang/blender_manual.po $T/tests/locale/$lang/LC_MESSAGES/blender_manual.po
    done
    cmp -s $C/pristine/selecting.rst $T/tests/manual/interface/selecting.rst ||
        cp -p $C/pristine/selecting.rst $T/tests/manual/interface/selecting.rst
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

sample_memory() {
    while true; do
        /bin/ps -ax -o pid=,ppid=,rss=,command= | grep -F "$T" | grep -v grep | sed "s/^/$EPOCHREALTIME /" >> $1
        /bin/sleep 0.25
    done
}

n=0
for v in ${=1}; do
    n=$((n + 1))
    id=$n-$v
    out=$X/runs/$id
    mkdir -p $out/private
    if [[ ${CODE[$v]} != $current ]]; then
        $PY -B ${CODE[$v]}/tools/reduced_manual/fixture.py sync --target $T --production ${CODE[$v]} > $out/sync.log 2>&1
        echo "sync rc=$?" >> $out/sync.log
        current=${CODE[$v]}
    fi
    unset BF_LIVEHTML_MIHR_MARKERS
    [[ $v == M ]] && export BF_LIVEHTML_MIHR_MARKERS=1
    export BF_LIVEHTML_PARALLEL_LANGUAGES=1 BF_LIVEHTML_MIHR_PARTITION=1
    echo "$(date -u +%H:%M:%S) start $id load=$(sysctl -n vm.loadavg)" | tee -a $X/memx.log
    ( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 \
        $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > $out/warm-build.log 2>&1
    cmd=($PY $H/soak.py $T $B $out --build-root build/tests --locale-dir tests/locale --idle 3 --pause 1
         --rounds 6 --page addons/rigify/bone_positioning --per-page 2 --workloads $WBONE)
    print -r -- "cd $T && BF_LIVEHTML_MIHR_MARKERS=${BF_LIVEHTML_MIHR_MARKERS:-unset} ${(j: :)${(q-)cmd}}" > $out/command.txt
    sample_memory $out/memory.txt &
    sampler=$!
    ( cd $T && exec $PY -c 'import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execv(sys.argv[1], sys.argv[1:])' $cmd ) > $out/harness.out 2>&1
    rc=$?
    /bin/kill $sampler 2>/dev/null; wait $sampler 2>/dev/null
    restore_pristine
    echo "rc=$rc" > $out/DONE
    echo "$(date -u +%H:%M:%S) end $id rc=$rc load=$(sysctl -n vm.loadavg)" | tee -a $X/memx.log
done
unset BF_LIVEHTML_MIHR_MARKERS
