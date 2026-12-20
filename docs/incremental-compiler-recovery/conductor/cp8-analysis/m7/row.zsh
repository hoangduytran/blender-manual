#!/bin/zsh
# M7 one row step, run inside run-locked.sh. Usage:
#   row.zsh build CLONE OUT                  warm build (not timed), log in OUT/warm-build.log
#   row.zsh soak  CLONE OUT SOAK.PY ARGS...  the timed soak; uptime/loadavg before/after in OUT/load.txt
# Execution note (not a rule change, Conductor option (b)): before the soak, wait inside the lock until the 1-min load
# is <= M7_PREWAIT (per class, set by driver.py; default 1.8) and the 1-min and 5-min loads are <= 2.5, so a soak's own load can stay under the after-load limit.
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
    local l1 l5 l15 waited=0
    while :; do
      read l1 l5 l15 <<< "$(sysctl -n vm.loadavg | tr -d '{}')"
      (( l1 <= ${M7_PREWAIT:-1.8} && l1 <= 2.5 && l5 <= 2.5 )) && break
      (( waited % 300 == 0 )) && print -r -- "strict-wait $(date -u +%FT%T) $l1 $l5 $l15" >> $out/load.txt
      /bin/sleep 5; (( waited += 5 ))
    done
    print -r -- "strict-wait-done $(date -u +%FT%T) waited=${waited}s" >> $out/load.txt
    print -r -- "before $(date -u +%FT%T) $(sysctl -n vm.loadavg) | $(uptime)" >> $out/load.txt
    print -r -- "cd $clone && ${(j: :)${(q-)@}}" > $out/command.txt
    $PY -c 'import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execv(sys.argv[1], sys.argv[1:])' $PY "$@" > $out/harness.out 2>&1
    rc=$?
    print -r -- "after $(date -u +%FT%T) $(sysctl -n vm.loadavg) | $(uptime)" >> $out/load.txt
    exit $rc ;;
  *) exit 2 ;;
esac
