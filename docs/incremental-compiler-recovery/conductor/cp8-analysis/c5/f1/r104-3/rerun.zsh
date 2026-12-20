#!/bin/zsh
# R104-3 re-runs: the stuck cells whose fault could not be shown from their logs, with f1q.v2.py, one lock call each.
set -u
S=/private/tmp/claude-501/s/796286061145/scratchpad/cp8
F=$S/f1; Q=$F/q
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
unset CP8_LOCK_HELD
run() {   # run ID PHASE ACTION [ENV=VALUE]
  local id=$1 phase=$2 action=$3; shift 3
  local out=$Q/cells/r104-3-$id
  mkdir -p $out
  echo "$(date +%T) start $id" >> $S/r104-3/rerun.log.txt
  zsh $S/run-locked.sh build $out/run.txt env "$@" $PY $F/tools/f1q.v2.py $Q/rm $out $phase $action > /dev/null 2>&1
  echo "$(date +%T) end $id rc=$? $(grep -o '"completed": [a-z]*' $out/result.json 2>/dev/null)" >> $S/r104-3/rerun.log.txt
}
run rm-rendering-stuck rendering stuck F1Q_R104=1
run rm-compilation-stuck-compiler-rejected compilation stuck-compiler F1Q_REJECTED_EDIT=1
echo "$(date +%T) rerun finished" >> $S/r104-3/rerun.log.txt
