#!/bin/zsh
# oneshot.sh LABEL: one-shot managed build of the disposable copy, timestamped, then per-language summary.
W=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p4/work/item2
source $W/env.sh
cd $W/rm
{ /usr/bin/time -p $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local 2>&1; echo "rc=$?"; } 2>&1 | $PY -u $W/ts.py > $W/oneshot-$1.log
$PY $W/perlang.py $W/oneshot-$1.log > $W/oneshot-$1.json
grep -h "rc=\| real " $W/oneshot-$1.log; $PY -c "import json;d=json.load(open('$W/oneshot-$1.json'));[print(r) for r in d['languages']]"
