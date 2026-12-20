# CP8 C5 L2 — benchmark root: architecture review (written before the code)

Base: ecf66bb89 with the L1 patch uncommitted in the checkout (L2 touches none of L1's files).
Owner decisions: 01:00 (filesystem consolidation), 02:03 §3 ("manual_warm_benchmark.py must not default to real
roots; use explicitly owned disposable roots"); Conductor 02:15 (FS-1, FS-3 traced to the default
`--build-root build-managed`).

## Problem

`tests/manual_warm_benchmark.py` defaults to `--build-root build-managed`, the owner's real managed root. Run
with that default it wrote `.manual-warm-benchmark.lock` (FS-3) into the real root and started `liveall` there,
whose `serve_docs` left `.serve_docs_reload.<port>` markers (FS-1). Nothing it creates is ever removed.

Required: no default to a real root; the benchmark runs only on a root it created and marked itself, and a
conservative `cleanup()` removes that root when nothing uses it. Done when: the parser has no real-root default;
an existing root without the benchmark's ownership marker is refused before anything is written into it; a new
root is created and marked; cleanup removes an owned, idle root and keeps (and reports) one that is not owned,
is linked, or is in use; tests with negative controls prove each refusal.

## Existing implementation(s) found

- Managed-root creation and validation: `resources.prepared_tree.managed_root` / `marked_root` (validates the
  path against the layout: direct child, no dot or link steps, no protected tree; creates the root and the
  managed marker `.resource-only-v1`). **Reused** to create the root; no second validator.
- Ownership-marker check: `resources.generated_assets.is_marked_dir` (real directory + regular, non-linked
  marker). **Reused.**
- Root locks: `resources.prepared_tree.lock` (the one lock implementation, `O_NOFOLLOW`, nonblocking mode) with
  `SESSION_LOCK` (`.stage6-session.lock`, one build or live session per root) and `LOCK_FILENAME` (`.lock`, the
  build lock). **Reused** for the liveness check before deletion.
- Disposable-checkout guards in sibling tools: `manual_livehtml_lifecycle.py`/`manual_livehtml_browser.py`
  require a checkout marked `.manual-browser-fixture` (their default root `author-preview` is inside a
  disposable checkout); `--fixture` here requires `.manual-acceptance-fixture`. Neither owns a build root; no
  existing "benchmark-owned root" concept exists (searched tests/, tests/conductor/, tools/).
- Watcher process: `Benchmark.proc` (the `liveall` child the benchmark starts; `Benchmark.stop()` stops it).

## Authoritative owner

The benchmark's own `main()` (test tooling) owns its root's lifecycle: two module functions in
`tests/manual_warm_benchmark.py`, `benchmark_root(repo, name)` (create/claim) and `remove_benchmark_root(root,
proc)` (cleanup). Root creation and locking stay with `resources.prepared_tree` (production), which the
benchmark calls; production code does not learn about the benchmark (rule 11).

## Callers / consumers

| Consumer | Kind | Effect |
|---|---|---|
| `tests/manual_warm_benchmark.py main()` | CLI | `--build-root` default removed (None → new `warm-benchmark-<timestamp>` root); `--keep-root` added |
| `Benchmark` class | imported by `manual_livehtml_lifecycle.py`, `manual_livehtml_browser.py`, reviewer-pack `bench/grouped-mode.py`, `bench/benchmark_state.py` | unchanged (they pass their own root inside disposable checkouts) |
| `tests/test_manual_warm_benchmark.py` | unit tests (collected by pytest, testpaths=tests) | new tests added |
| `tests/README-warm-benchmark.md` | docs naming `build-managed` and `author-preview` | updated |
| Sphinx hooks, Makefile, shell | none run the benchmark (grep `manual_warm_benchmark`: only the files above, docs and audits) | — |
| Dynamic imports | `translations/test_prewarmed_sphinx.py:176` imports the module for `MihrOutcome` counting | import-time behaviour unchanged |

New imports (test code → production, allowed direction): `resources.prepared_tree` (`marked_root`, `lock`),
`resources.generated_assets` (`is_marked_dir`), `resources.resource_names` (`SESSION_LOCK`, `LOCK_FILENAME`).
No production import changes; SCC count unchanged.

## Persisted format change

New marker file `.manual-warm-benchmark-root` inside roots the benchmark creates (JSON: checkout, creation time,
creating PID; informational, ownership is presence + regularity). Owned by the benchmark; read only by the
benchmark. No production reader or writer. Lifecycle: created with the root, removed with it.

## Concurrency / recovery impact

- Creation: the root must not exist (`lexists`), then `marked_root` creates it; the ownership marker is written
  with `O_EXCL` (`'x'`), so a concurrent creator fails rather than sharing it.
- Cleanup decides by ownership plus liveness, never by name or age: owned (regular marker in a real directory,
  root a direct child of the checkout, not a link); the watcher the benchmark started has exited; the session
  lock and the build lock are both taken exclusively without waiting (a live build or LiveHTML session on that
  root keeps it). The tree is deleted while both locks are held.
- Interruption: SIGTERM/SIGINT reach `main()`'s existing `finally` (signals mapped to `KeyboardInterrupt`), so
  cleanup runs after `job.stop()`. SIGKILL leaves the owned root; the next run refuses to reuse it only if it is
  not owned — an owned leftover can be reused with `--build-root <name>` and is removed by that run (no age or
  name sweep; L3's sweeper is the place for abandoned state, not this tool).
- Private MIHR Git: if the environment enables it, refs for the benchmark root's build key remain in the
  installation's repository after the root is removed (historical pins are never deleted; documented).

## Configuration

No `BF_*` switch. CLI: `--build-root` keeps its name, loses its real-root default; `--keep-root` (new) keeps an
owned root for a warm series. A first run on a new root makes one ordinary managed build to warm it (Reduced
Manual in a fixture checkout; on a Full Manual checkout this is a Full Manual build, which needs the owner's
approval — documented in the README).

## New concepts and why each is necessary

- `BENCHMARK_ROOT_MARKER` + `benchmark_root()`: the owner requires a root "created and marked by the
  benchmark"; the managed marker `.resource-only-v1` is written by every launcher build, so it cannot tell a
  benchmark root from the real `build-managed`.
- `remove_benchmark_root()`: the required conservative cleanup; no existing function removes a managed root.
- `Benchmark.cold_build()`: a new root has no warm artifacts and `preflight()` refuses a cold root by design;
  one ordinary launcher build warms it (same command and options as `warm_start`'s one-shot, no timeout because a
  cold build is not a timed case).
- `--keep-root`: needed for warm series (a cold build per run would make the warm benchmark unusable).

## Tests

Existing: `tests/test_manual_warm_benchmark.py` (safety of source edits, PO patches, reports); nothing covers the
root. To add (`BenchmarkRootTests`): no real-root default in the parser; an existing unmarked root (named
`build-managed`) is refused with nothing written into it; linked and nested names refused; a new root is created
with both markers; an owned root is reused; cleanup removes an owned idle root; cleanup keeps it when the session
lock is held, when the build lock is held, when the watcher is alive, when the marker is a link, and when the
root is not owned. Negative controls (disposable worktree): drop the ownership check in `benchmark_root`; drop
the lock/liveness checks in cleanup; restore `default='build-managed'`.

## Blockers

None. L2 needs none of L1's files.
