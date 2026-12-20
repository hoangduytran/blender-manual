# CP8 C5e-1: the 14-module knot dissolved by two moves: architecture review

- **Base:** f4d9e815c (origin after PE-1 and logging L3c; first built on e3a681813 and rebased, conflicts only in `test_architecture.py` tables and the stage-sweep test). Worktree `C5e1/wt`.
- **Plan:** C5e review (`tests/project_files/c5-c5e/architecture-review.md`) §3 and §4, as amended by the Conductor's
  decisions below. Simulation `sim.txt`: E1 + E2 leave runtime SCCs `[2]`.

## Conductor decisions (recorded)

- **Q1: E4 dropped.** Reason: `managed_sphinx_hook.install` uses `tracked_documents.install`'s result in the same
  listener (`tracked = deferred is not None and install(app)`; then `if tracked:` reuses the checksums and
  `not tracked` defers image dependencies). Registering tracking as its own listener would split one decision
  across two listeners and require re-proving Sphinx's listener order and the `deferred` precondition. After
  E1 + E2 the edge `managed_sphinx_hook → tracked_documents` is an ordinary downward function edge
  (`resources → incremental_build`), and its feedback entry is deleted as stale.
- **Q2:** `record_page_writes` moves into `document_removals` (no new module).
- **Q3:** C5e-1 edits `prewarmed_sphinx.py`'s import block (`MIHR_DURABLE_RENDER` from its owner) and the comment
  naming `record_page_writes`. Logging L3f edits only the prints near `prewarmed_sphinx.py:589`; the hunks differ,
  and **whichever of C5e-1 and L3f lands later rebases**.
- **Added by the Conductor:** the `_stage_owner_alive` fix (PE-1 review finding): ASCII digits only, the predicate of
  `serve_docs._process_id`, with a test and a negative control.
- **Added by the Conductor (auditor R71-1, same issue as F-2):** one owner for the pid parse. `serve_docs._process_id`'s
  rule (ASCII digits only, 1..2**31−1) moves into `common.scratch` as the public `parse_process_id`, used by
  `serve_docs` (unchanged behaviour), `prewarmed_sphinx._stage_owner_alive` and `mihr_repository`'s index-copy parse.
  Folded into C5e-1 rather than a separate PID-1, because C5e-1 already held the `_stage_owner_alive` change.
  `serve_docs::_process_id` is retired (check h). Logging L3e also edits `serve_docs`, in other regions;
  whichever lands second rebases.
  - `mihr_repository`: its regex admits only ASCII digits, and since PE-1 `process_exists` keeps 0 and over-large
    ids, so the switch removes a duplicate parse without changing behaviour. The mutant restoring `int()` is
    equivalent (recorded as surviving in `negative-controls.txt`).

## Moves

- **E1:** `safe_parts` and `unlink_artifact` (with `_FORBIDDEN_NAME_CHARACTERS`) move unchanged into
  `common.durability`, beside `sync_directory`, which `unlink_artifact` uses. Messages are byte-identical
  ("Unsafe Sphinx document path", "Unsafe generated document artifact"). `document_removals` imports both;
  `smart_mo_compile` calls `durability.unlink_artifact` through its existing `from common import durability`
  (the function-level import goes). Neither function logs.
- **E2:** `_output_version`, `_record_page_writes` and the three page-context constants move unchanged into
  `document_removals`; the function becomes the public `record_page_writes`. `document_removals` gains the Sphinx
  logger (`sphinx.util.logging.getLogger`, check i; it runs inside Sphinx). The one log line keeps its text; its
  logger name changes from `i18n_shards` to `incremental_build.document_removals` (no test or consumer reads it).
  `i18n_shards` imports it at function level in `_finish_render`'s existing import block; `document_removals`'s
  fallback import for the two `i18n_shards` spellings (and `_I18N_SHARDS_MODULE`) goes.
- **Forwarding:** `MIHR_DURABLE_RENDER` is imported from `translations.mihr_reconciliation` (owner) in
  `i18n_shards` and `prewarmed_sphinx`.
- **Retired names:** `_record_page_writes` joins `RETIRED_SYMBOLS`, and with R71-1 `serve_docs::_process_id` (floor 51 → 53 on f4d9e815c; corrected from "51 → 52" after review-c5e1 N4).

## Baselines

`ALLOWED_FEEDBACK_EDGES` 5 → 1; `CYCLE_EDGES` 25 → 2 (the RA→MP entry included); `ALLOWED_FORWARDING` 3 → 1;
`PRIVATE_BASELINE` 22 → 21; ceilings lowered to match. `_KNOT` deleted. `LAYER_BASELINE` (3) stays for C5e-2.

## Negative controls

Planted back edges in `NegativeControls` (replacing the plant that assumed the knot): `document_removals` importing
from `i18n_shards`, and `smart_mo_compile` importing from `document_removals`, each must report an unlisted cycle.
Controls run once (`controls.py`): no directory sync in `unlink_artifact`; links followed; `isdigit()` back;
a back edge; the forwarding import back.
