# C5 logging L3g: a blocked search publication is reported (architecture record, written before the code)

- **Item:** L3d review N3. When a background search publication returns `False` while its update is still the
  pending one, `SearchMaintenance.step` blocks the language until the next retry and reports nothing: no
  failed-batch line and no record. The Conductor asked for a WARNING.
- **Base:** 0639a9e6f + F2 + L3e r2 + L3f r2 + LOG-CHK, all staged in `$S/cp8/logimpl/l3g`. The negative controls
  run in `l3gnc`.

## The path
`SearchMaintenance.step` (`tools/livehtml/maintenance.py`) collects the finished future:
- **An exception, with the update still pending:** it is returned to the watcher, which counts it and prints the
  failed-batch contract line with its traceback (L3d).
- **`completed is False`, with the update still pending:** the language is added to `blocked`. Nothing is reported.
  `Coordinator.process` calls `poll_maintenance(retry=True)` after each batch, which clears `blocked`, so the update
  is retried after the next source batch.
- **`False` for a superseded update:** nothing is blocked; the newer update simply runs. This stays silent, as it is
  not a failure. `test_background_search_coalesces_rapid_po_events` covers it.

`Coordinator.publish_search` (`watcher.py`) returns `False` in two cases:
1. `update.cache.persist()` returns False: the compiler cache's receipt has moved on (`token != self.token`) or its
   PO is no longer current, or, in compact mode, its replay failed. I/O errors raise. (Corrected after review S-1;
   the first version said "could not be installed".)
2. the index child failed, and the PO's input signature changed while it ran (fast mode). The update is then
   superseded on disk, but the watcher may not have seen the PO event yet.

## Change
- `maintenance.py` gains `import logging` and `_logger = logging.getLogger(__name__)`.
  - Under LR-1, `livehtml.maintenance` is not on the Sphinx side (I checked with `sphinx_side_modules`), so it uses
    the stdlib logger.
  - Its namespace `livehtml` is in `PROJECT_LOGGER_NAMESPACES`.
- In the `completed is False` and still-pending branch, before blocking, it logs:
  `_logger.warning('Search publication for %s did not complete; its update is held until the next batch retries it', language)`.
  - **No traceback:** there is no exception.
  - **No counter:** `FAILED_BATCHES` counts exceptions. The watcher's contract line is for failed batches, and its
    parsers (`manual_warm_benchmark.watcher_failures`) must not count this case, which is not an error. So there is
    no stdout line.
- **Level:** WARNING, per the Conductor. Case 2 is a benign race that resolves itself, so the message does not call
  it a failure. The reviewer may prefer INFO for it. Distinguishing the two cases would need `publish` to return a
  reason, which is a behaviour change that is out of scope; I record it as a note.

## Consumers (`consumers.txt`)
- Nothing parses this path: `git grep` finds no reader of the maintenance module's output, and no test asserts that
  the watcher's stderr is empty.
- The new record goes to stderr through the process handler. `manual_warm_benchmark` counts `'WARNING:'`, which
  `LOG_FORMAT` records do not contain (L3e review S-6), so its counters are unchanged.
- stdout is unchanged.

## Tests (`tests/livehtml/test_maintenance_logging.py`, new)
- **T1:** `publish` returns `False` while the update is still pending. `step` returns no errors, blocks the
  language, and logs exactly one WARNING record, with the raw `msg` and its args, and with no `exc_info`.
  `step(retry=True)` then resubmits the update.
- **T2:** `publish` returns `False` for an update that was superseded before it was collected. There is no record,
  and the language is not blocked.
- **T3:** success: no record, and the pending entry is removed.

The tests drive `SearchMaintenance` directly, with a real one-worker executor and a `publish` stub, waiting on the
future.

## Negative controls (planned)
1. The warning is removed.
2. The warning at DEBUG.
3. The warning moved to the superseded branch as well (logs on every return of `False`).
4. The warning given `exc_info=True`.
5. The logger obtained through the Sphinx adapter. LOG-CHK's rule makes the architecture test fail.
