# CP8 C3f architecture review: markers versus the paragraph table (pre-implementation)

HEAD f75f32827. Phase 1 only: measured, nothing in the repository changed. Skills applied: `architecture-review`,
`code-retirement` (record §1), owner 00:05 retirement audit (§3a) as a plan. Evidence: `$S/cp8/c3f/` (S =
`/private/tmp/claude-501/s/796286061145/scratchpad`): `summary.json`, `latency-pooled.json`, `bench/`, `runs/*/`,
`consumers.md`, drivers `matrix.zsh`, `matrix2.zsh`, `tools/*.py`.

## Problem

Two implementations locate a document's translated elements for the one MIHR lane:
- **paragraph table** (`BF_LIVEHTML_MIHR_MARKERS` unset/0, the default): `native_occurrences`/`_native_positions`
  bind standalone `<p>` paragraphs (`is_plain_paragraph`) by their `render_paragraph` bytes; prepare renders old and
  new with two `render_paragraph` calls; 12-document limit; a page outside the pool declines (native).
- **markers** (`=1`): `marker_occurrences`/`bind_published`/`_marker_fragments` bind any element Sphinx writes for a
  marked node (`is_marked_paragraph`, element-local inline markup), prepare renders the whole document once;
  64-document limit; a page outside the pool is bound on demand.

Principle 1 (one authoritative implementation per responsibility) asks for one. Done when one locator remains,
its coverage is at least the other's in saves that publish, output is byte-identical to native Sphinx, and the
cost is measured.

## Measurements (disposable Reduced Manual, f75f32827)

Setup: detached worktree `$S/cp8/c3f/wt` at f75f32827; `fixture.py prepare` into `$S/cp8/c3f/rm` with the
catalogues copied from `blender-manual-test/tests/locale` (sha256 vi `9e4533ba…`, fr `188190c5…`, verified
before and after every row; the original was only read); 56 RST documents, cold en/vi/fr build 22.8 s.
Flags as the C3 qualification: `BF_LIVEHTML_PARALLEL_LANGUAGES=1 BF_LIVEHTML_MIHR_PARTITION=1`, harness defaults
(authoritative Git on, profiling on), `BF_LIVEHTML_MIHR_MARKERS=0|1`. Rows ran one at a time.

**Machine:** no test suite or other benchmark ran during the rows (checked with `/bin/ps`: only this matrix's
processes). It was not idle: the desktop (WindowServer, a Chrome renderer at 10–30 % CPU) kept load average at
2.2–3.6 on 10 cores during the latency rows (00:54–01:01 UTC); it rose to 6.4 only during this matrix's own
oracle builds. Treat differences under ~10 ms as noise-level.

### 1. Coverage (which saves each locator can take)

a) Tables stored by the production code after a native render (`tools/table_coverage.py`: LiveHTML, one save
touching every document in batches of ≤ 12, receipts' `mihr_fragment_base.documents[doc].paragraphs` read
back), 47 documents that have a qualifying message in both languages; denominators are translated messages
in the doctrees:

| | vi translated 4,082 | fr translated 3,859 |
|---|---|---|
| shape: plain paragraph / marked | 806 (19.7 %) / 3,117 (76.4 %) | 1,005 (26.0 %) / 2,935 (76.1 %) |
| bound, paragraph table | 804 (19.7 %), 45 documents | 980 (25.4 %), 45 documents |
| bound, markers | 2,741 (67.2 %), 47 documents | 2,618 (67.8 %), 47 documents |
| bound by both / markers only / table only | 678 / 2,063 / **126** | 851 / 1,767 / **129** |

b) The same comparison in one warm in-process Sphinx (`tools/locator_bench.py`, production functions, all 56
documents, same captured occurrences for both): vi 816 vs 2,846 identities, fr 1,017 vs 2,706; table-only
again 126 / 129 (identical sets), markers bind 50 documents, the table 46/47; `bind_published` binds 50.

c) **Table-only messages** are all on the two largest pages (vi: scene_gltf2 84, glossary/index 42; fr: 97, 32).
They are plain paragraphs the marker table drops by the 48,000-character bound (`MAX_BASELINE_CHARACTERS`):
markers bind more messages earlier in the page and the bound keeps page order. They are **not lost saves**:
a save of one finds it unbound and `bind_published(prefer=changes)` binds it. Row `evicted` (glossary/index,
the 41 vi / 32 fr evicted messages, 10 rounds): markers 20/20 saves MIHR, 0 native; paragraph table 20/20
MIHR; oracle on those messages (markers) identical. Cost: see 4.

d) Real saves, rotating cold pages (row `cold`, 3 pages, one page per save, 30 rounds): paragraph table
28 of 56 saves native (every edit of a page outside the last render), markers 0 of 56. Partition refusals
seen in the coverage runs (fr `vr_scene_inspection`, `library_overrides`: "Find and MIHR occurrence scopes
differ", the known stale French locations) are locator-independent.

### 2. Cold-page cost of markers

| | p50 | p95 / max | n |
|---|---|---|---|
| `bind_published` in LiveHTML, 3 small pages (row `cold`) | 8.6 ms | 17.2 ms | 4 |
| `bind_published` in LiveHTML, glossary/index 146 KB (rows `evicted`) | 58.8 ms | 65.7 ms | 15 |
| `bind_published`, warm in-process, all 56 pages vi | 5.7 ms | 32.1 / 64.8 ms | 56 (median of 7 each) |
| same, fr | 5.4 ms | 26.5 / 53.1 ms | 56 |
| what the paragraph table does instead: decline and render natively (row `cold`, ack) | 1,205 ms vi / 1,113 ms fr | 1,387 / 1,307 ms | 12 each |
| … page current (native) | 1,870 / 1,910 ms | 2,240 / 2,625 ms | 12 each |
| markers, same saves (ack) | 345 / 353 ms | 427 ms | 24 each |

Fixed costs markers add:
- **prewarm** (`mihr_marker_render.warm`, once per prewarmed renderer start): 13.8 ms vi, 13.7 ms fr p50
  (n = 10 fresh processes each, max 14.4 ms); a second call 1.9 ms.
- **confirm at every native render of a ticket document** (`marker_occurrences` instead of
  `native_occurrences`, warm in-process, median of 7): p50 4.3 vs 1.3 ms vi, 4.1 vs 1.4 ms fr; p95 26.1 vs
  6.1 ms vi; largest page 53.5 vs 13.0 ms (scene_gltf2 vi). Whole Reduced Manual vi 404 vs 120 ms. A 12-document
  native render took 2.8–4.8 s in the coverage runs in both modes (n = 8 per mode; the difference is below the
  run-to-run spread).

### 3. One-paragraph save latency (the paragraph table's best case)

`soak.py --page addons/rigify/bone_positioning --per-page 1 --rounds 40`, a plain `<p>` bound by both
(the C3 workload), run m0, m1, m0, m1 (ABAB), warm-up rounds excluded. 0 native saves in all four runs.

| | paragraph table | markers |
|---|---|---|
| ack, all saves (n = 144) p50 / p90 / p95 / max | 341.7 / 395.8 / 427.9 / 516.3 ms | 349.2 / 413.4 / 452.3 / 462.2 ms |
| ack, concurrent vi (n = 64) p50 / p95 | 344.9 / 427.9 | 352.1 / 452.3 |
| ack, concurrent fr (n = 64) p50 / p95 | 341.7 / 428.2 | 349.9 / 452.4 |
| ack, single language vi / fr (n = 8 each) p50 | 304.3 / 339.2 | 320.3 / 316.6 |
| `prepare_document` per document (n = 158) p50 / p95 | 10.7 / 13.2 ms | 16.3 / 20.6 ms |
| of which `marker_render` | — | 5.8 / 6.8 ms |
| locator part only, warm in-process (2 × `render_paragraph` vs `marked_elements`), p50 over 46–47 pages | 0.11 ms | 3.5–3.7 ms (p95 13–17 ms) |

Median ack difference markers − table: **+7.0 ms** (bootstrap 95 % interval 2.3–12.6 ms; vi and fr of one
concurrent round are not independent, so the interval is optimistic). On the 146 KB glossary page with
on-demand rebinding the difference is about +55 ms p50 (vi 447 vs 393 ms, fr 459 vs 402 ms, n = 8 each).
**So yes, the paragraph table is faster for one plain paragraph: about 5–6 ms of prepare work per document,
7 ms at the median end to end on a typical page, up to about 55 ms on the largest page.**

### 4. Byte equivalence with a native build (`oracle_check.py`)

| Workload | paragraph table | markers |
|---|---|---|
| plain paragraphs, 3 pages × 2 msgs (`workloads-3pages-baseline`) | ok, 4 MIHR saves, body/doctree/self-contained/served Find identical | ok, 4 MIHR saves, identical |
| marker-eligible, any parent (glossary, rig_features, baking; `marker_workloads.py --top 3`) | ok, but 0 MIHR saves (all native) | ok, 4 MIHR saves, identical |
| table-only (evicted) messages, glossary/index | (MIHR in soak, 20/20) | ok, 4 MIHR saves, identical |

### Measurement caveats
- Reduced Manual only; it does not certify Full Manual latency (REDUCED-MANUAL.md). Full Manual pages are
  larger: the per-document marker costs above grow with page size (the 146–160 KB pages are the upper end here).
- Profile spans are `RenderProfile` wall times; no physical disk I/O claim is made.
- `locator_bench.py` captures occurrences from the translated read form (as `bind_published` does), not the
  pre-Locale capture of a native render; the LiveHTML table counts in 1a are the production numbers.

## Architecture-review record

```
Problem:                 two locators for one operation (find a document's translated elements, replace them);
                         keep one.
Existing implementations: paragraph table (native_occurrences, _native_positions, _PARAGRAPH, render_paragraph,
                         is_plain_paragraph, PARAGRAPH_PARENTS, _plain_parent, markers-off branches of _eligible,
                         capture_occurrences, prepare_document, parsed_once(inline=False)); markers
                         (marker_occurrences, bind_published, _marker_fragments, mihr_marker_render.*).
Authoritative owner:     translations.mihr_multi_occurrences (marker_occurrences / bind_published /
                         prepare_document) with translations.mihr_marker_render (render) — surviving.
Callers / imports:       mihr_multi_proof.confirm (via i18n_shards handle_page hook), mihr_multi_render
                         (_prepare_documents, on-demand binding), prewarmed_sphinx (warm). No new import; the
                         function-level imports of marker_occurrences/bind_published/warm can become top-level
                         if no cycle results (check with the walker; otherwise leave as they are).
Persisted format change: none. Receipt table rows keep [source, line, text, start, end]. A table bound by the
                         paragraph table before the upgrade is re-verified by the marker prepare (_valid_table,
                         old bytes page[start:end], spliced page must contain the body Sphinx writes once);
                         a mismatch refuses that document (native), never publishes wrong bytes. Test to add.
Concurrency / recovery:  unchanged (same proof, acknowledgement, partition and native fallback).
New switch:              none. See the switch decision below (owner).
New concepts:            none.
Tests:                   see the retirement plan; negative controls listed there.
```

## Proposal: retire the paragraph table, keep markers

Justification: markers cover 3.4× (vi) / 2.7× (fr) the messages, every page (cold pages included, where the
table forces a 1.1–1.2 s native render instead of a ~0.35 s publication), the 64-document limit, and the
on-demand binding that also rescues the messages its own character bound evicts. Their price is a few
milliseconds per document (+7 ms median per one-paragraph save, +3 ms per document at native confirm,
13.7 ms once per renderer start), up to ~55 ms on the largest pages. Keeping the table only to save 5–6 ms on
plain paragraphs would keep a second implementation, a second eligibility rule and a second document limit,
which principle 1 rules out. Alternative considered and rejected: a hybrid (table for plain `<p>`, markers
for the rest) is exactly the two-implementations state.

## Code-retirement record (skill `code-retirement` §1)

```
Surviving implementation: mihr_multi_occurrences.marker_occurrences / bind_published / _marker_fragments /
                          prepare_document (marker branch); mihr_marker_render.marked_elements / _render / warm.
Replaced:                 native_occurrences, _native_positions, _PARAGRAPH (regex, mihr_multi_occurrences),
                          _markers(), the markers-off branches of _eligible / capture_occurrences /
                          prepare_document, render_paragraph, is_plain_paragraph, PARAGRAPH_PARENTS,
                          _plain_parent (mihr_paragraph_group), the `inline` parameter of
                          mihr_parse.translated_paragraph / parsed_once (every remaining caller passes True:
                          prepare_document after C3f, mihr_rst_edit), MAX_MIHR_DOCUMENTS=12 and the switch in
                          mihr_document_limit() (one limit, 64; the function becomes a constant read by
                          watcher, compiler_receipt, incremental_compiler, mihr_multi_proof._routes,
                          mihr_multi_render), the env condition of binds_on_demand (keeps `not native_only`),
                          the env condition around warm() in prewarmed_sphinx.
Compatibility:            receipts whose tables the paragraph table bound (re-verified, see above);
                          receipts with PENDING_MO tracked under the 12 limit (a subset of 64: valid).
Qualification required:   the owner's 09:26 / 06:02 list with markers as the only locator (below).
Tests to transfer:        see table below.
Retirement condition:     the default-change qualification passes with markers on (it is the same code path).
Owner of the retirement:  Conductor, C3f commit, placed with the default change (see "Interaction").
```

Kept (not paragraph-table specific): `has_inline`, `source_message` (capture), `local_inline`,
`is_marked_paragraph`, `node_source`, `is_message`, `MAX_PARAGRAPHS`, `MAX_BASELINE_CHARACTERS`,
`livehtml.fragments.native_patches` (DOM patches for plain `<p>` old/new under either locator).

### Test reconciliation

| Test | Covers | Action |
|---|---|---|
| 79 `[paragraph-table]` parametrisations (`test_mihr_multidoc_native` 32, `test_mihr_one_document_native` 45, `test_mihr_paragraph_parents` 1, `test_mihr_partial_pins` 1) | the same behaviours on the retired locator | drop the `'0'` parameter (`LOCATORS` → markers only); the `'1'` instances already assert the surviving behaviour |
| Locator-divergent expectations (`test_mihr_one_document_native.py:388-391, 529-532, 628-638, 748`; `test_mihr_multidoc_native.py:429`) | markers branch is the surviving behaviour | keep the markers expectation, remove the table branch |
| `test_mihr_bounds.OccurrenceBoundTests` (256 rows, 48,000 chars via `native_occurrences`) | bounds the survivor still enforces | transfer to `marker_occurrences` (bounded in page order, `prefer` first) and keep the `_splice` release test |
| `test_mihr_bounds` `MAX_MIHR_DOCUMENTS = mihr_document_limit()` | document limit | keep, against the single constant (64) |
| `test_mihr_paragraph_parents.test_definition_and_admonition_bodies_are_plain_paragraphs_lists_are_not`, `test_definition_paragraph_html_is_the_standalone_fragment` | only the retired parent rule / `render_partial` fragment | delete |
| `test_mihr_paragraph_parents.test_multi_line_source_paragraph_proves_its_occurrences` | capture of multi-line paragraphs | keep the markers case |
| `test_mihr_partition.test_an_included_occurrence_parsed_from_another_directory_is_refused` | the `node_source` guarantee (via `is_plain_paragraph`) | transfer to `is_marked_paragraph` (same guarantee, survivor) |
| new: upgrade compatibility | a receipt table bound by the paragraph table, then a marker save | MIHR identical or per-document native, never a wrong page (negative control: skip the body check in `_marker_fragments` → must fail) |
| new (if the switch stays, option A): `BF_LIVEHTML_MIHR_MARKERS=0` | disable switch | every translation save native (per-document), unset = markers |

Negative controls (disposable worktree only): re-add a `native_occurrences` import → architecture check
fails (RETIRED_SYMBOLS); make `confirm` bind nothing → the multidoc direct-publication tests fail; remove
`prefer` from `bind_published` → a new evicted-message test fails (glossary-size page fixture or a bounded
fixture with more than 48,000 characters).

### RETIRED_SYMBOLS additions (`tests/architecture/test_architecture.py`, floor 14 → 14 + n)

`native_occurrences`, `_native_positions`, `render_paragraph`, `is_plain_paragraph`, `PARAGRAPH_PARENTS`,
`_plain_parent`, `MAX_MIHR_DOCUMENTS_MARKERS`, and, if the function becomes a constant, `mihr_document_limit`.
Not `_PARAGRAPH` or `_markers` as bare patterns (`livehtml.fragments` has `_PARAGRAPH_OPEN`/`_PLAIN_PARAGRAPH`;
the patterns are regex alternatives, so they would need `\b…\b`, and `_markers` is too generic). If option B
below: `BF_LIVEHTML_MIHR_MARKERS` joins the RETIRED_SWITCHES inventory line and `ENV_MIHR_MARKERS` joins
RETIRED_SYMBOLS.

### Tooling and docs to update in the same change
- Reusable conductor tools that import the retired rule: `marker_coverage.py` (`fragment` column),
  `reduced_workloads.py` (`is_plain_paragraph` default class, `--baseline` docstring), `eligibility_inventory.py`
  (`eligible_now` is the paragraph rule). Switch them to `is_marked_paragraph` or drop the column; they stay
  as qualification tooling.
- Frozen evidence stays unchanged: `cp8-analysis/c4/c4p4/evidence/item1/*`, reviewer-pack scripts (18 `export
  BF_LIVEHTML_MIHR_MARKERS=1`), C3 qualification drivers.
- Docs: `tests/README-warm-benchmark.md:163-164`, `report-switches.md` (row :18, :48, F7, F9), `REDUCED-MANUAL.md`
  note 3, `CODE-CONSOLIDATION-REPORT.md:99`, `c3/plan.md` §8 (status), LEDGER row, `mihr_marker_render`
  docstring ("Replaces render_paragraph…", "Switch: …").
- Harness flag tuple `tests/conductor/repository_sessions.py:51` (keep if option A, drop if B).

## Decisions for the owner

1. **The disable switch (conflict with a permanent decision).** Owner 09:26 decision 1: "Marker rendering by
   default … Keep the disable switch and safe native fallback"; report-switches row :18 classifies
   `BF_LIVEHTML_MIHR_MARKERS` as a required compatibility control; F7 assumed the paragraph table *is* the
   disabled state. The brief expects C3f to remove the switch. Both cannot hold. Options:
   - **A (recommended):** keep `BF_LIVEHTML_MIHR_MARKERS` as the disable switch, default on (unset or `1`);
     `0` means MIHR does not update translated pages in place: no table is bound and every translation save
     takes the per-document native fallback. Reads shrink from 5 modules to 1–2 (`confirm`, on-demand binding),
     one locator. Honours 09:26 literally.
   - **B:** remove the switch; disabling in-place updates means `BF_LIVEHTML_MIHR=0` (which also turns off
     synchronized Find, DOM, the English adapter and authoritative Git). Simpler, but overrides 09:26.
2. **Ordering with the default change.** With markers the only locator, MIHR's default behaviour changes:
   if C3f landed while the switch still defaults to off, default MIHR would publish no translation save in
   place (every save native: ~1.2 s instead of ~0.34 s, measured in row `cold`). So C3f cannot land before
   the default change. Owner 06:02 put the default change in "a separate final CP8 commit after combined
   qualification". Either (i) C3f follows immediately after that commit (C3f deferred to the end of CP8), or
   (ii) the owner allows C3f and the marker default to be one commit (they are inseparable in effect).
   Recommend (ii) for markers only; the parallel-languages default stays its own commit.
3. **Qualification needed before either (09:26 decision 1 + 06:02 list), on the Reduced Manual with markers on,
   at the exact commit:** equivalence with Sphinx (`oracle_check`, direct, partition, shared message,
   any-parent workloads); one and several documents (incl. > 12, ≤ 64); RST and PO and mixed; concurrent
   languages; Git on and off (`--non-authoritative`, Git-disabled LiveHTML); per-document fallback
   (`--refuse-page`); atomic HTML and Find publication (served Find); interruption, restart, rollback
   (`partition_interrupt`, soak restart, native rollback); upgrade from a paragraph-table receipt; quiet
   performance (save→HTTP p50/p95 per language). The C3 qualification (93572d837) ran markers-on rows but the
   code has changed since (C4 series), so it must be rerun. Full Manual only in CP9 with approval.
4. **Optional follow-up (not C3f, no code proposed):** on the largest pages the marker table's character bound
   evicts messages in page order, and each save of one rebinds the page (15 of 27 prepares in row `evicted`,
   ~55 ms each). Accept as measured, or study the bound order later (C5/C6); it is not a coverage loss.

---

# Addendum (phase 2, owner 01:23): option B, before any code

Owner 01:23 supersedes 09:26 ("keep the disable switch") and 06:02 ("marker default in a separate commit")
for markers: retire the paragraph table completely, remove `BF_LIVEHTML_MIHR_MARKERS`, land C3f and the marker
default in one qualified commit; `BF_LIVEHTML_MIHR` is the sole MIHR control; per-document native fallback is the
only fallback; MIHR is enabled nowhere it was off. Decisions 1–2 above are closed (B, one commit).

## Changes to the plan for option B

- No switch reads remain: `_markers()`, the `confirm` branch, `binds_on_demand`'s env condition, the
  `prewarmed_sphinx` env condition around `warm()` and `mihr_document_limit()` all go. Every reader of the removed
  branches is already inside enabled MIHR (watcher `self.mihr`, compiler `track_pending_mo = BF_LIVEHTML_MIHR`,
  incremental_compiler `mihr`, the durable render's proof, the prewarmed MIHR renderer), so nothing outside MIHR
  changes: a build without `BF_LIVEHTML_MIHR=1` never reaches a locator, a proof or the limit.
- **Document limit:** `MAX_MIHR_DOCUMENTS` becomes the single constant 64 (the qualified marker value, P39);
  `MAX_MIHR_DOCUMENTS_MARKERS` and `mihr_document_limit()` retire. `MAX_MIHR_POOL` (12) is unrelated and stays.
- **Prewarm:** `warm(app)` always runs in the prewarmed renderer (13.7 ms once per renderer start, measured).
- **`mihr_paragraph_group.py`:** table-only names go (`is_plain_paragraph`, `PARAGRAPH_PARENTS`, `_plain_parent`,
  `render_paragraph`). Shared with markers, kept: `MAX_PARAGRAPHS`, `MAX_BASELINE_CHARACTERS`,
  `MAX_MESSAGE_CHARACTERS`, `node_source`, `is_message`, `is_marked_paragraph`, `_unreferenced_caption`,
  `_plain_label`, `local_inline`, `_LOCAL_INLINE`, `has_inline`, `source_message` (each has a marker-path caller:
  `_occurrences`, `capture_occurrences`, `marker_occurrences`, `mihr_parse`, `mihr_multi_render`, `po_delta`).
  The module stays (it is the eligibility and bounds owner for the marker path); its docstring is updated.
- **Architecture checks** (`tests/architecture/test_architecture.py`, only these lines; rebasable over C5b):
  RETIRED_SWITCHES inventory gets `BF_LIVEHTML_MIHR_MARKERS`; RETIRED_SYMBOLS gets `ENV_MIHR_MARKERS`,
  `native_occurrences`, `_native_positions`, `render_paragraph`, `is_plain_paragraph`, `PARAGRAPH_PARENTS`,
  `_plain_parent`, `MAX_MIHR_DOCUMENTS_MARKERS`, `mihr_document_limit`; the floor rises by the number added.
- **Tests:** the reconciliation table minus the option-A disable test; added: upgrade from a paragraph-table-bound
  receipt, and an evicted-message test.

## Configuration migration note

`BF_LIVEHTML_MIHR_MARKERS` is no longer read. Within enabled MIHR (`BF_LIVEHTML_MIHR=1`):
- `=1`: unchanged.
- unset or `=0` (the old default): saves use markers (wider eligibility, on-demand binding of pages outside the
  pool, up to 64 documents per generation, `warm()` at renderer start). Pages are byte-identical to native Sphinx
  either way (oracle). A receipt table bound by the paragraph table is re-verified on first use; a mismatch renders
  that document natively once.
- To turn in-place updates off: unset `BF_LIVEHTML_MIHR` (native Sphinx for every save; this also turns off
  synchronized Find, DOM patches, the English adapter and authoritative Git, which require MIHR).
Without `BF_LIVEHTML_MIHR=1` nothing changes. An old shell may still export the variable: it is ignored (no shim,
owner 01:23), and the architecture check fails if production reads it again.

## Consumer inventory of the switch (f75f32827)

| Where | What | Action |
|---|---|---|
| `tools/common/constants.py` (`ENV_MIHR_MARKERS`, `mihr_document_limit` read) | definition, limit | remove |
| `mihr_multi_occurrences._markers`, `mihr_multi_proof.confirm`, `mihr_multi_render` (on-demand), `prewarmed_sphinx` (warm) | 4 reads | remove |
| `watcher`, `compiler_receipt` (×2), `incremental_compiler`, `mihr_multi_proof._routes`, `mihr_multi_render` | indirect, via `mihr_document_limit()` | read the constant |
| `mihr_marker_render.py` docstring ("Switch: …") | doc | update |
| `tools/launcher.py`, `Makefile`, `make.bat`, `common/build_config.py`, `manual/conf.py` | none (never resolved or forwarded) | none |
| `tests/conductor/repository_sessions.py:51` | harness flag tuple | drop |
| tests: multidoc_native, one_document_native, reconciliation_native, markers_native, edit_pins, older_env_version_pins, paragraph_parents, bounds | patch.dict / parametrisation | remove the switch |
| `tests/README-warm-benchmark.md:163-164` | live doc | mark retired |
| `report-switches.md` rows :18, :48, F7, F9; `CODE-CONSOLIDATION-REPORT.md:99`; `REDUCED-MANUAL.md` note 3; `c3/plan.md` §8 | live docs | mark retired (note) |
| reviewer-pack scripts (18) and `BENCHMARKS.md`, `FINDINGS-RESOLUTION.md`; `cp8-analysis/*.json`; `c3/qualification/*`; `c4/c4p4/evidence/*`; `CHECKPOINT-3.md`; `MARKER-INVESTIGATION.md`; LEDGER P31/P32/P39 | history and evidence | unchanged (exports become no-ops) |
| **Owner's files (listed, not edited):** `blender-manual-test/tools/` (owner's Reduced Manual implementation copy, refreshed by `fixture.py sync`: constants.py, mihr_marker_render.py, mihr_multi_occurrences.py, mihr_multi_render.py, mihr_multi_proof.py, prewarmed_sphinx.py); `~/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/run-*.sh` (exports) | | none |
| Searched, no occurrence: shell rc files (`~/.zshrc`, `~/.zshenv`, `~/.zprofile`, `~/.bash*`, `~/.profile`), `build-managed/` snapshot and opts, `.idea`, `.github`, `.gitea`, `manual/`, `locale/` | | none |
