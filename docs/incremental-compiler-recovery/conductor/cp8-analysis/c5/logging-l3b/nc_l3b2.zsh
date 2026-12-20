#!/bin/zsh
# Negative controls of C5 logging L3b on l3b2nc = 7d5993e13 + L3/L3b/patch.patch; each mutation is reverted from l3b2.
cd /private/tmp/claude-501/s/796286061145/scratchpad/cp8/logimpl/l3b2nc
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3; WT=../l3b2; OUT=../L3/L3b/negative-controls.txt
echo "Negative controls of C5 logging L3b, run in the disposable worktree \$S/cp8/logimpl/l3b2nc (7d5993e13 + L3/L3b/patch.patch). Each mutation is reverted from l3b2." > $OUT
nc() {
  local name=$1 f=$2 expr=$3 sel=$4
  sed -i '' "$expr" $f
  if cmp -s $f $WT/$f; then echo "\n== $name: MUTATION DID NOT APPLY" >> $OUT; return; fi
  echo "\n== $name" >> $OUT; diff $WT/$f $f >> $OUT; echo "run: pytest $sel" >> $OUT
  $PY -m pytest -q -p no:cacheprovider ${=sel} 2>&1 | grep -E "^FAILED|^ERROR|passed|failed|error" | tail -8 >> $OUT
  cp $WT/$f $f
}
H=tests/logging_isolation.py; I=tests/test_logging_isolation.py; C=tests/conftest.py; A=tests/architecture/test_architecture.py
nc "NC1 handlers not restored" $H "/^        logger.handlers\[:\] = handlers$/d" $I
nc "NC2 the sphinx logger not in the snapshot" $H "s/^LOGGER_NAMES = (SPHINX_NAMESPACE, \*PROJECT_LOGGER_NAMESPACES,$/LOGGER_NAMES = (*PROJECT_LOGGER_NAMESPACES,/" $I
nc "NC3 owned root handler not removed" $H "s/^        root.removeHandler(handler)$/        pass/" $I
nc "NC4 propagate not restored" $H "s/^        logger.propagate, logger.disabled = propagate, disabled$/        logger.disabled = disabled/" $I
nc "NC5 the fixture is not autouse" $C "70s/^@pytest.fixture(autouse=True)$/@pytest.fixture()/" "$I::test_every_test_runs_with_the_isolation_fixture"
nc "NC6 the exemption rule removed (V5)" $A "/^            if names.obtains_logger(node.func) and _exemption(module) is not None:$/,+1d" "$A::NegativeControls::test_i_an_exempted_module_that_obtains_a_logger_fails"
nc "NC7 Sphinx getLogger forms not recognised (V5)" $A "s/^        return self.is_get_logger(func) or self.is_sphinx_get_logger(func)$/        return self.is_get_logger(func)/" "$A::NegativeControls::test_i_an_exempted_module_that_obtains_a_logger_fails"
for f in $(git status --short | awk '{print $2}'); do [[ -f $f ]] && ! cmp -s $f $WT/$f && echo "NOT RESTORED $f" >> $OUT; done
echo "\nAll mutations reverted (l3b2nc equals l3b2 on every changed file)." >> $OUT
