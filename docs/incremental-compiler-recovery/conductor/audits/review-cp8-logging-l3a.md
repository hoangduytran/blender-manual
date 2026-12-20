# Independent review: CP8 C5 logging L3a (common.scratch → Sphinx-namespace WARNING records)

```
Scope:    uncommitted L3a = $S/cp8/logimpl/L3/L3a/patch.patch (2 files, +64/−11) on 06bb78140
          The mirror tests/project_files/c5-logging/L3/L3a/ is byte-identical to the masters (all 14 files).
          The applied --name-status equals files.txt.
Verdict:  ACCEPT, with one condition recorded for L3c-2 (S1) and one record fix (S2). Nothing is blocking.
Reviewer: independent lane (cp8 l3a-review), 2026-12-20 07:25–07:40
```

## Method
- **Worktrees.** Disposable detached worktrees of 06bb78140: `$S/cp8/l3a-review/wt` (with
  `git apply --index patch.patch`) and `$S/cp8/l3a-review/base`.
- **What I read.** The full patch; `L3/architecture-review.md`, including its L3a section and risks; the L3a
  `pre-commit-review.md` and `negative-controls.txt`; and the L3c plan (`tests/project_files/c5-l3c/architecture-review.md`
  §3, §4 and §8) for L3c-2.
- **What I ran.**
  - The full suite and the architecture report, base and L3a.
  - `check_prints` with absolute paths, base and L3a. pyflakes.
  - My own reruns of NC1–NC5 and 3 extra mutants.
  - A test-order reproduction of the `WARNING: ` prefix.
  - A real sphinx-build probe of a build-finished caller under `-W`.
  - An import-cost measurement.
- **Where the outputs are.** All under `$S/cp8/l3a-review/`: `full-run.txt`, `arch-report-{base,wt}.txt`,
  `check_prints-{base,wt}.txt`, `nc-reviewer.out`, and `probe/` (with `proj/bf_ext.py`).

## The six points

### 1. The Sphinx-namespace choice: correct
- `sphinx_side_modules` contains `common.scratch`. Its shortest path from `conf` is
  `conf -> resources.prepared_tree -> common.scratch`.
- The Sphinx-side modules that import it directly are `livehtml.serving`, `resources.images`,
  `resources.prepared_tree` and `translations.mihr_repository`.
- Under LR-1 and the Conductor's R1 dual-use rule, it must therefore use `sphinx.util.logging.getLogger`.
  NC3 (a stdlib logger) fails check i.
- Because L2's R1 fix gives `sphinx.common` the project level, the records reach the owner's stderr handler in
  configured processes. They are WARNING, so they show with or without BF_VERBOSE.

### 2. Callers and `-W`: safe today; **L3c-2 would turn a cleanup report into a `-W` failure** (S1)
**Today's callers of `discard_abandoned_scratch`, traced through their call sites:**

| Caller | Process |
|---|---|
| `resources.sphinx_static_assets.prepare_actual:496` | the launcher (`managed_command.run_managed`), watcher (`watcher.py:1426`) or static CLI parent. Never the `--worker` that holds the `warningiserror=True` application |
| `livehtml.serving._cleanup_abandoned_snapshots:266` | `ServingState.__init__`, constructed only in `serve_docs.py:1731` |
| `livehtml.watcher:1403` | the launcher/run_live process |

- None of these processes ever creates a Sphinx application in-process.
- `grep` for `Sphinx(` and `build_main(` in tools/ finds only the prewarmed renderer (`prewarmed_sphinx.py:612, 928`)
  and the static `--worker` (`sphinx_static_assets.py:336`). Neither calls the sweep.
- So no record can meet `-W` today.

**L3c-2, as planned in `c5-l3c/architecture-review.md`:**
- §3 puts the sweep at the start of `index_builder.write_index`, which runs inside Sphinx through
  `search_index_builder`.
- §4 puts it at the start of `shared_assets._sync_shared_theme_static`, called from `on_build_finished`.

**Probe** (`probe/`, Sphinx 9.1.0). A `build-finished` handler runs the L3a sweep on a folder whose removal fails:

| Flags | Exit code | What is shown |
|---|---|---|
| none | 0 | both records, as Sphinx warnings with the traceback |
| `-W` | **1** | `build finished with problems, 2 warnings (with warnings treated as errors)` |

So, with L3a as written, L3c-2 would make an un-removable leftover fail a `-W` build: CI, a check build, or any
`warningiserror` application. A folder kept for the next sweep is not a defect of the build.

**Proposal, for the Conductor to decide before L3c-2 lands.** Report a kept folder at **INFO**: both records, with the
per-folder one keeping `exc_info`. Then:
- it never meets `-W`;
- in configured processes it is still visible at the default level, because `sphinx.common` is at INFO;
- inside Sphinx it is visible at default verbosity, and hidden only under `-q`;
- the traceback is kept.

The alternative is to keep WARNING and move the in-Sphinx sweeps out of Sphinx (into the parent process, before the
build). That is not possible for legacy unmanaged `sphinx-build` runs.

L3a may stay at WARNING until then, since no caller is inside Sphinx. But the L3 risk L3-R2 and the pre-commit §4.4
should state this constraint explicitly as a precondition of L3c-2 (S2).

### 3. The test fix (raw `msg % args`): justified, and it does not weaken the test
- **Reproduced** (one process, no randomisation): `tests/incremental/test_tracked_documents.py` and then the scratch
  test.
  - With the patch's assertion: 16 passed.
  - With `getMessage()` instead, alone: it passes.
  - With `getMessage()`, after the Sphinx test: it fails, matching the first failure in `full-run0-failed.txt`.
- **Cause:** a finished Sphinx application leaves its record translator on the `sphinx` logger tree, and it
  prefixes `WARNING: `.
- **The test still asserts:**
  - the exact level of both records;
  - the folder in the first record's message;
  - `PermissionError` as `exc_info`;
  - the exact summary text;
  - the sweep result and the kept folder.
- **The new subprocess test** checks the configured-process format end to end: `LOG_FORMAT` and the logger name,
  the traceback, and an empty stdout.
- The leak is test-order state of the V4 family. Restoring the `sphinx` logger state belongs in L3b's fixture, as
  planned.

### 4. Negative controls: 5 of 5, rerun by me (`nc-reviewer.out`)
The mutations were the same as the author's, each restored after the run.

| Control | Result |
|---|---|
| NC1, a bare print | 2 failed |
| NC2, no `exc_info` | 2 failed |
| NC3, a stdlib logger | `test_i_logging` failed |
| NC4, DEBUG | 2 failed |
| NC5, the summary dropped | 2 failed |

My extra mutants:
- ERROR level: 2 failed.
- The sweep re-raises instead of keeping the folder: 2 failed.
- `exc_info=True` in place of `exc_info=exc` survives. That is an equivalent mutant, because the call is inside the
  `except`.

### 5. Suite, architecture report and check_prints
- **Full suite** (your exact command, repo root): **1554 passed, 2 skipped; 1556 collected**, as expected (315 s, 07:27–07:33). The 2 skips are the known ones.
- **Architecture report:** base and L3a both have 131 modules, 446 runtime edges, the same two SCCs and 0 PROBLEM
  lines. The only difference is two lock-line numbers in `common.scratch` (86→91, 210→215).
- **check_prints**, `.cursor` checker with absolute paths:

| Tree | Errors | Warnings | Legitimate |
|---|---|---|---|
| base | 70 | 87 | 172 |
| L3a | 70 | 85 | 172 |

  - The only difference is the two removed `tools/common/scratch.py` "print to stderr in a library module" WARNs.
    Nothing is added.
  - The author's 66/95/171 comes from another invocation; the delta of −2 WARN agrees.
- **pyflakes** is clean on both changed files.

### 6. The seven §3a fields: accurate
Introduced, Superseded, Removed, Temporary (none), Permanent coverage (yes; the configured-process path is added)
and Duplication (none) are all correct.

The Remains/risk wording should add:
- the L3c-2 `-W` precondition (S1);
- the new import cost (N1).

## Findings
- **S1 · should-fix, before L3c-2; not a blocker for L3a.** `common/scratch.py::discard_abandoned_scratch`. A WARNING
  emitted inside a Sphinx build fails `-W` (probe: rc 1). The L3c-2 sweeps in `index_builder.write_index` and
  `shared_assets._sync_shared_theme_static` would run there. Decide the level before L3c-2: INFO is recommended, as
  above.
- **S2 · should-fix, records.** Pre-commit §4.4 and L3-R2 say "no caller in Sphinx today". Add that L3c-2 is the
  declared dependent that would put one there, and record S1's decision as its precondition.
- **N1 · note: the new import cost.** `common.scratch` now imports `sphinx.util.logging` at module level.
  - It pulls in about 15 sphinx and docutils modules.
  - `-X importtime` cumulative for `common.scratch`: about 25 ms on base against about 55 ms with L3a (3 runs).
  - `livehtml.watcher` and `translations.mihr_repository` now load Sphinx at import, which they did not on base.
  - This is acceptable: the same processes use Sphinx later anyway, and `common.po_catalog` already depends on it.
    The pre-commit record says "adds no new kind of dependency"; it should also say that it adds this import cost.
- **N2 · note: check_prints gives the wrong advice for this module.** Its WARN message on `common/scratch.py`
  recommended `logging.getLogger(__name__)`, which LR-1 forbids for this Sphinx-side module. check_prints derives
  the Sphinx side only one import level deep, so it does not know that `common.scratch` is Sphinx-side. Check i is
  the authority here. Consider deriving check_prints' Sphinx side from the same closure.

## Verdict
**ACCEPT.** Before L3c-2 lands, decide S1 and record it (S2) in the L3 risks and pre-commit §4.4. No code change to
L3a is required.
