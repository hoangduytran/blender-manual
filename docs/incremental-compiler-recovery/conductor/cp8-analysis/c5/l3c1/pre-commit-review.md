# CP8 C5 L3c-1: stale `.serve_docs_reload.<port>` markers: pre-commit review

- **Base:** 7d5993e13 (L5 b9ad6c901, recorded; rebased from 06bb78140, `git apply -3` clean). Worktree `L3c/wt`,
  uncommitted.
- **Patch:** `patch.patch` (sha256 8c2d193dc2821193, the new test file included) and `files.txt`: 3 files,
  `serve_docs.py` +97/−2, `common/durability.py` +5/−4, the new test file.
- **v2** applies review-l3c1 (`review-l3c1.md`: accept after fixes) R-1 to R-4 and records R-5 and R-7. v1 records
  are kept as `pre-commit-review-v1.md`, `commit-message-v1.txt`, `controls-v1.*`.
- **Architecture review:** `../architecture-review.md` §2, written before code; the split is in §9 and its
  revision, and the implementation note in §10.

## Files

- `tools/serve_docs.py`:
  - `_RELOAD_MARKER_NAME`, `_write_reload_marker` and `discard_stale_reload_markers`;
  - the sweep runs at listener start, and both in-place marker writes now go through `_write_reload_marker`;
  - imports of `stat`, `common.durability.replace_file`/`OPEN_FILE_MODE`/`TEMPORARY_SUFFIX` and
    `common.scratch.process_exists`;
  - v2 (R-1, R-2): `_process_id(text)`: a process id is ASCII digits only (no sign, whitespace or underscore) in
    `1.._PID_MAX` (`2**31 - 1`: `pid_t`, and `os.kill`'s C int). It parses both the marker content and the writer
    field of a staged name; anything else is kept and warned. The name pattern takes `[0-9]` (not `\d`, which
    matches any Unicode digit). A sign, space or underscore in a *name* never matches the pattern, so such a file
    is not a marker and is left alone silently;
  - v2 (R-4): the staged-name suffix is `durability.TEMPORARY_SUFFIX` (exactly 16 hex digits), not a copy;
  - v2 (R-7): the docstring states that liveness is this host's process table.
- `tools/common/durability.py` (v2, R-4): `_TEMPORARY_SUFFIX` renamed to the public `TEMPORARY_SUFFIX` (its two
  internal uses updated) so the format has one owner; no behaviour change.
- `tests/search/test_reload_marker_lifecycle.py` (new): T1–T12, 38 test cases (v1: 9). v2 adds:
  - T7: content `9`×30, `-<dead>`, `+<dead>`, ` <dead> \n`, `<d>_<ead>`, `0`: kept and warned, each with a
    negative control (`int` parse back: removed, unreported, or the sweep raises `OverflowError`);
  - T8: a staged name with writer `0` or `9`×30: kept and warned, each with a negative control;
  - T9: a staged name with a suffix of 8 hex, 17 hex or upper-case hex is not ours (R-4);
  - T10: another user's dead marker is kept (`os.getuid` monkeypatched; R-3a);
  - T11: a resident in-place restart (`_ReloadServer` once, `resident=True`) republishes through
    `_write_reload_marker` (R-3b);
  - T12: `_process_id` on its own (pid_t bounds, non-ASCII digits, `²`), and a name with non-ASCII digits is
    not a marker.

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Function | `discard_stale_reload_markers(directory)` | FS-1: the marker owner removes markers of dead listeners | no owner removed them; liveness reuses `common.scratch.process_exists` (the "file whose name or content records the process" proof) |
| Function | `_write_reload_marker(marker)` | atomic publication with the writer id in the staged name | a thin call of `replace_file`; the two writes shared it |
| Constant | `_RELOAD_MARKER_NAME` | the names the sweep owns (marker, staged write) | the existing `RELOAD_MARKER_PREFIX` alone also matches unrelated names; the suffix part is `durability.TEMPORARY_SUFFIX` |
| Function | `_process_id(text)` (v2) | R-1/R-2: a strict process-id parse | `int` accepts signs, spaces, underscores and overflows `os.kill`; `process_exists` is in logging L3a's file now (follow-up below) |
| Constant | `_PID_MAX` (v2) | the upper bound of a process id | none exists in the project |
| Rename | `durability._TEMPORARY_SUFFIX` → `TEMPORARY_SUFFIX` (v2) | R-4: one owner of the staged-name format | importing the private name would add a private cross-module use (check c) |
| Edges | `serve_docs` → `common.durability`, `common.scratch` | reuse of the owners | downward; no cycle; SCCs unchanged |
| Tests | T1–T6 | permanent coverage of each branch | — |

There is no new module, class, check, switch, lock, file format, persisted file, or `RENAMES`/`LOCKS` entry. The
write is a durable `replace_file`, so check d/f needs no catalogue entry and no ceiling change.

## SCC table (`full.txt`, `scc-after.txt`)

| | Base 7d5993e13 (`scc-base-7d5993e13.txt`) | After |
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

- **Full tree** (`full.txt`, v2 on 7d5993e13): **1592 passed, 2 skipped, 48 subtests; 1594 collected**. That is
  base 1556 plus the 38 cases of the new file. The 2 skips are the known ones. `test_server_shutdown` passes
  unchanged. `pyflakes` on the three files: clean.
- **v2 controls and mutants** (`controls.py`, `controls.txt`, in `L3c/wt`, every file restored after each; run on
  the marker tests, `test_server_shutdown` and `test_durability`): **all 17 killed**: N1, N2, N3, N3b, M1–M3 as
  in v1, plus R1 (uid check removed: T10), R5 (resident restart in place: T11), P1/P2 (`int` parse of content /
  writer: T7, T8), P3 (no lower bound: T7[zero], T8[0]), P4 (no upper bound: T7[huge], T8[huge]), P5 (sign and
  spaces accepted: T7), P6 (`isascii` dropped: T12), S1 (suffix any hex length: T9), S2 (`\d` in the name: T12).
  The v1 list below is kept for history.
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
- **Q1, Reduced Manual** (v1 code; not rerun for v2, whose changes are the parse, the exact suffix and a
  constant rename, all covered by T7–T12) (`qual.py`, `qual.out`, `evidence/`), on the disposable clone `$S/cp8/c5l/L3b/rm`, whose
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
              Known limitations (review-l3c1): R-5, an lstat/read/unlink error other than FileNotFoundError
              (e.g. PermissionError in a non-writable build directory) propagates and fails the listener start,
              as the marker write that follows would fail today; R-7, liveness is this host's process table, so a
              build directory shared with listeners on another host or PID namespace is not supported (as for
              every process_exists owner). Follow-up after logging L3a lands: process_exists in common.scratch to
              return True for pid <= 0 and on OverflowError, which would also protect mihr_repository and
              prewarmed_sphinx (not edited now: L3a owns that file).
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes; test_server_shutdown passes unchanged.
Unnecessary complexity or duplication: none; reuses replace_file and process_exists. v1 duplicated the
              staged-name format as [0-9a-f]+ (review R-4); v2 uses durability.TEMPORARY_SUFFIX, its one owner.
```

## Lane check

- `serve_docs.py` was released by logging L2 (committed). The serve_docs startup, bind and failure messages (logging
  L3) are untouched.
- The `debug_log` shim is left for logging; L3c-1 adds no `debug_log` call.
- `test_architecture.py` is untouched.
- `common/durability.py` (v2): one constant renamed; C5h (later) will touch `replace_file` there. The two do not
  overlap, but they must be sequenced.
- `common/scratch.py` is not touched (logging L3a).

## Review

Independent review requested (lifecycle and liveness).
