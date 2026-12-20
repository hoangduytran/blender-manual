# Independent review — CP8 C5 L5 (REPEAT PKZ retirement enforcement)

```
Scope:    uncommitted patch on dd3d91a77 (patch.patch sha256 cb2d6953f075d41e…bdf93, verified; mirror in
          tests/project_files/c5-l5/ has the same sha256 and the same commit-message.txt)
          files: tests/architecture/test_architecture.py; docs/.../c5/inventory/README.md;
                 docs/.../c5/inventory/filesystem-inventory.md
Reviewer: independent lane; fresh detached worktrees of dd3d91a77 under
          $S/cp8/c5l5-review/ (wt + 4 mutant worktrees), all removed at the end.
Verdict:  ACCEPT AFTER FIXES — no blocking finding; S1 (fix a wrong timestamp) and S2 (fix, or record the
          gap) should be settled before the commit.
```

## Method (my own checks; I did not reuse the author's scripts)

1. **Live use.** Ran `git grep` at dd3d91a77 over the whole tree (tools, build_files, manual/conf.py, tests,
   Makefile, `*.sh`, `*.py`) for all 12 retired names, plus `repeatable.pkl`, `repeatable.fingerprint`,
   `pkl.gz`, `gzip`, `fingerprint`, `'repeatable'` string building, and glob/rglob readers. Also grepped
   `/Dev/programming/find-replace` (`*.py`, `*.sh`) for `repeatable.pkl`, `repeatable.fingerprint` and
   `records_by_doc`.
2. **Former owners.** Ran `git grep` at `32710d5d2^` for each name. Listed every `def`, class and constant
   that 32710d5d2 removed.
3. **Check h fix.** Built my own planted-case probe (`probe/planted.py`): the real tree is copied and each
   case is planted and then restored. Compared `module_reads` on the real tree under the HEAD checker and
   the patched checker. Probed the `flat_ext` map for collisions with tools packages and the stdlib.
4. **Mutants.** Ran 4 mutants in disposable worktrees: revert the fix, a too-permissive alias guard,
   floor 48, and one entry dropped. Each ran `pytest tests/architecture`.
5. **Full suite.** In wt, ran `/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3 -m pytest -q -n 4
   -p no:cacheprovider -rf -rs` (no path arguments), then `--collect-only`.
6. **Architecture report.** Ran `python3 tests/architecture/test_architecture.py` with the patched and the
   HEAD checker on the same tree, and diffed the two outputs.
7. **Inventory.** Ran `git show 32710d5d2 -- tests/conductor/cache_inventory.py`. Read the quarantine
   `manifest.tsv` and `move-results.tsv`. Ran `stat` on the quarantined files. Listed (read-only) the
   Reduced Manual master's fixture roots.

## Results

| Check | Result |
|---|---|
| Live use of the 12 names (code) | **None.** The only hits are planning docs (`tests/20260622_…plan.md`) and docs-tree evidence. |
| A reader of `repeatable.pkl.gz` or `repeatable.fingerprint` by string | **None** in tools, build_files, conf.py or tests. The hits are evidence tooling only: `cp8-analysis/c5/inventory/scripts/quarantine.py:55` (the quarantine tool) and a historical comment in `reviewer-pack/scripts/repeat-json-roundtrip.py:8`. None in find-replace. Generic tree stampers (`incremental_build.warm_start._tree`, `compiler_receipt._source_files`) enumerate files but never open a PKZ. |
| Former owners | All correct: `write_gzip_pickle` was in `_doctree_extract`; `build_envelope` in `repeatable_extract`; the 4 fingerprint helpers in `repeatable_builder`; the constants and `PickleEnvelopeKey` in `common.constants`; `repeatable_pickle_filename` in conf.py and `build_config`. Every name 32710d5d2 removed is covered except `_qa_artifacts`, which was renamed to the live `qa_artifacts` and is not PKZ. |
| Floor | `len(RETIRED_SYMBOLS) == 47 == RETIRED_SYMBOLS_FLOOR`; 35 + 7 global + 5 qualified = 47. |
| `module_reads` on today's tree | 282 reads under HEAD, 282 patched, identical. No read goes through any `ext.*` module. |
| Check h / check c on today's tree | `retired_symbol_violations`, `retired_list_violations`, `retired_owner_violations` and `private_violations` all return `[]`. |
| `flat_ext` collisions | None with tools top-level packages, none with `sys.stdlib_module_names`. |
| Full suite | **1520 passed, 2 skipped** (the known matrix opt-in and the re-wrap skip), 0 failed, exit 0, 258.7 s. Collected: **1522**. |
| Architecture report | 130 modules, 436 runtime edges, 334 top-level, SCCs (2) and (14), 27 private uses (22 names), 0 PROBLEM lines. Byte-identical to the report from the HEAD checker. |

### Planted cases (check h, patched checker)

| Case | Expected | Got |
|---|---|---|
| P1 `import repeatable_extract`; `repeatable_extract.build_envelope` (module level) | caught | caught |
| P2 same, inside a function | caught | caught |
| P3 `import repeatable_builder as rb`; `rb._write_fingerprint` | caught | caught |
| P4 `from repeatable_extract import build_envelope` | caught | caught |
| **P5 `import build_files.extensions.repeatable_extract`; `build_files.extensions.repeatable_extract.build_envelope`** | caught | **missed** (S2) |
| P6 `import build_files.extensions.repeatable_extract as rx`; `rx.build_envelope` | caught | caught |
| P7 `getattr(repeatable_extract, "build_envelope")` after a flat import | caught | caught |
| P8 `importlib.import_module("repeatable_extract").build_envelope` | — | missed (N1) |
| P9 `__import__("repeatable_extract").build_envelope` | — | missed (N1) |
| P10 `getattr(importlib.import_module(...), "build_envelope")` | — | missed (N1) |
| P11 inside an extension: `import repeatable_extract as _rx`; `_rx.build_envelope` | caught | caught |
| P12 inside an extension: `from . import repeatable_extract`; attribute read | caught | caught |
| P13 `def write_gzip_pickle()` in tools (global entry) | caught | caught |
| P14 `{"repeatable_pickle_filename": 1}` (identifier string key) | caught | caught |
| P15 `repeatable_pickle_filename = "x"` in conf.py | caught | caught |
| P16 `Path("b") / "repeatable.pkl.gz"` (filename literal) | — | missed (N2) |
| C1 `build_envelope` / `_write_fingerprint` defined in `tools/common/scratch.py` | clean | clean |
| C2 `import repeatable_json`; `repeatable_json.build_envelope` (another ext, same name) | clean | clean |
| C3 a live attribute through a flat import (`repeatable_extract.extract_records`) | clean | clean |
| C4 `tools/repeatable_extract.py` shadows the ext name; the read is attributed to the tools module | clean | clean (no false positive) |

### Mutants

| Mutant | Outcome |
|---|---|
| Revert the fix (remove `or target == resolve.flat_ext.get(head)`) | **Killed**: `test_h_a_qualified_extension_symbol_read_through_a_flat_import_fails` fails on the flat case. |
| Floor raised to 48 | **Killed**: `test_h_retired_symbols`. |
| Drop the `REPEATABLE_SCHEMA_VERSION` entry | **Killed**: `test_h_retired_symbols` (46 < 47). |
| Guard replaced by `if target:` (binds the head of every dotted import to the submodule) | **Survives**: all 40 architecture tests pass (N4). |

## Findings

| ID | Severity | Where | Problem | Evidence |
|---|---|---|---|---|
| S1 | should-fix | `filesystem-inventory.md` row 38 and F-13; `commit-message.txt` ("the 02:40 quarantine") | **The quarantine time is wrong.** The files were moved at 02:12–02:13, not 02:40. 02:40 is the time of a Conductor note (L1 `architecture-review.md:5` lists "Conductor notes … 02:15, 02:40"). | `stat` ctime of `quarantine-20261220/build/vi/repeatable.pkl.gz` is 02:12:37 and of `.fingerprint` 02:12:38 (machine on GMT); the directory is 02:13:50. Quarantine recorded in 7c578d60f at 02:19:49 +0000 (LEDGER P133), before 02:40. Fix: "quarantined 2026-12-20 ~02:12 (LEDGER P133; owner 02:03 §2)". |
| S2 | should-fix | `tests/architecture/test_architecture.py::module_reads.owner_of` | **The same gap remains for the fully qualified path.** A read through `build_files.extensions.X.name` escapes every `ext.*` qualified entry. `owner_of` compares `ast.unparse(value)` with `graph.modules`, whose keys are `ext.X`. It does not normalise the `build_files.extensions.` prefix the way `_Resolver.__call__` does. This is the same class of escape that N7 closes for the flat form, and the qualified spelling is in use in the codebase (`incremental_build/document_removals.py:156`, `from build_files.extensions.i18n_shards import …`). Not blocking: no such read exists today. | Planted P5 is missed; P6 (the asname form) is caught. Suggested fix: in `owner_of`, map `build_files.extensions.` to `ext.` before the lookup, and add P5 to the new negative-control test. If deferred, record the limit in the commit message. |
| N1 | note | check h, generally | Dynamic imports (`importlib.import_module`, `__import__`, `getattr` on either) are not resolved. This is a limit inherent to the static checker. The only production dynamic import is `manual/conf.py:65 __import__(module_name)`, which loads extensions and reads no attribute. | P8–P10 |
| N2 | note | check h and the commit-message wording | Check h enforces identifiers only. The filename literals `"repeatable.pkl.gz"` and `"repeatable.fingerprint"` are not identifiers, so a future reader by string would not be caught. No such reader exists (grep, step 1). The L4 precedent also enforced names only. The commit's "makes that permanent" means the symbol level. A sentence saying so would keep the claim exact. No new mechanism is proposed (code-retirement §4a: reuse, do not add a framework). | P16 |
| N3 | note | `RETIRED_SYMBOLS`, global `write_gzip_pickle` | This is the one global entry that is a plausibly generic future name. `search.index_builder.write_index` writes gzip pickles today, and a shared helper of that name would be rejected and need a rename. Acceptable under the owner's "no PKZ"; the alternative is `ext._doctree_extract::write_gzip_pickle`. The other globals are PKZ-specific: `REPEATABLE_*_FILENAME`, `CONF_REPEATABLE_PICKLE_FILENAME`, `PickleEnvelopeKey`, `repeatable_pickle_filename`. `REPEATABLE_SCHEMA_VERSION` is distinct from the live `REPEAT_JSON_SCHEMA_VERSION`. The 5 generic names (`build_envelope` and the 4 fingerprint helpers) are correctly qualified (C1 is clean). | P13, C1 |
| N4 | note | the new test, or `NegativeControls` | The negative side of the alias guard is not pinned: the `if target:` mutant survives. The guard keeps `import a.b` from binding `a` to `a.b`. The gap predates L5, and today's tree reads the same either way. A one-line control (an `import pkg.sub` that must not attribute `pkg.sub.x` to `pkg.sub` through the alias `pkg`) would kill it. | mutant "permissive" |
| N5 | note | `_Resolver.flat_ext` | Bare extension names such as `reference`, `icons` and `peertube` would claim a same-named third-party import in tools. Before L5 this affected edges only; it now also affects reads (checks c and h). There is no collision today (probe). | `flat_ext` probe |
| N6 | note | `REPEAT-JSON.md` §2 | The consumer table still says `cache_inventory.py` "Lists the file". It is a pre-retirement table; §6 of the same document records the removal. Historical, so no change is needed. | `REPEAT-JSON.md:47`, `:406` |

## Inventory claims

- **The `cache_inventory.py` correction is accurate.** `git show 32710d5d2 -- tests/conductor/cache_inventory.py`
  removes `('repeatable.pkl.gz', 'REPEAT pickle')`, so the old "only `cache_inventory.py` lists it" was
  already stale at the time of the inventory. The new FS-2 and row 38 text says this correctly.
- **Row 38, FS-2 and F-13 "resolved" are accurate**, except for the 02:40 time (S1). The 4 files are in
  `manifest.tsv` rows 13–16 with sha256 values, `move-results.tsv` marks them MOVED, they are absent from
  `build/vi` and `build-managed/vi`, and no production reference remains.
- **The "Reduced Manual master's fixture roots still hold pairs" claim is accurate.** Pairs exist in
  `/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test/` under `build/oracle/{vi,fr}`,
  `build/tests/{vi,fr}` and `.superseded/build-tests-first-cold/vi`. All are dated Dec 17–18, before
  32710d5d2, and they are inert. I only listed them and did not touch them.

## Commit message

- All seven §3a fields are present: Introduced, Superseded, Removed, Remains, Temporary, Coverage,
  Complexity.
- The entry list, scope split, floor arithmetic (35 + 12 = 47), "check h and check c report nothing new"
  and "no attribute read through an ext.* module today" all agree with my measurements.
- Inaccurate: "the 02:40 quarantine" (S1).
- Optional: name the P5 limit (S2) and the symbol-level scope (N2).
- The trailer is present.

## Code retirement (§3a), independent view

- Nothing superseded is left behind.
- The patch adds no production code, and it does not weaken or remove any test.
- It adds one permanent negative control, which is killed by reverting the fix.
- No experimental code remains.

## Earlier findings

This is L5's first review; there are no earlier L5 findings. N7, the flat-import gap the author raised, is
resolved by this patch and has a regression test with a negative control (revert mutant killed).

## Verdict

**Accept after fixes.** Correct S1 in row 38, F-13 and the commit message. Either fix S2 (normalise the
prefix in `owner_of` and add P5 to the test), or state the limit in the commit message. N1–N6 need no
action.

Reviewer artefacts (scratch): `$S/cp8/c5l5-review/{full.txt,collect.txt,arch-report.txt,arch-head.txt,probe/}`.

---

## Verification of fixes (L5 rebased onto 06bb78140; patch sha256 0a22323a6ee95ab5…7333dd)

**Method.** I created a fresh detached worktree of 06bb78140 at `$S/cp8/c5l5-review/v2` and applied the patch; it
applied cleanly to the same 3 files. The mirror in `tests/project_files/c5-l5/patch.patch` has the same sha256.
On it I re-ran my planted-case probe with the expectations updated for N3, ran 5 mutants in disposable worktrees,
the full suite, the collection count and the architecture report, and compared that report with the one from
the HEAD checker.

| Finding | Status | Evidence |
|---|---|---|
| S1 (quarantine time) | **Resolved** | Row 38 and F-13 now read "~02:12 (LEDGER P133; owner 02:03 §2)". `02:40` no longer appears in `filesystem-inventory.md` or `README.md`. The commit message says "the quarantine of ~02:12 (LEDGER P133; owner 02:03 §2)". This matches the `stat` ctime of 02:12:37–02:13:50. |
| S2 (package spelling) | **Resolved** | `_Resolver.ext_spelling` (a classmethod) now holds the single prefix mapping. It is used by `_Resolver.__call__`, which replaces the old inline code, and by `module_reads.owner_of`. Planted P5 is now caught (`ext.repeatable_extract::build_envelope`, mihr_authoritative.py). The permanent test now plants the package form. The noextspelling mutant (revert only `owner_of`) is killed by that test. |
| N3 (`write_gzip_pickle` scope) | **Resolved** | The entry is now `ext._doctree_extract::write_gzip_pickle`. P13 (defined in tools) is clean. P13b (defined in `_doctree_extract`) and P13c (read through the flat `import _doctree_extract`) are caught. The other names are still global: P13d `REPEATABLE_SCHEMA_VERSION` in tools is caught. `len(RETIRED_SYMBOLS)` is 47, the floor is 47, and the count stays 6 global + 6 qualified = 12. |
| N4 (alias guard) | **Resolved** | The new control (`import common.durability`, then `common.scratch`, must not be read as `common.durability.scratch`) kills the `if target:` mutant, which survived before. |
| N1, N2, N5, N6 | Notes; unchanged, as expected | P8–P10 (dynamic import) and P16 (filename literal) are still missed: static limits. The commit message now says "Check h enforces identifiers; the file-name strings are not symbols", and "makes that permanent at the symbol level". |

**Planted cases on v2.** All 20 cases plus the 3 new P13b–d match expectations, except P8–P10, which are the known N1 limits. The C1–C4 controls are clean.

**Mutants on v2.** All 5 are killed.

| Mutant | Killed by |
|---|---|
| revert the flat-import fix | `test_h_a_qualified_extension_symbol_read_through_a_flat_import_fails` |
| guard → `if target:` | same test (the N4 control) |
| `owner_of` without `ext_spelling` | same test (the S2 package case) |
| floor 48 | `test_h_retired_symbols`, `test_h_the_retired_list_never_shrinks` |
| drop the `write_gzip_pickle` entry | `test_h_retired_symbols`, `test_h_the_retired_list_never_shrinks` |

During the mutant runs, `test_runs_quickly` also failed. That was load, not the mutants: the full suite was running in parallel. The unmutated v2 runs `tests/architecture` in 49 passed (21.5 s) with no load.

**Full suite on v2.** I ran it from the repo root with no path arguments.
- Result: **1554 passed, 2 skipped** (the matrix opt-in and the re-wrap skip), 0 failed, exit 0, 364.6 s.
- Collected: **1556**.

**Architecture report on v2.**
- Contents: 131 modules, 446 runtime edges, 344 top-level, SCCs of 2 and 14, 27 private uses (22 names), and 0 PROBLEM lines.
- It is byte-identical to the report from the HEAD (06bb78140) checker on the same tree. It also matches the author's `full.txt`.
- `module_reads` is unchanged by the patch: 287 reads (282 distinct), none through `ext.*`. This agrees with the "287 reads" in the commit message and in `reads-today.txt`. My earlier figure, 282, was the distinct count.

**Commit message.**
- All seven §3a fields are present.
- The entry scopes, the floor arithmetic, both resolver corrections, the test's planted forms and the two controls, the read count and the identifier-only scope all agree with what I measured.

**Verdict after verification: ACCEPT.** No open blocking or should-fix finding remains.

The worktrees (v2 and the 5 mutants) are removed. The main checkout was not touched.
