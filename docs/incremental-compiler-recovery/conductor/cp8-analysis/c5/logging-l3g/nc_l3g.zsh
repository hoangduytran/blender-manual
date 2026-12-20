#!/bin/zsh
# Negative controls of C5 logging L3g on g4nc = e980f5a5c + L3e r5 + L3f r5 + LOG-CHK (staged) + L3/L3g/patch.patch;
# each mutation is reverted from g4.
cd /private/tmp/claude-501/s/796286061145/scratchpad/cp8/logimpl/g4nc
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3; WT=../g4; OUT=../L3/L3g/negative-controls.txt
echo "Negative controls of C5 logging L3g, run in \$S/cp8/logimpl/g4nc (e980f5a5c + L3e r5 + L3f r5 + LOG-CHK + L3/L3g/patch.patch). Each mutation is reverted from g4. Full pytest output kept per control." > $OUT
f=tools/livehtml/maintenance.py; T=tests/livehtml/test_maintenance_logging.py
A="tests/architecture/test_architecture.py::ArchitectureTests::test_i_logging"
nc() {
  local name=$1 expr=$2 sel=$3
  sed -i '' "$expr" $f
  if cmp -s $f $WT/$f; then echo "\n== $name: MUTATION DID NOT APPLY" >> $OUT; return; fi
  echo "\n== $name" >> $OUT; diff $WT/$f $f >> $OUT; echo "run: pytest $sel" >> $OUT
  $PY -m pytest -q -p no:cacheprovider ${=sel} >> $OUT 2>&1
  cp $WT/$f $f
}
nc "NC1 the warning removed" '/^                        _logger.warning(.Search publication for %s did not complete/{N;s/.*\n.*/                        pass/;}' $T
nc "NC2 the warning at DEBUG" 's/^                        _logger.warning(.Search publication/                        _logger.debug('"'"'Search publication/' $T
nc "NC3 a superseded False logs too" 's/^                is_still_pending = self.pending.get(language) is update$/&\
                if completed is False and not is_still_pending:\
                    _logger.warning("Search publication for %s did not complete", language)/' $T
nc "NC4 the warning with exc_info" 's/^                                        .update is held until the next batch retries it., language)$/                                        '"'"'update is held until the next batch retries it'"'"', language, exc_info=True)/' $T
nc "NC5 the logger through the Sphinx adapter (LOG-CHK)" 's/^_logger = logging.getLogger(__name__)$/from sphinx.util.logging import getLogger as _sphinx_logger  # noqa: E402\
_logger = _sphinx_logger(__name__)/' "$A"
nc "NC6 review G11: the root logger" 's/^_logger = logging.getLogger(__name__)$/_logger = logging.getLogger()/' $T
nc "NC7 review G6: a name outside the project namespaces" "s/^_logger = logging.getLogger(__name__)\$/_logger = logging.getLogger('maintenance')/" $T
cmp -s $f $WT/$f && echo "\nAll mutations reverted (g4nc equals g4)." >> $OUT || echo "NOT RESTORED $f" >> $OUT
