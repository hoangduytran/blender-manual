# C5 logging L3d: pre-commit review (on d8c2bdacb, origin)

- **Architecture:** `architecture-review.md` in this folder, written and mirrored before the code.
- **Independence:** L3d does not depend on L3c, and its patch shares no file with it. Both edit no common file, so
  they apply in either order.

## 1. Complete diff read (`patch.patch`, 3 files, +113/−9)
**Revision (Conductor).** The base's counter order is kept: a failure is counted before the snapshots are
abandoned. No change of behaviour rides on this logging increment. A test and NC8 pin the order.

**`tools/livehtml/watcher.py`**
- Adds `import logging` and `_logger = logging.getLogger(__name__)`, with a comment: the launcher process, never
  inside Sphinx (LR-1).
- Adds `BATCH_TRACEBACK_MESSAGE = 'Batch error traceback (%s)'` beside `FAILED_BATCH_MESSAGE`. The comment explains
  why it holds none of the contract's text.
- A new static method, `_print_failed_batch(error)`, prints the unchanged contract line and logs
  `_logger.error(BATCH_TRACEBACK_MESSAGE, type(error).__name__, exc_info=error)`.
- `_report_failed_batch(error)` (used by the background-maintenance path) counts the failure, then calls
  `_print_failed_batch`.
- **The batch `except` block keeps the base's order:** it counts the failure, abandons the snapshots, then calls
  `_print_failed_batch(exc)`.
  - That call replaces its own contract print, the `BF_LIVEHTML_MIHR_SYNC_FIND`-gated `traceback.print_exc()` and
    the local `import traceback`.
  - The counter line is untouched by the diff.
  - If `abandon` raises, the failure is counted and the error propagates without a contract line, exactly as on the
    base.
- **After-batch upkeep:** `print('STAGE6 after-batch upkeep failed: …')` on stdout becomes
  `_logger.warning('After-batch upkeep failed (the batch completed): %s', exc, exc_info=exc)`.

**`tools/livehtml/maintenance.py`**
- `step` collects the exception object (`errors.append(exc)`), not `str(exc)`.
- The docstring says it returns exceptions, so that callers can report the tracebacks.
- The three consumers (`poll_maintenance` and the two `barrier()` loops) all pass the error to
  `_report_failed_batch`, which prints `{error}`, the same text as before.
- `close()` discards them, as before.

**`tests/livehtml/test_watcher.py`**
- Adds `import logging`.
- Adds the new class `BatchFailureLoggingTests`, which reuses `Stage6Tests`' fixture methods. Its 5 tests:
  - with synchronized Find unset and set: the contract line plus one ERROR record carrying the original exception,
    and no "failed batch" text in the record;
  - a background publication failure: the original exception object is in the record;
  - an after-batch upkeep failure: a WARNING record, and stdout keeps only `STAGE6 batch complete`;
  - the merged-log parser `watcher_failures` still returns exactly the contract line;
  - a raising `abandon`: the failure is still counted, the `OSError` propagates, and no contract line is printed. This
    is the base's behaviour.

## 2. Inventory of additions
- 1 logger, 1 message constant, 1 static method and 5 tests.
- The architecture report is identical to the base's apart from the header. The new import is stdlib `logging`, so
  no project edge is added.
- **Consumers.** By `git grep`, `STAGE6 failed batch` is parsed by `tests/manual_warm_benchmark.py`
  (`watcher_failures`) and asserted by `tests/manual_shared_acceptance.py:316` (`"failed batch"`); the contract line
  stays byte-identical, and the record contains neither text. `after-batch upkeep failed` has no consumer.

## 3. Nothing superseded left behind
- The gated `traceback.print_exc()` and its `import traceback` are gone.
- The `except` block's own contract print is gone. The print and the record live in one place,
  `_print_failed_batch`, which both failure paths use.
- The upkeep print is gone.
- **check_prints** (`.cursor` checker, `--all`): the base gives 66 / 93 / 171, and L3d gives 66 / 91 / 171. The two
  WARNs removed are the upkeep print and the second contract-print site. Nothing is added.
- **Not done (L7 scope).** The contract print is not marked `# stdout-contract`. No contract line in `tools/` carries
  the marker yet; L7 handles the contract families together with their parsers.
- pyflakes is clean. No debugging statement, no commented-out code, and no added line over 120 characters.

### 3a. Code-retirement audit
```
Introduced:        livehtml.watcher _logger; BATCH_TRACEBACK_MESSAGE; ERROR record with exc_info for every failed
                   batch (foreground and background); WARNING record with exc_info for after-batch upkeep;
                   SearchMaintenance.step returns exceptions; _print_failed_batch; 5 tests.
Superseded:        the BF_LIVEHTML_MIHR_SYNC_FIND-gated traceback.print_exc; the except block's own contract print;
                   the stdout 'STAGE6 after-batch upkeep failed' line; maintenance's str(exc).
Removed:           traceback.print_exc and its local import; the duplicate contract print; the upkeep print.
Remains, and why:  serve_docs (L3e, on L3c-1); LOG-2 (L3f, ruling (b)); the watcher's other non-contract prints
                   (proposal L5, per component with parser grep); contract markers/constants (L7).
Temporary or experimental code remaining:  none.
Permanent behavioural coverage preserved:  yes; the existing failure tests (failed_batches counters, pending
                   retention) pass unchanged; added: traceback in every mode, original exception through maintenance,
                   upkeep record, parser count, the failure counted when abandoning its snapshots raises.
Unnecessary complexity or duplication:  reduced: one print-and-log routine for both failure paths.
```

## 4. Validation (on d8c2bdacb)
1. **Full suite** (`full.txt`, complete output, `uptime` before and after): **1616 passed + 2 skipped = 1618
   collected**, exit 0. The base collects 1613; the 5 new tests account for the difference. The 5-minute load was 8.15
   at the start and 17.01 at the end, because other lanes' runs started during it.
   - The run before the counter fix is kept as `full-before-counter-fix.txt`: 1615 + 2 = 1617, exit 0.
   - The watcher and benchmark tests after the fix (`watcher-tests.txt`): 182 passed.
2. **Negative controls** (`negative-controls.txt` with the complete pytest output of each, `nc_l3d.zsh`, on l3dnc =
   d8c2bdacb + patch). All 8 fail as required, and every mutation was reverted:

| NC | Mutation | Result |
|---|---|---|
| NC1 | traceback gated on synchronized Find again | 3 fail |
| NC2 | `exc_info` dropped | 3 fail |
| NC3 | maintenance returns `str(exc)` again | fails |
| NC4 | upkeep back to a stdout STAGE6 line | fails |
| NC5 | upkeep at DEBUG | fails |
| NC6 | the record repeats "STAGE6 failed batch" | 3 fail, including the parser count |
| NC7 | contract line dropped | 4 fail |
| NC8 | counter moved after the abandon (the earlier L3d order) | the new counter test fails |

3. **Behaviour change (visible)**
   - A failed batch now always shows its traceback on the launcher's stderr, in the process format.
   - The upkeep failure moves from stdout to a stderr WARNING, without the `STAGE6` prefix.
   - Nothing changes when there is no failure.

## 5. Independent review
Due before commit.

## 6. Qualification
No Reduced Manual run: the changes are on failure paths only, covered end to end through `Coordinator`. The soak
harness merges stderr, and its failure count reads only the contract line (NC6 shows the count is protected).
