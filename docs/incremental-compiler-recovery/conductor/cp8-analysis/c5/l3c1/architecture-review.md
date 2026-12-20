# CP8 C5 L3c: architecture review (written before code)

Base: `3472d419e`, worktree `$S/cp8/c5l/L3c/wt`, which is unmodified. This is a record only; no code is written.

**Lane gate.** The code for L3c waits until logging L2 is committed. Logging L2 (`$S/cp8/logimpl/L2t/patch.patch`)
changes `tools/serve_docs.py` (around line 72, and `main()` around 1465) and `tools/search/index_builder.py` (around
59 and 543). Logging owns both files until then. When L2 lands, L3c is rebased onto it and this review is rechecked
against the rebased lines (§7).

Scope: inventory rows 9 (FS-1), 35 (F-9, the `.searchindex.pkl.gz.*` part) and the non-atomic theme-static copy into
`shared/_static`. Row 44 (durable-write temps) and the other F-9 families are not in L3c.

## 1. The rule every family follows

The rule is the L3 one in `common.scratch`. A leftover is removed only by the owner that created it, and only when
both of these are proven:

- **Ownership:** this user, a real file or folder, under the owner's own prefix.
- **Liveness:** the creating process no longer runs.

Age or name alone never decides. No new sweeper, lock, database, format or framework is added. Every removal happens
at the start of the existing owner's own run, in the directory it already writes to.

The liveness proofs are the two that `common.scratch` already offers:

- **`OwnedScratch` with `discard_abandoned_scratch`** (owner-file flock): used where the leftover can be a folder.
- **`process_exists(pid)`** for a name that records its creator: used where the published name is a fixed contract
  and only a file can exist.

## 2. `.serve_docs_reload.<port>` (row 9, FS-1)

**What happens today:**

- `_serve_until_stopped` (`serve_docs.py` around 1406–1437) writes the listener PID with `marker.write_text`. The
  write is not atomic.
- The `finally` block unlinks the marker, so a SIGKILL leaves it behind.
- Ports are often ephemeral, so markers for other ports pile up (10 were found in `build-managed`).
- A stale marker does no harm to behaviour: `_reload_listener` accepts the PID only if `lsof` shows it listening on
  that port. The only cost is the leak.

**Owner:** `serve_docs`, the reload-capable live listener of that build directory. The file name
`<build_dir>/.serve_docs_reload.<port>` is a contract with `serve_docs --reload` and
`tests/manual_livehtml_browser.py`, and it is kept.

**Liveness rule:** the PID recorded in the marker.

- `process_exists(pid)` is False: the marker is removed.
- The process is alive, or cannot be probed (another user's process: `process_exists` returns True): the marker is
  kept. A reused PID can only keep a marker longer, never remove a live listener's marker.
- The content cannot be parsed as a PID: the marker is kept and reported on stderr. After the atomic-write change
  below, no live writer can leave a partial marker, so such a file is foreign or corrupt. It is not ours to judge by
  name.
- Only regular files of this user are considered. Links and other users' files are left alone.

**Where:** in the owner, `_serve_until_stopped`, immediately before it writes its own marker. The sweep looks only in
its own build directory and only at the `RELOAD_MARKER_PREFIX` family. It is a small function in `serve_docs.py` that
uses `process_exists` and the existing ownership checks. Nothing is added to `common.scratch` unless a second caller
appears.

**Atomic marker write:**

1. The marker is staged in `<build_dir>/.serve_docs_reload.<port>.<pid>.tmp`, with the PID in the name.
2. It is published with `os.replace`.
3. A staged file whose PID is dead is removed by the same sweep, again with `process_exists`.

This is the "file whose name records the process" proof that `common.scratch` already documents (English edit stages
and MIHR index copies use it). The reload client never sees a partial PID.

## 3. `.searchindex.pkl.gz.*` (row 35, F-9)

**What happens today:**

- `index_builder.write_index` (line 254) creates `NamedTemporaryFile(dir=out_path.parent, prefix=".<name>.",
  delete=False)`.
- It publishes either with `os.replace` or through the caller's `publish(tmp)`. `build_compiled_index` passes
  `guarded_publish`, which renames under `render_lock(cfg)`.
- `write_index` itself takes no lock. With background search, the temporary file is written outside the render lock,
  so a lock-based proof ("I hold the lock, so nobody else is writing") does not apply.
- A kill leaves the temporary file, and nothing removes it.

**Callers:** `build_index` (line 340, which serves `build_compiled_index` / `publish_index`), `mihr_english.py:225`,
and `build_files/extensions/search_index_builder.py:290`.

**Owner:** `write_index`, the single writer of every search-index temporary file. Fixing it once covers all three
callers.

**Liveness rule:** reuse `OwnedScratch`, as Find native snapshots (`.find-native-*`, `livehtml/serving.py:214/266`)
and the actual-static scratch (`sphinx_static_assets.py:478/495`) already do. This is the F-9 recommendation ("reuse
the `.find-native-` pattern, not a new mechanism per name").

- **Staging:** `write_index` creates `OwnedScratch(out_path.parent, SEARCH_INDEX_STAGE_PREFIX)`, where the prefix is
  a dotted constant of `index_builder`. It writes the pickle into that folder and hands the temporary file to
  `os.replace` / `publish(tmp)`. The folder is in the same directory, so publishing stays a rename on the same file
  system, and `guarded_publish` is unchanged.
- **Cleanup:** the folder is removed in the existing `finally` (`scratch.cleanup()`).
- **Sweep:** at the start of `write_index`, `discard_abandoned_scratch(out_path.parent, SEARCH_INDEX_STAGE_PREFIX)`.
  A folder is removed only if its owner lock is free, so a live background writer in another process keeps its
  folder.
- **Interface:** unchanged. `publish(tmp)` still receives a path to a durable temporary file. The `write_index`
  docstring is updated (the temporary file is now in an owned stage folder, not loose beside `out_path`).

**Existing loose `.searchindex.pkl.gz.XXXX` files** from before this change carry no owner or liveness proof. Under
"never by name alone" they are **not** removed by the new code. They are counted in the qualification (dry inventory
only), and the count is reported to the Conductor and the owner. If any are to be removed, that happens under the
owner-approved legacy quarantine procedure, not by a second permanent sweeper.

## 4. `_sync_shared_theme_static`: atomic publication into `shared/_static`

**What happens today** (`shared_assets.py:161`, called from `on_build_finished` at 782 with `shared_root/"_static"`):

- For each `html_static_path` file that differs, it calls `ensuredir`, unlinks the existing file or link, then runs
  `shutil.copy2` directly into the shared tree.
- A kill, or a concurrent language build reading the file, can see the file missing or half-written. Every language
  links to this file.

**Finding that changes the plan in the brief.** The brief proposed staging through
`prepared_tree.publication_scratch(root)`. That does not apply here:

- `shared_assets` runs only when `shared_assets_enabled` is true, which means legacy, unmanaged builds.
- `managed_sphinx_hook.scope` refuses a managed root with legacy sharing enabled. `conf.py:706/714` disables
  `shared_assets` for `shared_stage5_native` and `shared_stage5d`.
- So this code never runs inside a managed root and never holds that root's exclusive `.lock`.
- `publication_scratch` requires that lock (its docstring: "Only a holder of the root's `.lock` taken exclusively may
  call this"). Using it here would break its proof.

**Plan:** the existing `images.atomic_copy(src, dst, *, scratch)`, with its scratch folder taken from the existing
liveness owner:

- **Copy:** each refreshed file is published with `atomic_copy(src_abs, shared_file, scratch=stage.path)`.
  `atomic_copy` stages the copy, syncs its data and calls `os.replace`, so readers see the old file or the new one,
  never a partial one.
- **Stage:** `stage = OwnedScratch(shared_root, SHARED_THEME_STAGE_PREFIX)`, where the prefix is a dotted constant of
  `shared_assets`. It is created once per `_sync_shared_theme_static` call and cleaned up in `finally`.
  `shared_root` is on the same file system as `shared_root/_static`, so the publish is a rename.
- **Sweep:** at the start of the call, `discard_abandoned_scratch(shared_root, SHARED_THEME_STAGE_PREFIX)`. Legacy
  per-language builds may share `shared_root` concurrently, so liveness must be the owner lock, not "nobody else is
  here". This is the same reason the actual-static scratch uses `OwnedScratch` in the shared checkout.
- **The unlink before the copy goes away.** `os.replace` replaces a regular file or a link at `shared_file`
  atomically. A directory at that path still fails, as it does today.
- `filecmp` skip, `ensuredir`, the refreshed count and the log line are unchanged.
- **To verify before code:** that nothing in `shared_assets` treats every entry of `shared_root` as a configured
  subdir. Today only `shared_assets_subdirs` entries are walked (`_dedup_subdir`), so a dotted stage folder beside
  them is not published. A test pins this (§6, T8).

No new mechanism: `atomic_copy`, `OwnedScratch` and `discard_abandoned_scratch` are all existing and already used
together.

## 5. Ownership and lanes

| File | Owner today | L3c change |
|---|---|---|
| `tools/serve_docs.py` | logging lane until logging L2 is committed | §2 marker sweep and atomic write |
| `tools/search/index_builder.py` | logging lane until logging L2 is committed | §3 owned stage and sweep |
| `build_files/extensions/shared_assets.py` | C5 | §4 atomic publication |
| `tests/architecture/test_architecture.py` | C5 | none expected; recheck `DIRECTORY_SYNCS` and the `atomic_copy` caller checks |
| inventory docs (rows 9, 35, FS-1, F-9) | C5 | marked resolved for these families |

No dependency edge is added that crosses a layer:

- `serve_docs` and `index_builder` already import from `common`.
- `shared_assets` gains imports of `common.scratch` and `resources.images`. Before writing code, I will check that the
  extension's `sys.path` setup already reaches `tools/`, and that check c (layering) allows `build_files/extensions`
  → `resources`. If it does not, I will stop and report rather than move `atomic_copy`.

## 6. Tests (permanent) and negative controls

**`tests/search/test_serving_generation.py`, or a new `tests/search/test_reload_marker_lifecycle.py`** (marker, §2):

- **T1:** a marker whose PID is dead (a reaped child's PID) is removed when the next listener starts; the new
  listener's own marker is written.
- **T2:** a marker whose PID is alive (the test process) is kept.
- **T3:** an unparsable marker is kept and reported.
- **T4:** a link named like a marker is left alone.
- **T5:** a dead-PID staged `.tmp` is removed, a live one is kept, and the published marker never holds a partial
  PID (the write goes through `os.replace`).

**`tests/search/test_resident_index.py`, or a new `test_index_stage_lifecycle.py`** (search index, §3):

- **T6:**
  - a stage folder abandoned by a killed writer (a subprocess killed with SIGKILL after the stage is created) is
    removed by the next `write_index`;
  - a stage folder held by a live writer (a subprocess holding the owner lock) is kept;
  - an earlier loose `.searchindex.pkl.gz.XXXX` file is kept (no proof);
  - `publish(tmp)` still receives a durable file, and the rename happens on the same file system.

**`tests/assets/test_shared_assets.py`** (theme static, §4; extends the tests around lines 223–269):

- **T7:** a copy killed partway through (`shutil.copy2` patched to raise after a partial write) leaves the previous
  `shared/_static` file byte-identical, and no partial file is in `_static`.
- **T8:** an abandoned stage folder in `shared_root` is removed by the next sync; a live one is kept; the stage folder
  is never treated as a shared subdir.
- **T9:** an existing link at `shared_file` is replaced atomically by a regular file, with no window where the file
  is missing.

**Negative controls**, each run once and recorded in `negative-controls.txt`; each must make the named test fail:

- **N1:** the marker sweep ignores liveness (it removes every marker): T2 fails.
- **N2:** the marker sweep is removed: T1 fails.
- **N3:** the marker write goes back to `write_text`: T5 fails.
- **N4:** `write_index` goes back to a loose `NamedTemporaryFile`: T6 fails.
- **N5:** the sweep uses `own_folders` without the lock test: T6's live case fails.
- **N6:** `_sync_shared_theme_static` goes back to unlink plus `copy2`: T7 and T9 fail.
- **N7:** the theme sweep is dropped: T8 fails.

**Mutants** (recorded in `mutants.txt`), one for each liveness branch:

- the `process_exists` result is inverted;
- the `PermissionError` (alive) branch is changed;
- the unparsable-content branch removes the file;
- the `discard_abandoned_scratch` call is removed in each of the two owners;
- the `scratch=` argument is passed as `out_path.parent` (staging inside the published tree).

All of them must be killed.

**Reduced Manual qualification** (a disposable clone only; Git on and Git off):

- **Q1:** SIGKILL a live listener (only a process I started), restart on another port, and confirm the dead marker is
  removed and the live one kept.
- **Q2:** SIGKILL a background search publish partway through and confirm the next publish removes the abandoned
  stage folder. Count the loose legacy temporary files and leave them.
- **Q3:** a legacy (`shared_assets_enabled`) English build with a theme CSS edit refreshes `shared/_static`
  atomically, and other languages' links still resolve.

**Overhead:** one `scandir` of the build directory per listener start, and one per index write and theme sync. This
is measured as a microbenchmark and reported separately from end-to-end save latency.

**Gates:**

- full tree, `--collect-only`, architecture `head -4`, and an SCC before/after comparison;
- the code-retirement inventory: the loose `NamedTemporaryFile` path and the unlink-then-copy path are both removed,
  with no parallel path kept;
- `pre-commit-review`;
- independent review, because the change touches concurrency and recovery.

## 7. Open points to settle before code

1. After logging L2 is committed: rebase onto it and recheck the §2 and §3 line references and the stderr
   reporting. The marker's unparsable-content report should use the logger once logging L2 provides it, not `print`.
2. Imports, checked read-only: `shared_assets` already imports `common.utils` through its `sys.path` setup (line 74),
   so `common.scratch` adds no new kind of edge. **No extension imports `resources.*` today**, so
   `shared_assets` → `resources.images` is a new edge. `resources.images` depends only on `common.*` and
   `resources.resource_names`. Before code, run check c and the SCC comparison with that edge. If check c refuses
   it, stop and report. Do not copy `atomic_copy` into the extension, which would duplicate an implementation.
3. The Conductor or the owner decides on the loose legacy `.searchindex.pkl.gz.*` files that Q2 counts: they are
   left unchanged unless the quarantine procedure covers them.

## 8. Addendum: probe of the `shared_assets` → `resources.images` edge against the Conductor's four conditions

The probe ran in a disposable worktree at `3472d419e`, since removed, with only the two import lines added (`edge-probe/probe-edge.diff`). `L3c/wt` was not changed. Outputs are in `edge-probe/`.

| Condition | Result | Evidence |
|---|---|---|
| Check c accepts the edge | **pass**: `tests/architecture/test_architecture.py` 39 passed; report has 0 `PROBLEM` lines | `arch-pytest-after.txt`, `arch-after.txt` |
| SCC report unchanged | **pass**: the same 2 SCCs (2 and 14 members); only the edge counts change, 436→438 runtime and 334→336 top-level | `arch-diff.txt` |
| No new cycle | **pass**: no new SCC, no new `PROBLEM` line | same |
| No stdlib logger or `print` in `resources.images` and its import closure | **fail**: see below | `check_prints-after.txt` |

**What the fourth condition finds:**

- The closure of `resources.images` is `common.constants`, `common.durability`, `common.utils`, `common.scratch` and
  `resources.resource_names`.
- check_prints (run with absolute paths, `--all`) finds nothing in five of them.
- `common.scratch` has two `print(..., file=sys.stderr)` calls in `discard_abandoned_scratch`, at lines 225 and 230.
  They are WARN, "print to stderr in a library module".
- After the edge, check_prints's one-level derivation counts `tools/common/scratch.py` and `tools/resources/images.py`
  as imported by `shared_assets`. The output is byte-identical before and after (332 lines; 70 errors, 87 warnings),
  because the library-stderr WARN takes precedence over the Sphinx-imported WARN.
- The plan imports `common.scratch` directly in any case (`OwnedScratch`, `discard_abandoned_scratch`). So the
  finding also applies without `resources.images`.

**Context for the decision:** the Sphinx process already loads both modules today, before the edge.
- `manual/conf.py:743` imports `resources.prepared_tree` in its setup, which imports `resources.images` and
  `common.scratch.own_folders`.
- `translations.sphinx_ui` also imports `prepared_tree`.

So the edge loads no new module into Sphinx. What it changes is that `discard_abandoned_scratch` (and its stderr
print) would run during a Sphinx build for the first time, at `build-finished`.

**Following the Conductor's instruction, L3c stops at this point.** No code is copied. Options for the Conductor and
the logging lane to decide:

- **(a)** The logging lane moves the two `common.scratch` stderr prints to a logger, with an owner rule that holds
  inside Sphinx. Then the edge passes unchanged.
- **(b)** Accept the existing prints as already loaded in the Sphinx process.
- **(c)** Defer the `_sync_shared_theme_static` part of L3c, and do only the marker and search-index families.

## 9. Decision (Conductor, after §8): option (c) now, option (a) later. L3c is split into two parts.

**L3c-1: marker and search-index families (§2, §3).**
- Starts once logging L2 is committed. Rebase onto it first, then recheck the line references in `serve_docs.py`
  and `index_builder.py`.
- Neither change adds an extension edge. `serve_docs` and `index_builder` already import `common`.
  `index_builder` is a Sphinx-side module (check_prints `SPHINX_SIDE_MODULES`), so the `common.scratch` call it gains
  (`discard_abandoned_scratch`) runs inside Sphinx through `search_index_builder`. That brings in the same two stderr
  prints as §8.
- Before code, I check with the Conductor whether L3c-1 also waits for (a), or whether `index_builder` may call
  `discard_abandoned_scratch` before (a) lands, given that `common.scratch` is already in the conf closure. **This is
  an open question; I will not decide it myself.**
- Tests: T1–T6. Negative controls: N1–N5. Mutants: those for the marker and search-index branches. Qualification:
  Q1 and Q2. Q2 counts the old loose `.searchindex.pkl.gz.*` temporaries and reports the count only. The Conductor
  adds them to the owner's later cleanup proposal with the Reduced Manual master's PKZ pairs.

**L3c-2: `_sync_shared_theme_static` (§4), deferred.**
- Waits until the logging lane has moved `common.scratch`'s two stderr prints (lines 225 and 230) to a logger.
  Because `common.scratch` is already in the conf closure through `prepared_tree`, the approved dual-use rule gives it
  the Sphinx-namespace logger.
- After that, the §8 probe is rerun. The edge must pass all four conditions: check c, the SCC report unchanged, no
  logger or `print` in the closure per check_prints, and no new cycle.
- Tests: T7–T9. Negative controls: N6 and N7. Qualification: Q3.
- The §4 design is unchanged: `atomic_copy` plus `OwnedScratch(shared_root)`, with the sweep run first.

### §9 revision (Conductor, after L5 went to review): the search-index family also waits for (a)

- **L3c-1 is the `.serve_docs_reload.<port>` markers only (§2).** `serve_docs` does not run inside Sphinx. This part
  starts once logging L2 is committed. Tests T1–T5, negative controls N1–N3, the marker mutants, qualification Q1.
- **L3c-2 is the `.searchindex.pkl.gz.*` stage (§3) and `_sync_shared_theme_static` (§4).** It starts after the
  logging lane has moved `common.scratch`'s two stderr prints to the Sphinx-namespace logger, which is option (a).
  `index_builder` runs inside Sphinx through `search_index_builder`, so its `discard_abandoned_scratch` call waits
  for the same change. Tests T6–T9, negative controls N4–N7, qualification Q2 (loose legacy temporaries are counted
  only) and Q3. The §8 probe is rerun before any code.

## 10. L3c-1 implementation note (markers only; base 06bb78140, after logging L2)

The §2 design is implemented with three refinements, none of which adds a mechanism:

1. **The marker is written by `common.durability.replace_file`**, the project's one atomic replacement, with
   `prefix=f"{marker.name}.{pid}."` and `mode=OPEN_FILE_MODE`. The staged name carries the writer's PID, as §2
   planned (`.serve_docs_reload.<port>.<pid>.<hex>`); a separate staging name is not invented.
   - The write is **durable as by default**. A non-durable `replace_file` counts as a new rename in check d/f's
     `RENAMES` catalogue and would raise its ceiling. A durable one is the owner's own path and needs no entry.
   - The cost is one data sync and one directory sync per listener start or in-place restart.
2. **A marker is removed only while its name still holds the file that was read**: the sweep compares `st_ino` and
   `st_mtime_ns` before and after reading. A new listener on that port that publishes in between (a new inode) keeps
   its marker; T6 covers this.
   - The window between that comparison and the `unlink` remains, and is recorded as a known limitation, with no
     lock added, as in C5k.
3. **An unparsable marker is reported through the L2 logging owner** (`serve_docs._logger.warning`). Removals are
   reported once at INFO. The serve_docs startup, bind and failure messages, which belong to logging L3, are
   unchanged.

**Tests:**
- T1–T5 as planned (T5 is split in two: the staged-write sweep, and publication by a rename).
- T6 (replaced since it was read) is added.
- Negative controls: N1–N3, plus N3b (a staged name without the writer id).
- Mutants: M1 (liveness inverted), M2 (an unparsable marker removed), M3 (the identity check removed).
