# CP8 C5e-2: protocol layering: pre-commit review

- **Base:** origin tip 32135210a (C5h pushed: code ae31affe4, docs 32135210a), worktree `C5e2/wt2`.
  - The code was developed in `C5e2/wt` on a local, unpublished detached commit c18fd85b6. That commit holds
    56f692ffd + C5h r2, and its tree is identical to ae31affe4 (`207ee97f…`).
  - 32135210a adds documentation only, so the patch applies byte-identically.
- **Patch:** `patch-32135210a.patch`, sha256 dca60a8882c4fa394628d2c4bfbb5d8404a236886d67bee59579bd93116371ec.
  11 files, +165/−77, including one rename at 100% similarity. Files: `files.txt`.
  - `patch.patch` (e1740f79…) is the state before `tests/test_common_serving_control.py` was added. The live
    qualification and focused suite ran on that state; the added file is a test only.
- **Architecture review:** `architecture-review.md` §1–§5, written before the code. §6 holds the rulings Q1–Q3 and
  the as-built design; §7 holds the logging consequence and its ruling (option A).

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Module | `common/serving_control.py` | one owner of the control protocol, below both of its ends | check b forbids `translations → livehtml.*`; the code is moved, not new, and no new names are introduced |
| Test | `NegativeControls::test_i_the_sphinx_logger_back_in_index_loader_fails` | ruling option A: index_loader's logger choice is now enforced | — |
| Tests | `tests/test_common_serving_control.py` (3) | direct tests of the protocol owner: framing, server error raised, oversized request refused | controls C6 (error ignored) and C9 (no size bound) survived every existing test; this gap predates C5e-2 |

No new lock, switch, format, framework or name.

## Growth

- **Production:** +74 / −58, of which +60 is the moved code in the new module.
  - `serving` −44 net.
  - `watcher`, `mihr_multi_render` and `mihr_multi_occurrences`: import lines only.
  - `index_loader` +5 / −4.
- **Tests:** +91 / −19.
- **Collected:** 1698 = 1694 (32135210a) + 1 (check-i control) + 3 (owner-module tests).
- **Catalogues:**
  - `LAYER_BASELINE` 3 → 0, ceiling 0.
  - `RETIRED_SYMBOLS` 61 → 62, floor 62.
  - `CYCLE_EDGES`, `ALLOWED_FEEDBACK_EDGES`, `ALLOWED_FORWARDING` and `PRIVATE_BASELINE` are unchanged.
- **Import edges:**
  - removed: `mihr_multi_render → livehtml.serving` and both renderer modules' edge to `livehtml.fragments`;
  - added, all downward: `serving`, `watcher` and `mihr_multi_render → common.serving_control`;
    `livehtml.serving → translations.fragments`.

## §3a seven fields

1. **Introduced:**
   - `common/serving_control.py` (moved code: `ServingOperation`, `ControlField`, `BYTES_PER_MIB`,
     `PROTOCOL_LIMIT`, `CONTROL_TIMEOUT_SECONDS`, `PROTOCOL_LINE_END`, `serving_call`);
   - one negative-control test and three direct tests of `common.serving_control`;
   - for logging (option A), `index_loader` takes `logging.getLogger(__name__)`.
2. **Superseded:**
   - the protocol definitions in `livehtml/serving.py`;
   - the location `livehtml/fragments.py`;
   - `index_loader`'s Sphinx logger (`sphinx.search.index_loader`), together with the logging-L2 note (line 131)
     that kept it there. That note was based on the earlier import closure, and this decision replaces it.
3. **Removed:**
   - from `serving.py`: the moved definitions and the `StrEnum`, `socket` and `COMPACT_JSON_SEPARATORS` imports that
     only they used;
   - three `LAYER_BASELINE` entries;
   - two function-level imports;
   - `index_loader`'s `sphinx.util.logging` import.
   - `livehtml.serving::serving_call` is retired with a qualified entry. There is no alias or re-export at the old
     locations.
4. **Remains, and why:**
   - `livehtml.serving` keeps the server half (`_Control`, `serving_control`), which listens.
   - `CONTROL_POLL_SECONDS` and `PAGE_LIMIT` are server-only.
   - `search.index_builder` stays on the Sphinx logger: `ext.search_index_builder` imports it, so it is Sphinx-side.
5. **Temporary or experimental code remaining:** none.
6. **Permanent behavioural coverage preserved:** yes. Focused suite: 524 passed (architecture, livehtml, search,
   logging, repeatable serving, MIHR partition, multi-document, markers, render acknowledgement, search invalidation,
   English, durability).
   - The dual-use test now asserts that `serve_docs`, `livehtml.serving` and `search.index_loader` are off the Sphinx
     side.
   - The check-i plant for "a Sphinx-side module may use the Sphinx logger" moves from `index_loader` to
     `index_builder`.
   - `test_logging_cli_and_search` checks INFO under the new logger name `search.index_loader`. `process_logging`
     configures it identically to its `sphinx.search` twin.
7. **Unnecessary complexity or duplication:** none. Each protocol name has one owner, both ends of the socket share
   it, and each module has one logger.

## Live LiveHTML qualification (Reduced Manual, disposable clone; `qual/`)

- **Setup.**
  - The clone `$S/cp8/c5l/L3b/rm` was synced from `C5e2/wt`. `livehtml/fragments.py` was moved aside by the sync,
    and the new files are present.
  - The harness ran under `run-locked.sh build` with a FIFO ticket.
  - The checkout is reached through a link (`qual/rm-link`), with build root `build/c5e2-qual`.
- **english-git** (`BF_LIVEHTML_MIHR_ENGLISH=1`): `MIHR English edit published` twice each for en, vi and fr.
  - Server side: NATIVE_BEGIN (native snapshot) 4 each and NATIVE_COMMIT (native publication) 4 each.
- **multi-git-dom and multi-nogit-dom** (3 pages, vi and fr, `BF_LIVEHTML_MIHR_DOM=1`):
  - `native` was false in all 4 measured rounds.
  - Server side, per row: PREPARE (Find prepared) vi 8 and fr 6; COMMIT (synchronized publication) vi 6 and fr 5;
    NATIVE_BEGIN and NATIVE_COMMIT vi 2 and fr 1 (warm-up).
  - With DOM on, every COMMIT runs `translations.fragments.verified_patches` in the server on the patches the renderer
    built with `native_patches` and bounded with `MAX_PROOF_BYTES`. A failure would raise in COMMIT and fall back to
    native, and none did.
- **Every row:**
  - harness exit 0, and `check.py` ok: page, doctree, searchindex.js and Find are regular, canonical, replaced and the
    same through the link;
  - no "Serving generation…", "Invalid serving request" or traceback lines;
  - RST and PO checksums restored.
  - The only new hidden entry is `.serve_docs_opts` in the first row: `serve_docs`'s saved options (`STATE_FILENAME`),
    written by the first LiveHTML start in a fresh build root. It is not a stage.
- **Load:** 1-minute load 2.6–3.3. No timing claims.

## Negative controls (`controls.py`, `controls.txt`, `controls-client.txt`)

| Control | Result |
|---|---|
| C1: the renderer imports the server again | killed: on a copy it fails four checks (forwarding, layering, retired-symbol check h, logging check i); no cycle appears (corrected after review SF2) |
| C2: any `translations → livehtml` import | killed (check b) |
| C3: the client defined again in the server | killed (check h, qualified retirement) |
| C4: the watcher reads the client through the server | killed (check h) |
| C5: the Sphinx logger back in `index_loader` | killed (check i) |
| C6: the moved client ignores a server error | survived the existing tests; **killed** by the new `test_a_server_error_is_raised_not_returned` |
| C7: the client no longer frames its request | killed (`test_mihr_partition`, and the new framing test) |
| C9: the client sends an oversized request | killed by the new `test_an_oversized_request_is_refused_before_connecting` |
| C8: the renderer drops the `MAX_PROOF_BYTES` bound | **survived** |

- **C8 is recorded, not fixed.** The gap predates C5e-2: the same line existed under the function-level import, and
  C5e-2 changes only where the name is imported from.
- Killing C8 needs a multi-document render whose patches exceed 256 KiB, a native-fixture test of the MIHR renderer.
  That is out of scope for a move-only increment; it is proposed as a follow-up.
- `controls.txt` (lock run on `C5e2/wt`) is the run before the owner-module tests existed. `controls-client.txt` is
  the C6/C7/C9 rerun against them on `C5e2/wt2`.

## Post-review corrections (independent review, `review-c5e2.md`)

- **SF1.** The `index_loader.prewarm()` comment still claimed the module runs inside Sphinx. It now says INFO is chosen because a missing index is the normal state before `make search-index`. The level is unchanged.
- **SF2a. Known enforcement gap R2, owned by the Conductor and recorded in DEFERRED-MAINTENANCE.md.**
  - The control planned in architecture-review §88, "copy `fragments` back under `livehtml`", was run by the reviewer, and it **survives**.
  - The retired-module check only catches imports of a module that is *missing*. A re-created `livehtml/fragments.py` imported by `serving` passes every check.
  - This is the same class of gap as C8.
- **SF2b.** C1 is re-labelled: it fails four checks; no cycle appears.
- **Revised patch:** `patch-r2.patch`, sha256 9d145d5e6b03fc216fbd4388ca2e5155c540bc2bcf26d55e76781f6f24a92205. Its only code change against r1 is that one comment. No retest is needed beyond the focused `tests/search` set and the architecture tests.
