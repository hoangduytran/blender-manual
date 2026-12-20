# C5 logging L3: architecture review (written before the code)

```
Base:      06bb78140 (origin; logging L2 = 1fd939fc7, records 06bb78140, LEDGER P140)
Worktree:  $S/cp8/logimpl/l3wt (detached)
Authority: owner 03:06 (approved logging proposal and conditions), 04:01 (third-party levels, SocketIO);
           Conductor: R1 dual-use decision; L3 scope message (after L2 push); L2 review V4/V5
Mirror:    tests/project_files/c5-logging/L3/
Revised:   after the L3a review (L3a/review-logl3a.md) and the Conductor's rulings: S1 INFO, L3f option (b),
           order L3b → L3c → L3d, then L3e after L3c-1, then L3f; base now 7d5993e13 (C5 L5)
```

## Scope (from L2's "Remains" and the Conductor's L3 message)
1. Restore the suppressed serve_docs startup, port-binding and failure messages (owner 03:06; proposal D1).
2. Complete exception information (owner 03:06; proposal D2) and remove duplicate stdout/stderr diagnostics
   (owner 03:06; proposal D5/LOG-2).
3. `common.scratch`: its two stderr prints move to the Sphinx-namespace logger (R1 dual-use rule). L3c-2 of the
   lifecycle lane depends on this, so it goes first and alone.
4. Retire the five `debug_log` shims (C5i): `serve_docs.py:81`, `search/index_builder.py:33`,
   `search/index_loader.py:35`, `search/po_watcher.py:90` and `translations/po_shortcuts.py:60`, with the two CLI
   `basicConfig` exceptions (`update_po`, `po_shortcuts`).
5. V4: logging levels that an in-process entry-point call leaves behind in a pytest worker.
6. V5: check i does not verify the exemption condition "while it obtains no logger".

Out of scope:
- per-component diagnostics (proposal L5);
- contract constants (L7);
- F1 (waits on Hoang);
- the `.cursor` guidelines.

## Facts that decide the design (verified on 06bb78140)
- **Logger owner per module (check i's `sphinx_side_modules`).** The runtime closure of `conf` includes
  `common.scratch`, `search.index_builder`, `search.index_loader`, `translations.environment_authority`,
  `livehtml.serving` and `resources.prepared_tree`. It does not include `serve_docs`, `search.po_watcher`,
  `translations.po_shortcuts`, `translations.update_po` or `livehtml.watcher`.
  - Rule LR-1/R1: modules inside the closure use `sphinx.util.logging.getLogger`, which gives `sphinx.<module>`.
    The others use `logging.getLogger(__name__)`.
  - Both are covered by the project levels set in L2.
- **No caller of `discard_abandoned_scratch` runs inside a Sphinx application.**
  - The callers are `sphinx_static_assets.prepare_actual:496`, which runs in the parent and not in the `--worker`
    (which has `warningiserror=True`); `livehtml.serving._cleanup_abandoned_snapshots:266`; and
    `livehtml.watcher:1403`.
  - So a WARNING from it cannot meet `-W` today. If one ever runs inside Sphinx, the record becomes a Sphinx warning
    with Sphinx's semantics, which is LR-1's intent.
  - `common.po_catalog` already imports `sphinx`, so `common` importing `sphinx.util.logging` adds no new kind of
    dependency.
- **Parsers.**
  - The scratch messages: only `tests/test_common_scratch.py:233` reads them, through `capsys.err`.
  - The serve_docs banner and failures: none; they are invisible today (D1).
  - `FAILED_BATCH_MESSAGE` and `STAGE6 …` are contract lines (they stay `print`).
  - `environment Git unavailable`: `tests/conductor/soak.py:431` reads it from the merged log, and
    `tests/translations/test_environment_git_startup.py:36-44,92,107` read stderr and stdout.
- **The lifecycle lane (L3c-1)** is editing `serve_docs.py:1340–1437`, `_serve_until_stopped` and the reload-marker
  write. Two shim calls sit inside that range: `:1367 "Terminated pid %s"` and `:1428 "\nShutting down."`.
- **In-process Sphinx applications in configured processes:**
  - the prewarmed renderers (`prewarmed_sphinx.py:612, 928`), with the default warning stream and no
    `warningiserror`;
  - the static worker (`sphinx_static_assets.py:340`), with `warningiserror=True`.

## Sequencing with the lifecycle lane: **serve_docs goes after L3c-1** (choice)
I will not edit `serve_docs.py` until L3c-1 has landed. The serve_docs increment (L3e below) then rebases onto it.
- Avoiding the hunks would leave two `debug_log` calls in `serve_docs.py`, so the shim (and RETIRED `debug_log`)
  could not be retired in one commit.
- Splitting the shim's retirement across two commits would add a temporary state that the code-retirement gate
  would have to record.
- Every other L3 increment touches no file of L3c-1.

## Increments (each with its own architecture note, pre-commit record, full suite and negative controls)

| # | Increment | Files | Owner decision needed? |
|---|---|---|---|
| L3a | `common.scratch` → Sphinx-namespace logger | `common/scratch.py`, `tests/test_common_scratch.py` | No (Conductor R1 rule) |
| L3b | V4 level isolation + V5 exemption condition | `tests/conftest.py`, `tests/architecture/test_architecture.py` | No (test-only) |
| L3c | Search and CLI shims: index_builder, index_loader, po_watcher, po_shortcuts, update_po | those 5 + their tests + check i exceptions | No (rules from 03:06 and L2's recorded reason) |
| L3d | D2: complete exception information in the watcher's failed batch and after-batch upkeep | `livehtml/watcher.py` (`:417`, `:724-732`) | No (approved proposal step "L4": `_logger.error(…, exc_info)` while the contract print stays) |
| L3e | serve_docs: shim retired; banner INFO; bind/port failures ERROR; `api/search error` with `exc_info`; RETIRED `debug_log` | `serve_docs.py` + tests + RETIRED_SYMBOLS | No for the levels (03:06 "restore"). **Sequenced after L3c-1** |
| L3f | LOG-2: the duplicated "environment Git unavailable" message | `environment_authority.py:327-328`, `prewarmed_sphinx.py:589`, `test_environment_git_startup.py` | Decided: option (b), see "Decisions". After L3e |

### L3a: `common.scratch` (implemented in this round)
- `_logger = sphinx.util.logging.getLogger(__name__)`, which gives `sphinx.common.scratch`.
- **Level: INFO for both records** (review S1, Conductor ruling). The text below was first written with WARNING. A
  folder kept for the next sweep is not a defect of a build. L3c-2 puts the sweep inside Sphinx (`index_builder.
  write_index` and `shared_assets._sync_shared_theme_static` from `build-finished`), where a WARNING fails `-W`
  (reviewer's probe: rc 1). INFO never meets `-W`, still shows at the default level in configured processes
  (`sphinx.common` is at INFO) and at Sphinx's default verbosity, and keeps `exc_info`.
- **The per-folder failure** becomes `_logger.warning('Abandoned temporary folder kept, removal failed: %s: %s',
  folder, exc, exc_info=exc)`. That keeps the complete exception information (03:06).
- **The summary** becomes `_logger.warning('%d abandoned temporary folder(s) could not be removed', n)`.
- **Where the records go:**
  - In a configured process (launcher/watcher, serve_docs, sphinx_static_assets CLI) they reach the owner's stderr
    handler in `LOG_FORMAT` at WARNING. WARNING is above the project level, so it is visible with or without
    BF_VERBOSE.
  - In an unconfigured process (a library user, pytest) they reach the root's handlers: pytest's `caplog`, or
    stdlib's last-resort stderr handler.
  - Before, the output was bare `print(..., file=sys.stderr)`.
- **Behaviour change:** the same text, now with a record prefix and the traceback of the `OSError`. Cleanup still
  never fails its caller: the exception is caught as before.
- **Tests:** `test_a_failed_removal_is_reported_kept_and_the_sweep_goes_on` moves from `capsys` to `caplog`. It asserts
  two WARNING records on `sphinx.common.scratch`, the folder in the first, the count in the second, and the
  `OSError` attached as `exc_info`. The sweep result and the kept folder are unchanged.
- **Negative controls:**
  - revert to `print`: the test fails, with no records;
  - drop `exc_info`: the test fails;
  - use a stdlib `logging.getLogger`: check i fails (LR-1, Sphinx side);
  - log at DEBUG: the test fails, because the record is hidden at the default level.
- **Dependencies:** `common.scratch → sphinx.util.logging` (third-party). No project edge is added, and the SCCs are
  unchanged.
- **Removed:** `import sys` from scratch, if it becomes unused. Nothing else is superseded.

- **Finding during L3a (it changes L3b).** A Sphinx application that ran earlier in the same process leaves its
  record translator on the `sphinx` logger tree.
  - After it, a `sphinx.common.scratch` WARNING's `getMessage()` reads `WARNING: …`.
  - Reproduced with `tests/incremental/test_tracked_documents.py` or `tests/translations/test_mihr_paragraph_parents.py`
    followed by the scratch test, in one process.
  - This is Sphinx's own semantics, which LR-1 keeps, so the L3a test asserts the raw `msg % args`.
  - The first full run failed on exactly this (`L3a/full-run0-failed.txt`, `full-run1-complete.txt`). Its cause is
    test-order state, the same family as V4.

### L3b: V4 and V5
- **V4.** An autouse fixture in `tests/conftest.py` saves, and restores after each test:
  - the level of every `PROJECT_LOGGER_NAMESPACES` logger and of its `sphinx.<ns>` twin;
  - the root level and the root's handlers that do not belong to pytest;
  - the `sphinx` logger's handlers, filters, level and `propagate`, which a finished in-process Sphinx application
    leaves behind (the L3a finding).
  - Negative control: a test that calls `configure_process_logging()` in-process, then a test that asserts the
    `search` level is NOTSET. The second fails without the fixture.
- **V5.** Check i adds a rule: a module covered by `LOGGING_MAIN_EXEMPTIONS` obtains no stdlib logger and no Sphinx
  adapter (`sphinx.util.logging.getLogger`, or `logging.getLogger` after `from sphinx.util import logging`).
  - Negative control: the reviewer's M16, a `__main__` CLI under `tools/utils_maintenance/` with a stdlib logger.
  - The retirement wording stays "permanent while it obtains no logger", now enforced.

### L3c: search and CLI shims
- **index_builder and index_loader** (Sphinx side): `_logger = _get_logger(__name__)` stays, and the shim calls
  become `_logger.<level>`.
  - Routine steps stay DEBUG.
  - `index_builder._main`'s "PO file not found" and "RST root not found" (both exit 1) become ERROR.
  - index_loader's "Search index not found" becomes WARNING.
- **po_watcher** (not Sphinx side): it moves to `logging.getLogger(__name__)`.
  - Snapshot and configuration failures become WARNING, with `exc_info`.
  - Routine tracking and hot-swap lines stay DEBUG.
- **po_shortcuts** (CLI):
  - `basicConfig(level=DEBUG, format='%(message)s')` becomes `configure_process_logging()`, as the first statement
    of its `__main__` block.
  - The stdlib logger replaces the Sphinx adapter.
  - The report lines ("Loaded …", "Compiled …", "Scanning …", "… shortcut change(s) …") become INFO, so they stay
    visible. The data-file errors and the usage message become ERROR.
- **update_po** (CLI): `basicConfig(level=DEBUG, format=file:func:line …)` becomes `configure_process_logging()`.
  - Its INFO and WARNING lines stay visible.
  - Its `>>> cmd` DEBUG lines show only under BF_VERBOSE.
  - The record format becomes `LOG_FORMAT`.
  - This is the 03:06 rule ("INFO normal; DEBUG under BF_VERBOSE") applied to a developer CLI, and it is a visible
    change. I record it here; no decision is needed, because the approved L2 reason for the exception already
    states it.
- **Check i:**
  - `LOGGING_CONFIG_EXCEPTIONS` loses both entries; the ceiling goes from 2 to 0.
  - `LOGGING_ENTRY_POINTS` gains `po_shortcuts::<main>` and `update_po::<main>`; the ceiling goes from 9 to 11.
  - RETIRED gains module-scoped `debug_log` for the four modules (floor raised).
- **Tests:** a CLI run of po_shortcuts in a subprocess shows its INFO report lines, and update_po's main path
  configures logging. Each has a negative control.

### L3d: D2, complete exception information in the watcher
- `watcher.py:724-732`: the contract print `FAILED_BATCH_MESSAGE{exc}` stays.
- Added: `_logger.error('LiveHTML batch failed; retained for the next source event', exc_info=exc)`, always.
- Removed: the `ENV_MIHR_SYNC_FIND`-gated `traceback.print_exc()`. The flag keeps its other reading at `:1371`.
- `:417` (`_report_failed_batch` for maintenance errors) and `:722` (`after-batch upkeep failed`) get the same
  treatment.
- The record's text differs from the contract line, so this is not a duplicate: the contract line is protocol, and
  the record carries the traceback.
- **Tests:** a failing batch produces the contract line on stdout and one ERROR record with a traceback, with or
  without the flag. Negative controls: no `exc_info`, and the flag gate restored.

### L3e: serve_docs (after L3c-1)
- serve_docs is not Sphinx side, so it uses `logging.getLogger(__name__)`; as a script that is `__main__`, which is
  a project namespace.
- Levels:

| Message | Level |
|---|---|
| `Serving Blender manual at …`, language URLs, search URL, live-reload, Ctrl-C, thread pool, PO-watcher stage | INFO |
| `Cannot bind to %s:%s — %s`, `Port %s still in use; aborting.` | ERROR (exit paths) |
| `No process listening`, `Terminated pid`, `Killed. Exiting.`, `Shutting down.` | INFO |
| `api/search error` | ERROR with `exc_info` |
| `api/search query=…` per request | DEBUG |
| state-file fallback | DEBUG |

- The shim is deleted. `debug_log` joins `RETIRED_SYMBOLS` globally (floor raised).
- **Tests:** in a subprocess serve_docs:
  - prints the INFO banner;
  - with the port taken, prints one ERROR record and exits nonzero.
  Negative controls: DEBUG banner, and a missing ERROR.
- **Qualification:** the soak with BF_VERBOSE unset now shows the banner (about 8 INFO lines per server start).
  Measure the volume, and save latency against a same-hour base.

## Decisions for the owner or Conductor
**Ruled (Conductor): option (b).** Under the owner's 03:06 rules "remove duplicate stdout/stderr output" and "keep
machine-readable contracts until their consumers migrate together":
- the stdout copy stays as the contract line, marked `# stdout-contract`, naming `tests/conductor/soak.py:431`;
- the stderr copy and the third print at `prewarmed_sphinx.py:589` are removed;
- `test_environment_git_startup.py` changes with it;
- migrating the soak consumer and the line is a later increment.

The original question, kept for the record:

**D-L3f. LOG-2.** `report_bootstrap_failure` writes `LEVEL: message` to stderr and `message` to stdout, and
`prewarmed_sphinx.py:589` prints the same text a third way. `environment_authority` is Sphinx side.
- **Option (a), recommended in the proposal:**
  - one `_logger.warning`/`_logger.error` record through the Sphinx logger;
  - `test_environment_git_startup.py` moves to `caplog`;
  - `soak.py:431` still matches through the merged log.
- **Consequence to decide.** In the prewarmed renderer, once its Sphinx application is set up, that record goes
  through Sphinx's warning stream and counts as a Sphinx warning, though without `-W` it fails nothing there.
  Under the static worker's `warningiserror=True` it would be fatal, but the function is not called there today.
- **Option (b):** keep the stdout copy as a contract line, and remove only the stderr copy.
- **Option (c):** keep the stderr copy as a stdlib record (an exception to LR-1), and remove the stdout copy.
- I need a ruling on the channel and on whether a Sphinx-side bootstrap warning may count as a Sphinx warning.

## Risks
| # | Risk | Mitigation |
|---|---|---|
| L3-R1 | A message that used to print bare now has a record prefix, and a parser anchored at the line start breaks. | The grep for parsers is recorded per increment. Only `test_common_scratch:233` (L3a) and the L3f readers parse such text today. |
| L3-R2 | A Sphinx-side WARNING meets `-W` and fails a build. | No caller of the sweep is in Sphinx today, but the lifecycle lane's **L3c-2 is the declared dependent that puts one there** (review S2). Precondition, met in L3a: both records are INFO (S1 ruling), pinned by a real `sphinx-build -W` test with a `build-finished` sweep (rc 0). L3f keeps the stdout contract line and emits no record (ruling (b)), so no renderer record becomes a Sphinx warning. |
| L3-R6 | Import cost: `common.scratch` now imports `sphinx.util.logging` at module level (review N1). | Measured (`L3a-r2/import-cost.txt`, 5 runs): `common.scratch` about 19 → 40 ms cumulative; `translations.mihr_repository` about 35 → 48 ms; `livehtml.watcher` unchanged within noise (median 159 vs 157 ms), but it now loads Sphinx at import, which it did not before. Accepted: these processes use Sphinx later anyway, and `common.po_catalog` already depends on it. |
| L3-R7 | `check_prints` advises `logging.getLogger` for Sphinx-side modules it does not detect (it looks one import level deep; review N2). | Check i is the authority. Noted for the Conductor's separate decision on the private checker; nothing changes here. |
| L3-R3 | serve_docs edits collide with L3c-1. | Sequenced after L3c-1. |
| L3-R4 | po_shortcuts/update_po CLI output changes format. | Recorded as visible change; INFO keeps the report lines; tests pin them. |
| L3-R5 | V4 fixture masks a real leak. | The fixture restores only logging state, and a negative control proves it acts. |

## Retirement accounting (whole L3)
- Removed: the 5 `debug_log` shims (61 calls rewritten), 2 CLI `basicConfig` calls, the gated `print_exc`, and the
  scratch and LOG-2 duplicate prints.
- RETIRED_SYMBOLS: `debug_log`, module-scoped in L3c and global in L3e; the floor rises accordingly.
- Ceilings: `LOGGING_CONFIG_EXCEPTIONS` goes from 2 to 0, and `LOGGING_ENTRY_POINTS` from 9 to 11.
