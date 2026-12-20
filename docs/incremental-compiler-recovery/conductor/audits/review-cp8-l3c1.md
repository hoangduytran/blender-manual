# Independent review: CP8 C5 L3c-1 (stale `.serve_docs_reload.<port>` markers)

```
Scope:    patch.patch (sha256 35d1e1b528dbcc3e974f9daf8db1cad3e3f6b145d433bff25425bf321b99d31b, verified)
          on 06bb78140; tools/serve_docs.py (M), tests/search/test_reload_marker_lifecycle.py (A).
Records:  $S/cp8/c5l/L3c/architecture-review.md §§1–3, 9, 10; L3c1/{pre-commit-review.md, controls.txt,
          qual.py, qual.out, evidence/, commit-message.txt}.
Worktree: $S/cp8/l3c1-review/wt (detached 06bb78140, patch applied with git apply --check first).
Method:   read the diff, common.durability.replace_file/_create_temporary/sync_fd/policy,
          common.scratch.process_exists, serve_docs._reload_listener/_serve_until_stopped,
          tests/manual_livehtml_browser.py marker use, check d/f RENAMES rules; my own probes
          (probe/probe.py), micro-benchmark (probe/bench.py), 9 own mutants (mutants.py, mutants.txt) in an
          isolated copy, architecture report base vs after, pyflakes, full suite from repo root.
Rules:    .cursor/rules/*.mdc, independent-review, pre-commit-review §2/§3a, robustness-guidelines.
```

## Verdict

**Accept after fixes.** No blocking finding. The design follows the L3 rule (owner-local, ownership + liveness,
no age or name-alone decision, no new mechanism), the reload contract is unchanged, and a live listener's marker
cannot be removed except in the recorded check-to-unlink window, whose effect is benign. Two should-fix items
concern robustness of the parse (a same-user foreign file can crash listener start, or be removed on a
non-PID value) and two coverage gaps on owner-rule branches. They are small and can land in this commit.

## Findings

| id | sev | where | problem | evidence |
|---|---|---|---|---|
| R-1 | **should-fix** | `serve_docs.discard_stale_reload_markers` (and `common.scratch.process_exists`) | A marker whose content, or a staged name whose writer field, is a decimal larger than a C int raises `OverflowError` from `os.kill`. It is not caught, so it propagates out of `_serve_until_stopped` and the listener fails to start. A sweep must never fail the owner's run, and the docstring promises "content not a process id → kept and reported". | `probe.py`: `'9'*30` content → `OverflowError: Python int too large to convert to C int`; `.serve_docs_reload.8001.<30 nines>.ab` → same. |
| R-2 | **should-fix** | same function, content parse | `int()` accepts values that are not process ids: `-77777`, ` +99999 \n`, `9_9999`. `os.kill(-77777, 0)` probes a **process group**; when none exists the file is removed. A foreign file is thus removed on a value that proves nothing (contrary to "legacy items with no proof are left alone"). `0` and `-1` happen to be kept (group/broadcast probe succeeds), by accident. | `probe.py`: `-77777` removed; ` +99999 \n` removed; `9_9999` removed; `0` kept. Fix for R-1 and R-2 together: accept only `content.isascii() and content.isdigit()` with `0 < pid` (and the writer field likewise), else keep and warn; or have `process_exists` return True for `pid <= 0` and on `OverflowError` (one owner, also covers `mihr_repository` and `prewarmed_sphinx`, which share the hazard; that file belongs to its lane). |
| R-3 | **should-fix** | `tests/search/test_reload_marker_lifecycle.py` | Two owner-rule branches have no test: (a) another user's marker is kept (`st_uid != os.getuid()`); (b) the resident in-place restart republishes through `_write_reload_marker`. My mutants R1 (uid check removed) and R5 (resident restart back to `write_text`) **survive** the new tests plus `test_server_shutdown`. (a) is testable without a second user by monkeypatching `serve_docs.os.getuid`; (b) by a `_StoppedServer` that raises `_ReloadServer` once with `resident=True` and a spy as in T1. | `mutants.txt` |
| R-4 | note | `_RELOAD_MARKER_NAME` | The staged-name suffix is `[0-9a-f]+`; `replace_file`'s real suffix is exactly 16 hex (`durability._TEMPORARY_SUFFIX`). The sweep owns a wider name set than its producer creates (e.g. `.serve_docs_reload.8001.<dead>.a` is removed), and the format knowledge is duplicated in two places. Liveness still gates removal, so it is not unsafe. Prefer `[0-9a-f]{16}` with a comment naming `_TEMPORARY_NAME_BYTES`, or a public pattern from `common.durability`. The §3a line "Unnecessary complexity or duplication: none" should mention it. | `probe.py`: real name `.serve_docs_reload.8001.123.777c7742f3ef034b`; short suffix removed. |
| R-5 | note | `discard_stale_reload_markers` | `lstat`/`read_text`/`unlink` errors other than `FileNotFoundError` (e.g. `PermissionError` in a non-writable build dir) propagate. Today the following marker write would fail the same way, so behaviour is not worse than before; record it, or narrow to "skip on OSError" in the same edit as R-1. | reading |
| R-6 | note | check-to-unlink window | Accepted as recorded. Reachable only when a new listener binds the **same** port (so the old one is already dead and the port free) and publishes in the microseconds between another listener's identity `lstat` and its `unlink`. Effect: that listener runs without a marker; `serve_docs --reload` exits with "no reload-capable server … left running" (`_reload_listener`), and the listener's `finally` unlink is `missing_ok`. No data loss, recovered by the next restart. POSIX has no unlink-if-inode; no lock is warranted. | `_reload_listener`, `_serve_until_stopped` |
| R-7 | note | liveness proof scope | `process_exists` is a local-host, same-PID-namespace probe. A build directory shared over NFS/SMB by listeners on two hosts, or bind-mounted into a container, would let one host remove the other's live marker. Same limitation as the existing `process_exists` owners (`mihr_repository`, `prewarmed_sphinx`); worth one sentence in the docstring. Inode stability is assumed by the identity check (true on APFS/HFS+/ext4; synthesized on exFAT/some FUSE). | reading |
| R-8 | note | durability on the start path | Cost measured (`bench.py`, n=50, internal SSD, 40 sibling markers): `standard` p50 0.167 ms / p90 0.214 ms vs `write_text` 0.087/0.153 ms; `strict` (F_FULLFSYNC) p50 11.5 ms / p90 19.9 ms / max 25 ms. Sweep of 41 live markers p50 0.95 ms, p90 2.3 ms. Once per listener start or in-place restart: acceptable. Durability buys nothing for a runtime advertisement (after power loss the listener is gone), so the only reason for `durable=True` is the catalogue rule. That reason is **correct**: check d/f counts `replace_file(durable=False)` or `sync_parent=False` as a rename to catalogue (`test_architecture.py` ~l.249–251, `_unsynced_replace` ~l.991), `RENAMES` ceiling is 24 (l.511), and a plain `os.replace` would equally need an entry. Not measured on the external build volume (`/Volumes/1TB_BK`) to avoid writing there. | `bench.py` output in this report |
| R-9 | note | T5/T1 `_dead_pid()` | A reaped child's PID could in principle be reused before the assertion (the test would see "alive" and fail). Sequential PID allocation on macOS makes this negligible; no change requested. | reading |

## Question-by-question

1. **Can a live listener's marker be removed?**
   - *PID reuse:* a dead listener's PID reused by another process makes `process_exists` True, so the marker is
     only kept longer. A live listener's own PID always exists. Safe.
   - *Another user's marker:* `lstat` + `st_uid != os.getuid()` skips it before any read; `process_exists` also
     returns True on `PermissionError`. Safe, but untested (R-3a).
   - *Same-port restart between read and unlink:* `os.replace` of a staged file gives the name a new inode (the
     staged file exists while the old inode is still linked, so the numbers cannot coincide) and a new
     `mtime_ns`; T6 covers the read-to-check interval. The check-to-unlink interval remains (R-6), benign.
     A staged file of a live writer carries its live PID and is kept.
   - *Several build roots:* the sweep is confined to `marker.parent`, the build directory this listener serves.
     Two listeners on different ports of one build directory are the designed case (Q1 C kept B's marker).
     Cross-host or cross-namespace sharing is R-7.
   - *Links:* a link named as a marker is skipped (`S_ISREG` on `lstat`); a swap to a link after `lstat` is caught
     by the identity check, and `unlink` never follows. The write side improved: `write_text` used to write
     **through** a link at the marker path; `_create_temporary` uses `O_EXCL|O_NOFOLLOW` and `os.replace`
     replaces the link itself.
2. **Reload client.** Name (`RELOAD_MARKER_PREFIX + port`, l.1654) and content (ASCII PID, no newline) are
   unchanged, as are permissions (0o666 less umask; `write_text` gave the same on creation). During the write a
   reader sees the previous file, or no file on the first publish (the client then exits with its usual
   message, as before the first `write_text`); it can no longer see an empty or partial file. An old-version
   reader reads the same name and content. An old-version *writer* (`write_text`) running alongside could be
   observed empty by the new sweep: kept and warned (T3 path); a partial PID is practically impossible because
   the PID is written in one `write()`. `tests/manual_livehtml_browser.py` compares `file_version(stat())` before
   and after a restart; a new inode only makes that change more certain.
3. **Durable write cost and ceiling reason:** acceptable; reason correct (R-8).
4. **Second sweeper?** No. It is the marker owner's own start-of-run removal in its own directory, using the
   shared liveness primitive `common.scratch.process_exists`, the pattern `common.scratch` documents for "a file
   whose name records the process" and that `mihr_repository` (l.~527) and `prewarmed_sphinx` (l.~745) already
   follow. It does not duplicate `discard_abandoned_scratch` (folders, flock) and could not use
   `replace_file(remove_stale=True)`: with a PID-bearing prefix that only matches this process's own
   temporaries, and without one it would remove another live listener's staged write by name alone. Name-format
   duplication: R-4.
5. **Controls and mutants.** The author's 7 (N1, N2, N3, N3b, M1, M2, M3) are recorded KILLED with named tests in
   `controls.txt`; I did not reuse `controls.py` (§24.1). My own 9 mutants in an isolated copy (`mutants.txt`):
   killed R2 (S_ISREG removed), R3 (staged names parsed by content), R8 (sweep in cwd). Survived: R1 (uid check
   removed) and R5 (resident restart writes in place) → R-3; R4 (sweep after own write), R6/R7 (identity by
   mtime only / inode only) and R9 (unlink via resolve) are equivalent mutants under the current guards (own
   marker is live; either identity component changes on replacement; links are skipped earlier).
6. **Full suite and architecture report:** see below.
7. **Q1 and commit message:** `qual.py` rsyncs the tools of `L3c/wt`; I verified `L3c/wt` is at 06bb78140 and
   its `serve_docs.py` and the new test are byte-identical to the patch applied here, so Q1 exercised the
   reviewed code. `qual.out`/`evidence/B.log`: A SIGKILLed, marker left; B removed it ("Removed 1 stale reload
   marker(s)" from PID 82571); C kept B's; `--reload` of B rc 0 with B alive; B, C SIGTERM, no marker left;
   Q1 PASS. Only the script's own processes were signalled. The commit message carries all seven §3a fields
   (Introduced, Superseded, Removed, Remains and why, Temporary/experimental, Permanent coverage, Unnecessary
   complexity) and the owner reference; after R-4 the last field should name the suffix pattern.

## Gates run here

- `pyflakes tools/serve_docs.py tests/search/test_reload_marker_lifecycle.py`: clean.
- Architecture report (`tests/architecture/test_architecture.py` as script), base 06bb78140 vs after:
  only line 1 differs, `446 → 448` runtime and `344 → 346` top-level edges (`serve_docs → common.durability`,
  `common.scratch`, both downward); the same 2 SCCs (2 and 14 members); private uses 27 (22 names) unchanged;
  0 `PROBLEM` lines; no new `rename`/`lock` site. `serve_docs` is not Sphinx-side, so the `common.scratch`
  import brings no stderr print into Sphinx; only `process_exists` (no print) is called.
- Logging: the sweep logs through `serve_docs._logger` (L2 owner): one WARNING per unparsable marker, one INFO
  per sweep with removals. No startup, bind or failure message changed (logging L3 untouched).
- Full suite, repo root, no path arguments (`python3 -m pytest -q -n 4 -p no:cacheprovider -rf -rs`):
  **1562 passed, 2 skipped, 48 subtests passed, 0 failed, 362 s; `--collect-only` 1564 collected** (as expected).
  Skips are the two known ones (`test_incremental_matrix.py:118` integration matrix; `test_mihr_english_translated.py:235`).
  The new file and `test_server_shutdown` pass (11 passed alone).

## Cleanup

Review worktree removed with `git worktree remove --force`; probe, base archive and mutant copy moved to
`$S/trash`. The main checkout, `defaults.rst`, the PO copy, `tests/po_db`, `.cursor`, `build-managed/` and real
roots were not touched. No process was signalled.

---

## Verification of fixes

```
Patch:    patch.patch sha256 8c2d193dc28211932971f9665e70d27ac94b732eafa4711abfeda9ae3a8e71fb (verified), rebased on
          7d5993e13 (C5 L5; L5 changes no file under tools/ or build_files/). 3 files: tools/serve_docs.py,
          tools/common/durability.py, tests/search/test_reload_marker_lifecycle.py.
Worktree: $S/cp8/l3c1-review/v2 (detached 7d5993e13, git apply --check then apply); mutants in an isolated copy.
```

**Verdict: accept.** R-1, R-2, R-3 and R-4 are resolved with regression tests; R-5 and R-7 are recorded (R-7 in
the `discard_stale_reload_markers` docstring). No new finding above note.

| Earlier finding | Status | Evidence (re-run by me) |
|---|---|---|
| R-1 OverflowError | **resolved** | probe: `'9'*30` content → kept + WARNING, no exception; 30-digit writer staged name → not a marker name (suffix must be 16 hex), kept. `_process_id('2147483648')` → None. Tests T7, T8, T12. |
| R-2 non-PID content removed | **resolved** | probe: `-77777`, `0`, ` +99999 \n`, `9_9999` all kept + WARNING; `'١٢٣'` (Arabic-Indic digits) → None, and a marker name with non-ASCII digits does not match (`[0-9]`, not `\d`). |
| R-3 uid / resident restart untested | **resolved** | my mutants R1 (uid check removed) → KILLED by T10; R5 (resident restart writes in place) → KILLED by T11. |
| R-4 loose suffix, duplicated format | **resolved** | `_RELOAD_MARKER_NAME` now uses `durability.TEMPORARY_SUFFIX`; probe: `.serve_docs_reload.8001.99999999.a` kept; real name `.serve_docs_reload.8001.123.f9992cb0a3813a97` still matches. T9. |
| R-5, R-7 | recorded | R-7 sentence in the docstring; R-5 unchanged behaviour (no worse than before). |
| R-6, R-8, R-9 | notes, unchanged | — |

**My 9 mutants, re-run** (`mutants-v2.txt`, 40 tests in the two files): KILLED R1, R2, R3 (now also by T8/T9), R5,
R8. Survived R4, R6, R7, R9: the same equivalent mutants as before (own marker is live; either identity component
changes on replacement; links are skipped before the unlink).

### The three judgements

1. **`TEMPORARY_SUFFIX` made public: right owner exposure.** `common.durability` owns the staged-name format
   (`_create_temporary`); exposing the pattern lets a consumer recognise exactly what the owner produces instead of
   copying it, which is what R-4 asked for. A private import would have added a private cross-module use (the
   architecture report keeps 27 uses / 22 names, unchanged). It is a read-only regex fragment, not a mechanism or
   switch; `_TEMPORARY_NAME_BYTES` stays private and the constant is derived from it, so there is still one source.
   The only consumers are `serve_docs` and the test. A function such as `temporary_name_pattern(prefix)` would be
   marginally tighter (it would carry the "prefix + suffix" composition too) but is not needed for one caller.
   Acceptable as is.
2. **Upper bound 2**31−1 on macOS: correct for its stated purpose.** It is the `pid_t` (int32) and C-int limit,
   which is exactly what makes `os.kill` safe (no `OverflowError`); `process_exists(2**31-1)` returns False
   without error. macOS's kernel `PID_MAX` is 99999 (`kern.maxproc` here 6000), so values 100000..2**31−1 are
   accepted as ids that cannot be live and such a marker is removed (probe `99999999` → removed). That is
   consistent with the liveness rule: the file is ours by name, uid and type, and no process with that id can
   exist; no live listener can be affected. A platform-specific tighter bound would add a constant with no safety
   gain. Note only: leading zeros (`0001234` → 1234) are accepted; harmless, no writer produces them.
3. **Skipping the Q1 rerun: acceptable.** Between the Q1 run and this patch, the only runtime changes are the
   parse guard (`_process_id`), the stricter name pattern and the constant rename; for every value a real
   listener writes (its own PID, a `replace_file` 16-hex staged name) the behaviour is identical, and the real
   staged-name format is confirmed by probe and T9. The rebase base adds no runtime code (L5 touched only
   `tests/architecture/test_architecture.py` and records). The end-to-end path is exercised in-process by T1 and
   T11 through `_serve_until_stopped` with the real `replace_file`. A Q1 rerun would retest unchanged behaviour.
   Record the reasoning in the pre-commit record.

### Gates

- Full suite, repo root, no path arguments: **1594 collected**. First run: 1 failed, 1591 passed, 2 skipped —
  the failure was `ArchitectureTests.test_runs_quickly` (5.27 s ≥ 5.0 s) while I was running the architecture
  report and mutants concurrently and other agents' pytest processes were active. Re-run with nothing of mine
  concurrent: **1592 passed, 2 skipped, 0 failed** (384.8 s); the two known skips. `test_runs_quickly` alone:
  base 7d5993e13 5.14 s / 3.63 s, patched 3.17 s / 3.49 s, all passing: a load flake, not a regression.
- Architecture report, base 7d5993e13 vs patched: only line 1 differs (446→448 runtime, 344→346 top-level edges:
  `serve_docs → common.durability, common.scratch`); same 2 SCCs; private uses 27 (22) unchanged; 0 PROBLEM lines.
- pyflakes on the three files: clean.
- Commit message: all seven §3a fields present; "Introduced" names `_process_id`, `_PID_MAX` and the public
  `TEMPORARY_SUFFIX`; the duplication field now says the suffix pattern is reused.

Cleanup: v2 worktree removed with `git worktree remove --force`; base archive, mutant copy and probe dirs moved to
`$S/trash`. Main checkout untouched; no process signalled.
