#!/bin/zsh
# Negative controls of C5 logging L3e on e6nc = e980f5a5c (L3c-3 pushed) + L3/L3e/patch.patch; each mutation is
# reverted from e6.
cd /private/tmp/claude-501/s/796286061145/scratchpad/cp8/logimpl/e6nc
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3; WT=../e6; OUT=../L3/L3e/negative-controls.txt
echo "Negative controls of C5 logging L3e, run in the disposable worktree \$S/cp8/logimpl/e6nc (e980f5a5c (L3c-3 pushed) + L3/L3e/patch.patch). Each mutation is reverted from e6. Full pytest output kept per control." > $OUT
nc() {
  local name=$1 f=$2 expr=$3 sel=$4
  sed -i '' "$expr" $f
  if cmp -s $f $WT/$f; then echo "\n== $name: MUTATION DID NOT APPLY" >> $OUT; return; fi
  echo "\n== $name" >> $OUT; diff $WT/$f $f >> $OUT; echo "run: pytest $sel" >> $OUT
  $PY -m pytest -q -p no:cacheprovider ${=sel} >> $OUT 2>&1
  cp $WT/$f $f
}
S=tools/serve_docs.py; T=tests/search/test_serve_docs_logging.py; A=tests/architecture/test_architecture.py
nc "NC1 the banner at DEBUG" $S 's/^    _logger.info("Serving Blender manual at %s", base_url)$/    _logger.debug("Serving Blender manual at %s", base_url)/' "$T"
nc "NC2 the port-in-use failure at DEBUG" $S 's/^            _logger.error($/            _logger.debug(/' "$T"
nc "NC3 exc_info dropped from the api/search error" $S 's/"api\/search error: %s", exc, exc_info=exc)$/"api\/search error: %s", exc)/' "$T"
nc "NC4 the api/search error at DEBUG" $S 's/_logger.error("api\/search error: %s"/_logger.debug("api\/search error: %s"/' "$T"
nc "NC5 the Sphinx adapter back (logger sphinx.__main__)" $S 's/^_logger = logging.getLogger(__name__)$/from sphinx.util.logging import getLogger as _get_logger  # noqa: E402\
_logger = _get_logger(__name__)/' "$T"
nc "NC6 the leading newline back in the banner" $S 's/^    _logger.info("Serving Blender manual at %s", base_url)$/    _logger.info("\\nServing Blender manual at %s", base_url)/' "$T"
nc "NC7 Shutting down at DEBUG" $S 's/^        _logger.info("Shutting down.")$/        _logger.debug("Shutting down.")/' "$T"
nc "NC8 the shim restored (globally retired symbol)" $S 's/^_logger = logging.getLogger(__name__)$/_logger = logging.getLogger(__name__)\
\
\
def debug_log(message, *args):\
    _logger.debug(message, *args)/' "$A::ArchitectureTests"
nc "NC9 the global retirement dropped" $A "/^    'debug_log': Entry('serve_docs', _RETIRED,/,/^                       'module logs through its own logger under common.process_logging'),$/d" "$A::ArchitectureTests"
nc "NC10 review R1: Cannot bind at DEBUG" $S 's/_logger.error("Cannot bind to/_logger.debug("Cannot bind to/' "$T"
nc "NC11 review R2: the configuration error at DEBUG" $S 's/_logger.error("serve_docs: %s", exc)/_logger.debug("serve_docs: %s", exc)/' "$T"
nc "NC12 review R4: the search-unavailable warning removed" $S '/^        _logger.warning("PO search engine not available: %s", _SEARCH_IMPORT_ERROR)$/s/_logger.warning(.*/pass/' "$T"
nc "NC13 review R5: both port-still-in-use lines at DEBUG" $S 's/_logger.error("Port %s still in use; aborting."/_logger.debug("Port %s still in use; aborting."/' "$T"
nc "NC14 review R11: the search warning before the configuration" $S '/^    configure_process_logging()$/{N;N;s/^    configure_process_logging()\n\(    if _SEARCH_IMPORT_ERROR is not None:\n        _logger.warning(.*)\)$/\1\
    configure_process_logging()/;}' "$T"
nc "NC15 review S-2: no state file at DEBUG again" $S 's/_logger.warning("No state file found/_logger.debug("No state file found/' "$T"
nc "NC16 review R7: the per-request query at INFO" $S 's/_logger.debug("api\/search query=/_logger.info("api\/search query=/' "$T"
nc "NC17 review V-1: the fixture's process replacements removed" $T '/^    monkeypatch.setattr(serve_docs, ._find_pids., lambda port: \[\])$/d;/^    monkeypatch.setattr(serve_docs, ._kill_pids., _refuse_signal)$/d;/^    monkeypatch.setattr(serve_docs, ._reload_listener., _refuse_signal)$/d' "$T"
nc "NC18 F2-3: the old ThreadedHTTPServer order (F2's bind test retired into L3e's)" $S '/^        # Own state first: a failed bind makes socketserver call server_close() from super().__init__ (CP8 C5 F2).$/d;/^        super().__init__(server_address, RequestHandlerClass)$/d;s/^        self.serving_owner = serving_owner$/        super().__init__(server_address, RequestHandlerClass)\
        self.serving_owner = serving_owner/' "$T"
nc "NC19 review V-TB: the bind failure logged, then raised" $S 's/^        _logger.error("Cannot bind to %s:%s — %s", args.host, args.port, exc)$/&\
        raise/' "$T"
nc "NC20 review V-EXC: the bind report with exc_info" $S 's/^        _logger.error("Cannot bind to %s:%s — %s", args.host, args.port, exc)$/        _logger.error("Cannot bind to %s:%s — %s", args.host, args.port, exc, exc_info=exc)/' "$T"
for f in $(git status --short | awk '{print $2}'); do [[ -f $f ]] && ! cmp -s $f $WT/$f && echo "NOT RESTORED $f" >> $OUT; done
echo "\nAll mutations reverted (e6nc equals e6 on every changed file)." >> $OUT
