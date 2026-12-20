# Independent review: CP8 RC-2 (render-proof scratch folder leak)

**Verdict: ACCEPT.** No blocking findings. Four non-blocking notes follow. None of them needs a code change before the commit.

## Scope
- Patch `S/cp8/c5l/RC2/patch-a0e684815.patch`, sha256 1eaf5319c42e0924674024f8aa024442a2bfb719b0bd63170c80d6d3031e324a (checked). Base a0e684815.
- Files: `tools/translations/render_acknowledgement.py` (+27/−4) and `tests/translations/test_render_proof_scratch.py` (new, 3 tests).

## Method
I worked in a reviewer worktree, `S/cp8/review-rc2-d1/rc2` (a0e684815 + patch), with `TMPDIR=S/cp8/review-rc2-d1/tmp-rc2`. I ran every check myself and did not reuse the author's `controls.py`.

I read the following code:
- `common/scratch.py` in full: `OwnedScratch`, `discard_abandoned_scratch`, `_remove_owner_last`.
- `run_sphinx`.
- `launcher._run_render_process`.
- The proof-directory writers in `i18n_shards._start_render`/`_finish_render` and `prewarmed_sphinx`.
- Every user of `OwnedScratch` and `discard_abandoned_scratch` (serving, watcher, static assets, index_builder, shared_assets).
- The RC-2 architecture and pre-commit records.

## Checks

### Owner and liveness rules: the existing L3 owner, no new mechanism
- `run_sphinx` (render_acknowledgement.py:117) creates the folder with `common.scratch.OwnedScratch`. The sweep (render_acknowledgement.py:58-68) is a direct call of `discard_abandoned_scratch`.
- The patch adds no new lock, sweeper rule, flock call or persisted format. It uses the same ownership proof (private folder of this user plus a regular owner file opened `O_NOFOLLOW`) and the same liveness proof (a non-blocking flock succeeds) as serving, Find snapshots, static assets and index stages.
- **Process-id reuse:** liveness is the flock on an open file description, not a process id, so a reused pid cannot keep a dead folder alive or expose a live one.
- **Folder created between listing and removal:** the sweeper cannot open the owner file before it exists. If it locks the owner file before the creator does, `OwnedScratch.__init__` sees `_is_same_file` fail and retries with a new folder. The sweeper also re-checks `(st_dev, st_ino)` of both the folder and the owner file under the lock. `tests/test_common_scratch.py` covers these races, and it passes in my focused run.
- **Folders without an owner file are never touched:** `os.open(... O_NOFOLLOW)` fails and the sweeper continues. The new test pins this with its legacy folder, and my control N6 confirms the test kills a sweep that removes ownerless folders.
- **Sweep timing:** the sweep runs before the first render (line 111, before the attempt loop) and is cached with `functools.cache`.
- **Fork and spawn:** I checked both empirically (`tools/` probe):
  - A forked child inherits the populated cache and does not sweep again. This is correct, because the sweep is only cleanup.
  - A spawned process has a fresh cache and sweeps once.
  - A child forked while the parent holds an `OwnedScratch` inherits the lock's open file description. The folder was kept while that child lived and swept after it exited. This is the conservative direction.

### Exception fidelity and cleanup
- On success, exception and KeyboardInterrupt, `OwnedScratch.__exit__` → `cleanup()` removes the folder and then closes the descriptor in `finally`.
- On KeyboardInterrupt during `run`, `_run_render_process`'s `finally` kills the process group first (returncode is still None), so the workers are gone before the folder goes.
- `cleanup` uses `rmtree(ignore_errors=True)`. The old `TemporaryDirectory` cleanup could raise from `__exit__` and mask the render's own exception, so this is an improvement in fidelity.
- Creation errors (`OSError`) propagate exactly as `mkdtemp` did before.
- The sweep never raises for removal failures (it logs at INFO), so it cannot fail a render's start.

### Permissions and durability
- The folder is 0700 (`mkdtemp`), the same as before. The owner file uses `LOCK_FILE_MODE`.
- Proofs are ephemeral and were never synced; that has not changed.
- Nothing lists the proof folder's entries: I grepped `iterdir`, `listdir`, `scandir` and `glob` over `tools/translations` and `build_files/extensions`. The added `.serving-owner` file therefore cannot be mistaken for a proof.

### Tests and negative controls
- New tests: 3 passed.
- Focused run: 195 passed, exit 0, in 271 s. It covered architecture, the new tests, `test_render_acknowledgement_native`, `test_common_scratch`, `test_mihr_reconciliation_native`, `test_mihr_multidoc_native` and `test_mihr_authoritative_faults`. Output: `S/cp8/review-rc2-d1/rc2-focused.txt`.
- My own mutants (`S/cp8/review-rc2-d1/tools/rc2_mutants.py`, output `rc2-controls.txt`) were all killed:

| Control | Mutation | Result |
|---|---|---|
| N1 | `TemporaryDirectory` restored | killed, 1 failed |
| N2 | sweep call removed | killed, 1 failed |
| N3 | `@cache` removed | killed, 3 failed. The failure is the missing `cache_clear` attribute: the author's N3 variant, which stubs `cache_clear`, kills it through the once-per-process assertion. |
| N4 | sweep ignores the lock (rmtree every owned folder) | killed, 2 failed |
| N5 | owner lock released (`LOCK_UN`) after creation | killed, 1 failed |
| N6 (extra) | sweep also removes ownerless folders | killed, 1 failed |

### Count
`pytest --collect-only` gives 1694 at base a0e684815 and 1697 with the patch: +3, which matches the claim.

## Findings

**RC2-1 · non-blocking (note) · render_acknowledgement.py:113-120 `run_sphinx` / launcher.py:233 `_run_render_process`**
- **What differs:** the proof folder's lock is held only by the coordinator. The Sphinx child gets no `pass_fds=(scratch.owner,)`, unlike serving and static assets, which pass the owner descriptor to their children.
- **Why the orphan case is realistic:** `_run_render_process` starts the child with `start_new_session=True`. If the coordinator is SIGKILLed, the child (and its parallel workers) keep running in their own session.
- **Failure scenario:** any process that starts its first translated render afterwards sweeps the orphan's folder. The orphan's next proof write (`write_ticket`, `record_page_writes`, the retired-proof `touch`, `MultiDocumentProof` files) fails with FileNotFoundError, and the orphan render fails.
- **Effect:** the documented reasoning holds. Only the dead coordinator would have acknowledged, so nothing is acknowledged and the generation stays pending. No writer recreates the folder with `parents=True` (checked), so no unowned folder can reappear.
- **Possible hardening:** pass `scratch.owner` to `launcher.run` through `pass_fds`. It is not possible for the prewarmed runner (an already-running process), which is why I accept the single rule as written.

**RC2-2 · non-blocking (note) · render_acknowledgement.py:58-68 `discard_abandoned_render_proofs`**
- **What it does:** the cache key ignores `tempfile.gettempdir()`. A process whose `TMPDIR` changes after its first render (in practice only tests) does not sweep the new directory.
- **Failure scenario:** none in production. The tests clear the cache in `private_temp`.

**RC2-3 · non-blocking (note) · the existing native render tests**
- **What happens:** tests such as `test_render_acknowledgement_native` call `run_sphinx` without `private_temp`. A test session therefore sweeps the real `$TMPDIR/manual-render-proof-*` folders whose lock is free.
- **Effect:** those folders are abandoned by definition, and legacy ownerless folders are untouched, so this is the production rule. The pre-commit record says so (§3a.4).
- **Record gap:** the "Full suite: see `full.txt`" line in `pre-commit-review.md` names a file that is not in `tests/project_files/c5-rc2/`. Add it, or correct the line.

**RC2-4 · non-blocking (note) · test_render_proof_scratch.py:52-58**
- The test class borrows methods from two other test classes by assignment (`setUp = base.NativeIdentityTests.setUp`, …). This is the existing pattern of the native tests, but a renamed helper in those classes breaks this file at import.

**Retirement (code-retirement §3a):**
- Removed: the `TemporaryDirectory` import and the inline prefix literal. No alias.
- Leftover proof folders from before this change have no owner file. They stay under the 04:05 quarantine procedure (architecture review Q2), and this is correctly not done by code.
- No `RETIRED_SYMBOLS` entry is needed: no named symbol was retired.
