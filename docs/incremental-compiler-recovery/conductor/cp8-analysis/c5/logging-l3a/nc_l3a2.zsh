#!/bin/zsh
# Negative controls of C5 logging L3a (rebased on 7d5993e13, INFO ruling) on l3a2nc = 7d5993e13 + L3/L3a-r2/patch.patch.
cd /private/tmp/claude-501/s/796286061145/scratchpad/cp8/logimpl/l3a2nc
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3; WT=../l3a2; OUT=../L3/L3a-r2/negative-controls.txt
echo "Negative controls of C5 logging L3a (rebased on 7d5993e13; INFO by the Conductor's S1 ruling), run in the disposable worktree \$S/cp8/logimpl/l3a2nc (7d5993e13 + L3/L3a-r2/patch.patch). Each mutation is reverted from l3a2." > $OUT
nc() {
  local name=$1 f=$2 expr=$3 sel=$4
  sed -i '' "$expr" $f
  if cmp -s $f $WT/$f; then echo "\n== $name: MUTATION DID NOT APPLY" >> $OUT; return; fi
  echo "\n== $name" >> $OUT; diff $WT/$f $f >> $OUT; echo "run: pytest $sel" >> $OUT
  $PY -m pytest -q -p no:cacheprovider ${=sel} 2>&1 | grep -E "^FAILED|^ERROR|passed|failed" | tail -8 >> $OUT
  cp $WT/$f $f
}
S=tools/common/scratch.py; T=tests/test_common_scratch.py; A=tests/architecture/test_architecture.py
SEL="$T::test_a_failed_removal_is_reported_kept_and_the_sweep_goes_on $T::test_in_a_configured_process_the_report_is_a_process_log_record_with_its_traceback $T::test_a_sweep_failure_inside_a_sphinx_build_never_fails_dash_w"
nc "NC1 back to a bare stderr print (per folder)" $S "s/^                _logger.info('Abandoned temporary folder kept, removal failed: %s: %s', folder, exc, exc_info=exc)$/                print(f'Abandoned temporary folder kept, removal failed: {folder}: {exc}', file=__import__('sys').stderr)/" "$SEL"
nc "NC2 exception information dropped" $S "s/, folder, exc, exc_info=exc)$/, folder, exc)/" "$SEL"
nc "NC3 a stdlib logger in a Sphinx-side module (LR-1)" $S "s/^_logger = _get_logger(__name__)$/import logging as _std_logging\\
_logger = _std_logging.getLogger(__name__)/" "$A::ArchitectureTests::test_i_logging"
nc "NC4a both records at WARNING (the S1 hazard: -W fails)" $S "s/^                _logger.info('Abandoned/                _logger.warning('Abandoned/; s/^        _logger.info('%d abandoned/        _logger.warning('%d abandoned/" "$SEL"
nc "NC4b summary at DEBUG: hidden at the default level" $S "s/^        _logger.info('%d abandoned/        _logger.debug('%d abandoned/" "$SEL"
nc "NC4c per-folder record at WARNING only" $S "s/^                _logger.info('Abandoned/                _logger.warning('Abandoned/" "$SEL"
nc "NC5 summary record dropped" $S "/^        _logger.info('%d abandoned temporary folder(s) could not be removed', len(failed))$/s/_logger.info(.*/pass/" "$SEL"
for f in $(git status --short | awk '{print $2}'); do [[ -f $f ]] && ! cmp -s $f $WT/$f && echo "NOT RESTORED $f" >> $OUT; done
echo "\nAll mutations reverted (l3a2nc equals l3a2 on every changed file)." >> $OUT
