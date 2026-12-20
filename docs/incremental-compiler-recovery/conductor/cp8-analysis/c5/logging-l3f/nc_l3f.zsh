#!/bin/zsh
# Negative controls of C5 logging L3f on l3f4nc = 0ab5f056d (L3c-3) + L3e r3 (staged) + L3/L3f/patch.patch; each mutation
# is reverted from l3f4.
cd /private/tmp/claude-501/s/796286061145/scratchpad/cp8/logimpl/l3f4nc
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3; WT=../l3f4; OUT=../L3/L3f/negative-controls.txt
echo "Negative controls of C5 logging L3f, run in the disposable worktree \$S/cp8/logimpl/l3f4nc (0ab5f056d + L3e r3 + L3/L3f/patch.patch). Each mutation is reverted from l3f4. Full pytest output kept per control." > $OUT
nc() {
  local name=$1 f=$2 expr=$3 sel=$4
  sed -i '' "$expr" $f
  if cmp -s $f $WT/$f; then echo "\n== $name: MUTATION DID NOT APPLY" >> $OUT; return; fi
  echo "\n== $name" >> $OUT; diff $WT/$f $f >> $OUT; echo "run: pytest $sel" >> $OUT
  $PY -m pytest -q -p no:cacheprovider ${=sel} >> $OUT 2>&1
  cp $WT/$f $f
}
EA=tools/translations/environment_authority.py; PW=tools/translations/prewarmed_sphinx.py; IB=tools/search/index_builder.py
TS=tests/translations/test_environment_git_startup.py; TP=tests/translations/test_prewarmed_environment_git_report.py
TN="tests/translations/test_search_invalidation_native.py::NativeSearchTests::test_search_reports_its_inputs_and_an_unchanged_index_as_info_records_not_stdout"
nc "NC1 the stderr copy restored" $EA 's/^    print(f.{level}: {message}., flush=True)  # stdout-contract: tests\/conductor\/soak.py:431$/&\
    print(f"{level}: {message}", file=sys.stderr, flush=True)/' "$TS"
nc "NC2 the severity dropped from the contract line" $EA 's/print(f.{level}: {message}., flush=True)  # stdout-contract/print(message, flush=True)  # stdout-contract/' "$TS"
nc "NC3 the contract line removed" $EA '/^    print(f.{level}: {message}., flush=True)  # stdout-contract: tests\/conductor\/soak.py:431$/d' "$TS"
nc "NC4 the levels swapped" $EA "s/level = 'ERROR' if config.environment_git_authoritative else 'WARNING'/level = 'WARNING' if config.environment_git_authoritative else 'ERROR'/" "$TS"
nc "NC5 the renderer report removed (ruling 2)" $PW "s/^            _logger.warning('LiveHTML environment Git unavailable for %s: %s', code, exc, exc_info=exc)$/            pass/" "$TP"
nc "NC6 the renderer report without its exception" $PW "s/, code, exc, exc_info=exc)$/, code, exc)/" "$TP"
nc "NC7 the renderer report back to print" $PW "s/^            _logger.warning('LiveHTML environment Git unavailable for %s: %s', code, exc, exc_info=exc)$/            print(f'LiveHTML environment Git unavailable for {code}: {exc}', flush=True)/" "$TP"
nc "NC8 an index_builder line back to print (N5)" $IB 's/^            _logger.info("SEARCH inputs reused from compiler")$/            print("SEARCH inputs reused from compiler", flush=True)/' "$TN"
nc "NC9 the unchanged-index line at DEBUG (N5)" $IB 's/^            _logger.info(UNCHANGED_INDEX_MESSAGE)$/            _logger.debug(UNCHANGED_INDEX_MESSAGE)/' "$TN"
HC=tools/search/heading_cache.py
TI="tests/translations/test_search_invalidation_native.py::NativeSearchTests::test_watcher_children_publish_an_rst_edit_and_restore_with_unchanged_po"
TPO="tests/translations/test_search_invalidation_native.py::NativeSearchTests::test_search_inputs_parsed_from_po_are_an_info_record"
nc "NC10 review M7 / S1: the STAGE7 prefix renamed" $HC "s/print('STAGE7 search_sections '+json.dumps(metrics),flush=True)/print('STAGE7 sections '+json.dumps(metrics),flush=True)/" "$TI"
nc "NC11 review M3 / N1: the renderer through the Sphinx adapter" $PW 's/^_logger = logging.getLogger(__name__)$/from sphinx.util.logging import getLogger as _sphinx_logger; _logger = _sphinx_logger(__name__)/' "$TP"
nc "NC12 review M8 / N2: parsed from PO at DEBUG" $IB 's/^            _logger.info("SEARCH inputs parsed from PO (compiler projection unavailable)")$/            _logger.debug("SEARCH inputs parsed from PO (compiler projection unavailable)")/' "$TPO"
for f in $(git status --short | awk '{print $2}'); do [[ -f $f ]] && ! cmp -s $f $WT/$f && echo "NOT RESTORED $f" >> $OUT; done
echo "\nAll mutations reverted (l3f4nc equals l3f4 on every changed file)." >> $OUT
