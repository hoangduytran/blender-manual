#!/bin/zsh
# f2 bisect step: run.zsh COMMIT NAME [ROUNDS]
# Detached worktree $F/wt-NAME, disposable Reduced Manual $F/rm-NAME, case 1 soak (authoritative Git, markers 0).
set -u
F=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/f2
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
REPO=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual
PROD=/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
C=$1; N=$2; ROUNDS=${3:-3}
W=$F/wt-$N; T=$F/rm-$N; OUT=$F/out-$N
if [[ ! -d $W ]]; then git -C $REPO worktree add --detach $W $C > $F/wt-$N.log 2>&1 || exit 1; fi
if [[ ! -d $T ]]; then
  $PY -B $W/tools/reduced_manual/fixture.py prepare --production $W --target $T \
     --catalogue vi=$PROD/tests/locale/vi --catalogue fr=$PROD/tests/locale/fr > $F/prepare-$N.log 2>&1 || exit 2
  mkdir -p $F/pristine-$N/vi $F/pristine-$N/fr
  for l in vi fr; do cp -p $T/tests/locale/$l/LC_MESSAGES/blender_manual.po $F/pristine-$N/$l/; done
  ( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 \
      $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > $F/cold-$N.log 2>&1 || exit 3
fi
restore() { for l in vi fr; do cmp -s $F/pristine-$N/$l/blender_manual.po $T/tests/locale/$l/LC_MESSAGES/blender_manual.po || cp -p $F/pristine-$N/$l/blender_manual.po $T/tests/locale/$l/LC_MESSAGES/blender_manual.po; done; }
trap restore EXIT
[[ -e $OUT ]] && command mv $OUT $F/trash/out-$N.$(date +%s)
mkdir -p $OUT/private
export BF_LIVEHTML_MIHR_MARKERS=0 BF_LIVEHTML_PARALLEL_LANGUAGES=1 BF_LIVEHTML_MIHR_PARTITION=1
( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 \
    $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > $OUT/warm-build.log 2>&1
cmd=($PY $W/tests/conductor/soak.py $T $B $OUT --build-root build/tests --locale-dir tests/locale --idle 3 --pause 1 \
     --rounds $ROUNDS --page addons/rigify/bone_positioning --per-page 1 --workloads $E/workloads-bone_positioning-baseline.json)
print -r -- "$C ${(j: :)cmd}" > $OUT/command.txt
( cd $T && exec $PY -c 'import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execv(sys.argv[1], sys.argv[1:])' $cmd ) > $OUT/harness.out 2>&1
echo "rc=$?" > $OUT/DONE
$PY -c '
import json,sys
s=json.load(open(sys.argv[1]))
r=s["restart"]; n=s["native_rollback"]
print(sys.argv[2], "pins_kept=",r["pins_kept"], "mbv=",n["managed_build_verified"], "ntood=",n["no_targets_out_of_date"])' $OUT/summary.json $C
echo "lastpins: $(cat $OUT/last-pins.txt | tr '\n' ' ')"
