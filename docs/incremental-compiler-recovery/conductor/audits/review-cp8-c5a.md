# Independent review of 82e6f52ca (CP8 C5a: image geometry and resource-report ownership)

Scope:  a986a089f..82e6f52ca (one commit, detached; made in tests/project_files/worktrees/c5a).
        16 files: tools/resources/image_geometry.py (new), tools/livehtml/watcher.py, sphinx_documents.py,
        reload_response.py, tools/resources/prepared_tree.py, managed_command.py, resource_names.py,
        tools/launcher.py, tools/incremental_build/warm_start.py; tests/resources/test_image_geometry.py (+ data
        fixture), test_managed_command.py, test_prepared_tree.py, tests/livehtml/test_watcher.py,
        tests/architecture/test_architecture.py, tests/manual_read_audit/sitecustomize.py.
Reviewer: independent subagent (cp8 c5a review); read-only on the main checkout and on worktrees/c5a.

## Method

Read: `.cursor/skills/independent-review/SKILL.md`; architecture-technique-guidelines §11; the C5 plan §1 (image
geometry), §5 C5a, §6 risks; §Q owner addenda 07:05, 14:40, 15:04 in CONDUCTOR-RESUME-PROGRAM.md; the
implementer's STATUS.md, protection_off.txt, cross_version.txt, pyright_compare.txt, measure/summary.json (as claims
to test, not as proof). Full diff of every changed file read line by line against a986a089f.

Run (my own scripts, in scratch worktrees under `scratchpad/cp8/c5a-review/`; none of the author's scripts reused):

| Check | Script / command | Result |
|---|---|---|
| Focused suites at 82e6f52ca | `pytest -n 4 tests/architecture tests/resources tests/livehtml tests/build_config` | 322 passed, 1 skipped |
| Behavioural differential, old vs new, same inputs | `scripts/diff_old_new.py` run on a986a089f `tools/` and on 82e6f52ca `tools/` (SVG, SVGZ, PNG with DPI, JPG, unreadable PNG, nested dir, vi override in both `images` and `_images`, fr override outside codes; image_state, startup_geometry ×2, image_delta ×10 event sets × published/unpublished, affected_documents for each, save_geometry_changes ×10, stdout) | 55 outputs compared (signatures scrubbed, they differ only by temp-dir inode): **0 differ** |
| Persisted manifest cross-version, both directions, same tree | `scripts/new_to_old.py` | old→new and new→old cold writes byte-identical (1,333 B); a986a089f warm run over a C5a-written record leaves bytes and mtime unchanged; decoded state and startup output identical |
| Warm-start signature inputs | import `warm_start.ROOT_RECORDS`, `sphinx_documents.{GEOMETRY,REFS,OWNER_SEPARATOR,IMAGE_SUFFIXES}`, `STABLE_LAYOUT` on both sides | identical values and identical tuple order |
| Logic added? | `ast` statement census of the 9 production files, docstrings excluded | executable statements **2,035 → 2,035**; moved geometry function bodies 136 → 135 statements; imports 161 → 171; module constants 145 → 140; defs 151 → 153 |
| Architecture report | `python3 -B tests/architecture/test_architecture.py` | 130 modules, 436 edges; SCCs [2, 14, 4]; image_geometry in no SCC; CEILINGS equal the collection sizes (6/30/3/1/4/25/24/7/2/16) |
| Architecture negative controls (own) | wt2: plant function-level `from livehtml import watcher` in image_geometry; plant top-level `import livehtml.sphinx_documents` in image_geometry; re-plant a function-level `from livehtml.watcher import LIVE` in managed_command | all three fail the architecture test (the third reports both "New import inside a cycle" and "Layering violation" for managed_command → watcher) |
| Mutations (own, 16) | `scripts/mutate.py` on 82e6f52ca; survivors re-run on the full `tests/` tree; equivalent mutations on a986a089f (`scripts/mutate_base.py`) | see F1 |

## Findings

### F1 · should-fix · tests: eight behaviours of the moved/inlined code have no test (all pre-existing)

16 own mutations at 82e6f52ca (`c5a-review/mutations.txt`), survivors re-run on the whole `tests/` tree
(`mutations_full.txt`, 1,402 passed each), equivalents on a986a089f (`mutations_base.txt`):

| id | file:function | mutation | 82e6f52ca (full suite) | a986a089f (focused) |
|---|---|---|---|---|
| M1 | image_geometry.image_delta | `None` not a change | killed | – |
| M3 | image_geometry.affected_documents | override never shadows shared | killed | – |
| M7 | image_geometry._render_size | raster size always re-measured | killed | – |
| M8 | resource_names.LOCALE_IMAGE_DIRECTORIES | drop `_images` alias | killed | – |
| M9 | prepared_tree.reload_languages | shared writes no longer widen | killed | – |
| M12 | prepared_tree.is_english_preparation | language list ignored | killed | – |
| M15 | image_geometry.read_geometry | invalid record accepted | killed | – |
| M16 | watcher.Coordinator.process | STATIC_PUBLICATION test inverted | killed | – |
| **M2** | image_geometry.geometry_snapshot | records of languages outside *codes* dropped | **survives** | survives (B2) |
| **M4** | image_geometry.save_geometry_changes | removed image keeps its record | **survives** | survives (B4) |
| **M5** | image_geometry.touches_any | suffix-less ancestor (directory rename/removal) ignored | **survives** | survives (B5) |
| **M6** | image_geometry.save_geometry_changes | directory event not expanded to the owner's images | **survives** | survives (B6) |
| **M10** | prepared_tree.STATIC_PUBLICATION | value changed to `existing-statics` | **survives** | survives (B10) |
| **M11** | launcher.main (inlined select_live) | resolved build root not copied back to *args* | **survives** | survives (B11) |
| **M13** | image_geometry.image_delta | `published_images` ignored (source bytes compared) | **survives** | survives (B13) |
| **M14** | image_geometry.startup_geometry | no change ever detected → no document re-rendered after an offline image edit | **survives** | survives (B14) |

None is a regression: each survivor also survives at the base, and the only geometry tests the commit touched
were moved 1:1 (`test_warm_geometry_no_header_reads`, `test_corrupt_geometry_is_rebuilt`,
`test_geometry_with_rational_dpi_round_trips`; `affected_documents` was imported but unused in the old
test_watcher.py). But C5a is the change that claims ownership of this code, and three survivors sit on lines
C5a itself rewrote: M10 (STATIC_PUBLICATION is now *computed* as `PUBLICATION_PREFIX + STATIC_DIR.removeprefix('_')`
instead of the literal `'existing-static'`), M11 (select_live inlined into launcher.main), M5 (touches_any
re-implemented with `is_relative_to`). My reading and differential (below) show all three equivalent today, but
nothing pins them. Required before acceptance of the ownership move: tests for M14 (startup/one-shot after an
offline image change re-renders the referencing documents), M13, M11, M10 (equality with the value
`refresh_shared_static` actually reports), M2, M4/M6, M5. Each with a protection-off proof.

### F2 · should-fix · ownership/process: `resources.image_geometry` is a new module the owner has not approved

- Plan §5 C5a names `resources.images`. Owner 15:04 Q2 approved exactly two new modules
  (`livehtml/language_renders.py`, `common/serving_control.py`). Nothing in 14:40 or 15:04 approves a third.
  The commit subject cites "owner 2026-12-19 14:40/15:04", which reads as owner authority for the module; STATUS.md
  says "owner 15:04 allows a new module for a distinct responsibility" — the 15:04 text does not say that.
- The technical justification holds and I verified it: `resources.prepared_tree` imports `resources.images`
  (prepared_tree.py:20), and the geometry needs `prepared_tree.load_manifest/save_manifest/override_inventory`,
  so geometry inside images.py would create images ↔ prepared_tree. Guidelines §11 ("add a module and wire it
  in") supports a module. It is one concept with one persisted state (GEOMETRY) plus the REFS reader that
  consumes it; its docstring needs an "and", which §11 flags as a review prompt.
- Import direction is clean: image_geometry imports only `common.constants`, `resources.images`,
  `resources.prepared_tree`, `resources.resource_names`; importers are watcher, sphinx_documents, managed_command,
  warm_start (all downward); not in any SCC (architecture report).
- Action: record the deviation for owner ratification (or explicit conductor decision citing §11) and correct the
  plan's "resources.images" target and the commit/LEDGER wording, before publication.

### F3 · should-fix · ownership: the persisted record still has writers and a key-format parser outside its owner

`image_geometry`'s docstring says it is "Owner of the record and its format". But:
- `resources/managed_command.py:run_managed` (lines 98–105) writes `root / GEOMETRY` with `save_manifest` itself
  and encodes the key format (`key.startswith(OWNER_SEPARATOR)` ⇒ shared record) to decide which records a
  single-language build may acknowledge — persistence policy and key-format knowledge outside the owner.
- `livehtml/watcher.py:run_live` (line 1528) writes `save_manifest(root / GEOMETRY, *geometry)` directly.
Behaviour is unchanged from the base (pre-existing), and the new test
`test_single_language_build_keeps_the_shared_geometry_record` pins it. But owner 14:40 asks to keep orchestration
apart from persistence; a single `image_geometry` commit function (e.g. `commit_startup_geometry(root, records, *,
languages=None)`) would make the owner claim true and remove `OWNER_SEPARATOR` from managed_command.

### F4 · should-fix (minor) · docstrings and type hints on moved code (§Q 07:05)

- All functions in image_geometry.py, `is_english_preparation`, `reload_languages`, `touch_reload_markers` have
  complete parameter and return annotations (checked with `ast`).
- Public functions without `:param:` fields although they take parameters: `touches_any`, `decode_geometry`,
  `image_state`, `read_geometry`. `raster_size` has no `:returns:`. STATUS.md C5a-1 ("All of image_geometry.py has
  … `:param:`/`:returns:` docstrings") is therefore overstated.
- Module docstring (image_geometry.py:12) cites `tests/resources/test_images.py`, which does not exist; the test is
  `tests/resources/test_image_geometry.py`.
- `Geometry = tuple | None` and `raster_size(geometry: Any) -> Any` are weak; `tuple[Any, ...] | None` and
  `-> list | tuple | None` would say more. Note-level.

### F5 · note · `touches_any` is a generic path predicate placed in the geometry module

`watcher.Routing.route` now calls `image_geometry.touches_any` for **static** roots too (watcher.py ~187), so a
non-geometry routing decision depends on the geometry module, and `watcher.below` keeps a second copy of the same
"below" relation. Behaviour equals the old `Routing._touches_any` (PurePath.relative_to and is_relative_to apply
the same parent test). Consider a path helper in a common module, or leave it in Routing and pass it in.

### F6 · note · `is_english_preparation` compares with `list(codes)`, slightly looser than the old `== codes`

Old watcher and managed_command compared `report['languages'] == codes` strictly. The new owner accepts any
iterable in the same order (its test passes a tuple). Production callers all pass the `list` from
`generated_assets.language_codes`, and `prepare_actual` reports `list(codes)` (prepared_tree.py:450), so neutral.

### F7 · note · import cost of the Sphinx extension

`livehtml.sphinx_documents` is loaded in every Sphinx process and now imports `resources.image_geometry` at top
level (plus `resources.images.signature`, formerly function-level). `-X importtime`, one cold run each, after
`sphinx.application`: sphinx_documents cumulative 26.8 ms → 35.6 ms; new loads `gzip` 0.3 ms, `xml.etree.ElementTree`
2.1 ms, image_geometry self 2.2 ms. Uncontrolled single sample; small, but not zero, and not disclosed.

### F8 · note · persisted manifest and REFS compatibility: verified

- Old→new and new→old cold writes on the same tree are byte-identical (1,333 B, SVG + PNG with DPI + unreadable
  SVG + vi override in `images` and `_images`). A base (a986a089f) warm run over a C5a-written record neither
  rewrites nor touches it (bytes and mtime equal). Same for C5a over a base record (author's fixture test, and
  `test_manifest_written_at_head_is_read_unchanged` kills M7).
- Format names (`GEOMETRY`, `REFS`, `OWNER_SEPARATOR`, `IMAGE_SUFFIXES`, `GeometryField`, `GeometryKind`) have the
  same values; key order is `json.dumps(new)` of the same dict construction order (identical bytes prove it).
- Warm-start: `warm_start.ROOT_RECORDS` is the identical tuple, in the same order, on both sides.
- `01123540e` is an ancestor of a986a089f and watcher.py / sphinx_documents.py / prepared_tree.py are identical
  between them, so the fixture's provenance claim is sound.

### F9 · note · `removed` retirement is behaviour-neutral: verified

At a986a089f, `affected_documents(root, codes, changes, removed, previous)` never reads `removed` (removal is
detected as `new == MISSING_IMAGE`); `image_delta`'s `removed` set and `startup_geometry`'s `removed` fed only
that parameter. Callers at base: `watcher.Coordinator.process` (two sites) and `startup_geometry`; no test called
`image_delta`; `managed_command` uses only `startup_geometry`, whose return shape is unchanged. Differential:
10 event sets including a removed override (`o.svg`) and a never-existing name (`gone.png`), both
`published_images` modes — affected documents and the `STAGE6 unresolved image` stdout identical.

### F10 · note · `select_live` inlined into `launcher.main`: identical

Old: `probe = copy.copy(args); probe.command = 'resources'; select(probe, repo, True); args.build_root =
probe.build_root; return True` (return value unused by main). New: same statements with
`LauncherCommand.RESOURCES` (a StrEnum equal to `'resources'`), same `select` (already imported in main),
inside the same `try/except (OSError, ValueError, RuntimeError)`, reached only when `managed_live`. Non-live and
unmanaged modes never executed it before or after. Not covered by any test (F1, M11).

### F11 · note · cycle-edge removals and CEILINGS are genuine, not loosened

- The architecture test deletes-or-fails stale entries (`_stale`, test_architecture.py:670–708, 738), so the five
  removed entries had to go once the edge disappeared; CEILINGS now equal each collection's size exactly.
- Re-planting a function-level `from livehtml.watcher import LIVE` in managed_command fails both the cycle check
  and the layer check; planting `from livehtml import watcher` (function level) or `import
  livehtml.sphinx_documents` (top level) in image_geometry also fails.
- `launcher → managed_command` stays in CYCLE_EDGES correctly: SCC-4 (launcher, watcher, managed_command,
  sphinx_static_assets) remains until C5b (edge C10). `_COMPOSITION` text updated accordingly.

### F12 · note · test-patch targets and line accounting

- No silent patch targets: every `patch('…')` string naming a production module resolves to a name read at call
  time — `resources.image_geometry.image_size/signature` (module globals used by `geometry_snapshot`),
  `resources.managed_command.startup_geometry` (imported into and called from managed_command),
  `livehtml.watcher.save_geometry_changes` (called from `Coordinator.process`; M16 and the author's protection-off
  row show it is live). No remaining reference to any removed watcher/sphinx_documents name in tools/, tests/ (outside
  project_files) or build_files. The manual_read_audit probe now names image_geometry.py, where `image_size` lives.
- Line accounting is honest: `ast` census of the 9 production files gives executable statements 2,035 → 2,035;
  the moved geometry function bodies 136 → 135 (−4 for `removed`, +3 for `raster_size`/`_shared_images`/typed
  dict in `_geometry_paths`). The six-category "+20 executable" is line splitting of `a; b` statements and wrapped
  signatures, not logic.

## Earlier findings

None open against C5a before this review (auditor rounds C5a-1..C5a-4 were the implementer's own loop; C5a-1
docstring claim is partly contradicted by F4).

## Verdict

**Accept after fixes. Nothing blocking.**

Persisted manifest, REFS and warm-start inputs are unchanged in both directions; the moved code is
behaviour-identical on every path I exercised (55/55 outputs), including the `removed` retirement and the
inlined `select_live`; the C9 edge and its baselines are genuinely gone.

Before publication: F2 (owner ratification of the third new module, and the commit/plan wording), F1 (tests
for the eight unprotected behaviours, with protection-off proofs — M14, M13, M11 and M10 first), F3 (one writer
of the geometry record), F4 (docstring gaps and the wrong test path). F5–F7 are for the conductor's judgement.

Scratch worktrees used (`c5a-review/wt`, `wt2`, `basewt`) were left clean and removed with `git worktree remove`.
Scripts and raw outputs: `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5a-review/` (`scripts/`,
`mutations*.txt`, `old.json`, `new.json`).

---

## Fix verification (fa0d9c025, CP8 C5a-b, on top of 82e6f52ca)

Method: I made a detached scratch worktree `c5a-review/fx` at fa0d9c025, read the full diff against 82e6f52ca, and ran only my own scripts. I did not reuse the author's evidence scripts; I read f1_mutations.txt, full2.txt and importtime.txt only to compare against my results. The worktree was clean afterwards and has been removed with `git worktree remove`. Raw outputs: `c5a-review/mutations_fx.txt`, `old2.json`, `fx.json`, and `scripts/mutate_fx.py`.

### Runs

| Check | Result |
|---|---|
| Full suite at fa0d9c025 (`pytest -n 4 tests`) | **1,413 passed**, 2 skipped, 32 subtests. The author's full2.txt reports 1,366 passed / 28 subtests, so it was not taken on this tree; my run replaces it. |
| Focused suites (architecture, resources, livehtml, build_config, test_common_utils) | 335 passed, 1 skipped |
| Architecture report | 130 modules, 436 → 438 edges (watcher → common.utils and image_geometry → common.utils). SCCs are still [2, 14, 4]; image_geometry and common.utils are in none of them. Private uses: still 30. |
| My `diff_old_new.py`, a986a089f vs fa0d9c025 | **55/55 outputs identical** (signatures scrubbed) |
| My `new_to_old.py` | cold writes byte-identical (1,333 B); a base warm run over a C5a-b record keeps its bytes and mtime; decoded state and startup output are identical |
| The 8 review survivors, re-applied at fa0d9c025 | **8/8 killed**: M2, M4, M5 (now in common.utils), M6, M10, M11, M13, M14. Each is killed by its named new test. |
| New-code mutations | P1 (`keep_shared` ignored), P2 (JSON normalisation dropped from `publish_geometry`) and P3 (managed_command passes `keep_shared=False`): all killed |
| Single-writer guard, control | planting `save_manifest(root / GEOMETRY, …)` in managed_command fails `test_only_publish_geometry_writes_the_record` |
| `ET.ParseError` subclass of `SyntaxError` (it justifies removing `ET.ParseError` from the except tuple) | True on the project's Python 3.14 |
| Import cost (`-X importtime`, cumulative for `livehtml.sphinx_documents` after `sphinx.application`, 3 cold runs each) | base 27.2 / 20.9 / 28.1 ms; fix 24.7 / 25.1 / 27.8 ms. Same range, so F7 is resolved. The author's importtime.txt shows about +2 ms, which is within this noise. |

### Owner 18:05 conditions

| Condition | Status | Evidence |
|---|---|---|
| One owner (calculation, validation, record, publication) | met | `image_geometry` now holds the shared-record rule and the JSON normalisation. managed_command no longer imports `GEOMETRY`, `OWNER_SEPARATOR` or `save_manifest`. |
| One writer | met in today's tree; the guard has blind spots (V1) | A grep of tools/ shows the only uses of `GEOMETRY` outside the owner are reads: warm_start ROOT_RECORDS fingerprint (stat only), sphinx_documents `load_manifest`, watcher `.is_file()`. |
| Reuse durability | met | `publish_geometry` → `prepared_tree.save_manifest` → `images.atomic_json`, the existing durable write that also skips unchanged content. No new I/O code. |
| No reverse dependency on watcher; no new cycles | met | See the architecture report above. `common.utils` imports only `common.constants` and the standard library. |
| Superseded code and forwarding wrappers removed | met | `touches_any` exists only in common.utils, with no re-export from image_geometry. `publish_geometry` carries real policy (keep_shared, normalisation), so it is not a forwarding wrapper. Note: `watcher.below` still overlaps `touches_any` in meaning (as before). |
| Permanent tests for the 8 behaviours | met | 8/8 killed, see above |
| Documentation standards | met for the changed code | Every public function in image_geometry and the new `touches_any` documents all its parameters, and its return value where it has one. The stale `test_images.py` path is fixed. Types now include `Record`, `Size` and `tuple[Any, ...]`. Pre-existing gaps in other common/utils functions (`format_duration`, `canonical_json`, `timing`) are untouched and out of scope. |
| 55/55 equivalence and byte-identical manifests | met | My own reruns above |

### Behaviour changes made by the fix

- `startup_geometry` now returns `(old, new)` without JSON normalisation; `publish_geometry` normalises at write time instead. I checked both callers: they pass the tuple straight to `publish_geometry` and nothing reads or mutates it in between (watcher.run_live:1515→1528, managed_command.run_managed:81→98). Normalising later instead of earlier leaves the written bytes the same, as the differential and byte checks show. `new` can now share record dicts with `old` until publication, which is harmless because nobody mutates them; `keep_shared` builds a new dict.
- `image_size` imports gzip and ElementTree lazily. ImportError is still caught, and ParseError is still caught through SyntaxError.

### V1 · should-fix · the single-writer AST guard has blind spots

I fed snippets to `tests/resources/test_image_geometry.py:geometry_writes` (the guard itself):

| Write pattern | Guard |
|---|---|
| `save_manifest(root / GEOMETRY, …)` (control) | seen |
| `atomic_json(root / ig.GEOMETRY, …)`; `open(root / GEOMETRY, 'w')` + `json.dump` | seen |
| path bound to a variable first (`p = root / GEOMETRY; save_manifest(p, …)`) | **missed** (its docstring admits this) |
| aliased import (`from resources.image_geometry import GEOMETRY as RECORD`) | **missed** |
| loop over record names (`for n in (GEOMETRY,): save_manifest(root / n, …)`) | **missed**. This is how warm_start already handles its ROOT_RECORDS (read only today). |
| `shutil.copyfile(…, root / GEOMETRY)`, `os.remove(root / GEOMETRY)` (callees not in `WRITE_CALLS`) | **missed** |
| file name built by concatenation; a helper called with `GEOMETRY` as an argument | **missed** |
| read-only `open(root / GEOMETRY).read()` | flagged (a false positive; noisy but safe) |

Today's tree has no writer in any of these forms (grep above), so the condition is met *now*. But the guard is the permanent protection, and the likeliest future writers (path variables, loops over record names, aliases) get past it. My recommendation is not to widen the call list but to invert the check: every use of the name `GEOMETRY`, or the file name string, outside `resources.image_geometry` must be on an explicit list of read sites (warm_start ROOT_RECORDS, sphinx_documents.dimensions, watcher.run_live `is_file`). Resolve `import … as` aliases, and keep the planted-writer negative control. That costs less code than the current call-name heuristic and closes every row above except string concatenation.

### V2 · note · function-level imports conform to the standards

`.cursor/skills/implementation-review/SKILL.md` allows a function-level import "only for a documented reason (optional dependency, measured start-up cost) written beside it". The new gzip/ElementTree imports in `image_size` carry that comment ("start-up cost, CP8 C5a review F7"). The cost is measured in the author's importtime.txt and in my runs. They hide no cycle: both are standard library. The older function-level imports in the module (PIL; `sphinx.util.images`) carry the same kind of comment. Conformant.

### V3 · note · `touches_any` in `common.utils`

It is a general event-path predicate and is now used by both watcher.Routing (image and static roots) and image_geometry; common is the lowest layer, and the move adds no cycle. That resolves F5. The overlap with `watcher.below` remains, a small duplication left as before.

### Status of the earlier findings

| Finding | Status |
|---|---|
| F1 (8 untested behaviours) | resolved in fa0d9c025: 8/8 mutations killed by permanent tests |
| F2 (owner approval of the module) | resolved by the owner's 18:05 approval |
| F3 (writers outside the owner) | resolved in fa0d9c025: one writer, `publish_geometry`. The guard needs strengthening (V1). |
| F4 (docstrings and type hints) | resolved in fa0d9c025 |
| F5 (`touches_any` placement) | resolved, now in common.utils (V3) |
| F6 (`list(codes)`) | note, unchanged, acceptable |
| F7 (import cost) | resolved: lazy imports, same range as the base |
| F8–F12 | still hold: equivalence and bytes rechecked |

### Verdict on the fix

**Accept. Nothing blocking.** Every 18:05 condition is met in the tree. One should-fix remains: V1, strengthening the single-writer guard so it protects against future writers rather than only today's form. It can land as a follow-up before C5 closes. Also, the author's full-suite evidence (full2.txt, 1,366 passed) was not taken on fa0d9c025; use my run (1,413 passed) or rerun.
