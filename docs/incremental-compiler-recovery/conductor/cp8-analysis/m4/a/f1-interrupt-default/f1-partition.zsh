#!/bin/zsh
# M4-a review F-1: qualify the default-on per-document fallback (BF_LIVEHTML_MIHR_PARTITION retired) with
# tests/conductor/partition_interrupt.py on a disposable Reduced Manual clone, WITHOUT the partition export.
# Clone: $Q/rm (APFS clone of the finished L2 lane's $S/cp8/logimpl/q/rm), synced from the M4-a tree $W.
# cleanup(): restores the pristine catalogues of the clone only. Nothing outside $Q is written; the
# production master and the original RST and PO files are never touched.
# Run under: run-locked.sh build <out> zsh f1-partition.zsh
set -u
S=/private/tmp/claude-501/s/796286061145/scratchpad
Q=$S/cp8/m4/q
W=$S/cp8/m4/wt2
SRC=$S/cp8/logimpl/q/rm
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
WSEED=$E/partition-auth/workloads-seed.json
PAGES3=files/blend/open_save,interface/selecting,interface/undo_redo
T=$Q/rm
OUT=$Q/runs/interrupt-default
cleanup() {
    [[ -d $T/tests/locale ]] || return 0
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
unset BF_LIVEHTML_MIHR_PARTITION BF_LIVEHTML_MIHR_MARKERS BF_VERBOSE PYTHONTRACEMALLOC
mkdir -p $Q/runs
if [[ ! -d $T ]]; then
    cp -c -R $SRC $T || { echo "clone failed"; exit 3; }
    echo "$(date -u +%H:%M:%S) cloned $SRC -> $T"
fi
if [[ ! -d $Q/pristine ]]; then
    # The clone's catalogues must equal its manifest's copies before they become the pristine reference.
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
[[ -e $OUT/DONE ]] && { echo "already done"; exit 0; }
mkdir -p $OUT
# Default flags of the MIHR lane at M4-a (the synchronized features are still separate switches until M4-b);
# no BF_LIVEHTML_MIHR_PARTITION anywhere.
export BF_LIVEHTML_PARALLEL_LANGUAGES=1
env | grep -c '^BF_LIVEHTML_MIHR_PARTITION=' > $OUT/partition-env-count.txt
( cd $T && BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 \
    $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > $OUT/warm-build.log 2>&1
echo "warm build rc=$?"
cmd=($PY $W/tests/conductor/partition_interrupt.py $T $B $OUT --page $PAGES3 --refuse-page interface/undo_redo
     --workloads $WSEED)
print -r -- "cd $T && ${(j: :)${(q-)cmd}}" > $OUT/command.txt
( cd $T && exec $PY -c 'import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execv(sys.argv[1], sys.argv[1:])' $cmd ) > $OUT/harness.out 2>&1
rc=$?
(cd $T && shasum -a 256 -c $Q/po.sha256) > $OUT/po-final.log 2>&1
cleanup 2> $OUT/restore.log
(cd $T && shasum -a 256 -c $Q/po.sha256) > $OUT/po-after-restore.log 2>&1
echo "rc=$rc" > $OUT/DONE
echo "$(date -u +%H:%M:%S) partition_interrupt rc=$rc"
