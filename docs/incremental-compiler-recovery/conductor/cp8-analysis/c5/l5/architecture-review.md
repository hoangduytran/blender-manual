# CP8 C5 L5: obsolete REPEAT PKZ references (owner 2026-12-20 02:03 §3): architecture review

Written before any code. Worktree `wt/`, detached at 3472d419e, clean.

## 1. What the PKZ references are

"PKZ" was the REPEAT records package that a translated HTML build wrote beside its pages:

- `<lang>/repeatable.pkl.gz`: a gzip pickle of `{schema_version, language, records_by_doc, ...}` (the "envelope");
- `<lang>/repeatable.fingerprint`: a digest of the records, so an unchanged build skipped the rewrite.

The owner retired it on 2026-12-19 (00:51 decision §H, 03:21 instruction; LEDGER P84, P101, P109). REPEAT
records now live as deterministic JSON in the MIHR environment commits (P102, P103). `repeatable.po` and
`repeatable_mismatch.txt` remain the translator and QA exports (`RepeatableFile`), and are not PKZ.

The 02:03 §3 item is: "Remove obsolete REPEAT PKZ production references." Its expected outcome is "no PKZ".

## 2. Who creates, reads and removes them

Checked at 3472d419e, by grep over `tools/`, `build_files/`, `manual/conf.py`, `Makefile`, `.gitignore` and
`tests/` (all `*.py`), for the file names and for every identifier commit 32710d5d2 removed.

| Role | Before 32710d5d2 | At 3472d419e |
|---|---|---|
| Writer | `repeatable_builder` (`build-finished`) via `_doctree_extract.write_gzip_pickle`, `repeatable_extract.build_envelope`, `_write_fingerprint` | **none** |
| Reader | `_artifacts_match` (the fingerprint), tests only for the pickle (REPEAT-JSON §2: no consumer in `tools/`, the browser, MIHR or find-replace) | **none** |
| Configuration | `repeatable_pickle_filename` (conf.py, `build_config`), `CONF_REPEATABLE_PICKLE_FILENAME`, `REPEATABLE_PICKLE_FILENAME`, `REPEATABLE_FINGERPRINT_FILENAME`, `REPEATABLE_SCHEMA_VERSION`, `PickleEnvelopeKey` | **none** |
| Remover | none (a build never removed the pair) | none; the owner-approved one-time quarantine (02:03 §2) moved the production pairs |

Every one of those identifiers has **0** occurrences in `tools`, `build_files`, `manual/conf.py` and `tests`
(`*.py`) today. The file names appear only in historical documents: the superseded plan
`tests/20260622_141959_repeatable-record-sphinx-extension-plan.md` (marked superseded), `REPEAT-JSON.md`,
`LEDGER.md`, `RESUME.md`, the C5 inventory and the quarantine records. Those are history and stay.

## 3. What leaks today, with evidence

- **Production roots:** nothing. C5 inventory row 38 and FS-2 found the pair only in `build/vi` (Dec 14) and
  `build-managed/vi` (Dec 15), left by builds before 32710d5d2. The 02:03 quarantine moved those four files to
  `en-manual/quarantine-20261220/` (sha256 manifest, tested RESTORE.md; `move-results.tsv` rows 13–16: MOVED). A
  read-only `find -maxdepth 3` of `build/` and `build-managed/` today finds none.
- **Nothing can create a new one:** there is no writer (§2), so the family cannot accumulate.
- **Outside production (not in scope, reported only):** the Reduced Manual master
  `/Volumes/NVME_9904TB/.../blender-manual-test` still holds pairs in `build/oracle/{vi,fr}`,
  `build/tests/{vi,fr}` and `.superseded/build-tests-first-cold/vi`, from fixture builds before 32710d5d2. Those
  are test evidence roots; the 02:03 quarantine scope was the real production roots, so they are left unchanged.
  They are inert (nothing reads them). Moving them would need the owner's approval.
- **Stale inventory text:** row 38 and FS-2 say "only `tests/conductor/cache_inventory.py` lists it". That is no
  longer true: 32710d5d2 removed that listing (its line 35 now lists `repeatable.po`). Row 38's "removal needs owner
  approval" is also overtaken by the 02:03 quarantine.

## 4. Owner and liveness rule; sweeper

None is needed, and none must be added:

- A file family with no writer has no live instance to protect and no future instance to sweep. The only
  instances (production) were removed by the approved one-time quarantine, which the owner said is "not general
  production cleanup" and "must not become a second permanent production sweeper".
- Adding the PKZ names to `discard_abandoned_scratch`, `own_folders` or any L3 sweep would be a name-based rule
  ("never decide by age or name alone") for files that are not scratch and have no owner file. So L5 adds no
  cleanup code. Ownership for the record: the family is **retired**; its last owner was
  `ext.repeatable_builder`, which now owns only `repeatable.po`, `repeatable_mismatch.txt` and
  `reading_hints.json`.

## 5. Retention and pins

- PKZ was never stored in a MIHR Git store or referenced by a pin; it was a build-output file. REPEAT JSON is
  in the environment commits, and pins keep those commits reachable. L5 changes nothing in Git, refs, pins,
  `pack-refs` or maintenance. Pins are never deleted (L1); nothing here deletes anything.

## 6. Proposed change (within 02:03 §3 and §4 "code-retirement gates")

Since no production reference remains, "remove the references" is already true. What is missing is the
*permanent* guarantee and a correct inventory:

1. **Enforcement through the existing mechanism:** add the retired PKZ identifiers to
   `tests/architecture/test_architecture.py::RETIRED_SYMBOLS` (check h, the same mechanism L1 used for the pin
   deletion names), and raise `RETIRED_SYMBOLS_FLOOR` accordingly. Specific names are global entries
   (`write_gzip_pickle`, `PickleEnvelopeKey`, `REPEATABLE_PICKLE_FILENAME`, `REPEATABLE_FINGERPRINT_FILENAME`,
   `CONF_REPEATABLE_PICKLE_FILENAME`, `REPEATABLE_SCHEMA_VERSION`, `repeatable_pickle_filename`); generic names are
   qualified to their former module (`ext.repeatable_extract::build_envelope`,
   `ext.repeatable_builder::_records_fingerprint|_fingerprint_path|_artifacts_match|_write_fingerprint`). Check h
   also reads identifier-shaped string constants, so `repeatable_pickle_filename` is caught as a conf key
   (`getattr`, `add_config_value`).
   - Limit, recorded: check h does not read file-name strings such as `'repeatable.pkl.gz'`. Catching those
     would need a new check, which is outside the approval; a writer would anyway need one of the retired
     helpers or a new pickle writer, which the pickle and durability ownership checks already govern.
2. **Inventory correction (documentation):** row 38, FS-2 and F-13 of `c5/inventory/filesystem-inventory.md`
   and FS-2 in its README: resolved (writer retired in 32710d5d2; production pairs quarantined at ~02:12 (LEDGER P133); no
   reference remains; enforced by check h); the stale `cache_inventory.py` claim corrected; the Reduced Manual
   master's pairs noted as out of scope.
3. **Negative controls:** plant each retired name in a disposable copy of a production module and show check h
   fails (a planted definition, a planted import, a planted conf key string), then restore.

Not proposed: any cleanup code, any new check, any retention setting, any change to the Reduced Manual master.
Nothing here is outside the 02:03 approval, so I proceed with §6 unless told otherwise.

## 7. Files, ownership, sequencing

- `tests/architecture/test_architecture.py` (shared with L4, which removes one `DIRECTORY_SYNCS` name: a
  different hunk); the two inventory documents (L4 edits row 31, FS-4 and the README FS-4 line: different lines).
  L5 is based on 3472d419e as instructed; if L4 lands first, L5 applies with offsets (to be checked then).
- No logging-lane file. No production module changes.

## 8. Addendum (Conductor, after acceptance): the check-h gap N7 is fixed inside L5

Written before the change. The negative controls showed that check h's attribute-read resolution
(`module_reads`) did not bind a flat extension import: `import repeatable_extract` resolves to
`ext.repeatable_extract`, but the alias was kept only when the resolved name equalled the bound name, so
`repeatable_extract.build_envelope` escaped every `ext.*::` entry. The Conductor approved fixing it in L5, as a
correction of the existing check (no new mechanism):

- in `module_reads`, an `import X` whose `X` is a flat extension binds `X` to its `ext.*` module (the resolver's
  existing `flat_ext` map); nothing else changes;
- a permanent test plants three forms (flat import with attribute read, flat import with an alias, from-import)
  and requires check h to fail for each, and requires control C1 (the generic name in another module) to pass;
- `module_reads` also feeds check c (private cross-module uses), so the report is compared before and after;
- the existing `ext.*` entries are run against today's tree. If they find real hits, stop and report; nothing is
  whitelisted.

## Rebase note

L4 landed first (d9c8153fb, recorded in dd3d91a77). L5 was rebased onto dd3d91a77 with the floor at 47. The design is unchanged; see `pre-commit-review.md` §Sequencing for the conflict resolution.

Logging L2 landed next (1fd939fc7, recorded in 06bb78140). L5 was rebased onto 06bb78140 cleanly; the design is unchanged.
