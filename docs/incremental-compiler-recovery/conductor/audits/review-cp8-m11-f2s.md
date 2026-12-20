# Review lane: M11-F2 standalone (session lock inherited by every root-writing child)

- Patch: `S/cp8/deferred/m11-f2s/patch.patch`, sha256 `36067407ee694b77a5603ad0a8b2c0f9bbff21d0b1e29d1d98af79f46d8bc731` (verified), parent `b0ae8f1e3`.
- My worktree: `S/cp8/review-lane/f2s`, b0ae8f1e3 with the patch applied. `diff -rq` against the author's `m11-f2s/wt` for `tools/` and `tests/` shows no differences.
- All runs were one `run-locked.sh build` call each:
  - `S/cp8/review-lane/f2s-harness/controls.out`, 22:00:51–22:02:00.
  - Harness: `f2s-harness/controls.zsh`, `mutate.py`, and `race_lsof.py` (the author's `race.py` plus an `lsof` of the lock and a `ps` count after the kill).

## Verdict: ACCEPT WITH FIXES

The mechanism is correct. The race is shown on the control clone and prevented on the fixed one, and R106-6 recovery holds on both.

One writer is still outside the lock: the one-shot `serve` HTTP server (B1). Requirement 2, "every root-writing child inherits the lock or is shown not to write", is therefore not met, and the patch's docstring states the opposite. Three test gaps let real regressions pass (S1–S3).

## 1. Race re-run on the kept clones

Sync was checked first:
- `rm-base` tools equal `base-wt` (d97a5c820). `git diff d97a5c820 b0ae8f1e3 -- tools build_files` is empty, so the control base is equivalent to the parent.
- `rm-fix` `tools/` and `build_files/` equal my worktree.

| | base (control) | fix |
|---|---|---|
| launcher rc | -9 | -9 |
| render alive after kill | yes | yes |
| probe after kill acquired | **true** | **false** |
| second session rc / refused | 0 / no | 1 / "Another integrated build/live session is active" |
| render still alive after second | yes | yes |
| render's first write after second started | yes (`race_shown`) | — (`race_prevented`) |
| probe after render exit | acquired | acquired |
| lock holders after kill (`lsof`) | none | render main (pid 16899) and its forked `-j` reader (16900, pgid 16899), nothing else |
| R106-6: false acknowledgement | false | false |
| R106-6: next one-shot | rc 0, page has edit, receipt not pending (rendered 4552) | same |
| R106-6: restore one-shot | rc 0, page clean, not pending (4553) | same |
| vi PO restored | yes | yes |

This matches the author's `run4.out`. The hold landed in a forked Sphinx `-j` reader worker on both sides. With the fix, both the worker and its parent hold the lock, and it is released once the group exits.

## 2. Spawn paths, `pass_fds` and `close_fds` (static)

- **`lock()`** (`prepared_tree.py:336`) opens with `os.open`, which is non-inheritable (O_CLOEXEC). Every `subprocess` call uses the default `close_fds=True`. Only a child named with `pass_fds` receives the descriptor.
- **Managed one-shot children:**
  - MO compile: `run_writer` (`managed_command.py:112`) inherits.
  - Render: `run_sphinx(..., run_writer)`, `_run_render_process` with `start_new_session=True`, inherits.
  - Compiled search index (`:121` → `launcher.py:403`) inherits.
  - `search-index` command (`:94`) inherits.
  - `smart_mo_compile.py` and `index_builder.py` start no children.
  - Preparation's native worker (`sphinx_static_assets.py:416`) inherits only its scratch owner lock and writes scratch, not the root. It is shown not to write the root.
- **Server:** see B1.
- **Live (`run_live`):** unchanged by the patch. It still uses `pass_fds=descriptors` for every child, and for the server only when synchronized (`watcher.py:1595`).

## 3. Descriptor hygiene

- Sphinx 9.1 parallel workers use `multiprocessing.get_context('fork')`, so they inherit the descriptor. That is intended: they write the root. They are in the render's own process group, and `lsof` shows exactly those two processes.
- No long-lived process holds the lock. The server does not inherit it, by O_CLOEXEC plus `close_fds`, and mutant R4 confirms the test pins this.

## 4. `search-index` refusal and the no-root case (`rm-fix`, with a real exclusive `flock` held by my own process)

| | result |
|---|---|
| fix, lock held | rc **1**; stderr `managed build: Another integrated build/live session is active`; **0** files under `build/tests` newer than the stamp |
| base (control), lock held | rc 0; `index_builder` ran; **3** files written while another session held the lock |
| fix, no root (`--build-root build/f2s-review-noroot`) | rc 0; "vi: no vi/ yet, skipping"; **no root created** |

## 5. Tests and NC1–NC7 genuine; my own mutants

- Baseline:
  - new file: 8 passed (verbose list in `controls.out`);
  - focused set: 72 passed;
  - `tests/livehtml/test_watcher.py`, `tests/resources`, `tests/architecture` and `tests/build_config` under `-n 4`: 377 passed, 1 skipped.
  - Collection is **1812**, and the author's parent run shows 1804.
- The author's NC1–NC7 (`run4.out`) each fail the intended test. The inherited/control parametrisation of the race test is itself a live negative control: `control-not-inherited` passes only because the lock *is* acquired.

My mutants, each run on the focused set and then restored (sha256 checked):

| mutant | result |
|---|---|
| R3 MO compile without the descriptor (`managed_command.py:112` → `launcher.run`) | killed (writing-children test) |
| R4 HTTP server given the lock (`:125` → `run_writer`) | killed (writing-children test) |
| R1 `search-index` command drops `pass_fds` (`:94`) | **survives** (S1) |
| R2 `cmd_search_index` does not forward `pass_fds` to the index builder (`launcher.py:403`) | **survives** (S1) |
| R5 the launcher's lock taken blocking (`launcher.py:636`, `nonblocking=False`) | **survives** focused and the 320-test extended suite (S3) |
| R6 a separate, unlocked open of the lock file is passed instead of the locked descriptor (`launcher.py:637`) | **survives** (S2) |

## 6. Managed and live behaviour otherwise unchanged

- `session()` was `marked_root` followed by `lock(SESSION_LOCK, nonblocking=True)`. The new code in `launcher.main` does the same for preparing commands. `session()` keeps its caller `request_stop` (`watcher.py:718`).
- `search-index` now locks an existing root. That is the intended change.
- Other one-shots (`snapshot`) are unchanged.
- The live path is untouched, and the watcher suite passes.

## Findings

### Blocking

**B1: the managed one-shot `serve` server writes the root without the lock.**
- Where: `managed_command.py:125`, with the claim at `:48`.
- `serve_argv(config)` is called without `no_search_html_rebuild`, and without the external-watch option that `run_live` passes. So `serve_docs.py:1779` starts `MultiPOWatcher(rebuild_html=True)` on `build_root`. On any PO change, and at startup when a PO is newer than its `searchindex`, it runs:
  - `index_builder --build <root>/<lang>` (`po_watcher.py:219`);
  - `smart_mo_compile` and `sphinx-build` into the root (`po_watcher.py:222`–`296`).
- It also writes reload markers in `build_dir`.
- The server runs in the launcher's process group, not its own session. It is the "plain-child" case that the new test itself treats as in scope: it survives a SIGKILL of the launcher pid alone.
- Failure scenario:
  1. `launcher serve` runs managed.
  2. The launcher pid is SIGKILLed. The lock is released, because the server has no descriptor.
  3. A new `build` or live session takes the root.
  4. The translator saves the PO, and the orphan server's watcher runs `sphinx-build` and `index_builder` into the same root concurrently with the new session.
  5. Result: interleaved outputs, and the receipt/page mismatch M11-F2 exists to prevent.
- Before the patch this was the same (pre-existing). Now the patch's docstring asserts "writes nothing", and requirement 2 is not met.
- Fix, one of:
  - (a) pass the lock to the one-shot server, `run_writer(..., check=False)`. A restart is then refused while an orphan server lives, which is correct since it writes. Mutant R4's expectation in the test changes accordingly.
  - (b) make the one-shot server non-writing (`no_search_html_rebuild`, external watch, as `run_live`). This is a behaviour change for `serve`.
  - (c) the auditor explicitly accepts it as a documented residual, and the docstring is corrected.

### Should-fix

**S1: the `search-index` command path's forwarding is not pinned (R1, R2 survive).**
- Where: `test_session_lock_inheritance.py:130`. The stub replaces `cmd_search_index`, so `launcher.cmd_search_index`'s own forwarding (`launcher.py:403`) is never exercised. The writing-children test covers only `build` and `serve`, never the `search-index` branch (`managed_command.py:94`).
- Failure scenario: a refactor drops either `pass_fds`. Every test still passes, and an index builder orphaned by a killed `search-index` launcher writes `searchindex` into a root another session has just taken.
- Fix:
  - add `_one_shot('search-index', …)`, expecting `[('search-index', (7,))]`;
  - add a direct test of `cmd_search_index(cfg, pass_fds=(7,))` with `launcher.run` patched.

**S2: the descriptor's identity is pinned by inode, not by open file description (R6 survives).**
- Where: `test_session_lock_inheritance.py:157`, `:178`. `same file` compares `st_ino`, and `held` probes from outside while the launcher holds the lock. A fresh `os.open` of the same file passes both, yet it carries no `flock`.
- Failure scenario: `pass_fds=(os.open(root/SESSION_LOCK, …),)`, or any re-open such as a "safe" duplicate made by path. The children inherit an unlocked description, the launcher's SIGKILL frees the lock, and the race returns with every unit test green. Only the real-clone race would show it.
- Fix: in `one_shot`, try `fcntl.flock(pass_fds[0], LOCK_EX | LOCK_NB)`.
  - On the locked description this succeeds, because it is the same description.
  - On a separate open it raises `BlockingIOError`.
  - Assert success. An `F_GETPATH` check is not enough.

**S3: `nonblocking=True` at the launcher is not pinned (R5 survives 320 tests).**
- Where: `launcher.py:636`. The refusal used to come from `session()`. It is now inlined, and nothing tests that a held root refuses at once.
- Failure scenario: with a blocking lock, a second one-shot started while a live session or an orphan render holds the root waits silently. With a live session, that may be forever. It does not fail with "Another integrated build/live session is active". My `search-index` control shows the refusal works today, but no test keeps it.
- Fix: a `_main` test with the lock pre-held by the test, expecting `LauncherExit.FAILED` and the message, with a timeout.

### Non-blocking

- **N1:** "marked_root + nonblocking SESSION_LOCK" now exists in three places:
  - `prepared_tree.session` (`:365`);
  - `watcher.run_live` (`:1357`);
  - `launcher.main` (`:628`–`637`).

  `session()` could yield `(root, descriptor)` so that there is one source of truth. That is architecture §single implementation; it was the reason `session()` existed.
- **N2:** for `search-index`, the `root.is_dir()` check runs before the lock is taken (`launcher.py:634`). A root created by another session in between makes the command run unlocked. The window is tiny and `cmd_search_index` skips languages without output, so the practical risk is low.
- **N3 (pre-existing, in-process):** `run_managed` calls `config.publish_client_documents()` (`managed_command.py:61`) for `snapshot` too, which takes no lock. This is outside M11-F2's orphan scope; I note it for the lock inventory.
- **N4:** `rm-base` runs d97a5c820, not b0ae8f1e3. I verified the `tools/` and `build_files/` diff between them is empty, so the control is valid. The record should say so.

---

## r2: re-verification (B1 by ruling (a), S1–S3, N1 required, N2)

- Patch: `deferred/m11-f2s/patch.patch`, sha256 `9af0df65b1bdf3e551eac8571146f120d464bddd27a972d7362819102e0e8160` (verified), parent `b0ae8f1e3`.
- My worktree: `S/cp8/review-lane/f2s2`. `diff -rq` against the author's `wt` for `tools/` and `tests/` shows no differences, and `rm-fix` is in sync with it.
- Everything ran in one `run-locked.sh build` call: `S/cp8/review-lane/f2s2-harness/controls.out`, 22:50:35–22:54:39.
  - Harness files: `controls.zsh`, `mutate.py`, `holders_probe.py`.
  - The render race used my `race_lsof.py`; the server race used the author's `race_serve.py`, read only.
- Scope update: the auditor ruled that the serve_docs-children residual is F2 and blocking, to be fixed in r3. Item 5 is checked here only for "r2 does not make it harder".

### Verdict r2: ACCEPT (for r2's scope; the r3 residual is pending)

B1 (by ruling (a)), S1, S2, S3 and N1 are closed. N2 is partly closed, as declared.

### 1. Races on the kept clones, with R106-6

| | render race base | render race fix | server race base | server race fix | **server race NC8 (fix with the server not given the descriptor, on `rm-fix`)** |
|---|---|---|---|---|---|
| launcher rc | -9 | -9 | -9 | -9 | -9 |
| orphan alive after kill | yes | yes | yes | yes | yes |
| probe after kill acquired | true | **false** | true | **false** | **true** |
| second session | rc 0 | rc 1, refusal | rc 0 | rc 1, refusal | **rc 0** |
| refusal names the holder | — | sphinx-build pids | — | serve_docs pid 36624 (`refusal_names_a_server_pid`) | — |
| orphan wrote while a new holder had the root | yes (`race_shown`) | no (`race_prevented`) | **yes** | no | **yes (`race_shown`)** |
| R106-6 (next rc 0, edit rendered, not pending; restore clean) | recovered | recovered | recovered | recovered | recovered |

- The render-race `lsof` after the kill on the fix shows exactly the render main process and its forked `-j` reader. On the base it shows none.
- **NC8 on the real clone:** I edited `rm-fix/tools/resources/managed_command.py` (`run_writer` → `launcher.run` for the server) and restored it afterwards. `cmp` with my worktree confirms it is identical again. The vi PO was restored and the `locale` link removed after every run.
- NC8 reproduces the base behaviour exactly. The server's descriptor is what prevents the race, not something else in r2.

### 2. Holder listing (`prepared_tree.lock_holders`, `:353`): my probe, `holders_probe.py`

| case | result |
|---|---|
| lock free | acquired, `lsof` not run |
| holder plus its forked child (two processes share the description) | both listed with pid and command; refusal in 0.18 s; `kill` advice names both |
| holder's parent killed, forked child still holding | only the child listed (correct after the lock moves) |
| the refusing process itself | not listed (`- {os.getpid()}`; mutant Q1 is killed by the refusal test) |
| `lsof` missing | still refused: "its holder could not be listed", 0.0 s |
| `lsof` hangs (a fake that sleeps 60 s) | refused after **10.0 s**, "could not be listed" |
| `ps` hangs for each of 2 holders | refused after **20.25 s**, holders listed with command `?` |
| an unrelated process with the lock file merely open (no `flock`) | **listed as a holder, and included in "kill …"** |

The listing cannot hang without bound and never changes the outcome. It does not list the refusing process. Several holders are handled.

### 3. Single owner (N1)

- The session lock is now taken in one place: `prepared_tree.session` (`:420`). `grep SESSION_LOCK` and `grep session(` over `tools/` find only these callers:
  - `launcher.py:628`;
  - `watcher.py:718` (`request_stop`);
  - `watcher.py:1356` (`run_live`);
  - `prepared_tree.py:702`;
  - `sphinx_static_assets.py:518`.
- No other `lock(..., nonblocking=True)` and no raw `.stage6-session.lock` remain.
- `request_stop` is unchanged in behaviour:

| managed `stop` | base | fix |
|---|---|---|
| marked scratch root, free | "No Stage 6 live session running", rc 0 | same |
| marked scratch root, held by my process, no control directory | "managed live: Active session is not a Stage 6 watcher", rc 1, 0.17 s | same, rc 1, 0.31 s (the extra time is `lsof`, whose message `request_stop` discards) |

### 4. `restart-server` and `stop`

- `restart-server` on a free port gives identical output on base and fix ("Port 59997 has no reload-capable server…", rc 1). Its code (`launcher.py:609`–`618`) is outside the diff.
- A reloading listener re-`exec`s (`serve_docs.py:1520`, `os.execv`). The descriptor stays inheritable there, because `pass_fds` sets it inheritable in the child, so the lock survives a reload.
- I did not run the legacy `launcher stop`, because it kills listeners on configured ports and could hit other lanes' servers. It is outside the diff.

### 5. serve_docs children (settled as F2 blocking for r3): r2 does not make it harder

- serve_docs receives the descriptor as inheritable. Its `po_watcher` children (`po_watcher.py:219`, `:296`, `subprocess.run` with the default `close_fds=True`) do not inherit it: confirmed statically.
- To fix it in r3, serve_docs needs the descriptor number (an option or environment variable from `run_writer`'s caller) and must forward `pass_fds` to those calls.
- r2 makes this no harder:
  - `session()` yields the descriptor;
  - `run_writer` is the single hand-off point;
  - `execv` keeps it;
  - `lock_holders` will list those children automatically once they inherit it.

### 6. Tests, NC, my mutants

- Baseline:
  - new file: 15 passed;
  - focused set: 85 passed;
  - `tests/livehtml`, `tests/resources`, `tests/architecture` and `tests/build_config` under `-n 4`: 520 passed, 1 skipped;
  - collection **1819**.

| my mutant | result |
|---|---|
| Q1 the refusing process is not excluded from the holders | killed (refusal test) |
| Q2 `lsof` never found (no holders ever) | killed |
| Q3 no "kill …" advice | killed |
| Q5 `create=False` ignored (search-index would create the root) | killed |
| Q6 `session` takes the lock blocking | killed (`test_a_held_root_is_refused_at_once`, after its 30 s join) |
| Q8 server without the descriptor | killed (writing-children `[serve]`), and on the real clone above |
| Q9 search-index takes the lock but does not pass it | killed (launcher hand-over `[search-index]`) |
| Q4 the N2 re-check after the lock removed (`prepared_tree.py:421`) | **survives** (focused set, and 453 across livehtml, resources and build_config) |
| Q7 no `lsof` timeout | survives (no hang test; my probe D covers it as evidence) |

All files were restored and checked by sha256.

### 7. Restacked F1 r2 (cf6bb0ad) and warn r3 (9b312a2f)

- **F1:** the changed lines (`+`/`-`) are identical to 1f854d98. Only context and offsets differ.
- **warn:** only the two `ENSURE_ONLY` lines differ: "missing language" became "missing **translated** language" (my r3-N3).
- A stack of b0ae8f1e3 + F2s r2 + F1 + warn applies cleanly and matches the author's `m11-f1-warn/wt`. Its tests (`test_managed_command`, `test_managed_build_options`, `test_session_lock_inheritance` and `test_live_validation`) give 65 passed.

### Findings r2

**Blocking:** none in r2's scope. The serve_docs-children residual is F2 blocking by the auditor's ruling and is tracked for r3.

**Should-fix:**
- **r2-S1: the N2 re-check is not pinned (Q4 survives).**
  - Where: `prepared_tree.py:421`.
  - Failure scenario: a refactor drops the `managed_root` call after the lock. A root unmarked or replaced by a link between the check and the lock is then written by the one-shot, and no test fails.
  - Fix: a test that unmarks the root between `managed_root` and `lock` (for example by patching `lock` to remove the marker on entry) and expects `ValueError`.

**Non-blocking:**
- **r2-N1: the listing names openers, not lock holders.**
  - Where: `prepared_tree.py:353`–`375`. `lsof -t` lists every process with the file open. My probe shows a process that merely opened the lock file, without locking it, listed as a holder and included in the "kill" advice.
  - Today nothing else opens it except a concurrent contender in the instant before its own refusal (and harness probes).
  - Suggestion: word it as "processes with the lock file open", or drop pids whose open is not the locking description. macOS `lsof` cannot show `flock` ownership, so the wording is the practical fix.
- **r2-N2: worst-case latency grows with the number of holders.** It is 10 s plus 10 s per holder (my probe E: 20.25 s for two). One `ps -o pid=,command= -p <pid,pid,…>` call would cap the total at 20 s.
- **r2-N3: the refusal prints each holder's full command line.** Multi-line `python -c` bodies appear as `\012` runs, making it long. Consider truncating each command, for example to 200 characters.
- **r2-N4:** `request_stop` now pays for an `lsof` query whose message it discards (about 0.14 s). This is harmless.

---

## r3: incremental re-verification (shortened at the coordinator's request: credit emergency)

- Patch sha256 `e0676142…` (verified). My worktree `review-lane/f2s3` matches the author's wt.
- The run is `review-lane/f2s3-harness/controls.out`, one `run-locked.sh build` call starting 23:21:47.
- **Verdict r3: ACCEPT.** Managed-root exclusivity holds, including the server's own rebuild children.

**Evidence (my runs):**
- Collection is 1826. The new tests give 22 passed; the focused set 230; livehtml, resources, architecture, build_config and search under `-n 4` give 665 passed, 1 skipped.
- Server-kill race (SIGKILL of the server pid during a held `smart_mo_compile`):

| side | second session | result | R106-6 |
|---|---|---|---|
| r2 control on `rm-base` | rc 0 | the child wrote while the new holder had the root (`race_shown`) | recovered |
| fix | rc 1 | refusal names the child pid, `race_prevented` | recovered |
| real-clone negative control: `rm-fix` with serve_docs `writer_fds=()` | rc 0 | `race_shown` | recovered |

  After the negative control, `rm-fix` was restored and `cmp` confirms it.
- **dev/ino guard:** U1 (identity ignored) and U2 (re-opening the lock) are killed. A stale, foreign or closed number gives `()`, which the unit test covers.
- **execv probe:** a descriptor inherited through `pass_fds` stays open across `os.execv`; one not passed is closed. Reload, however, applies only to `--no-search-html-rebuild` servers (live), not to the one-shot `serve`.
- **No leak to non-writers:** serve_docs starts subprocesses only through `po_watcher` (now with `pass_fds`) and `lsof` (`close_fds`). The search pool uses the default start method (spawn on macOS), so it does not inherit the lock.
- **Unmanaged path unchanged:** there is no variable, so `inherited_session_lock` returns `()` and `subprocess.run(..., pass_fds=())` equals the default. The unmanaged po_watcher test case passes.
- **Live-kill mechanism, from the code:** prewarmed workers share a socketpair with their owner.
  - During a render, `_wait_with_owner` (`prewarmed_sphinx.py:185`) `select`s on it every 25 ms. The owner's death closes its end, the socket becomes readable (EOF), and the worker sends `killpg(SIGTERM)` to its own group, then SIGKILL after 0.5 s.
  - An idle worker ends on EOF at `for request in stream`.
  - This is a kernel EOF, not timing luck. It works the same whether the launcher pid or its group is killed, because the socket ends are CLOEXEC and held only by the owner.
  - My pid-only live-kill run was still running when this was written. The author's group-kill evidence (`run7.out`) is reused.
- **r2 items:** S1 (U11 killed), N1 wording (U10 killed), N3 truncation (U8 killed) and N2 (a single deadline) are all closed.

**Should-fix (non-blocking):**
1. **U12 survives the unit suite.** No unit test covers serve_docs `main` passing `writer_fds=inherited_session_lock(...)` (`serve_docs.py:1808`); only the real-clone control catches it. Add a test of the `main` wiring.
2. **`report-switches.md` updates the wrong section.** `BF_SESSION_LOCK_FD` was added to sections 1 and 2, which are the historical analysis at b78a2c8f8 ("kept as history"), with the count changed 12→13. Section 5.2, "Switch inventory now", still lists 11 internal-protocol names without it, and its totals ("Of the 38 switches the branch added, 23 remain") are not updated. Move the entry to 5.2 and revert sections 1 and 2.
3. U7 (inode-only comparison) and U9 (no overall deadline) survive. Both are low risk.

**r3 addendum (the run finished, 23:31):**
- **Live kill, group and pid-only, on base and fix:**
  - workers exit 0.19–0.36 s after the kill;
  - the lock is held while they live;
  - nothing is written to the root after the kill;
  - the lock is free after they exit;
  - recovery build rc 0, and the catalogues are pristine.
- Killing only the launcher pid behaves like a group kill. This confirms the socket end-of-file mechanism.
- **Serve fd probe (managed `serve`, `rm-fix`):** the lock is held only by the launcher and serve_docs, even after a search query has started 9 search-pool workers. There is no leak to non-writers. After `killpg`, nothing holds it.
- The verdict stays **ACCEPT**.
