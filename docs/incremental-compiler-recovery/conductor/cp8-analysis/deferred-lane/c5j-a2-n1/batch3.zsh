#!/bin/zsh
# Controls for c5j-a2-n1, c6e-n5 and m11-f1-warn (one run-locked build run).
D=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/deferred
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
TRASH=/private/tmp/claude-501/s/796286061145/scratchpad/trash
T() { "$@" 2>&1 | grep -E "^FAILED|^ERROR|ERROR:|passed|failed|error|no tests ran" | head -10; }
keep() { cp $1 $2; }
back() { cp $2 $1; cmp -s $1 $2 || print "RESTORE FAILED $1"; }

print "########## c5j-a2-n1"
cd $D/c5j-a2-n1/wt || exit 2
print "## focused"; T $PY -m pytest -q -p no:cacheprovider tests/architecture
print "## collect"; $PY -m pytest --collect-only -q -p no:cacheprovider tests 2>&1 | tail -1
A=tests/manual_read_audit/sitecustomize.py; P=tests/manual_phase_profile/sitecustomize.py
keep $A $D/c5j-a2-n1/a.fixed; keep $P $D/c5j-a2-n1/p.fixed
print "## NC1 an inline file test inside an 'or' (a shape the reader skips): completeness must fail"
$PY - $A <<'PY'
import sys
p = sys.argv[1]; s = open(p).read()
a = 'elif function == "_validate_resource" and filename.endswith("/tools/resources/managed_sphinx_hook.py"):'
assert s.count(a) == 1
s = s.replace(a, 'elif function == "_validate_resource" and (filename.endswith("/tools/resources/managed_sphinx_hook.py")'
                 ' or filename.endswith("/tools/resources/managed_sphinx_hook2.py")):', 1)
open(p, 'w').write(s)
PY
T $PY -m pytest -q -p no:cacheprovider tests/architecture/test_profile_patch_targets.py
back $A $D/c5j-a2-n1/a.fixed
print "## NC2 a table of project files that is never looked up: completeness must fail"
printf '\n_UNREAD = {"_write_cache": ("/tools/translations/smart_mo_compile.py", "unread")}\n' >> $P
T $PY -m pytest -q -p no:cacheprovider tests/architecture/test_profile_patch_targets.py
back $P $D/c5j-a2-n1/p.fixed
git status --short

print "########## c6e-n5"
cd $D/c6e-n5/wt || exit 2
F=tests/fresh_interpreter.py; X=tests/translations/test_zz_c6e_n5_control.py
keep $F $D/c6e-n5/f.fixed
print "## focused: the fresh-interpreter tests under -n 4"
T $PY -m pytest -q -p no:cacheprovider -n 4 tests/translations/test_mihr_english.py tests/translations/test_mihr_english_translated.py
print "## collect"; $PY -m pytest --collect-only -q -p no:cacheprovider tests 2>&1 | tail -1
printf 'import pytest\n\n\n@pytest.mark.fresh_interpreter\n@pytest.mark.xfail(strict=True)\ndef test_marked_and_xfail():\n    pass\n\n\ndef test_plain():\n    pass\n' > $X
print "## N1 the offending test deselected (-k plain): the run goes on"
T $PY -m pytest -q -p no:cacheprovider $X -k plain; $PY -m pytest -q -p no:cacheprovider $X -k plain >/dev/null 2>&1; print "pytest exit $?"
print "## N2 the offending test selected: refused"
T $PY -m pytest -q -p no:cacheprovider $X; $PY -m pytest -q -p no:cacheprovider $X >/dev/null 2>&1; print "pytest exit $?"
print "## NC the check back before deselection (modifyitems): N1 must be refused again"
sed -i '' 's/^def pytest_collection_finish(session):$/def pytest_collection_modifyitems(session, items):/; s/    refused = \[item.nodeid for item in session.items$/    refused = [item.nodeid for item in items/' $F; grep -c "def pytest_collection_modifyitems(session, items)" $F
T $PY -m pytest -q -p no:cacheprovider $X -k plain; $PY -m pytest -q -p no:cacheprovider $X -k plain >/dev/null 2>&1; print "pytest exit $?"
back $F $D/c6e-n5/f.fixed
command mv -f $X $TRASH/c6e-n5-control.py
git status --short

print "########## m11-f1-warn (stacked on m11-f1 r2)"
cd $D/m11-f1-warn/wt || exit 2
L=tools/launcher.py; W=tools/livehtml/watcher.py
keep $L $D/m11-f1-warn/l.fixed; keep $W $D/m11-f1-warn/w.fixed
print "## focused"
T $PY -m pytest -q -p no:cacheprovider tests/resources/test_managed_command.py tests/build_config/test_managed_build_options.py tests/livehtml/test_live_validation.py
print "## watcher and architecture"; T $PY -m pytest -q -p no:cacheprovider -n 4 tests/livehtml/test_watcher.py tests/architecture
print "## collect"; $PY -m pytest --collect-only -q -p no:cacheprovider tests 2>&1 | tail -1
print "## E2E unmanaged liveall with environment Git and MIHR: refused first, no warning"
ROOT=$D/m11-f1-warn/e2e-root; mkdir -p $ROOT
$PY $D/D2/run_bounded.py 60 env -u BF_MANAGED_BUILD BF_LIVEHTML_ENVIRONMENT_GIT=1 BF_LIVEHTML_MIHR=1 $PY tools/launcher.py liveall --build-root $ROOT > $D/m11-f1-warn/e2e.txt 2>&1
cat $D/m11-f1-warn/e2e.txt; print "files under the build root: $(find $ROOT -mindepth 1 | wc -l | tr -d ' ')"
print "## NC1 the warning removed: the warning test must fail"
sed -i '' 's/^        if ignored:$/        if False and ignored:/' $L; grep -c "if False and ignored" $L
T $PY -m pytest -q -p no:cacheprovider tests/resources/test_managed_command.py -k "warn"
back $L $D/m11-f1-warn/l.fixed
print "## NC2 a switch dropped from MANAGED_SESSION_SWITCHES: the pin and the warning test must fail"
sed -i '' 's/^                            ENV_SERVING_TRACE)$/                            )/' $W; grep -c "^                            )$" $W
T $PY -m pytest -q -p no:cacheprovider tests/resources/test_managed_command.py -k "warn or livehtml_switch"
back $W $D/m11-f1-warn/w.fixed
print "## NC3 stop warned too: the no-warning test must fail"
sed -i '' 's/ and args.command != LauncherCommand.STOP$//' $L; grep -c "args.command in LIVE$" $L
T $PY -m pytest -q -p no:cacheprovider tests/resources/test_managed_command.py -k "no_warning"
back $L $D/m11-f1-warn/l.fixed
git status --short
