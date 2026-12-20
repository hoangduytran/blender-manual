# CP8 C5 L5: obsolete REPEAT PKZ references (owner 02:03 §3): pre-commit review

- **Base:** 06bb78140 (logging L2 1fd939fc7, recorded). Rebased from 3472d419e onto dd3d91a77 after L4, then onto 06bb78140 after logging L2. Worktree `wt/`, uncommitted. `patch.patch` and `files.txt` are relative to 06bb78140.
- **Architecture review:** `architecture-review.md`, written before any change. Its finding: there is no
  production PKZ reference left to remove (32710d5d2 removed the writer, reader, configuration and constants;
  the quarantine of ~02:12, LEDGER P133, moved the production files). L5 therefore makes the retirement permanent through the
  existing enforcement (check h) and corrects the inventory. No cleanup code, no sweeper, no new check, no
  retention setting, no production module change.

## Files (`files.txt`)

- `tests/architecture/test_architecture.py`: 12 entries in `RETIRED_SYMBOLS` (7 global, 5 qualified to their
  former module), `_PKZ_RETIRED` reason, `RETIRED_SYMBOLS_FLOOR` 35 → 47 (L4 35 + L5 12); the N7 correction in `module_reads`
  (a flat extension import binds its `ext.*` module) and its permanent test.
- `docs/.../c5/inventory/filesystem-inventory.md` (row 38, FS-2, F-13) and `README.md` (FS-2): resolved; the stale
  claim that `cache_inventory.py` lists the pair corrected; the Reduced Manual master's fixture pairs noted.

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Catalogue entries | 12 `RETIRED_SYMBOLS` entries and `_PKZ_RETIRED` | 02:03 §3 "no PKZ" made permanent | check h is the existing mechanism (L1 used it for pin deletion) |
| Constant change | `RETIRED_SYMBOLS_FLOOR` 47 | the floor rises with each entry (auditor R37-1) | — |
| Correction | `module_reads`: `import X` of a flat extension binds `ext.X` | N7: check h's `ext.*::` entries were bypassable | corrects the existing resolution; reuses `_Resolver.flat_ext` |
| Correction | `_Resolver.ext_spelling`, shared by the resolver and `module_reads.owner_of` | review S2: the package spelling `build_files.extensions.X.name` escaped `ext.*::` entries | replaces the resolver's inline prefix mapping (one normalisation, not two) |
| Test | `test_h_a_qualified_extension_symbol_read_through_a_flat_import_fails` | permanent N7 and S2 negative controls, C1, and the N4 alias-guard control | — |
| New module, function, class, check, switch, lock, rename, format, persisted file | none | | |

## Architecture report

Unchanged from the base (06bb78140): 131 modules, 446 runtime edges, 344 top-level, the same 2 SCCs, 27 private uses (`full.txt`). No production module changed.

## Tests and negative controls

- Architecture tests on 06bb78140: 49 passed.
- Full tree with the review fixes, rebased on 06bb78140 (`full.txt`, patch sha256 0a22323a6ee95ab5):
  **1554 passed, 2 skipped; 1556 collected**. That is logging L2's 1555 plus the N7 test. The same 2 known skips.
  Architecture unchanged from the base: 131 / 446 / 344, the same 2 SCCs, 27 private uses (`scc-after.txt`).
  Earlier runs: on dd3d91a77, 1520 passed, 2 skipped, 1522 collected; on 3472d419e, 1497 passed, 2 skipped, 1499
  collected.
- Reruns on 06bb78140, in a disposable worktree with the patch applied (since removed): `negative-controls.txt`
  (N1–N8 fail check h; C1 and C2 pass); `mutants.txt` (all 6 killed). `fix-negative-control.txt` is the earlier
  run at dd3d91a77; mutant R1 repeats it on the current base.
- Negative controls (`negative-controls.py`, disposable worktree `mut/`, removed; every planted file restored,
  `git status` in `negative-controls.txt`). Check h failed, as required, for a planted:
  - N1 definition of `write_gzip_pickle`;
  - N2 import of `REPEATABLE_PICKLE_FILENAME`;
  - N3 conf key string `repeatable_pickle_filename`;
  - N4 `_write_fingerprint` in `repeatable_builder`;
  - N5 class `PickleEnvelopeKey`;
  - N6 `from repeatable_extract import build_envelope`.
  - The control C1, `_write_fingerprint` in another module, passed: the qualification limits it to its former
    module, as intended.
- **N7, fixed in L5 (Conductor approval):** check h missed `import repeatable_extract` followed by
  `repeatable_extract.build_envelope`. `module_reads` kept an `import X` alias only when the resolved module equalled
  `X`, and a flat extension resolves to `ext.X`. Now such an import binds `X` to `ext.X`, using the resolver's
  existing `flat_ext` map. New permanent test
  `test_h_a_qualified_extension_symbol_read_through_a_flat_import_fails`:
  - flat import with an attribute read, flat import with an alias, and from-import must all fail;
  - C1 must still pass.
  - With the fix reverted, the test fails (`fix-negative-control.txt`).
- **Existing `ext.*` entries against today's tree** (`ext-entries-today.txt`):
  - 15 entries are checked;
  - there are 0 attribute reads through `ext.*` modules in production;
  - check h finds no violations;
  - check c finds no violations.
  - Nothing was whitelisted. The private-use count is unchanged at 27 (22 names).

## §3a code-retirement assessment

```
Introduced:   12 RETIRED_SYMBOLS entries and their reason; the floor raised to 47; the module_reads
              correction for flat extension imports and its permanent test.
Superseded:   module_reads' alias rule that dropped flat extension imports; the resolver's inline
              build_files.extensions. mapping, now _Resolver.ext_spelling shared with module_reads.
Removed:      nothing in code (no reference remained); stale inventory text corrected.
Remains, and why: historical documents that name the PKZ (REPEAT-JSON.md, LEDGER, RESUME, the superseded
              2026-06-22 plan, the C5 inventory and quarantine records) are history. The PKZ pairs in the
              Reduced Manual master's pre-32710d5d2 fixture roots are inert and outside the 02:03 quarantine
              scope. Moving them needs the owner's approval.
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes; check h now guards the retirement.
Unnecessary complexity or duplication: none; no new mechanism.
```

## Review fixes (`review-c5l5.md`: accept after fixes, nothing blocking)

- **S1:** the quarantine time is corrected to "~02:12 (LEDGER P133; owner 02:03 §2)" in row 38, in F-13, in the
  commit message and in these records. A grep finds no remaining wrong time in the patch or the records.
- **S2:** `owner_of` normalises the package spelling through `_Resolver.ext_spelling`, the same mapping
  `_Resolver.__call__` now calls. The permanent test plants `import build_files.extensions.repeatable_extract` /
  `build_files.extensions.repeatable_extract.build_envelope` (P5); it fails as required.
  - Today's tree at 06bb78140 (`reads-today.py`, `reads-today.txt`), read by the base checker and by the fixed checker: 287
    module reads either way, 0 through `ext.*`, check c [] and check h [].
- **N3:** `write_gzip_pickle` is retired only in `ext._doctree_extract`, its former module
  (`32710d5d2^:build_files/extensions/_doctree_extract.py:101`; `repeatable_builder` only imported it). There are
  still 47 entries and the floor stays at 47.
  - New negative controls: N8 (the package spelling) fails; C2 (`write_gzip_pickle` defined in
    `search/index_builder.py`) passes.
  - N1 (a definition in `_doctree_extract`) still fails.
- **N4:** the alias guard's negative side is pinned. In the permanent test, `import common.durability` followed by
  `common.scratch` must not appear as a read of `common.durability`.
- **Reruns**, all in a disposable worktree at 06bb78140 with the patch applied (since removed), every file
  restored:
  - `negative-controls.txt`: N1–N8 fail as required; C1 and C2 pass.
  - `mutants.txt`: the reviewer's four mutants (R1 revert the N7 fix, R2 floor 48, R3 drop an entry, R4 the guard
    as `if target:`) and two for the fixes (S2 normalisation removed, N3 entry dropped). **All 6 killed**; R4
    survived before N4.
- Full tree with the fixes: see "Tests and negative controls" (`full.txt`).

## Sequencing

- L5 and L4 both touch `test_architecture.py` and the inventory documents, at different lines. Whichever lands
  second applies with offsets.
- **Rebase onto 06bb78140 (after logging L2 landed as 1fd939fc7):** the patch applied cleanly (`git apply -3`, no
  conflict) over L2's check i, `_closure` and ceilings. There are still 47 entries with the floor at 47.
- **Rebase (after L4 landed as d9c8153fb, recorded in dd3d91a77):** the patch was reapplied three-way. Two
  conflicts, both resolved by keeping both sides: in `test_architecture.py`, the L4 `_PO_SNAPSHOT_RETIRED` reason
  and its 7 entries are kept next to the L5 `_PKZ_RETIRED` reason and its 12 entries, and the floor becomes 47
  (`len(RETIRED_SYMBOLS)` = 47, `retired_list_violations()` = []); in the inventory README, the L5 FS-2 line
  and the L4 FS-4 line are both kept. No other line changed.
