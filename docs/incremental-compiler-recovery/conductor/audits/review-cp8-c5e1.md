# Independent review: CP8 C5e-1 (the 14-module knot dissolved; one pid parse, R71-1)

```
Scope:    $S/cp8/c5l/C5e1/patch.patch (sha256 cc29b2bf1dcc4ad4…, written on f4d9e815c), applied with --3way (clean)
          on 60780cfae (origin 0639a9e6f + L3c-2) in the disposable worktree $S/cp8/c5e1-review/wt;
          base worktree $S/cp8/c5e1-review/base at 60780cfae for comparisons. Both are removed afterwards.
          13 files: common/durability.py, common/scratch.py, incremental_build/document_removals.py,
          ext i18n_shards.py, serve_docs.py, translations/{mihr_repository, prewarmed_sphinx, smart_mo_compile}.py,
          tests/architecture/test_architecture.py and four test files.
Method:   - read the whole diff and the records (architecture review written before the code, pre-commit
            review, commit message, negative-controls.txt);
          - compared the moved functions by AST (docstrings excluded);
          - ran the architecture report on base and patch, and computed every CEILINGS collection and the
            RETIRED floor from the module;
          - ran my own mutants Y1–Y8 (focused files, tree restored from the index after each);
          - timed the architecture analysis, interleaving base and patch;
          - ran the full suite twice: once gated by hand, then through $S/cp8/run-suite.sh (auditor R74-1).
Standards: architecture.mdc, development-discipline.mdc; skills independent-review, code-retirement,
          pre-commit-review §2/§3a.
Verdict:  ACCEPT AFTER FIXES (one should-fix, S1; no blocking finding)
```

## Findings

**Should-fix**

- **S1 · `serve_docs`: R71-1's single pid parse is not complete.**
  - `parse_process_id`'s docstring says it is "The one parse of a process id recorded in a name or a file
    (serve_docs reload markers, …)". `serve_docs` still parses a pid in two other places:
    - `_reload_listener` (serve_docs.py ≈1404): `pid = int(marker.read_text(encoding=MARKER_ENCODING))`.
      This is the same reload-marker file that `discard_stale_reload_markers` now reads through
      `parse_process_id`. `int()` accepts `' 12 '`, `'+12'`, `'1_2'` and `'١٢'`, so the two readers of one
      file disagree.
      - The risk is low: the pid must also be in the lsof listener list before a `SIGHUP` is sent.
    - `_find_pids` (≈1366): `[int(p) for p in r.stdout.split() if p.isdigit()]` on lsof output.
      - A non-ASCII digit passes `isdigit()`, then `int()` raises (for `'²'`).
      - The broad `except Exception` then turns this into "no listener", so `_wait_for_port_release` would
        report the port free. lsof never prints such text, so this is theoretical.
  - Fix: route both through `parse_process_id`. For `_find_pids`, skip the entries that return `None`. The
    marker is written by `_write_reload_marker` as ASCII `str(pid)`, so nothing valid changes. Alternatively,
    narrow the docstring's claim and record the two as out of scope. Since auditor R71-1 asked for one parse,
    routing both through it is the better choice.

**Notes**

- **N1 · The `'\u0663'` stage case is real, but it discriminates only on a host where process 3 does not
  exist.**
  - The old `_stage_owner_alive` read ARABIC-INDIC THREE as pid 3.
  - Here `os.kill(3, 0)` gives `ProcessLookupError`, so the old code would remove the stage. My mutant **Y1b**
    (`isdigit()` kept, `'²'` filtered) is KILLED by that assertion on this Mac.
  - On a host where pid 3 exists (often a kernel thread on Linux), the old code would keep the stage too, and
    the stage test would not catch the regression.
  - The host-independent guard is `test_a_process_id_is_ascii_digits_within_pid_t` (`'\u0663'` → `None`),
    so coverage is sufficient.
  - The `'²'` case is real on every host: the old code raised `ValueError` from `int('²')` and stopped the
    sweep.
- **N2 · Four test files still import `MIHR_DURABLE_RENDER` through `translations.render_acknowledgement`:**
  - `test_mihr_authoritative_faults.py`;
  - `test_mihr_multidoc_native.py`;
  - `test_mihr_one_document_native.py`;
  - `test_mihr_reconciliation_native.py`.

  The forwarding check covers `tools/` only, and `render_acknowledgement` uses the name itself, so this is no
  violation. Pointing the tests at the owner (`mihr_reconciliation`) would finish the move.
- **N3 · `document_removals` keeps its existing `print("MANAGED retired documents …")`** (line 248). This
  predates C5e-1. Now that the module has a Sphinx logger, the logging lane may want to look at it.
- **N4 · Records:** `architecture-review.md` still says "floor 51 → 52". The commit message and the
  pre-commit review correctly say 51 → 53, after R71-1 was folded in.
- **N5 · A full-suite failure, investigated:** `ArchitectureTests.test_runs_quickly` measured 5.80 s against a
  5.0 s limit.
  - My first run started inside the load gate (`{4.97 9.82 17.28}`). Other agents' work then pushed the
    5-minute load to 60.16 by the end.
  - The patch does not change the analysis algorithm. Interleaved timing of the analysis at the same hour
    gave 0.99, 0.99 and 0.97 s on base, and 0.98, 0.97 and 0.97 s on the patch (n = 3 each).
  - It is a timing test under load, not a regression. The clean serialised re-run is recorded below.

## 1. Moved bodies and durability semantics

- **AST comparison** (docstrings excluded):

  | Moved function | Result |
  |---|---|
  | `safe_parts` (document_removals → durability) | identical |
  | `unlink_artifact` (document_removals → durability) | identical |
  | `_output_version` (i18n_shards → document_removals) | identical |
  | `serve_docs._process_id` → `scratch.parse_process_id` | identical |
  | `_record_page_writes` → `record_page_writes` | identical apart from one name: the `logger` → `_logger` call |

- **The changed logger.** Both are Sphinx loggers (`i18n_shards` uses `from sphinx.util import logging`). The
  line stays at INFO with the same text; only the logger name changes, from `sphinx.i18n_shards` to
  `sphinx.incremental_build.document_removals`.
- **Durability semantics are unchanged:**
  - `O_NOFOLLOW | O_DIRECTORY` descriptor walk;
  - the `S_ISREG` check with `follow_symlinks=False`;
  - `os.unlink(dir_fd=)`, then `sync_directory(fd)`, which is the same function and is now module-local;
  - `FileNotFoundError` → `False`;
  - both messages byte-identical.
- `durability` imports `stat` and `PurePosixPath`. `document_removals`' local `stat = path.stat()` in
  `_output_version` no longer shadows a module import, because `import stat` left that module.
- `smart_mo_compile` uses its existing top-level `from common import durability`, and its function-level import
  is gone.
- **Mutants:**

  | Mutant | Result |
  |---|---|
  | Y3 no directory sync | KILLED by the new `test_a_removal_syncs_the_directory_it_unlinks_from` |
  | Y4 `O_NOFOLLOW` dropped from the walk | KILLED by `test_symlink_ancestor_and_traversal_are_refused` |

## 2. `document_removals` and check i

- `sphinx_side_modules` derives the Sphinx side from the import graph. `document_removals` is imported by
  extensions (`i18n_shards`, the lifecycle listeners), so it is Sphinx-side.
- My mutant **Y8** (stdlib `logging.getLogger`) is KILLED by `test_i_logging`, plus three logging negative
  controls.
- Its only logger call is `_logger.info(...)`. There is no warning or error record, so nothing can fail `-W`.
  The pre-existing `print` (N3) is not a log record.

## 3. Cycle, baselines and planted edges

- **Architecture report:**

  | Tree | Modules | Runtime edges | Top-level edges | Runtime SCCs | Private uses |
  |---|---|---|---|---|---|
  | base 60780cfae | 131 | 454 | 352 | [2, 14] | 27 (22 names) |
  | patch | 131 | 454 | 353 | **[2]** | 25 (21 names) |

  - The two runtime edges removed are `document_removals → i18n_shards` and
    `smart_mo_compile → document_removals`. Two are added: `i18n_shards → document_removals` and
    `prewarmed_sphinx → mihr_reconciliation`; the second is top-level, hence the +1.
  - `mihr_reconciliation` imports only `common.constants`, `compiler_keys` and `mihr_keys`, so the new
    top-level edge is light and points downward.
  - The other line changes in the report are lock line numbers that shifted.
  - **The 14-module knot is gone.**
- **Baselines are exact.** Computed from the module: every `CEILINGS` entry equals its collection's size, and
  `len(RETIRED_SYMBOLS) == RETIRED_SYMBOLS_FLOOR == 53` (51 on base).
  - The two feedback entries removed along with the cycle entries, `mihr_multi_render → livehtml.serving` and
    `managed_sphinx_hook → tracked_documents`, are now ordinary edges that close no cycle.
  - The layer violation `mihr_multi_render → livehtml.serving` is still listed in `LAYER_BASELINE` for C5e-2,
    so nothing is left loose.
- **Planted back edges.** Each one undoes one move, as a function-level import:
  - `document_removals → i18n_shards` closes a cycle through `i18n_shards → document_removals`;
  - `smart_mo_compile → document_removals` closes one through
    `document_removals → managed_sphinx_hook → tracked_documents → warm_start → smart_mo_compile`.

  Both must report "Unlisted runtime import cycle", and both pass in `NegativeControls`.
- **The old plant had to go.** The old "New import inside a cycle" plant (`document_removals` top-level
  importing `smart_mo_compile`) closes no cycle any more, so it would no longer test anything. The two back
  edges are the meaningful replacement: they prove each move is what keeps the knot open.
- **Forwarding.** My mutant **Y6** (`prewarmed_sphinx` importing `MIHR_DURABLE_RENDER` from
  `render_acknowledgement` again) is KILLED by `test_a_no_unjustified_cycles`.

## 4. `parse_process_id`

- **serve_docs behaviour is exact:** the body is AST-identical to `_process_id`, and `_PID_MAX` moved with it.
- **The stage tests are real:**
  - `'²'`: the old code raised `ValueError`, so the sweep stopped. This is host-independent.
  - `'\u0663'`: real on this host (N1).
  - My mutant **Y1** (the old `isdigit()`/`int()`) is KILLED, and so is **Y1b**.
- **The `mihr_repository` survivor is truly equivalent.**
  - The index-copy regex captures only `[0-9]+` (ASCII). On such strings, `int()` and `parse_process_id` agree
    except for 0 and values above `2**31 − 1`.
  - For those, `process_exists` (since PE-1) returns `True` (`pid <= 0`, and `OverflowError` caught), so the
    copy is kept. `parse_process_id` returns `None`, so it is kept too.
  - Leading zeros give the same integer either way.
  - My mutant **Y2** (`int()`) survives, as the record says.

## 5. Code retirement

- **Nothing left behind in tools/ or build_files/:**
  - no remaining definition or call of `_record_page_writes` or `_process_id`;
  - no alias, forwarding function or two-spelling fallback (`_I18N_SHARDS_MODULE` is gone);
  - no unused import; pyflakes was clean on the 13 files, per the record, and I spot-checked: the
    `i18n_shards` constants and `_output_version` were removed with their only user.
- **RETIRED entries:**
  - `'_record_page_writes'` (unqualified) blocks the old private name anywhere;
  - `'serve_docs::_process_id'` is qualified to its module.
  - My mutant **Y7** (an `_process_id` wrapper back in serve_docs) is KILLED by `test_h_retired_symbols`.
  - The floor is raised with the two entries.
- **§3a:** all seven fields are present and accurate, apart from S1's limit on "one parse" and N4.

## 6. Controls and mutants

- **Author's controls** (`negative-controls.txt`): C1–C5 and P1, P2 and P4 are recorded KILLED. P3 is recorded
  as an equivalent survivor; I confirm it (Y2). I did not re-run `controls.py` (§24.1); I ran my own:

  | Mutant | Result | Killed by |
  |---|---|---|
  | Y1 stage parse back to `isdigit`/`int` | KILLED | |
  | Y1b ARABIC-INDIC case alone | KILLED | |
  | Y2 `mihr_repository` `int()` | survives | equivalent |
  | Y3 no directory sync | KILLED | |
  | Y4 links followed | KILLED | |
  | Y6 forwarding back | KILLED | |
  | Y7 retired name back | KILLED | |
  | Y8 stdlib logger | KILLED | check i |

- My first batch had a broken backup step in zsh. I discarded its results, restored the tree from the index
  (`git checkout --` on the patched files, which leaves `git diff` empty), and re-ran every mutant with a
  restore after each.

## 7. Full suite

- **First run** (by hand, started at load `{4.97 9.82 17.28}`, 10:18:09):
  - 1643 passed, 1 failed (`test_runs_quickly`, 5.80 s against 5.0 s), 2 skipped, exit 1;
  - the load at the end, 10:26:56, was `{58.37 60.16 42.34}`;
  - investigated in N5.
- **Collected:** 1646. That is 1640 on 60780cfae plus C5e-1's net +6: +1 directory-sync test, +12
  parse cases, −7 cases moved out of the reload test. This matches the record's arithmetic.
- **Serialised run** (`run-suite.sh`, auditor R74-1): see below.
- **Serialised run** (`$S/cp8/run-suite.sh`, shared lock, HEAD 60780cfae plus the patch):
  - **1644 passed, 2 skipped** (the integration matrix and the re-wrap index case), 50 subtests, exit 0, 194 s;
  - **1646 collected**;
  - load at the start `10:40 … 4.79 7.88 18.94` (5-minute 7.88); at the end `10:43 … 5.61 6.87 16.24`;
  - `test_runs_quickly` passed, which confirms N5;
  - output in `$S/cp8/c5e1-review/full-serial.txt`.

## Verdict

**ACCEPT AFTER FIXES.**
- The architecture change is correct: the 14-module knot is gone, the baselines are exact, the moves are
  identical, and the retirement is complete.
- Fix S1 by routing `_reload_listener` and `_find_pids` through `parse_process_id` (or narrow its documented
  claim). The fix needs a check of the diff and a focused test, not a new review.
- N2 and N4 are record and test hygiene.
