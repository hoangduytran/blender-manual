#!/bin/zsh
# R81-1: base vs F1 idle shutdown latency, interleaved pairs, all inside ONE run-locked.sh measure call:
#   run-locked.sh measure $Q/latency/run.txt latency.zsh [PAIRS]
# Pair p runs base and F1 back to back (order alternates by pair), for SIGINT to the group and SIGTERM to the pid.
# Each sample is f1q.py idle with F1Q_LATENCY_ONLY=1 (no restart; the matrix's idle cells carry that check).
# Writes only under $Q/latency; f1q.py restores and stops what it started.
set -u
F=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/f1
Q=$F/q; PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
PAIRS=${1:-5}
mkdir -p $Q/latency
export F1Q_LATENCY_ONLY=1
for p in {1..$PAIRS}; do
  if (( p % 2 )); then order=(rm-base rm); else order=(rm rm-base); fi
  for action in sigint-group sigterm-pid; do
    for tree in $order; do
      out=$Q/latency/p$(printf %02d $p)_${tree}_${action}
      [[ -e $out/result.json ]] && grep -q '"completed": true' $out/result.json && continue
      echo "$(date +%T) $out load=$(sysctl -n vm.loadavg)"
      $PY $F/tools/f1q.py $Q/$tree $out idle $action
    done
  done
done
echo "$(date +%T) latency finished"
