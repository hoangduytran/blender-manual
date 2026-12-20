#!/bin/zsh
cd /private/tmp/claude-501/s/796286061145/scratchpad/cp8/deferred/c6-e3/wt || exit 2
D=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/deferred/c6-e3
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
FILES=(tests/translations/test_mihr_english.py tests/translations/test_mihr_english_translated.py)
T() { "$@" 2>&1 | grep -E "^FAILED|^ERROR|^SKIPPED|fresh interpreter|more than one OS thread|UsageError|cannot be combined|passed|failed|error|warning" | head -14; }
print "## F1 -n 4"; T $PY -m pytest -q -rs -p no:cacheprovider -n 4 $FILES
print "## F2 serial"; T $PY -m pytest -q -rs -p no:cacheprovider $FILES
print "## collect"; $PY -m pytest --collect-only -q -p no:cacheprovider tests 2>&1 | tail -1
print "## architecture"; T $PY -m pytest -q -p no:cacheprovider tests/architecture
E=tests/translations/test_mihr_english.py; P=tests/fresh_interpreter.py; cp $E $D/e.fixed; cp $P $D/p.fixed
restore() { cp $D/e.fixed $E; cp $D/p.fixed $P; cmp -s $D/e.fixed $E && cmp -s $D/p.fixed $P || print "RESTORE FAILED"; }
print "## N1 a raw _thread (invisible to threading) alive at the fork, under -n 2: must fail"
$PY - $E <<'PY'
import sys
p = sys.argv[1]; s = open(p).read()
a = "    warm = app_for(root)\n    pid = os.fork()\n"
assert s.count(a) == 1
s = s.replace(a, "    warm = app_for(root)\n    import _thread\n    _thread.start_new_thread(time.sleep, (30,))\n    pid = os.fork()\n", 1)
open(p, 'w').write(s)
PY
T $PY -m pytest -q -rs -p no:cacheprovider -n 2 $E -k "correct_result and tree"
restore
print "## N2 a hung forked child, limit 20 s: must fail, and leave no process alive"
sed -i '' 's/^TIME_LIMIT_SECONDS = 300$/TIME_LIMIT_SECONDS = 20/' $P; grep -c "TIME_LIMIT_SECONDS = 20" $P
$PY - $E <<'PY'
import sys
p = sys.argv[1]; s = open(p).read()
a = "        try:\n            replace = os.replace\n"
assert s.count(a) == 1
s = s.replace(a, "        Path(os.environ['C6E_PIDS']).write_text(f'{os.getpid()} {os.getppid()}')\n"
                 "        time.sleep(120)\n" + a, 1)
open(p, 'w').write(s)
PY
PIDS=$D/n2-pids.txt; : > $PIDS
C6E_PIDS=$PIDS T $PY -m pytest -q -rs -p no:cacheprovider $E -k "correct_result and tree"
/bin/sleep 2
print "recorded (forked child, its pytest parent): $(cat $PIDS)"
for p in $(cat $PIDS); do
  if /bin/kill -0 $p 2>/dev/null; then print "LEAK: $p alive"; /bin/ps -o pid,ppid,command -p $p; /bin/kill -9 $p; else print "gone: $p"; fi
done
restore
print "## N3 the marker switched off: the tests fork in-process under -n 4 (evidence: Python warns)"
sed -i '' "s/^MARK = 'fresh_interpreter'$/MARK = 'fresh_interpreter_off'/" $P; grep -c "fresh_interpreter_off" $P
T $PY -m pytest -q -rs -p no:cacheprovider -n 4 $E -k "correct_result or through_forks"
restore
print "## N4 fresh_interpreter with xfail: refused at collection"
X=tests/translations/test_zz_c6e_xfail_control.py
printf 'import pytest\n\n\n@pytest.mark.fresh_interpreter\n@pytest.mark.xfail(strict=True)\ndef test_marked_and_xfail():\n    pass\n' > $X
T $PY -m pytest -q -p no:cacheprovider $X
$PY -m pytest -q -p no:cacheprovider $X >/dev/null 2>&1; print "pytest exit $?"
command mv -f $X /private/tmp/claude-501/s/796286061145/scratchpad/trash/c6e3-xfail-control.py
print "## N5 an exported BF_TEST_FRESH_INTERPRETER=1 (r2's switch) no longer turns isolation off, -n 4"
BF_TEST_FRESH_INTERPRETER=1 T $PY -m pytest -q -rs -p no:cacheprovider -n 4 $E -k "correct_result or through_forks"
print "## restored"; git status --short
