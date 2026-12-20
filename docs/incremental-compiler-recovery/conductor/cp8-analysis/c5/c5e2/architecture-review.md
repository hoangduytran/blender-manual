# CP8 C5e-2: protocol layering (`LAYER_BASELINE` 3 → 0): architecture review (no code yet)

- **Plan:** C5e review (`tests/project_files/c5-c5e/architecture-review.md`) §1 E3 and §3 row "C5e-2". It was
  scheduled after logging L3d (`watcher.py`, landed as 3ab8088e4) and after the C5h refactor (`mihr_multi_render.py`).
- **Base:** the logging stack tip 56f692ffd plus C5h (surveyed in `C5h/wt4`). C5e-2 lands after C5h.
- **Read first:** `.cursor/rules/architecture.mdc`, `development-discipline.mdc` and the `architecture-review`
  skill. No conflicting instruction was found.

## 1. State (surveyed on 56f692ffd + C5h)

`LAYER_BASELINE` has three entries (`test_architecture.py:182–188`). Each is an import from `translations` up into
`livehtml`, which check b forbids (`is_translations_to_livehtml`):

| Entry | Import | What is needed |
|---|---|---|
| `mihr_multi_render → livehtml.serving` | top-level, `mihr_multi_render.py:23` | `serving_call` and `ServingOperation`: 2 calls (`:512` COMMIT, `:651` NATIVE_BEGIN) |
| `mihr_multi_render → livehtml.fragments` | function-level, `:506` | `MAX_PROOF_BYTES` |
| `mihr_multi_occurrences → livehtml.fragments` | function-level, `:337` | `native_patches` |

**The control protocol in `livehtml/serving.py`** has both a client and a server half.
- Client: `serving_call` (`:110–124`).
- Server: the handler at `:637–663`, which uses `CONTROL_TIMEOUT_SECONDS`, `PROTOCOL_LIMIT`, `PROTOCOL_LINE_END` and
  `ControlField`.
- Shared: `ServingOperation` (`:62`), `ControlField` (`:75`), `BYTES_PER_MIB`, `PROTOCOL_LIMIT`,
  `CONTROL_TIMEOUT_SECONDS` and `PROTOCOL_LINE_END` (`:35–43`).
- Not part of the protocol, and staying in `serving`: `CONTROL_POLL_SECONDS`, the listener's shutdown poll, and
  `PAGE_LIMIT`.
- Users of the protocol names in production:
  - `ServingOperation`: `serving`, `watcher` and `mihr_multi_render`.
  - `serving_call`: `watcher` (9 calls, `:549–1626`) and `mihr_multi_render` (2 calls).
  - `ControlField` and the limits: `serving` only.

**`livehtml/fragments.py`** (150 lines) is the browser occurrence-proof builder and checker:
- `native_patches`, `verified_patches`, `FragmentHistory`, `MAX_PROOF_BYTES` and `MAX_TRANSITIONS`.
- It imports only the standard library.
- Importers:
  - production: `serving` (`:27`, the checker), `mihr_multi_render` and `mihr_multi_occurrences` (the producers);
  - tests: `tests/search/test_serving_generation.py:722` and `:744`.

**Tests patch the client by module attribute:**
- `test_language_renders.py:126` (`watcher.serving_call`);
- `test_watcher.py:763` (`livehtml.watcher.serving_call`);
- `test_mihr_multidoc_native.py:81` (`mihr_multi_render.serving_call`).

These keep working when each module does `from common.serving_control import serving_call`, because the patched name
is the importer's own binding.

## 2. Proposed change (two moves; no behaviour change)

- **M1: a new `common/serving_control.py`, the one owner of the private watch-session control protocol.**
  - It holds `ServingOperation`, `ControlField`, `PROTOCOL_LIMIT` (and its `BYTES_PER_MIB`), `CONTROL_TIMEOUT_SECONDS`,
    `PROTOCOL_LINE_END` and the client `serving_call`. It imports only the standard library and
    `common.constants.COMPACT_JSON_SEPARATORS`.
  - `livehtml/serving.py` imports these names for its server half and keeps `serving_control` (the handler and
    listener), `CONTROL_POLL_SECONDS` and `PAGE_LIMIT`.
  - `watcher` and `mihr_multi_render` import `serving_call` and `ServingOperation` from `common.serving_control`.
    `watcher` keeps importing `render_settled` and `verified_search_seed` from `serving`, which is livehtml to
    livehtml and allowed.
  - Why `common` rather than a lower `livehtml` module: check b forbids `translations → livehtml.*` as a whole, and
    both ends of the protocol need it. Placing it in `common` creates no new edge class: `common` stays at the bottom,
    imports nothing above it, and adds one module.
- **M2: `git mv tools/livehtml/fragments.py tools/translations/fragments.py`, unchanged** (rename detection keeps the
  blame).
  - The producers (`mihr_multi_occurrences`, `mihr_multi_render`) are in `translations`. The checker (`serving`,
    livehtml) imports downward.
  - The two function-level imports become top-level: the module is stdlib-only, so the import cost is negligible and
    there is no cycle (see Q2).
  - `tests/search/test_serving_generation.py:722` and `:744` follow the new path.
- **Architecture test:**
  - All three `LAYER_BASELINE` entries go, and its ceiling goes 3 → 0.
  - The `test_layering` fixture (`:1841–1848`) is synthetic and unaffected.
  - Check h retirement: see Q3.

**Net code:** a move of about 60 lines, plus one new module of about the same size. There are no new names and no
parallel path. The serving protocol has one owner, and `serving.py` loses about 60 lines.

## 3. Risks and evidence planned

- **Pickled or persisted names:** none. `ServingOperation` and `ControlField` values travel as plain JSON strings over
  the socket, and their spellings stay the same. `fragments` objects are never pickled; `FragmentHistory` is in-memory
  per `serving` state.
- **Startup import order:** `serve_docs.py:1807` imports `ServingState` and `serving_control` from `livehtml.serving`
  inside a function, and that is unchanged. Moving the protocol into `common` adds no import to `serve_docs`.
- **Tests and controls:**
  - focused runs of `tests/livehtml`, `tests/search/test_serving_generation.py`,
    `tests/translations/test_mihr_multidoc_native.py`, `test_mihr_partition.py` and the architecture suite;
  - negative controls: re-add a `translations → livehtml` import (check b must fail); leave a second
    `serving_call` definition in `serving` (check h with Q3); copy `fragments` back under `livehtml` (check b, through
    `serving`'s import, or the duplication check);
  - the full suite through `run-suite.sh`.
- **Live qualification:** a short LiveHTML multi-document row and an English row on the disposable Reduced Manual
  (`run-locked build`). This proves the control socket, the COMMIT and NATIVE_BEGIN calls, and the browser patches
  (`fits_proof`), end to end.

## 4. Collisions (as of 56f692ffd)

| Lane / item | Overlap |
|---|---|
| C5h (pending commit) | `mihr_multi_render.py` imports (C5h edits the `common.durability` import line; C5e-2 the `livehtml.serving` line, `:23`). Different lines; C5e-2 rebases after C5h. `test_architecture.py`: C5h `RETIRED_SYMBOLS`, C5e-2 `LAYER_BASELINE`/`CEILINGS` (+ `RETIRED_SYMBOLS` if Q3). |
| Logging L5 (later) | `watcher.py`, `mihr_multi_render.py`: import lines only from C5e-2. |
| C5d, C5c, C5f, C5g, C5g2, C5i, C5j | Not surveyed here. Each gets its own record. |

## 5. Questions for the Conductor

- **Q1. Where does `fragments` live?**
  - The plan says `translations/`, and this record recommends `translations/fragments.py` with the name unchanged.
  - The alternative is `common/`. It is not general-purpose code, though: it is Sphinx-HTML occurrence proofs.
- **Q2. Should the two function-level `fragments` imports become top-level?**
  - Recommended. They were function-level only because the target sat in an upper layer.
  - If import-time cost on the renderer's start matters to the owner, keep them function-level. The module has 150
    lines and imports only the standard library.
- **Q3. Should `livehtml.serving::serving_call` be retired with a qualified entry, so the client cannot be
  redefined in the server module?**
  - The other moved names are still *used* in `serving` (the server half), so a qualified entry for them would
    trip check h. Only `serving_call` qualifies.
  - The `livehtml.fragments` module disappears, so a qualified entry cannot name it (check h requires the owner module
    to exist). After the move, check b already refuses a `translations → livehtml` copy.
  - With Q3, the RETIRED floor goes from 61 (after C5h) to 62.

## 6. Rulings and as-built design (Conductor, after this record)

- **Q1:** `fragments` moves to `translations/`. Done with `git mv`; its content is unchanged.
- **Q2:** the two function-level `fragments` imports become top-level, as long as no cycle appears.
  - Done: `mihr_multi_render` imports `MAX_PROOF_BYTES` and `mihr_multi_occurrences` imports `native_patches` at
    top level.
  - The architecture checks report no cycle: `CYCLE_EDGES` and `ALLOWED_FEEDBACK_EDGES` are unchanged, and checks
    a–h pass.
- **Q3:** `livehtml.serving::serving_call` is retired with a qualified entry. The RETIRED floor goes 61 → 62.
- **As built:**
  - `common/serving_control.py` (60 lines) holds `ServingOperation`, `ControlField`, `BYTES_PER_MIB`,
    `PROTOCOL_LIMIT`, `CONTROL_TIMEOUT_SECONDS`, `PROTOCOL_LINE_END` and `serving_call`. Their bodies and spellings
    are unchanged.
  - `livehtml/serving.py` imports the protocol from `common.serving_control` and keeps the server: `_Control`,
    `serving_control`, `CONTROL_POLL_SECONDS` and `PAGE_LIMIT`. Its `enum.StrEnum`, `socket` and
    `COMPACT_JSON_SEPARATORS` imports go, as they were used only by the moved code.
  - `watcher` and `mihr_multi_render` import `serving_call` and `ServingOperation` from `common.serving_control`.
  - `LAYER_BASELINE` is empty (now typed as `dict[...]`), and its ceiling goes 3 → 0.

## 7. Consequence for logging: `search.index_loader` leaves the Sphinx side (Conductor ruling, option A)

- **What changed.** Removing `mihr_multi_render → livehtml.serving` takes `search.index_loader` out of the import
  closure of `conf`, which LR-1 uses to decide which logger a module takes.
  - That edge was its only path into the closure: `serving` imports `index_loader` inside a function.
  - At runtime, `index_loader` never ran inside a Sphinx process. That function import executes only in the LiveHTML
    server.
  - Its importers are now all outside the closure: `serve_docs`, `livehtml.serving`, `search.resident_index` and
    `search.index_searcher`.
- **The earlier logging decision this replaces.** The logging-L2 architecture review
  (`docs/incremental-compiler-recovery/conductor/cp8-analysis/c5/logging-l2/architecture-review.md`, line 131) says:
  "L3 must keep index_builder and index_loader on the Sphinx logger".
  - That was decided on the earlier import closure, whose membership came from the layering violation C5e-2 removes.
  - This C5e-2 decision **replaces it for `index_loader`**. `index_builder` is unaffected: `ext.search_index_builder`
    imports it, so it stays Sphinx-side with the Sphinx logger.
- **Ruling (option A).** LR-1's criterion decides. `index_loader` is not Sphinx-side, so it takes
  `logging.getLogger(__name__)`.
  - Option B, a check-i exception that kept the Sphinx logger, was rejected: it would add an entry that serves nothing.
- **Logger name.** `sphinx.search.index_loader` becomes `search.index_loader`.
  - `common.process_logging` configures both names identically: `PROJECT_LOGGER_NAMESPACES` includes `search`, and
    each namespace's `sphinx.<namespace>` twin gets the same level, INFO or DEBUG under `BF_VERBOSE`.
  - The records reach the same root handler with the same format, so output and levels do not change.
- **Tests.**
  - `test_i_the_sphinx_side_holds_..._dual_use_search_modules` no longer expects `index_loader` on the Sphinx side.
    It now asserts that `serve_docs`, `livehtml.serving` and `search.index_loader` are **not** on it.
  - The check-i plant in `test_i_a_sphinx_logger_outside_sphinx_fails` that showed a Sphinx-side module may use the
    Sphinx logger moves from `index_loader` to `index_builder`.
  - New negative control `test_i_the_sphinx_logger_back_in_index_loader_fails`: putting the Sphinx logger back in
    `index_loader` fails check i.
  - `test_logging_cli_and_search.py::test_index_loader_reports_a_missing_index_at_info` uses the new logger name.
