# Architecture review: C4p-4b (recorded after the fact) and C4p-4c (review-c4p4 S1-S3, N1)

## C4p-4b (59ff879ff), recorded retrospectively (review-c4p4 S5)
Problem: a receipt pin whose environment Sphinx discards (older env_version) made the durable native
recovery fail twice (proof unavailable) and LiveHTML exit at startup.
Existing implementation: run_sphinx's recovery branch, which already acknowledges natively when
prepare_native selects a fresh build. No second recovery path was added; the discard was routed into the
native acknowledgement.
Authoritative owner: translations.render_acknowledgement.run_sphinx (acknowledgement);
i18n_shards._start_render (the render's proof).
Gap found by review-c4p4: the render was not made the fresh build (S1), no negative control (S2), no reason
(S3), and a new i18n_shards -> environment_authority edge for one constant (N1). C4p-4c below fixes these.

## C4p-4c (this change)
Problem: when Sphinx does not use the seed of a native recovery, the render must be exactly the fresh
native build prepare_native's fresh branch makes (every page written, -E -a, no filenames, no durable
proof, no tracked documents or source events), the reason must be recorded, and a valid seed must stay
durable. Known to work when: a targeted (z) render over a discarded seed leaves y.html current; a valid
current seed is acknowledged durably; the reason names Sphinx's error or the guard's refusal.

Existing implementations found:
- run_sphinx's fresh branch (argv/env transformation): reused, extracted into one helper used by both the
  fresh branch and the discarded-seed re-render (one recovery path, not two).
- environment_authority.guard_sphinx: the owner of loading the recovery seed; it already wraps Sphinx's
  _load_existing_env. The reason is recorded there (no second loader).
- PARTIAL_RENDER_STATUS (render_acknowledgement): precedent for a render reporting an outcome through
  its exit status; SEED_DISCARDED_STATUS follows it.
Searched: tools/translations, build_files/extensions, tools/livehtml (watcher retry), tools/launcher.py,
tools/resources/managed_command.py (the three run_sphinx callers; all pass check=False).

Authoritative owners:
- environment_authority.guard_sphinx: why the seed was not used (SEED_DISCARD_REASON_ATTR on the app).
- render_acknowledgement.stop_if_seed_discarded: the decision in the Sphinx child (seed set and
  app.fresh_env_used) and the marker; replaces mark_seed_discarded.
- render_acknowledgement.run_sphinx: re-renders as the fresh build through _fresh_native_build.

Design choice (S1: "detect before writing, or re-run as fresh; keep one path"): the child detects the discard
at builder-inited (the environment is loaded before builder-inited, nothing read or written yet), writes the
reason and exits with SEED_DISCARDED_STATUS; run_sphinx then runs the fresh native build (same helper as the
fresh branch). Cost: one Sphinx start-up, not a second full read. Forcing Sphinx to write all pages from inside
the child was rejected: it would bypass managed resources, tracked documents and source-event handling that
key on the targeted render, i.e. a second definition of "fresh build".

Callers / imports / direction:
- i18n_shards._start_render now imports only render_acknowledgement (as before C4p-4b); the C4p-4b edge
  i18n_shards -> environment_authority is removed (N1).
- render_acknowledgement -> environment_authority: existing (run_sphinx, function-level); no cycle
  (environment_authority imports neither render_acknowledgement nor i18n_shards).
Persisted format change: none. The marker lives in run_sphinx's TemporaryDirectory for one call; it now
holds the reason text instead of being empty.
Concurrency / recovery: the child stops before the render lock is taken and before the ticket is written.
A crash of the parent between the stopped child and the fresh re-render leaves the receipt pin, ticket and
guard, so the next start repeats the recovery (unchanged). SystemExit passes through Sphinx's event manager
and build_main (they catch Exception) and the process exits with the status.
New switch: none.
New concepts: SEED_DISCARDED_STATUS (needed: the child must tell the parent to re-render without a full
read; follows PARTIAL_RENDER_STATUS); SEED_DISCARD_REASON_ATTR (needed: Sphinx logs the load error only as
text; the guard is the owner that can see it); _fresh_native_build (extraction, used twice).
Retired: mark_seed_discarded; run_sphinx's is_seed_discarded native acknowledgement of a partial render.
Tests:
- existing: test_mihr_older_env_version_pins (pending over an older pin, native recovery);
  test_damaged_environment_native (guard).
- to add: a targeted render over a discarded seed rewrites the untargeted page (S1); a valid current seed
  stays durable through recovery (S2, kills review M1/M3); the reason for a guard refusal and for Sphinx's
  version check (S3).
- negative controls: mutants run on scratch copies (evidence/c4p4c/mutations.txt).

## Addendum (2026-12-20, retirement gate 0007 RET-2): retired-symbol check
Problem: nothing stops a retired symbol from being reintroduced (gains_reading_hint, PILL_*_CSS_CLASS,
i18n_en_hint, i18n_native_hint, is_reading_hints_document, mark_seed_discarded, UNBUILT_OUTPUT_FILES).
Existing implementation: tests/architecture/test_architecture.py check g (RETIRED_SWITCHES /
switch_violations) and its Graph (one AST per production module), Entry, CEILINGS, NegativeControls._tree.
Reused; no new framework, module or helper library.
Owner: tests/architecture/test_architecture.py, as check h beside g. Entries in a RETIRED_SYMBOLS dict
(pattern -> Entry), counted by CEILINGS like the other collections; the switch list stays in the inventory doc.
Scope decision: identifiers (Name), attributes (Attribute.attr), definitions (def/class/argument names) and
imported names (alias name and asname) through the AST; string constants not checked: the pill class values
("i18n-en-hint") remain the browser's live classes in the theme CSS and client JS, and docstrings and comments
keep history. Server markup is checked on output by the MIHR tests (SERVER_MARKUP, page comparisons).
Production code unchanged; persisted formats, concurrency, switches: none.
Tests: the real tree passes; negative controls plant a definition, an import, an attribute and a pattern match
(PILL_X_CSS_CLASS) and require one finding each; a docstring/string mention is not flagged.

## Addendum A2 (2026-12-20, review-c4p4c), written before the C1/C2/string/A1 changes
### Bounded retry (R35-1), recorded after the fact
The R35-1 change (`_RENDER_ATTEMPTS = 2`, final `RuntimeError`) was made after this record without an addendum
(review-c4p4c A2). Problem: the re-render loop ended only because the fresh build drops `NATIVE_SEED`.
Owner: run_sphinx (the same loop). Design: an explicit bound of two renders, the requested one and the fresh
native build; a third would mean the fresh build was itself stopped as seeded, which raises (an invariant
broken, not a recovery outcome). No new mechanism, switch or persisted state; the constant follows
PARTIAL_RENDER_STATUS / SEED_DISCARDED_STATUS. Test: test_a_recovery_renders_at_most_twice (mutant killed).

### Check h coverage (C1, C2, strings), before the change
Problem: check h misses `PILL_CSS_CLASS` (pattern needs a middle part), names bound by keyword arguments,
global/nonlocal, except-as and match captures, and dynamic consumers (`getattr(m, "name")`, `__all__`,
`importlib` keys) because strings were excluded.
Owner: tests/architecture/test_architecture.py check h (`_names`, `retired_symbol_violations`). Same owner; no new
helper module.
Design: pattern `PILL_(?:\w+_)?CSS_CLASS`; `_names` also reads ast.keyword.arg, Global/Nonlocal.names,
ExceptHandler.name, MatchAs/MatchStar.name, MatchMapping.rest; a string constant counts as a name only when it
is a Python identifier (`str.isidentifier`) that fully matches a retired pattern and is not a docstring (the
existing `_docstrings` helper of check f is reused). Hyphenated values (the browser's "i18n-en-hint") are not
identifiers, so stay excluded. Prerequisite: 0 false positives on the real tree (to be confirmed by the test).
RETIRED_SYMBOLS gains the other absent C4p-3 symbols (_install_reading_hints, message_reading_hint,
is_reading_label, reset_navigation_cache, ReadingHintTranslator, ReadingHintAttr, ReadingHintSide), each
verified absent from production first; the floor rises to the new count.
### Test helpers (A1)
`_render` of test_mihr_older_env_version_pins duplicates RepeatWorkspace.render; fold `filenames` and a
per-child hook into RepeatWorkspace.render (test_mihr_multidoc_native.py, its owner) and delete `_render`.
`older_pin` and `current_pin` share one fixture builder (env_version parameter: None = current).
