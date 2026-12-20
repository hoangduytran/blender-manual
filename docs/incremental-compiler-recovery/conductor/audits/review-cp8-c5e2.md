# Independent review: CP8 C5e-2 (protocol layering, LAYER_BASELINE 3 → 0)

Reviewer: independent lane (did not write the code). Date 2026-12-20.

```
Scope:   patch-32135210a.patch (sha256 dca60a8882c4fa394628d2c4bfbb5d8404a236886d67bee59579bd93116371ec, verified)
         on base 32135210a; 11 files, +165/−77, one 100 % rename.
Records: tests/project_files/c5-c5e2/{architecture-review.md, pre-commit-review.md, commit-message.txt,
         controls.py, controls.txt, controls-client.txt, focused.txt, qual/}; CONDUCTOR-RESUME-PROGRAM.md
         (C5e-2 rulings ~12:50, Option A ~13:00).
Verdict: ACCEPT AFTER FIXES (two should-fix items, no blocking finding).
```

## Method

- Own detached worktree `S/cp8/c5e2-review/wt` at 32135210a; patch applied with `git apply --3way` (clean).
- Own scripts (not the author's): `S/cp8/c5e2-review/closure.py` (static conf closure and the BFS path),
  `runtime_closure.py` (fresh interpreter: `Config.read` + import of conf's extensions; and a real
  `sphinx.application.Sphinx(...)` constructed on `manual/`), `mutants.py` (14 mutants, R1–R14).
- Base comparison tree `S/cp8/c5e2-review/base` = `git archive 32135210a` (tools, build_files, tests, manual/conf.py,
  report-switches.md, Makefile).
- Architecture report (`python tests/architecture/test_architecture.py <root>`) on base and patched.
- pyflakes on every changed production module: clean.
- One full suite through `S/cp8/run-suite.sh` (output `S/cp8/c5e2-review/suite.txt`).

## 1. Moved code is byte-identical — confirmed

- AST source segments of `ServingOperation`, `ControlField`, `BYTES_PER_MIB`, `PROTOCOL_LIMIT`,
  `CONTROL_TIMEOUT_SECONDS`, `PROTOCOL_LINE_END`, `serving_call` in `tools/common/serving_control.py` equal those of
  base `tools/livehtml/serving.py` (7/7 True). No symbol in the new module that the base lacked. The
  `CONTROL_TIMEOUT_SECONDS` comment moved with it.
- `tools/translations/fragments.py` sha256 9ee1e2cb…94b2 = base `tools/livehtml/fragments.py`. Imports only the stdlib.
- Removed imports in `serving.py` (`StrEnum`, `socket`, `COMPACT_JSON_SEPARATORS`) are unused after the move
  (pyflakes clean); `json` and `BYTES_PER_MIB` (for `PAGE_LIMIT`) still used.

## 2. No forwarding imports, aliases or re-exports — confirmed

- `git grep` over tools, build_files, tests (incl. tests/conductor): no import of `serving_call`, `ServingOperation`,
  `ControlField` or the limits from `livehtml.serving`, and no `serving.<name>` attribute access. Remaining
  `from livehtml.serving import …` lines take server-only names (`ServingState`, `serving_control`,
  `GENERATION_HEADER`, `_snapshot_resource`, `render_settled`, `verified_search_seed`, `ExpiredGeneration`,
  `PublishedResource`).
- No `livehtml.fragments` reference remains in tools/tests/build_files (only historical docs and the living
  LEDGER, see N4).
- Monkeypatches: `watcher` calls `serving_call` (11 call sites incl. `partial(serving_call, …)`) and
  `mihr_multi_render` (2) through their own module-global binding from `from common.serving_control import …`;
  `test_language_renders.py:126` (`setattr(watcher, 'serving_call')`), `test_watcher.py:763`
  (`patch('livehtml.watcher.serving_call')`) and `test_mihr_multidoc_native.py:81` therefore patch the name actually
  called. All three pass in the full suite.

## 3. Layering — confirmed

- `tools/common`: no import of `livehtml` or `translations` (any level). `tools/translations`: no import of
  `livehtml` (the only `livehtml.` text is the pre-existing string `'livehtml.sphinx_documents'` in
  `mihr_authoritative._MANAGED_LISTENERS`, a listener name, not an import).
- Architecture report: base 0 PROBLEM, patched 0 PROBLEM. Only line changing: 131 → 132 modules, 454 → 457 runtime
  edges. SCC unchanged (the 2-module compiler knot); `CYCLE_EDGES`, `ALLOWED_FEEDBACK_EDGES`, `ALLOWED_FORWARDING`,
  `PRIVATE_BASELINE` untouched by the diff.
- `LAYER_BASELINE` = {} and `CEILINGS['LAYER_BASELINE']` = 0 (R11: re-adding one entry fails check b and
  `test_no_collection_grows`).

## 4. Option A (auditor requirement) — demonstrated

Static closure of `conf` (own BFS over `build_graph`):

| | base 32135210a | patched |
|---|---|---|
| closure size | 74 | 69 |
| `search.index_loader` | in, via `conf ← ext.i18n_shards ← translations.render_acknowledgement ← translations.mihr_multi_render ← livehtml.serving` (serving's function-level import in `_resident_index`) | **not in closure** |
| `livehtml.*`, `search.index_searcher`, `search.resident_index` | in | not in |
| `common.serving_control`, `translations.fragments` | — | in (stdlib-only; no logger) |

Runtime (fresh `python -I`):
- `Config.read(manual)` + import of all 13 configured extensions: `search.index_loader`, `livehtml.*`, `serve_docs`
  absent — on base and patched.
- A real `Sphinx(manual, …)` application (70 extensions set up) on the patched tree: `search.index_loader` and every
  `livehtml.*` absent from `sys.modules`.
- The MIHR renderer side (`i18n_shards`, `render_acknowledgement`, `mihr_multi_render`, `mihr_multi_proof`,
  `mihr_multi_occurrences`, `prewarmed_sphinx` imported): base loads `livehtml.serving`, `livehtml.fragments`,
  `serving_trace`, `http_names` but **not** `index_loader` (function-level only); patched loads no `livehtml` module
  at all. So the commit's claim "it never ran inside Sphinx" holds on base too, and the patched closure is exact.
- `_resident_index` (the only `serving → index_loader` path) runs only in the server (`ServingState`).

`process_logging` equivalence (configured in a fresh process, BF_VERBOSE unset and `1`):

| | logger | effective level | own handlers | propagate | root handlers |
|---|---|---|---|---|---|
| base | SphinxLoggerAdapter `sphinx.search.index_loader` | INFO / DEBUG | [] | True | [StreamHandler] |
| patched | Logger `search.index_loader` | INFO / DEBUG | [] | True | [StreamHandler] |

`index_loader` calls only `_logger.debug/.info` with %-args (no Sphinx-only `location=`/`type=` kwargs), so the
stdlib logger is a drop-in. No server process builds a Sphinx app (no `sphinx.util.logging.setup` in serve_docs /
serving / resident_index / index_searcher), so the old adapter never routed through Sphinx handlers there either.

L2 supersession: recorded honestly in architecture-review §7, pre-commit §3a field 2, the commit message and the
Conductor ruling, quoting L2 line 131 verbatim. The L2 document itself is historical and left unedited — acceptable.
**But see SF1**: the module's own comment still asserts the superseded premise.

## 5. Tests and negative controls

New tests (`tests/test_common_serving_control.py`, 3; check-i control, 1): collected 1694 → 1698 confirmed.

Own mutants (`mutants.py`, output `S/cp8/c5e2-review/mutants.txt`; worktree restored after each, verified clean):

| # | Mutant | Result |
|---|---|---|
| R1 | `livehtml/fragments.py` restored + function-level `from livehtml.fragments import …` in `mihr_multi_occurrences` | KILLED (check b) |
| R2 | `livehtml/fragments.py` restored as a duplicate and `serving` imports it (livehtml → livehtml) | **SURVIVED** (SF2) |
| R3 | `common.serving_control` imports `livehtml.http_names` | KILLED (check b) |
| R4 | `serving` re-imports `serving_call`, `watcher` takes it from `serving` | KILLED (forwarding, check h ×2) |
| R5 | `watcher` takes `ServingOperation` through `serving` | KILLED (forwarding check, reported in test_a) |
| R6 | a Sphinx-side extension imports `search.index_loader` | KILLED (check i ×6 incl. the dual-use test and the new control) |
| R7 | client drops `settimeout(CONTROL_TIMEOUT_SECONDS)` | SURVIVED (N1, pre-existing) |
| R8 | client reads the reply with unbounded `readline()` | SURVIVED (N1, pre-existing) |
| R9 | client returns the whole reply | KILLED (new framing test) |
| R10 | `PROTOCOL_LIMIT` halved | SURVIVED (N1, pre-existing) |
| R11 | a `LAYER_BASELINE` entry returns | KILLED (check b, ceiling) |
| R12 | = C8: renderer drops the `MAX_PROOF_BYTES` bound | SURVIVED — confirms C8; the identical line existed at base under the function-level import (pre-existing gap, honestly recorded) |
| R13 | retired entry removed **and** floor lowered to 61 | SURVIVED — by design: the floor itself is the owner-approval guard |
| R14 | retired entry removed, floor 62 kept | KILLED (check h, list-never-shrinks) |

Author's C1 re-checked on a copy: it fails the forwarding check, check b, check h (retired
`livehtml.serving::serving_call`) and check i (index_loader back in conf's closure with a stdlib logger) — **not** a
cycle (no SCC appears). The label "check a: the cycle returns" (pre-commit-review.md:107) and "(check b)"
(controls.py:25) are inaccurate (part of SF2).

## 6. §3a, RETIRED floor, dead code

- The seven §3a fields are present in pre-commit-review.md and the commit message, and match the diff.
- `len(RETIRED_SYMBOLS)` = 62 = `RETIRED_SYMBOLS_FLOOR` (evaluated from the patched module).
- No leftover dead code: pyflakes clean; every name in `common.serving_control` has a production user
  (`DIGESTS`, the limits and `PROTOCOL_LINE_END` by the server half).

## 7. Live qualification records (`qual/`)

Plausible and complete for a move-only change:
- The disposable clone `S/cp8/c5l/L3b/rm` holds `common/serving_control.py`, `translations/fragments.py`, no
  `livehtml/fragments.py`; its `serving_control.py`, `serving.py`, `mihr_multi_render.py`,
  `mihr_multi_occurrences.py`, `index_loader.py` are byte-equal to the patch; mtimes 12:42, before the 12:54 run.
- `qual.txt`: three rows exit 0, `check.py` ok, errors 0, sources restored (before/after sha256 files identical).
- `rounds.jsonl`: `native` false in all 4 measured rounds of both DOM rows (true only in warm-up 9000/9100), as
  claimed. `build_dom_patches` profile spans (33 in multi-git-dom) show the renderer ran `native_patches` from the
  new top-level import; server COMMIT/PREPARE/NATIVE_* counts match pre-commit-review.
- Limits: it ran `patch.patch` (before the test file; tests only), English row only with Git on, and server-side
  `verified_patches` success is inferred from absence of errors/native fallback, not logged directly. Acceptable.

## 8. Full suite (one run)

`S/cp8/c5e2-review/suite.txt`: worktree at 32135210a + patch applied (uncommitted paths 11 — the patch; reviewers
do not commit), **1698 collected; 1696 passed, 2 skipped, exit 0**, 204 s, load 3.0 → 5.7.

## Findings

| id | severity | file:function | problem | evidence / fix |
|---|---|---|---|---|
| SF1 | should-fix | `tools/search/index_loader.py:193` (`prewarm`) | Comment "INFO, not WARNING: this module also runs inside Sphinx, where a WARNING fails -W (L3a ruling S1)" states the premise that this change (and its own new header comment, `:30–33`) declares false. | Reword to the real reason (e.g. kept at INFO as before; level unchanged by C5e-2), or record a decision to change the level. |
| SF2 | should-fix | `tests/project_files/c5-c5e2/pre-commit-review.md:103–121` (negative controls); `controls.py:25` | (a) The control planned in architecture-review.md:88 ("copy `fragments` back under `livehtml`") was not run and is not mentioned; run as R2 it **survives**: a re-created `livehtml/fragments.py` imported by `serving` passes every check (the retired-module check only catches imports of a *missing* module). (b) C1 is labelled "check a: the cycle returns" / "(check b)"; it is actually killed by the forwarding, layering, retired-symbol and logging checks, with no cycle. | Record R2 as a known enforcement gap (owner/follow-up, like C8), and correct the C1 label. No code change required for acceptance. |
| N1 | note | `tools/common/serving_control.py::serving_call` | Timeout, reply bound and limit value are unguarded by tests (R7, R8, R10 survive). Pre-existing: same code at base; moved unchanged. | Candidate for the C8 follow-up. |
| N2 | note | `tests/architecture/test_architecture.py` RETIRED floor | R13 (entry + floor removed together) survives — by design; reviewers must watch floor edits. | — |
| N3 | note | `tools/livehtml/watcher.py:36` | `from common.serving_control …` sits among the `livehtml` imports; the block was already unsorted. | Style only. |
| N4 | note | `docs/incremental-compiler-recovery/conductor/LEDGER.md:276` | Living ledger row B1 still names `livehtml/fragments.py`. | Update at the next ledger edit (C5z docs reconciliation). |

Earlier findings: none open against this increment.

## Verdict

**ACCEPT AFTER FIXES.** The move is byte-identical, there are no forwarding paths, the three layering exceptions
are gone with no new cycle or catalogue growth, Option A is correct (index_loader is outside conf's static and
runtime closure, and its logging configuration is identical), the RETIRED floor equals the list, and the full suite
passes at 1698. Fix SF1 (one comment line) and SF2 (record corrections) before commit; neither needs a re-run of
the suite or the live qualification (SF1 is comment-only; rerun `tests/architecture` + `tests/test_logging_cli_and_search.py`
if the line changes).
