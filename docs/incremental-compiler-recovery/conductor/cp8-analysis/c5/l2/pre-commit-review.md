# CP8 C5 L2 — benchmark root: pre-commit review

Base: 70e7c3016 (HEAD at the time of the run). The checkout also holds L1 (uncommitted, under independent
review); L2 touches none of L1's files. Architecture review: `architecture-review.md` (written before the code).

## Files (explicit paths)

`files.txt`: `tests/manual_warm_benchmark.py`, `tests/test_manual_warm_benchmark.py`, `tests/README-warm-benchmark.md`.
No production file changed.

## §2 addition inventory

| Kind | Item | Why necessary | Why existing code cannot provide it |
|---|---|---|---|
| Constant | `BENCHMARK_ROOT_MARKER` (`.manual-warm-benchmark-root`) | the owner requires a root "created and marked by the benchmark" | `.resource-only-v1` is written by every launcher build, so it cannot tell a benchmark root from `build-managed` |
| Constant | `BENCHMARK_ROOT_PREFIX` (`warm-benchmark-`) | name of the root created when none is given | — |
| Constant | `GROUP_POLL_SECONDS` | named poll interval | — |
| Function | `benchmark_root(repo, name)` | create-and-mark or claim an owned root; refuse anything else | creation and validation reuse `prepared_tree.marked_root`; the ownership check reuses `generated_assets.is_marked_dir`; no existing function decides benchmark ownership |
| Function | `remove_benchmark_root(root, watcher)` | the required conservative cleanup | no function removes a managed root; reuses `prepared_tree.lock` (the one root-lock implementation) for liveness |
| Function | `stop_process_group(process, timeout)` | found by the SIGTERM qualification: an interrupted cold build left an orphaned launcher child holding the session lock, so cleanup (correctly) kept the root | `subprocess.run` kills only the direct child; `maintenance_interrupt.cleanup` and similar helpers kill a group without waiting for its members and live in other tools |
| Method | `Benchmark.cold_build()` | a new root is cold and `preflight()` refuses cold roots by design | `warm_start()`'s one-shot asserts the warm path and has a timeout |
| Function | `arguments()` | the parser, so its defaults are testable (no real-root default) | — (moved out of `main`, not a wrapper) |
| CLI | `--keep-root`; `--build-root` default `None` | warm series; no real-root default | — |
| Persisted | marker JSON (checkout, created, pid) | ownership | benchmark-only; no production reader |
| Internal dependency | test → `resources.prepared_tree`, `resources.generated_assets`, `resources.resource_names` | reuse the owners | direction allowed (tests → production); no production import changed; SCC count unchanged |
| Switch | none | | |

## §3a code-retirement assessment

```
Introduced:   benchmark-owned roots (marker, create/claim, conservative removal), process-group stop of an
              interrupted cold build, --keep-root; 8 permanent tests.
Superseded:   the real-root default --build-root build-managed (FS-1/FS-3 source), and the main()-local
              "root.parent != repo" check (now in benchmark_root).
Removed:      default='build-managed'; README instructions that ran the benchmark in build-managed / author-preview.
Remains, and why: Benchmark class unchanged for its other callers (manual_livehtml_lifecycle.py,
              manual_livehtml_browser.py, reviewer-pack bench/grouped-mode.py and benchmark_state.py), which run in
              disposable checkouts marked .manual-browser-fixture or on author-preview of a disposable checkout;
              README line 109 (`make local liveall BUILDDIR=author-preview`) is a manual LiveHTML example, not the
              benchmark.
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes; existing 13 safety tests unchanged and passing.
Unnecessary complexity or duplication: none found; stop_process_group is benchmark-local (other tools' kill
              helpers have different contracts), noted for C6 test-tooling consolidation.
```

## §4 validation

- Focused: `tests/test_manual_warm_benchmark.py` 21 passed (8 new in `BenchmarkRootTests`);
  `translations/test_prewarmed_sphinx.py` (imports the module) passed; the module also runs under plain
  `unittest` without conftest (as the README's ZIP does): 20/20 then, now 21.
- Static: pyflakes clean on both Python files.
- Negative controls, disposable detached worktree `$S/cp8/c5l/L2/negwt` (70e7c3016 + patch; removed after),
  `negative-controls.txt`: M1 unmarked existing root accepted → KILLED (3); M2 cleanup ignores locks → KILLED;
  M3 default back to build-managed → KILLED; M4 cleanup ignores a running watcher → KILLED; M5 cleanup ignores
  ownership → KILLED; M6 interruption signals only the leader → KILLED (first version of the test SURVIVED
  because it signalled before the shell forked its member; fixed with a readiness file, then KILLED).
- End-to-end lifecycle on a disposable Reduced Manual clone (`$S/cp8/c5l/L2/rm`, APFS clone of
  blender-manual-test; Git persistence unset). The Reduced Manual has no velocity page, so `preflight()` always
  stops with "Missing warm en Manual artifacts" after the cold build; the root lifecycle is what is qualified:
  | Run | Outcome |
  |---|---|
  | normal (`run1`): create, mark, cold build, preflight fails | root removed (`benchmark root cleanup` PASS) |
  | SIGTERM during the cold build, before the group stop (`term`) | root KEPT: orphaned launcher child held the session lock (cleanup reported why) → led to `stop_process_group` |
  | SIGTERM during the cold build, after the fix (`term2`) | group stopped, root removed, no process left |
  | SIGKILL during the cold build (`kill`) | root left, orphaned build keeps running (own group) |
  | restart on the same name while the orphan runs (`kill-restart1`) | refused ("already owns this root"), root kept (lock held) |
  | restart after the orphan ended (`kill-restart2`) | owned root reused, removed at the end |
  | reuse of the leftover `term` root (`term-reuse`) | owned root reused, removed |
  | a `build-managed` named root (unit test with a real-root layout) | refused before writing; nothing in the root or downloads changed |
  The clone's top level is unchanged after all runs (`ls -a` identical to the source).
- Full suite: `full.txt` (covers the checkout, i.e. L1 + L2 together).

## §5 independent review

Not required by the skill's list (test tooling, no production, persistence-format, concurrency or recovery
change in production). The Conductor may still ask for one.

## Notes for L3 (not done here)

- `/tmp/manual-view-*` is `watcher.py:1407` `TemporaryDirectory(prefix='manual-view-', dir='/tmp')`, removed by the
  watcher's `ExitStack` on a normal exit only; a SIGKILL (or an unhandled SIGTERM) of a synchronized watcher
  leaves it with its `control` socket. Counts before/after this suite: see `manual-view-before.txt` /
  `manual-view-after.txt`.
