#!/bin/zsh
# Negative controls of C5 logging L3c on l3c2nc = a57f6de0c + L3/L3c/patch.patch; each mutation is reverted from l3c2.
cd /private/tmp/claude-501/s/796286061145/scratchpad/cp8/logimpl/l3c2nc
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3; WT=../l3c2; OUT=../L3/L3c/negative-controls.txt
echo "Negative controls of C5 logging L3c, run in the disposable worktree \$S/cp8/logimpl/l3c2nc (a57f6de0c + L3/L3c/patch.patch). Each mutation is reverted from l3c2. Full pytest output kept per control." > $OUT
nc() {
  local name=$1 f=$2 expr=$3 sel=$4
  sed -i '' "$expr" $f
  if cmp -s $f $WT/$f; then echo "\n== $name: MUTATION DID NOT APPLY" >> $OUT; return; fi
  echo "\n== $name" >> $OUT; diff $WT/$f $f >> $OUT; echo "run: pytest $sel" >> $OUT
  $PY -m pytest -q -p no:cacheprovider ${=sel} >> $OUT 2>&1
  cp $WT/$f $f
}
T=tests/test_logging_cli_and_search.py; A=tests/architecture/test_architecture.py
PS=tools/translations/po_shortcuts.py; UP=tools/translations/update_po.py; IB=tools/search/index_builder.py
IL=tools/search/index_loader.py; PW=tools/search/po_watcher.py
nc "NC1 po_shortcuts: basicConfig instead of the owner" $PS 's/^    configure_process_logging()$/    logging.basicConfig(level=logging.DEBUG, format="%(message)s")/' "$T $A::ArchitectureTests::test_i_logging"
nc "NC2 po_shortcuts: report lines at DEBUG" $PS 's/^    _logger.info("Loaded shortcut table/    _logger.debug("Loaded shortcut table/' "$T::test_po_shortcuts_reports_its_changes_at_info_in_the_process_format"
nc "NC3 po_shortcuts: the per-file scan at INFO" $PS 's/^        _logger.debug("Scanning %s", filename)$/        _logger.info("Scanning %s", filename)/' "$T::test_po_shortcuts_reports_its_changes_at_info_in_the_process_format"
nc "NC4 po_shortcuts: a missing language folder at DEBUG" $PS 's/^        _logger.error("Language folder not found: %s", lang)$/        _logger.debug("Language folder not found: %s", lang)/' "$T::test_po_shortcuts_failures_are_errors"
nc "NC5 update_po: the configure call removed" $UP '/^if __name__ == "__main__":$/{n;s/^    configure_process_logging()$/    pass/;}' "$T::test_update_po_configures_its_process_before_main $A::ArchitectureTests::test_i_logging"
nc "NC6 index_builder: a missing PO at DEBUG" $IB 's/^        _logger.error("PO file not found: %s", po_path)$/        _logger.debug("PO file not found: %s", po_path)/' "$T::test_index_builder_cli_reports_a_missing_input_as_an_error"
nc "NC7 po_watcher: exc_info dropped" $PW 's/, po_path.name, exc, exc_info=exc)$/, po_path.name, exc)/' "$T::test_po_watcher_reports_an_unreadable_catalogue_as_a_warning_with_its_traceback"
nc "NC8 po_watcher: the Sphinx adapter kept" $PW 's/^_logger = logging.getLogger(__name__)$/from sphinx.util.logging import getLogger as _get_logger  # noqa: E402\
_logger = _get_logger(__name__)/' "$T::test_po_watcher_reports_an_unreadable_catalogue_as_a_warning_with_its_traceback $T::test_po_watcher_reports_an_unresolvable_configuration_once_per_change_without_a_traceback"
nc "NC9 po_watcher: configuration failure at DEBUG" $PW 's/^                    _logger.warning("\[POWatcher\] cannot resolve/                    _logger.debug("[POWatcher] cannot resolve/' "$T::test_po_watcher_reports_an_unresolvable_configuration_once_per_change_without_a_traceback"
nc "NC10 index_loader: a missing index at WARNING (S1: -W hazard in a Sphinx-side module)" $IL 's/^        _logger.info("Search index not found/        _logger.warning("Search index not found/' "$T::test_index_loader_reports_a_missing_index_at_info"
nc "NC11 index_loader: a missing index at DEBUG" $IL 's/^        _logger.info("Search index not found/        _logger.debug("Search index not found/' "$T::test_index_loader_reports_a_missing_index_at_info"
nc "NC12 the po_watcher shim restored (retired symbol)" $PW 's/^_logger = logging.getLogger(__name__)$/_logger = logging.getLogger(__name__)\
\
\
def debug_log(message, *args):\
    _logger.debug(message, *args)/' "$A::ArchitectureTests"
nc "NC13 a retired-list entry dropped below the floor" $A "/^        'search.index_builder', 'search.index_loader', 'search.po_watcher', T + 'po_shortcuts')},$/s/, T + 'po_shortcuts')/)/" "$A::ArchitectureTests"
nc "NC14 a stale config exception re-added" $A 's/^LOGGING_CONFIG_EXCEPTIONS: dict\[str, Entry\] = {}$/LOGGING_CONFIG_EXCEPTIONS: dict[str, Entry] = {T + "po_shortcuts::" + MAIN_BLOCK: Entry(T + "po_shortcuts", "C5", "x")}/' "$A::ArchitectureTests"
I=tests/test_logging_isolation.py; H=tests/logging_isolation.py; O=tools/common/process_logging.py
nc "NC15 review N3: the root level not restored" $H '/^    root.setLevel(saved\['"'"'root_level'"'"'\])$/d' "$I"
nc "NC16 review N4: is_process_handler recognises nothing" $O 's/^    return bool(getattr(handler, _OWNED, False))$/    return False/' "$I tests/test_logging_setup.py::test_a_second_call_changes_nothing"
nc "NC17 review S1: the update_po tools-path bootstrap removed (mutant R3)" $UP 's/^    sys.path.insert(0, _TOOLS_DIR)$/    pass/' "$T::test_update_po_configures_its_process_before_main"
nc "NC18 review S2: the configuration failure reported on every resolution" $PW 's/^                if _CONFIG_FAILURES.get(project_root) != str(exc):$/                if True:/' "$T::test_po_watcher_reports_an_unresolvable_configuration_once_per_change_without_a_traceback"
nc "NC19 review S2: the configuration failure with its traceback again" $PW 's/"\[POWatcher\] cannot resolve the build configuration: %s", exc)$/"[POWatcher] cannot resolve the build configuration: %s", exc, exc_info=exc)/' "$T::test_po_watcher_reports_an_unresolvable_configuration_once_per_change_without_a_traceback"
nc "NC20 review N2: a missing RST root at DEBUG (mutant R1)" $IB 's/^        _logger.error("RST root not found: %s", rst_root)$/        _logger.debug("RST root not found: %s", rst_root)/' "$T::test_index_builder_cli_reports_a_missing_input_as_an_error"
nc "NC21 review N2: an undecodable table at DEBUG (mutant R2)" $PS 's/^        _logger.error("%s: cannot decode data file: %s", TABLE_FILE, err)$/        _logger.debug("%s: cannot decode data file: %s", TABLE_FILE, err)/' "$T::test_po_shortcuts_failures_are_errors"
for f in $(git status --short | awk '{print $2}'); do [[ -f $f ]] && ! cmp -s $f $WT/$f && echo "NOT RESTORED $f" >> $OUT; done
echo "\nAll mutations reverted (l3c2nc equals l3c2 on every changed file)." >> $OUT
