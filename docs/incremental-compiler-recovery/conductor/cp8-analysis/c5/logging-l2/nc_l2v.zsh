#!/bin/zsh
# Negative controls of C5 logging L2 after the review fixes (R1-R4, N1-N4), on nc5 = dd3d91a77 + L2v/patch.patch.
# Each mutation is planted in nc5, its test run, and the file restored from wt5.
cd /private/tmp/claude-501/s/796286061145/scratchpad/cp8/logimpl/nc5
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3; WT=../wt5; OUT=../L2v/negative-controls.txt
echo "Negative controls of C5 logging L2 (review fixes), run in the disposable worktree \$S/cp8/logimpl/nc5 (dd3d91a77 + L2v/patch.patch). Each mutation is reverted from wt5." > $OUT
nc() {
  local name=$1 f=$2 expr=$3 sel=$4
  sed -i '' "$expr" $f
  if cmp -s $f $WT/$f; then echo "\n== $name: MUTATION DID NOT APPLY" >> $OUT; return; fi
  echo "\n== $name" >> $OUT; diff $WT/$f $f >> $OUT; echo "run: pytest $sel" >> $OUT
  $PY -m pytest -q -p no:cacheprovider ${=sel} 2>&1 | grep -E "^FAILED|passed|failed" | tail -6 >> $OUT
  cp $WT/$f $f
}
P=tools/common/process_logging.py; S=tests/test_logging_setup.py; A=tests/architecture/test_architecture.py
nc "NC1 spawned pool worker not configured" tools/search/index_searcher.py 's/multiprocessing.Pool(n, initializer=configure_process_logging)/multiprocessing.Pool(n)/' "$S -k spawned"
nc "NC2 extension warning without location" build_files/extensions/repeatable_builder.py 's/            location=(record.docname, record.source_line),//' "$S -k dash_w"
nc "NC3 record format loses the process" $P 's/ %(processName)s\[%(process)d\]//' "$S -k bf_verbose_level"
nc "NC4 BF_VERBOSE ignored for the level" $P 's/    _set_project_level(logging.DEBUG if TranslationOptions.from_environment(os.environ).verbose else logging.INFO)/    _set_project_level(logging.INFO)/' "$S -k bf_verbose_level"
nc "NC5 compiler reading default swapped" tools/common/build_config.py 's/verbose=_flag(environ, ENV_VERBOSE, False)/verbose=_flag(environ, ENV_VERBOSE, True)/' "tests/build_config/test_build_config.py -k bf_verbose"
nc "NC6 Sphinx reading default swapped" tools/common/build_config.py 's/ConfigInput.VERBOSE: _flag(environ, ENV_VERBOSE, True)/ConfigInput.VERBOSE: _flag(environ, ENV_VERBOSE, False)/' "tests/build_config/test_build_config.py -k bf_verbose"
nc "NC7 configured at import time (runtime test)" $P '$ a\
configure_process_logging()
' "$S -k importing"
nc "NC7b configured at import time (check i)" $P '$ a\
configure_process_logging()
' "$A::ArchitectureTests::test_i_logging"
nc "NC8 serve_docs.main stops configuring" tools/serve_docs.py '/^    configure_process_logging()$/d' "$A::ArchitectureTests::test_i_logging"
nc "NC9 stdlib logger in index_builder (Sphinx side)" tools/search/index_builder.py 's/^_logger = _get_logger(__name__)$/import logging as _std\
_logger = _std.getLogger(__name__)/' "$A::ArchitectureTests::test_i_logging"
nc "NC10 guard removed: a second call adds a second handler" $P 's/    if any(getattr(handler, _OWNED, False) for handler in root.handlers):/    if False:/' "$S -k second_call"
nc "NC11 -W no longer passed" $S 's/    flags = ("-W",) if warning_is_error else ()/    flags = ()/' "$S -k dash_w"
nc "NC12 root back at INFO (third-party INFO printed)" $P 's/        root.setLevel(logging.WARNING)/        root.setLevel(logging.INFO)/' "$S -k third_party"
nc "NC13 __main__ left out (runtime test)" $P "s/^PROJECT_LOGGER_NAMESPACES = ('__main__', /PROJECT_LOGGER_NAMESPACES = (/" "$S -k third_party"
nc "NC13b __main__ left out (check i)" $P "s/^PROJECT_LOGGER_NAMESPACES = ('__main__', /PROJECT_LOGGER_NAMESPACES = (/" "$A::ArchitectureTests::test_i_logging"
nc "NC14 project namespaces not raised" $P 's/^        logging.getLogger(namespace).setLevel(level)$/        pass/' "$S"
nc "NC15 (R1) sphinx.<ns> twin not set: dual-use INFO hidden" $P "/^        logging.getLogger(f'sphinx.{namespace}').setLevel(level)$/d" "$S -k dual_use"
nc "NC16 (R1) the whole sphinx tree raised: Sphinx's own INFO printed" $P "s/^        logging.getLogger(f'sphinx.{namespace}').setLevel(level)$/        logging.getLogger('sphinx').setLevel(level)/" "$S -k dual_use"
nc "NC17 (N4) guard back to any root handler: foreign handler skips the levels" $P 's/    if any(getattr(handler, _OWNED, False) for handler in root.handlers):/    if root.handlers:/' "$S -k foreign"
nc "NC18 (N3) --verbose no longer lowers the level" tools/translations/smart_mo_compile.py 's/^        use_debug_level()$/        pass/' "$S -k verbose_flag"
nc "NC19 (R3) static-asset worker stops configuring" tools/resources/sphinx_static_assets.py '/^    configure_process_logging()  # both modes/d' "$A::ArchitectureTests::test_i_logging"
nc "NC20 (R3) prepared_tree recorded neither as entry nor exemption" $A "/^    'resources.prepared_tree::main': Entry/d" "$A::ArchitectureTests::test_i_logging"
nc "NC21 (R2) M3 planted in production: module-level logger setLevel at import" tools/search/po_watcher.py '$ a\
import logging as _planted_logging\
_planted = _planted_logging.getLogger(__name__)\
_planted.setLevel(10)
' "$A::ArchitectureTests::test_i_logging"
nc "NC22 (R2) M1 planted in production: bare basicConfig() imported by name" tools/livehtml/serving.py '$ a\
from logging import basicConfig as _planted_basic\
_planted_basic()
' "$A::ArchitectureTests::test_i_logging"
nc "NC23 (N1) smart_mo_compile configures after parsing" tools/translations/smart_mo_compile.py 's/^    configure_process_logging()$/    _late = 1\
    configure_process_logging()/' "$A::ArchitectureTests::test_i_logging"
for f in $(git status --short | awk '{print $2}'); do [[ -f $f ]] && ! cmp -s $f $WT/$f && echo "NOT RESTORED $f" >> $OUT; done
echo "\nAll mutations reverted (nc5 equals wt5 on every changed file)." >> $OUT
