#!/bin/zsh
# Pre-C3 control (64cba6342): same soak row on $Q/rm0 with that commit's harness.
# cleanup(): put the pristine catalogues back in rm0 if a run left them edited.
set -u
Q=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c3q
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
T=$Q/rm0; H=$Q/wt0/tests/conductor
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
cleanup() { for l in vi fr; do cmp -s $Q/pristine/$l/blender_manual.po $T/tests/locale/$l/LC_MESSAGES/blender_manual.po || cp -p $Q/pristine/$l/blender_manual.po $T/tests/locale/$l/LC_MESSAGES/blender_manual.po; done; }
trap cleanup EXIT
out=$Q/control/$1; shift; mkdir -p $out/private
export BF_LIVEHTML_MIHR_MARKERS=${MARKERS:-0} BF_LIVEHTML_PARALLEL_LANGUAGES=1 BF_LIVEHTML_MIHR_PARTITION=1
( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > $out/warm-build.log 2>&1
cmd=($PY $H/soak.py $T $B $out --build-root build/tests --locale-dir tests/locale --idle 3 --pause 1 "$@")
print -r -- "MARKERS=${MARKERS:-0} ${(j: :)cmd}" > $out/command.txt
( cd $T && exec $PY -c 'import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execv(sys.argv[1], sys.argv[1:])' $cmd ) > $out/harness.out 2>&1
echo "rc=$?" > $out/DONE
(cd $T && shasum -a 256 -c $Q/po.sha256) > $out/po-final.log 2>&1
echo "rc ok" > $out/rst-final.log
