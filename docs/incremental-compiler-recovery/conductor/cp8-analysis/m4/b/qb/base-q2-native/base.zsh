#!/bin/zsh
# M4-b Reduced Manual qualification (architecture record §10, rows Q1-Q5) on a disposable clone.
# Clone: $Q/rm (APFS clone of the finished L2 lane's $S/cp8/logimpl/q/rm), synced from the M4-b tree $W.
# cleanup(): restores the pristine catalogues of the clone; the harnesses stop only the processes they start.
# Nothing outside $Q is written; the production master and the original RST and PO files are never touched.
# Run under: run-locked.sh build <out> zsh m4b.zsh [ROW-GLOB]
set -u
S=/private/tmp/claude-501/s/796286061145/scratchpad
Q=$S/cp8/m4/qbase
W=$S/cp8/m4/base4
SRC=$S/cp8/logimpl/q/rm
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
WSEED=$E/partition-auth/workloads-seed.json
PAGES3=files/blend/open_save,interface/selecting,interface/undo_redo
SOAKOPTS=(--build-root build/tests --locale-dir tests/locale --idle 3 --pause 1 --rounds 6 --page $PAGES3
          --workloads $WSEED)
RETIRED=(BF_LIVEHTML_FAST BF_LIVEHTML_BACKGROUND_SEARCH BF_LIVEHTML_MIHR_SYNC_FIND BF_LIVEHTML_MIHR_DOM
         BF_LIVEHTML_INCREMENTAL_RECOVERY BF_SHARED_STAGE6 BF_SHARED_STAGE5D BF_LIVEHTML_MIHR_PARTITION)
FILTER=${1:-*}
T=$Q/rm
cleanup() {
    [[ -d $T/tests/locale && -d $Q/pristine ]] || return 0
    local lang
    for lang in vi fr; do
        cmp -s $Q/pristine/$lang/blender_manual.po $T/tests/locale/$lang/LC_MESSAGES/blender_manual.po || {
            echo "cleanup: restoring $lang catalogue in $T" >&2
            cp -p $Q/pristine/$lang/blender_manual.po $T/tests/locale/$lang/LC_MESSAGES/blender_manual.po
        }
    done
}
trap 'cleanup; exit 130' INT TERM
trap cleanup EXIT
unset ${RETIRED[@]} BF_LIVEHTML_MIHR BF_VERBOSE PYTHONTRACEMALLOC
mkdir -p $Q/runs
if [[ ! -d $T ]]; then
    cp -c -R $SRC $T || { echo "clone failed"; exit 3; }
    echo "$(date -u +%H:%M:%S) cloned $SRC -> $T"
fi
if [[ ! -d $Q/pristine ]]; then
    $PY -B $W/tools/reduced_manual/fixture.py verify --target $T > $Q/verify-before.json 2>&1 || {
        echo "fixture verify failed before the run"; exit 3; }
    for lang in vi fr; do
        mkdir -p $Q/pristine/$lang
        cp -p $T/tests/locale/$lang/LC_MESSAGES/blender_manual.po $Q/pristine/$lang/
    done
    (cd $T && shasum -a 256 tests/locale/vi/LC_MESSAGES/blender_manual.po tests/locale/fr/LC_MESSAGES/blender_manual.po) > $Q/po.sha256
fi
$PY -B $W/tools/reduced_manual/fixture.py sync --target $T --production $W > $Q/sync.log 2>&1
echo "sync rc=$?" >> $Q/sync.log
for d in tools build_files; do
    diff -rq -x __pycache__ $W/$d $T/$d > $Q/verify-$d.txt 2>&1 || { echo "clone $d differs from $W"; exit 3; }
done
echo "$(date -u +%H:%M:%S) clone tools/ and build_files/ equal $W"

finish() {   # finish OUT RC
    (cd $T && shasum -a 256 -c $Q/po.sha256) > $1/po-final.log 2>&1
    cleanup 2> $1/restore.log
    (cd $T && shasum -a 256 -c $Q/po.sha256) > $1/po-after-restore.log 2>&1
    echo "rc=$2" > $1/DONE
    echo "$(date -u +%H:%M:%S) end ${1:t} rc=$2"
}
warm() {     # warm OUT [ENV...]: the soak driver's one-shot managed build first
    local wout=$1; shift
    ( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 "$@" \
        $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > $wout/warm-build.log 2>&1
    echo "warm rc=$?" >> $wout/warm-build.log
}
soak() {     # soak ID [ENV...] -- [SOAK ARGS...]
    local id=$1; shift
    local out=$Q/runs/$id envs=()
    while [[ $# -gt 0 && $1 != -- ]]; do envs+=$1; shift; done
    [[ ${1:-} == -- ]] && shift
    [[ $id == ${~FILTER} ]] || return 0
    [[ -e $out/DONE ]] && { echo "skip $id"; return 0; }
    mkdir -p $out
    echo "$(date -u +%H:%M:%S) start $id load=$(sysctl -n vm.loadavg)"
    warm $out ${envs[@]}
    local cmd=(env ${envs[@]} $PY $W/tests/conductor/soak.py $T $B $out $SOAKOPTS "$@")
    print -r -- "cd $T && ${(j: :)${(q-)cmd}}" > $out/command.txt
    ( cd $T && exec $cmd ) > $out/harness.out 2>&1
    finish $out $?
}

# Q1 static/offline: unmanaged build of en,vi into a separate root, the PO search index, and /api/search.
if [[ q1-static == ${~FILTER} && ! -e $Q/runs/q1-static/DONE ]]; then
    out=$Q/runs/q1-static; mkdir -p $out
    echo "$(date -u +%H:%M:%S) start q1-static"
    ( cd $T && $PY -B tools/launcher.py build --build-root build/static-m4 --langs en,vi --jobs auto --local ) > $out/build.log 2>&1
    rc=$?
    if (( rc == 0 )); then
        ( cd $T && $PY -B tools/launcher.py search-index --build-root build/static-m4 --langs en,vi --local ) > $out/search-index.log 2>&1
        rc=$?
    fi
    (( rc == 0 )) && { $PY -B $Q/static_check.py $T $T/build/static-m4 $out/static-check.json > $out/static-check.out 2>&1; rc=$?; }
    finish $out $rc
fi
# Q2 LiveHTML without MIHR (the soak's native lane: MIHR and environment Git off).
soak q2-native -- --native
# Q3 LiveHTML with MIHR only among the LiveHTML switches (pickled environment; Git mirror on), with a refused page.
soak q3-mihr BF_LIVEHTML_MIHR=1 -- --non-authoritative --refuse-page interface/undo_redo
# Q4 MIHR with the authoritative Git environment, with a refused page.
soak q4-mihr-auth BF_LIVEHTML_MIHR=1 -- --refuse-page interface/undo_redo
# Q5 retired names exported on the native lane: they must select nothing.
soak q5-retired BF_LIVEHTML_FAST=1 BF_LIVEHTML_BACKGROUND_SEARCH=1 BF_LIVEHTML_MIHR_SYNC_FIND=1 \
    BF_LIVEHTML_MIHR_DOM=1 BF_LIVEHTML_INCREMENTAL_RECOVERY=1 BF_SHARED_STAGE6=1 BF_SHARED_STAGE5D=1 \
    BF_LIVEHTML_MIHR_PARTITION=1 -- --native
echo "$(date -u +%H:%M:%S) matrix finished"
