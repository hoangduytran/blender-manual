# C5 logging L3d: architecture note (written before the code)

- **Base:** d8c2bdacb (origin; docs only on top of a57f6de0c). Worktree `$S/cp8/logimpl/l3d`.
- **Independent of L3c.** The files are `tools/livehtml/watcher.py`, `tools/livehtml/maintenance.py` and the tests
  of both; none of them is an L3c file. `test_architecture.py` is not touched: there is no new entry point, exception
  or retired name.
- **Rules:** owner 03:06 ("Preserve complete exception information"; "Remove duplicate stdout/stderr diagnostics";
  "Preserve existing machine-readable output contracts until their consumers are migrated together"), proposal D2,
  and the approved proposal's decision 4 (diagnostics go to stderr records; contract lines stay bare on stdout).

## What loses exception information today (d8c2bdacb)
| Site | Today | Lost |
|---|---|---|
| `Coordinator.process`, batch failure (`watcher.py:724-732`) | contract print `STAGE6 failed batch; retained for next source event: {exc}`, plus `traceback.print_exc()` **only** when `BF_LIVEHTML_MIHR_SYNC_FIND=1` | the traceback, in every other mode |
| `_report_failed_batch` (`:415-417`), background search publications | the contract print of `str(error)` | everything but the text. `SearchMaintenance.step` (`maintenance.py:56`) stores `str(exc)`, so the exception is gone before the watcher sees it |
| after-batch upkeep (`:718-722`) | `print('STAGE6 after-batch upkeep failed: {exc}')` on stdout | the traceback; and it is a diagnostic printed as if it were a protocol line |

**Consumers** (`git grep`, all non-PO files):
- `STAGE6 failed batch` is a contract. `tests/manual_warm_benchmark.py:48,222-224` (`watcher_failures`) collects
  every log line containing it, and `tests/test_manual_warm_benchmark.py:132-133` pins the text.
- `failed batch` is asserted in the merged log by `tests/manual_shared_acceptance.py:316`.
- `after-batch upkeep failed` has **no consumer** anywhere.

## Design
- **The logger.** `livehtml.watcher` gets `_logger = logging.getLogger(__name__)`.
  - It is not Sphinx side, by check i's closure, so it uses stdlib logging (LR-1).
  - `livehtml` is a project namespace: INFO by default in the launcher process, which hosts `run_live`.
- **Batch failure.**
  - The contract print stays byte-identical.
  - The `BF_LIVEHTML_MIHR_SYNC_FIND`-gated `traceback.print_exc()` is replaced by an unconditional
    `_logger.error('Batch error traceback (%s)', type(exc).__name__, exc_info=exc)`.
  - The flag keeps its other reading (`:1371`, the synchronized-Find mode).
  - The record's text contains neither `STAGE6 failed batch` nor `failed batch`, so `watcher_failures` and the
    acceptance assertion count exactly as before.
  - The record repeats no stdout text: the message names the exception type, and the traceback is the content that
    was missing. This is not a duplicate diagnostic. The contract line is the protocol, and the record is the
    diagnosis.
- **Background search failures.**
  - `SearchMaintenance.step` returns the **exceptions**, not their strings. The docstring says so, and `barrier` and
    `close` are unchanged.
  - `_report_failed_batch(error)` prints the same contract text (`str(error)` is what was stored before) and logs the
    same ERROR record with `exc_info=error`.
  - All three callers (`poll_maintenance`, and the two `barrier()` loops at `:429` and `:519`) go through
    `_report_failed_batch`, so the change is in one place.
- **After-batch upkeep.**
  - The stdout print becomes `_logger.warning('After-batch upkeep failed (the batch completed): %s', exc,
    exc_info=exc)`.
  - WARNING: the batch is unaffected ("never fails the batch"), but the user should see it.
  - It moves from stdout to a stderr record because it has no consumer and is a diagnostic (decision 4). The `STAGE6`
    prefix, which marks protocol lines, is dropped from it.
- **Traceback import.** The local `import traceback` goes; `logging` formats the traceback.

## Behaviour change (visible)
- Every failed batch now prints its traceback, in the process format, on the launcher's stderr. Before, that
  happened only under synchronized Find.
- The harnesses merge stderr into the soak log, so the log gains a traceback per failed batch. Failed batches are
  rare: 0 in the soak runs of `c10-soak-auth`.
- The after-batch upkeep failure line changes channel and text, and it has no consumer.

## Tests (each with a negative control)
1. **A failing `prepare`** (the `test_failure_recovery_without_idle_retry` shape), with `BF_LIVEHTML_MIHR_SYNC_FIND`
   unset and then set:
   - the stdout contract line is unchanged;
   - there is exactly one ERROR record on `livehtml.watcher`, with `exc_info` naming the `RuntimeError`;
   - no `STAGE6`/`failed batch` text is in the record.
   - NC: the gate restored (the unset case fails); `exc_info` dropped.
2. **A background search publication that raises** (`background_search=True`, with a `publish` that raises):
   - after `poll_maintenance`/`close`, the contract line has the same text as before;
   - one ERROR record carries the original exception object (`exc_info[1] is` the raised one).
   - NC: maintenance returns `str(exc)` again.
3. **`after_batch` raising:**
   - one WARNING record with `exc_info`;
   - stdout has `STAGE6 batch complete` and nothing about the upkeep.
   - NC: back to the stdout print; WARNING becomes DEBUG.
4. **`watcher_failures`** on a log that contains the new records still returns only the contract lines. NC: the
   record text contains `STAGE6 failed batch`.

## Risks
- A contract consumer reading stdout alone would no longer see the upkeep line. There is none (grep).
- Tracebacks may contain paths. That is the same content `print_exc` already showed under synchronized Find.
- Performance: failure paths only.
