#!/bin/zsh
# Negative controls of C5 logging L3d on l3dnc = d8c2bdacb + L3/L3d/patch.patch; each mutation is reverted from l3d.
cd /private/tmp/claude-501/s/796286061145/scratchpad/cp8/logimpl/l3dnc
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3; WT=../l3d; OUT=../L3/L3d/negative-controls.txt
echo "Negative controls of C5 logging L3d, run in the disposable worktree \$S/cp8/logimpl/l3dnc (d8c2bdacb + L3/L3d/patch.patch). Each mutation is reverted from l3d. Full pytest output kept per control." > $OUT
nc() {
  local name=$1 f=$2 expr=$3 sel=$4
  sed -i '' "$expr" $f
  if cmp -s $f $WT/$f; then echo "\n== $name: MUTATION DID NOT APPLY" >> $OUT; return; fi
  echo "\n== $name" >> $OUT; diff $WT/$f $f >> $OUT; echo "run: pytest $sel" >> $OUT
  $PY -m pytest -q -p no:cacheprovider ${=sel} >> $OUT 2>&1
  cp $WT/$f $f
}
W=tools/livehtml/watcher.py; M=tools/livehtml/maintenance.py; T="tests/livehtml/test_watcher.py::BatchFailureLoggingTests"
nc "NC1 the traceback gated on synchronized Find again" $W 's/^        _logger.error(BATCH_TRACEBACK_MESSAGE, type(error).__name__, exc_info=error)$/        if os.environ.get(ENV_MIHR_SYNC_FIND) == ENV_FLAG_ON: _logger.error(BATCH_TRACEBACK_MESSAGE, type(error).__name__, exc_info=error)/' "$T"
nc "NC2 exc_info dropped from the batch record" $W 's/, type(error).__name__, exc_info=error)$/, type(error).__name__)/' "$T"
nc "NC3 maintenance returns the message string again" $M 's/^                    errors.append(exc)$/                    errors.append(str(exc))/' "$T"
nc "NC4 after-batch upkeep back to a stdout protocol line" $W "s/^                    _logger.warning('After-batch upkeep failed (the batch completed): %s', exc, exc_info=exc)$/                    print(f'STAGE6 after-batch upkeep failed: {exc}', flush=True)/" "$T"
nc "NC5 after-batch upkeep at DEBUG" $W "s/^                    _logger.warning('After-batch upkeep failed/                    _logger.debug('After-batch upkeep failed/" "$T"
nc "NC6 the record repeats the contract text" $W "s/^BATCH_TRACEBACK_MESSAGE = 'Batch error traceback (%s)'$/BATCH_TRACEBACK_MESSAGE = 'STAGE6 failed batch traceback (%s)'/" "$T tests/test_manual_warm_benchmark.py"
nc "NC7 the contract line dropped (record only)" $W "/^        print(f'{FAILED_BATCH_MESSAGE}{error}', flush=True)$/d" "$T tests/livehtml/test_watcher.py"
nc "NC8 the counter moved after the abandon (the earlier L3d order)" $W '/^            self.counters\[BatchCounter.FAILED_BATCHES\]+=1$/d; s/^            self._print_failed_batch(exc)$/            self._report_failed_batch(exc)/' "$T"
for f in $(git status --short | awk '{print $2}'); do [[ -f $f ]] && ! cmp -s $f $WT/$f && echo "NOT RESTORED $f" >> $OUT; done
echo "\nAll mutations reverted (l3dnc equals l3d on every changed file)." >> $OUT
