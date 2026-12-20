# Independent review: M10 (C5z docs reconciliation)

**Reviewer:** an independent, read-only subagent. **Date:** 2026-12-20.

**Verdict: ACCEPT.** Nothing blocks. Three non-blocking wording items are listed in §6.

## 0. What I reviewed
- **Patch:** `S/cp8/m10/patch.patch`, sha256 `c3f4dff4fac25c394afbd4153e91787cf532fea709e1b812f8fb6bb4f4812af8`. It is
  byte-identical to `m10/patch.patch`.
- **Base:** `0e105b8bc` (code `fe364f92b`).
- **Worktree:** my own, `S/cp8/review-m10/wt`, with the patch applied with `git apply --index`. It was removed at the
  end of the review.
- **Size:** 18 files, +507/−11, documentation and recorded data only.
  - There are no `.py` or test changes.
  - No `.cursor/` file and no RST or PO file is touched.
- **Locked run:** everything was executed once, through
  `zsh S/cp8/run-locked.sh build S/cp8/review-m10/locked-run.txt zsh S/cp8/review-m10/run.zsh`.
  - It queued behind M7's measure lock.
  - It ran at 16:47, with load 2.4.
  - It exited 0.

## 1. Accuracy against fe364f92b (check 1)
I spot-checked each reconciled statement against the code.

| Statement | Evidence | OK |
|---|---|---|
| Three modes; MIHR opt-in; mode resolved once | `ManagedBuildOptions` `mihr=managed and is_on(ENV_LIVEHTML_MIHR)` (build_config.py:669) | yes |
| Only the MIHR lane opens a serving socket | `watcher.run_live`: `endpoint = None; if mihr: … endpoint = …` (1367–1373) | yes |
| Per-document fallback always on where an endpoint exists; whole generation native when impossible | `mihr_multi_render.partition_possible(endpoint, single_early_page)` (:88) and its docstring | yes |
| Native search kept | `run_parallel_search` (`index_searcher.py:389`, `serve_docs.py:1127`) | yes |
| Child reads of `BF_LIVEHTML_MIHR` | `compiler_receipt.py:652`, `incremental_compiler.py:246,304`, `prewarmed_sphinx.py:459` | yes |
| Authoritative environment Git requires MIHR | `ManagedBuildOptions.validate` message | yes |
| Tag shims | `manual/conf.py:713-717`, `mihr_authoritative.py:33-34`; tags defined once in `sphinx_ui.py:22-23` | yes |
| LEDGER notes | `MAX_MIHR_DOCUMENTS = 64`; `ReceiptField.MIHR_FRAGMENT_BASE`; `index_terms` public; `is_marked_paragraph`; watcher.py 1,678 lines; build_config.py 1,611 lines | yes |
| Commits cited | 87d80f89d (C1), 7e705b562 (C3d), 7e5fcab7f (C3f), 6b2c3add3 (C3a), 3ce6751af, ef521cb22 (M4-a): subjects match | yes |
| `livehtml` and `liveall` commands | Makefile:173, 194; `LauncherCommand.LIVEALL` | yes |

**Switch counts.** I computed these with the test's own `documented_switches` and `retired_switches` functions, on
the base inventory and on the patched one.

| Set | Base | Patched | Added | Removed |
|---|---|---|---|---|
| Documented | 44 | 42 | none | `BF_STAGE7_SECTION_DIRTY`, `BF_LIVEHTML_ENVIRONMENT_GIT_COMPACT` |
| Retired | 13 | 15 | those two | none |

- **§5.2 table arithmetic is consistent.**
  - The rows are 21 upstream, 7 configuration, 1 compatibility, 1 opt-in, 3 diagnostic and 11 internal. That is 44
    names, and 42 of them are `BF_*` (`BLENDER_BIN` and `BLENDER_MANUAL_SERVING_SOCKET` are not).
  - Branch-added names remaining: 44 − 21 = 23. Retired: 2 + 4 + 1 + 3 + 5 = 15. 23 + 15 = 38.
  - User-visible: 7 + 1 + 1 + 3 = 12. That is against the 26 and the planned 13 in §4, line 210, of the same file.
- **Every one of the 42 documented names is still referenced** in `tools/`, `build_files/`, the Makefile or
  `conf.py`.
- **No retired name is read by production.** The only hits are prose in `INCREMENTAL_MANUAL.md` that says the
  name is retired.

**Metrics.** I re-ran `reviewer-pack/scripts/code-metrics.py` on fe364f92b.
- The figures are identical to the committed `fe364f92b.json`. The only difference is the order of tied entries in
  the "most imported" list.
- Handwritten code is sloc minus `tools/git/sha1_to_rev.py`, which has 9,286 lines and is unchanged between
  810c897fd and fe364f92b.
  - 810c897fd: 39,772 − 9,286 = **30,486**.
  - fe364f92b: 41,855 − 9,286 = **32,569**.
  - The difference is **+2,083**.
- Files 131−1 = 130, functions and classes 1,645 / 237, internal imports 425 and environment names 46 all match §5.
- The test count "1,794 passed, 2 skipped" adds up to the 1,796 collected.

**Graph.** My locked `report()` output is identical to the author's `gen/graph-fe364f92b.txt`.
`dependency-graph.py` is identical apart from the trailer. The report's figures match the run:
- 131 modules;
- 1,278 records, 192 of them function-level;
- 454 runtime and 358 top-level edges;
- no SCC;
- 25 private uses, "21 distinct".

## 2. History (check 2)
- **Every removed line survives inside its replacement.** I checked this mechanically for all 11 removed lines.
  - 10 are LEDGER and DEFERRED rows with a *Superseded (CP8 M10)* note or a resolution appended.
  - 1 is a CODE-CONSOLIDATION list line with an inline `*(superseded: …)*` inserted. I confirmed by exact string
    comparison that removing the insertion gives back the original line.
- **All other edits are added notes or sections.** These are the headers on the b78a2c8f8 and ab537aa5 reports,
  REVISION_1.9, native-acceptance, MARKER-INVESTIGATION, PER-DOCUMENT-FALLBACK, report-switches §5,
  CODE-CONSOLIDATION §5, and the INCREMENTAL_MANUAL Modes section.
- **The three new files do not overwrite anything:** `report-cycles-fe364f92b.md`, `cycles-fe364f92b.txt` and
  `fe364f92b.json`.
- **Nothing historical is rewritten or deleted.**

## 3. C5j linked, not copied (check 3)
- **CODE-CONSOLIDATION §5 and report-cycles §3 link to the list instead of copying it.** They point to
  `cp8-closure/C5J-PRIVATE-API-EXCEPTIONS.md` and do not reproduce its table of owners, consumers, decisions and
  hazards.
- **The counts agree with `PRIVATE_BASELINE`.** It has 21 entries:
  - 15 are C5j: 14 `incremental_compiler → smart_mo_compile` entries, plus `index_builder → _read_cache`. That is the
    C5J doc's 14 rows, where row 14 names both consumers.
  - 6 are other entries.

## 4. Check g and the `> 40` assertion (check 4)
- **The change only tightens check g.**
  - No name was added to the documented set.
  - The new line starts exactly with `RETIRED_SWITCHES` (`'Retired switches (production must not read them):'`).
  - Every other `BF_*` name in §5 is either already documented or already retired, so §5 widens nothing.
- **Tests:** `pytest tests/architecture/test_architecture.py` on the patched tree gives **60 passed**.
- **My own negative control.** I copied `tools/`, planted reads of both names, and checked it against each
  inventory:
  - With the patched inventory, check g reports both as "is retired".
  - With the base inventory, it reports nothing (the M4B-DOC gap).
- **The `> 40` assertion** (`test_graph_is_complete`, test_architecture.py:1754) **is acceptable but nearly used up.**
  - It is a parse-sanity guard: an empty or unparsable inventory would give 0. It is not a coverage floor.
  - At 42 it has a margin of 2, so the next retirement of 2 or more switches will trip it for the wrong reason.
  - Suggestion for the test-owning lane: assert against a lower sanity floor (for example `>= 30`), or pin the
    expected set. This is not a defect in M10.

## 5. The three reported mismatches (check 5)
I confirmed all three. None of them is a defect in M10.

1. **Evidence scripts export retired switches.** Examples: `reviewer-pack/scripts/run-restart-gate.sh:28` and
   `run-partition-interrupt-no-gate.sh:13` set `BF_LIVEHTML_FAST=1`, and the c3, c3f and c4p4 scripts do the same.
   - All of them set the retired switches together with `BF_LIVEHTML_MIHR=1`, and none uses `=0` to select a lane.
     I grepped for this, so ignoring the retired switches cannot silently change the lane they run.
   - Keeping them as evidence is correct.
2. **The `launcher.main` docstring names `BF_BUILD_ROOT`** (launcher.py:549), but the code reads `BUILDDIR`
   (`constants.ENV_BUILD_ROOT = "BUILDDIR"`, :156).
   - This is a real documentation error inside code, so fixing it is a code change. It belongs in the ledger, and it
     is right not to fix it in a docs-only commit.
3. **User-visible switches are 12, against a plan of 13.** This is explained by `BF_LIVEHTML_MIHR_MARKERS` being
   retired (C3f, P136) instead of kept. It is a recorded deviation from the plan, not an error.

## 6. Non-blocking items
- **NB-1, report-cycles §3 wording.**
  - "There are 21 distinct names" repeats the generator's label. The generator counts (caller, owner, name) triples:
    there are 19 distinct name strings.
  - "6 names outside C5j" lists 5 names, which are 6 entries, because `_strip_tones` has two consumers.
  - Suggest "21 entries" and "6 entries". CODE-CONSOLIDATION §5 already says "entries".
- **NB-2, INCREMENTAL_MANUAL Modes.** "This per-document fallback is always on" leaves out the exception: on the
  singleton early page the whole generation is rendered natively. report-switches §5.1 states it. One clause would
  fix it.
- **NB-3, the `> 40` margin** (§4).

## 7. Not run
- The full suite and any Reduced Manual run: not needed, since the patch is documentation only.
