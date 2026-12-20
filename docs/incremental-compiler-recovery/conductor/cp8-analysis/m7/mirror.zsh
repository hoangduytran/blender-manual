#!/bin/zsh
# M7 mirror loop: after each completed row (a new "end " line in driver.log), runs analyze.py and copies the interim
# records to the git-ignored mirror. Copies only; never removes. Stops when m7/mirror.stop exists.
D=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/m7
M=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tests/project_files/m7
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
last=-1
while [[ ! -e $D/mirror.stop ]]; do
  n=$(grep -c ' end ' $D/driver.log)
  if [[ $n != $last ]]; then
    $PY -B $D/analyze.py $D > $D/analysis-interim.txt 2>&1
    $PY -B $D/option2_score.py $D > $D/option2-interim.txt 2>&1
    cp -p $D/state.jsonl $D/load-history.csv $D/driver.log $D/analysis-interim.txt $M/ 2>/dev/null
    for f in results.csv analysis.json proctree.csv option2-scores.csv option2-verdicts.csv option2-proposal.sha256 option2-interim.txt option2-proposal.md option2_score.py analyze.py driver.py row.zsh loadhist.zsh proctree_sampler.py mirror.zsh; do [[ -e $D/$f ]] && cp -p $D/$f $M/; done
    print -r -- "$(date -u +%FT%T) mirrored after $n row ends" >> $D/mirror.log
    last=$n
  fi
  /bin/sleep 30
done
