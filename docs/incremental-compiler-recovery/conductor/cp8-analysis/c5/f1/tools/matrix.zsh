#!/bin/zsh
# F1 qualification matrix on disposable Reduced Manual copies only ($Q/rm = F1, $Q/rm-base = c9408b06f).
# Each cell runs f1q.py under run-locked.sh (shared lock, load gate); a cell with a DONE marker is skipped.
# Usage: matrix.zsh [GLOB]   (cell ids: <tree>-<phase>-<action>[-<n>])
# cleanup: f1q.py restores its catalogue and stops what it started; this script writes only under $Q.
set -u
F=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/f1
Q=$F/q
S=/private/tmp/claude-501/s/796286061145/scratchpad/cp8
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
FILTER=${1:-*}
mkdir -p $Q/cells
verify() {   # both copies hold exactly their source's code, or nothing runs
  local t src x
  for t src in rm $F/wt rm-base $F/base; do
    for x in tools build_files; do
      diff -rq -x __pycache__ $src/$x $Q/$t/$x > $Q/verify-$t-$x.txt 2>&1 || { echo "verify: $t/$x differs from $src"; exit 3; }
    done
  done
  echo "$(date +%T) verify: rm == wt, rm-base == base (tools, build_files)" | tee -a $Q/matrix.log.txt
}
cell() {   # cell TREE PHASE ACTION MODE [N]   (N "unsync": F1Q_UNSYNCHRONIZED=1, the RC-1 rows)
  local tree=$1 phase=$2 action=$3 mode=$4 n=${5:-}
  local id=$tree-$phase-$action${n:+-$n}
  [[ $id == ${~FILTER} ]] || return 0
  local out=$Q/cells/$id
  [[ -e $out/DONE ]] && { echo "skip $id"; return 0; }
  mkdir -p $out
  echo "$(date +%T) start $id load=$(sysctl -n vm.loadavg)" | tee -a $Q/matrix.log.txt
  if [[ $n == unsync ]]; then export F1Q_UNSYNCHRONIZED=1; else unset F1Q_UNSYNCHRONIZED; fi
  if [[ $n == nofast ]]; then export F1Q_NO_FAST=1; else unset F1Q_NO_FAST; fi
  if [[ $n == rejected ]]; then export F1Q_REJECTED_EDIT=1; else unset F1Q_REJECTED_EDIT; fi
  if [[ -n ${MATRIX_LOCKED:-} ]]; then   # the caller already holds the shared lock (a chunk: one ticket)
    { echo "mode=$mode (held by the chunk)"; uptime; $PY $F/tools/f1q.py $Q/$tree $out $phase $action; echo "exit $?"; } > $out/run.txt 2>&1
  else
    $S/run-locked.sh $mode $out/run.txt $PY $F/tools/f1q.py $Q/$tree $out $phase $action > /dev/null 2>&1
  fi
  unset F1Q_UNSYNCHRONIZED F1Q_NO_FAST F1Q_REJECTED_EDIT
  echo "$(date +%T) end $id $(tail -3 $out/run.txt | head -1)" | tee -a $Q/matrix.log.txt
  # Only a completed cell is final; an incomplete one is kept aside and retried by the next run.
  if grep -q '"completed": true' $out/result.json 2>/dev/null; then touch $out/DONE
  else command mv $out $Q/cells/failed-$id-$(date +%H%M%S); fi
}
verify
for phase in startup socket idle compilation rendering publication git maintenance; do
  for action in sigint-group sigterm-pid; do
    cell rm $phase $action build
  done
done
cell rm rendering sigint-repeat build
cell rm idle sigint-repeat build
cell rm git sigint-repeat build
cell rm rendering stuck build
cell rm compilation stuck-compiler build nofast
cell rm compilation sigint-group build rejected
cell rm compilation stuck-compiler build rejected
cell rm rendering stuck-worker build
cell rm rendering sigkill-group build
cell rm git sigkill-group build
for phase in idle rendering git; do
  for action in sigint-group sigterm-pid; do
    cell rm-base $phase $action build
  done
done
for tree in rm-base rm; do   # RC-1: the unsynchronized server after its watcher's SIGKILL / SIGTERM
  cell $tree idle sigkill-pid build unsync
  cell $tree idle sigterm-pid build unsync
done
# Latency (R81-1) is not here: tools/latency.zsh runs interleaved pairs inside one run-locked.sh measure call.
echo "$(date +%T) matrix finished" | tee -a $Q/matrix.log.txt
