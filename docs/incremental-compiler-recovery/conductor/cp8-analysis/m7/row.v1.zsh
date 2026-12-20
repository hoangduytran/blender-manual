#!/bin/zsh
# M7 one row step, run inside run-locked.sh. Usage:
#   row.zsh build CLONE OUT                  warm build (not timed), log in OUT/warm-build.log
#   row.zsh soak  CLONE OUT SOAK.PY ARGS...  the timed soak; loadavg before/after in OUT/load.txt
# Creates nothing outside OUT; the soak's own cleanup() stops LiveHTML and restores catalogues.
set -u
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
mode=$1 clone=$2 out=$3; shift 3
cd $clone || exit 9
unset BF_VERBOSE PYTHONTRACEMALLOC BF_LIVEHTML_MIHR_MARKERS
export BF_LIVEHTML_PARALLEL_LANGUAGES=1 BF_LIVEHTML_MIHR_PARTITION=1
case $mode in
  build)
    BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 \
      $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local > $out/warm-build.log 2>&1
    exit $? ;;
  soak)
    print -r -- "before $(date -u +%FT%T) $(sysctl -n vm.loadavg)" >> $out/load.txt
    print -r -- "cd $clone && ${(j: :)${(q-)@}}" > $out/command.txt
    $PY -c 'import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execv(sys.argv[1], sys.argv[1:])' $PY "$@" > $out/harness.out 2>&1
    rc=$?
    print -r -- "after $(date -u +%FT%T) $(sysctl -n vm.loadavg)" >> $out/load.txt
    exit $rc ;;
  *) exit 2 ;;
esac
