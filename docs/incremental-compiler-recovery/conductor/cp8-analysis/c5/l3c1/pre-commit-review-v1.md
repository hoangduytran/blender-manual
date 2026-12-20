# CP8 C5 L3c-1: stale `.serve_docs_reload.<port>` markers: pre-commit review

- **Base:** 06bb78140 (logging L2 1fd939fc7, recorded). Worktree `L3c/wt`, uncommitted.
- **Patch:** `patch.patch` (sha256 35d1e1b528dbcc3e, the new test file included) and `files.txt`.
- **Architecture review:** `../architecture-review.md` §2, written before code; the split is in §9 and its
  revision, and the implementation note in §10.

## Files

- `tools/serve_docs.py`:
  - `_RELOAD_MARKER_NAME`, `_write_reload_marker` and `discard_stale_reload_markers`;
  - the sweep runs at listener start, and both in-place marker writes now go through `_write_reload_marker`;
  - imports of `stat`, `common.durability.replace_file`/`OPEN_FILE_MODE` and `common.scratch.process_exists`.
- `tests/search/test_reload_marker_lifecycle.py` (new): T1–T6, 9 test cases.

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Function | `discard_stale_reload_markers(directory)` | FS-1: the marker owner removes markers of dead listeners | no owner removed them; liveness reuses `common.scratch.process_exists` (the "file whose name or content records the process" proof) |
| Function | `_write_reload_marker(marker)` | atomic publication with the writer id in the staged name | a thin call of `replace_file`; the two writes shared it |
| Constant | `_RELOAD_MARKER_NAME` | the names the sweep owns (marker, staged write) | the existing `RELOAD_MARKER_PREFIX` alone also matches unrelated names |
| Edges | `serve_docs` → `common.durability`, `common.scratch` | reuse of the owners | downward; no cycle; SCCs unchanged |
| Tests | T1–T6 | permanent coverage of each branch | — |

There is no new module, class, check, switch, lock, file format, persisted file, or `RENAMES`/`LOCKS` entry. The
write is a durable `replace_file`, so check d/f needs no catalogue entry and no ceiling change.

## SCC table (`full.txt`, `scc-after.txt`)

| | Base 06bb78140 | After |
|---|---|---|
| Modules | 131 | 131 |
| Runtime edges | 446 | 448 (+2: the two edges above) |
| Top-level edges | 344 | 346 (+2) |
| SCCs | 2 (2 and 14 members) | the same |
| Private uses | 27 (22 names) | 27 (22 names) |
| PROBLEM lines | 0 | 0 |

`serve_docs` is not Sphinx-side (check i), so the `common.scratch` import does not bring its stderr prints into
Sphinx. Only `process_exists` is used, and it has no print.

## Tests and checks

- **Full tree** (`full.txt`): **1562 passed, 2 skipped; 1564 collected**. That is base 1555 plus the 9 new test
  cases. The 2 skips are the known ones. `test_server_shutdown` (both signals) passes unchanged.
- **Negative controls and mutants** (`controls.py`, `controls.txt`), run in a disposable worktree at 06bb78140 with
  the patch applied (since removed), `serve_docs.py` restored after each. **All 7 killed:**
  - N1, the sweep ignores liveness: T2, T5 and T6 fail.
  - N2, the sweep is not called: T1 fails.
  - N3, the marker is written in place again: T1 fails. Before T1 pinned `_write_reload_marker`, N3 survived; T1
    now asserts it.
  - N3b, the staged name has no writer id: T5 fails.
  - M1, liveness inverted: T1, T2 and T5 fail.
  - M2, an unparsable marker is removed: T3 fails.
  - M3, the identity check removed: T6 fails.
- **Q1, Reduced Manual** (`qual.py`, `qual.out`, `evidence/`), on the disposable clone `$S/cp8/c5l/L3b/rm`, whose
  tools are synced to this worktree, with a managed `build --langs en,vi` into the new `build/l3c1q` (rc 0, 25 s).
  Only the script's own processes are signalled.
  - Listener A (port 54462) published its marker. **SIGKILL** left `.serve_docs_reload.54462` = 82553.
  - Listener B (port 54463) started and **removed A's marker**. Its log: "Removed 1 stale reload marker(s) in
    …/build/l3c1q" at INFO.
  - Listener C (port 54464) started while B was alive: **B's marker was kept**, and C's was added.
  - `serve_docs --reload --port 54463` returned rc 0, "Requested server-only restart on port 54463 (PID 82571)".
    B is still alive with its marker, so the reload contract is intact.
  - B and C stopped with SIGTERM (rc 0): both markers were removed and **no marker remains**.
  - The log line names the logger `sphinx.__main__` because serve_docs runs as a script. That is the L2 logger's
    existing naming; L3c-1 does not change it.

## §3a code-retirement assessment

```
Introduced:   discard_stale_reload_markers, _write_reload_marker, _RELOAD_MARKER_NAME; two downward edges.
Superseded:   the two in-place marker writes (marker.write_text).
Removed:      both in-place writes; no parallel path is kept.
Remains, and why: the window between the identity check and the unlink is a known limitation without a lock (as
              in C5k). The marker removal on a normal stop (finally) is kept: it is the owner's own clean-up,
              and the sweep only covers a kill. L3c-2 (the search-index stage and the theme-static copy) waits
              for common.scratch to log through the Sphinx logger (decision §9).
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes; test_server_shutdown passes unchanged.
Unnecessary complexity or duplication: none; reuses replace_file and process_exists.
```

## Lane check

- `serve_docs.py` was released by logging L2 (committed). The serve_docs startup, bind and failure messages (logging
  L3) are untouched.
- The `debug_log` shim is left for logging; L3c-1 adds no `debug_log` call.
- `test_architecture.py` is untouched.

## Review

Independent review requested (lifecycle and liveness).
