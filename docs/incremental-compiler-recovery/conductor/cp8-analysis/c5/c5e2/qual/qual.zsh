#!/bin/zsh
# CP8 C5e-2 live LiveHTML qualification (control protocol in common.serving_control, fragments in translations) on the disposable Reduced Manual clone (Reduced Manual only).
# Run under: run-locked.sh build <out> zsh qual.zsh
# - the checkout, and so the build root, is reached through a link ($Q/rm-link -> clone). A link *below*
#   the project (build/c5h-link -> build/c5h-real) is refused by managed mode ("Invalid managed build root":
#   prepared_tree.managed_root refuses a symbolic link on the root's path; attempt 1,
#   attempt1-linked-build-root-refused.log), so that layout cannot reach publication;
# - rows: an English edit and a translated multi-document edit, each with authoritative environment Git
#   (persistence on) and with the pickled environment (--non-authoritative: Git persistence of the
#   environment off; the harness keeps the Git mirror);
# - after each row: check.py (outputs regular, canonical, the same through the link; no new hidden entry)
#   and the MIHR publication lines of the watcher logs.
# The harnesses restore every RST and PO edit; the catalogue and source checksums are compared at the end.
set -u
setopt null_glob
Q=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5l/C5e2/qual
RM=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5l/L3b/rm
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
H=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5l/C5e2/wt/tests/conductor
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
T=$Q/rm-link
ROOT=build/c5e2-qual
REAL=$RM/$ROOT
PAGES3=addons/rigify/bone_positioning,addons/rigify/rig_types/limbs,animation/armatures/bones/editing/bone_roll
unset BF_LIVEHTML_MIHR_MARKERS BF_VERBOSE
# BF_LIVEHTML_MIHR_ENGLISH: the English lane is off unless enabled (constants.ENV_MIHR_ENGLISH; attempt 2 ran native).
export BF_LIVEHTML_PARALLEL_LANGUAGES=1 BF_LIVEHTML_MIHR_PARTITION=1 BF_LIVEHTML_MIHR_ENGLISH=1

[[ -f $RM/.reduced-manual-owned ]] || { echo "not the disposable clone"; exit 2; }
[[ -L $T ]] || ln -s $RM $T
(cd $RM && find tests/locale tests/manual -type f \( -name '*.po' -o -name '*.rst' \) -print0 | sort -z | xargs -0 shasum -a 256) > $Q/sources-before.sha256

echo "$(date -u +%T) warm build through $T/$ROOT load=$(sysctl -n vm.loadavg)"
( cd $T && BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 \
    $PY -B tools/launcher.py build --build-root $ROOT --langs en,vi,fr --jobs auto --local ) > $Q/warm-build.log 2>&1
rc=$?; echo "warm build exit $rc"; (( rc == 0 )) || exit 3

row() {   # row ID KIND CHECKED -- harness args
    local id=$1 kind=$2 checked=$3; shift 3
    local out=$Q/runs/$id
    mkdir -p $out
    PYTHONPATH=$RM/tools $PY $Q/check.py baseline $REAL $out/hidden-before.txt
    local start=$(date +%s)
    echo "$(date -u +%T) start $id load=$(sysctl -n vm.loadavg)"
    local cmd
    case $kind in
        english) cmd=($PY $H/english_edit.py $T $B $out --build-root $ROOT --workloads $E/partition-auth/workloads-seed.json "$@") ;;
        multi) cmd=($PY $H/soak.py $T $B $out --build-root $ROOT --locale-dir tests/locale --idle 3 --pause 1 "$@") ;;
    esac
    print -r -- "cd $T && ${(j: :)${(q-)cmd}}" > $out/command.txt
    ( cd $T && $cmd ) > $out/harness.out 2>&1
    echo "$id harness exit $?"
    PYTHONPATH=$RM/tools $PY $Q/check.py $REAL $T/$ROOT $start $out/hidden-before.txt $out/check.json $checked | tee $out/check.txt
    grep -ho 'MIHR English edit published [a-z]* [^:]*' $out/watcher-*.log 2>/dev/null | sort | uniq -c > $out/english-published.txt
    grep -ho 'MIHR synchronized HTML staged [a-z]*' $out/watcher-*.log 2>/dev/null | sort | uniq -c > $out/multi-staged.txt
    grep -ho 'MIHR synchronized \(Find prepared\|publication\|native snapshot\|native publication\) [a-z]*' $out/watcher-*.log 2>/dev/null | sort | uniq -c > $out/control.txt
    grep -h 'Traceback\|Serving generation\|Invalid serving request\|Linked render artifact\|Unexpected destination revision' $out/watcher-*.log 2>/dev/null | sort | uniq -c > $out/errors.txt
    echo "$id english-published: $(tr '\n' ';' < $out/english-published.txt)"
    echo "$id multi-staged: $(tr '\n' ';' < $out/multi-staged.txt)"
    echo "$id control (server side): $(tr '\n' ';' < $out/control.txt)"
    echo "$id errors: $(wc -l < $out/errors.txt | tr -d ' ')"
}

EN_CHECK=en:interface/selecting,vi:interface/selecting,fr:interface/selecting
MULTI_CHECK=vi:addons/rigify/bone_positioning,vi:addons/rigify/rig_types/limbs,vi:animation/armatures/bones/editing/bone_roll,fr:addons/rigify/bone_positioning,fr:addons/rigify/rig_types/limbs,fr:animation/armatures/bones/editing/bone_roll
row english-git english $EN_CHECK --page interface/selecting --rounds 2 --pause 1
export BF_LIVEHTML_MIHR_DOM=1   # browser DOM patches: translations.fragments built (renderer) and verified (livehtml.serving)
row multi-git-dom multi $MULTI_CHECK --rounds 4 --warmup 2 --page $PAGES3 --workloads $E/cp2-multidoc/workloads-3pages-baseline.json
row multi-nogit-dom multi $MULTI_CHECK --rounds 4 --warmup 2 --page $PAGES3 --workloads $E/cp2-multidoc/workloads-3pages-baseline.json --non-authoritative

(cd $RM && find tests/locale tests/manual -type f \( -name '*.po' -o -name '*.rst' \) -print0 | sort -z | xargs -0 shasum -a 256) > $Q/sources-after.sha256
cmp -s $Q/sources-before.sha256 $Q/sources-after.sha256 && echo "sources restored: yes" || echo "sources restored: NO"
echo "$(date -u +%T) done load=$(sysctl -n vm.loadavg)"
