"""Regenerate the fixtures of ``test_old_compiler_pickles.py`` with the compiler of commit 94efaefa3.

Usage (from the checkout)::

    mkdir /tmp/c94 && git archive 94efaefa3 tools build_files tests | tar -x -C /tmp/c94
    python3 tests/translations/data/compiler_pickles_94efaefa3/generate.py /tmp/c94 OUT_DIR

It runs, with that commit's own code and tests, the scenario of
``IncrementalCompilerTests.test_compaction_keeps_previous_baseline_until_receipt_commit``
(a recovery chain compacted to one generation) and copies the tier cache
(``vi.pkl``), the recovery baseline and the receipt that anchors it into
*OUT_DIR*. Not collected by pytest (no ``test_`` prefix).
"""

import os
import shutil
import sys
from pathlib import Path
from unittest.mock import patch

root = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2])
sys.path[:0] = [str(root / 'tools'), str(root / 'build_files/extensions'), str(root / 'tests/translations')]
os.environ['PYTHONPATH'] = os.pathsep.join(sys.path[:2])
import test_incremental_compiler_native as old_tests  # noqa: E402  # pyright: ignore[reportMissingImports]
from translations import compiler_receipt as receipts  # noqa: E402
from translations import compiler_recovery as recovery  # noqa: E402

if not Path(recovery.__file__).resolve().is_relative_to(root):
    raise SystemExit(f'Not the exported compiler: {recovery.__file__}')
case = old_tests.IncrementalCompilerTests('test_compaction_keeps_previous_baseline_until_receipt_commit')
case.setUp()
try:
    case.enable_recovery()
    case.change('Generation B')
    assert case.fast.compile().persist()
    case.catalog.get('Add', context='Strip').string = 'Changed second document'
    case.write()
    with patch.object(recovery, 'MAX_GENERATIONS', 1):
        assert case.fast.compile().compact
    out.mkdir(parents=True, exist_ok=True)
    for path in [*case.cfg.cache_dir.glob('*.pkl'), receipts.receipt_path(case.cfg)]:
        shutil.copyfile(path, out / path.name)
        print('94efaefa3 wrote', path.name)
finally:
    case.doCleanups()
