# CP8 C5d: the compiler knot (compiler_receipt <-> pending_invalidations): architecture review

- **Base:** origin a0e684815. The code tree equals 32135210a; neither module changed since.
- **Status:** record only, no code yet. Implementation follows C5e-2: see §5 for the collision.

## 1. The knot today

- `compiler_receipt → pending_invalidations`, a top-level edge (`import ... as pending`). It uses `pending.FIELD` (2 uses),
  `FRAGMENT_BASE` (2), `load`, `prepare` and `complete`: the receipt persists the pending state inside its JSON.
- `pending_invalidations → compiler_receipt`, function-level only: `receipt_path` (3 uses), `read_previous`
  and `CACHE_DEFERRED`, in `_read`, `render_snapshot_locked`, `acknowledge_locked` and `reopen_locked`.
- Catalogue debt:
  - `ALLOWED_FEEDBACK_EDGES` has 1 entry (pending → receipt);
  - `CYCLE_EDGES` has 2 entries (`_COMPILER_KNOT`).
- `LOCKS['translations.pending_invalidations::render_lock']` is the language render lock.

## 2. Options

| | A (plan §C5d): transactions into `compiler_receipt` | **D: the pure state model into `compiler_receipt`** |
|---|---|---|
| Moves | `_read`, `render_lock`, `render_snapshot_locked`, `ticket*`, `acknowledge*`, `reopen_locked`, `RenderTicket`, `_ticket_current`, `_pin_covers` (~175 lines, with the lock) | `VERSION`, `empty_state`, `validate`, `load`, `prepare`, `complete` and their helpers (~150 lines, pure functions); `FIELD`/`FRAGMENT_BASE` into `compiler_keys` |
| Lock | moves; the `LOCKS` key is renamed | untouched; `LOCKS` unchanged |
| Retargets | ~30 production import sites, ~84 test references | 24 production references in 5 files (`compiler_receipt` 7, `environment_authority` 7, `incremental_compiler` 2, `serving` 2, `compiler_recovery` 1) and ~19 test references (`FIELD` 12, `FRAGMENT_BASE` 7) |
| Fit | contradicts `compiler_receipt`'s docstring ("not a render acknowledgement") | the receipt owner owns the state it persists. `prepare` and `complete` already run inside the compiler's `Receipt`. The render side keeps the render lock and the acknowledgement. |
| Resulting edges | receipt → pending is gone; pending's importers retarget | `compiler_receipt` no longer imports `pending_invalidations`. `pending → compiler_receipt` becomes a **top-level downward** edge (the four function-level imports become one). |
| Cycle check | — | `compiler_receipt`'s other `translations` imports (`compiler_keys`, and `fragment_owners` lazily) import nothing from `translations`, so no new cycle. |

**Recommendation: D.**
- It clears the cycle (`CYCLE_EDGES` 2 → 0, `ALLOWED_FEEDBACK_EDGES` 1 → 0) without touching the lock.
- Compared with A, it moves fewer lines and retargets about a third of the references.

## 3. Private crossings and duplication (resolved within D)

- **Private crossings:** `_docs` (used by `acknowledge_locked` and `reopen_locked`) and `_integer` (used by `_ticket_current`) move
  with the model. They become public names in `compiler_receipt`, `pending_documents(values)` and `is_counter(value)`,
  so no `PRIVATE_BASELINE` entry is added. `_integer` and `_docs` are retired with qualified entries.
- **Duplication:**
  - `pending._slug(v)` equals `isinstance(v, str) and v != ORPHAN and compiler_receipt.safe_slug(v)`. The two
    agree for every string: `PurePosixPath(s).is_absolute()` is the same as `s.startswith('/')`, and the unsafe
    segments and characters are identical (`os.curdir`/`os.pardir` are `.` and `..`).
  - `_slug` becomes that one-line expression over `safe_slug`.
  - Pending's copies of `_SLUG_SEPARATOR`, `_UNSAFE_SLUG_CHARACTERS` and `_UNSAFE_SLUG_SEGMENTS` are removed (code
    retirement). `RETIRED_SYMBOLS` gains qualified entries for each.
- **No alias or re-export** at the old locations; every importer is retargeted.

## 4. Tests and controls (planned)

- Equivalence test: `_slug` versus the folded rule over a table of slugs: `''`, `'.'`, `'..'`, `'/a'`, `'a//b'`,
  `'a\\b'`, `'a\x00'`, `ORPHAN`, non-strings and valid slugs.
- Existing coverage to keep green: `test_pending_invalidations*`, `test_compiler_receipt*`, the
  render-acknowledgement native tests, environment-authority recovery, the MIHR suites and the architecture checks.
- Negative controls:
  - the cycle returns (a function-level receipt → pending import);
  - the old names are read from `pending_invalidations` (check h);
  - `_slug` stops refusing `ORPHAN`;
  - `safe_slug` accepts an absolute path;
  - the private `_docs` is used across modules (check c).
- Catalogues: `CYCLE_EDGES` 2 → 0 and `ALLOWED_FEEDBACK_EDGES` 1 → 0, with ceilings lowered; the `RETIRED_SYMBOLS`
  floor is raised.

## 5. Collision table (remaining C5 items)

| Item | Status | Files shared with C5d |
|---|---|---|
| C5e-2 | in independent review | `livehtml/serving.py` (2 `FIELD` sites) and `tests/architecture/test_architecture.py` → **C5d starts after C5e-2 lands** (or rebases onto it) |
| RC-2 | ready, in independent review | none (`render_acknowledgement` imports `RenderTicket`/`acknowledge`, which stay in `pending_invalidations` under D) |
| C5c | next after C5d (with C5g2) | `compiler_receipt.py` and `test_architecture.py` → sequential after C5d |
| C5g2 | mandatory (M4) | `prewarmed_sphinx`, `sidebar_cache`, `maintenance` → no C5d overlap |
| C5f, C5g, C5i, C5j, C6 | deferred (owner 13:07) | — |

## 6. Questions

- **Q1:** does D replace plan option A? This record recommends D.

## 7. Conductor ruling and as-built design (2026-12-20)

- **Ruling:** option D is approved over A. One condition (owner 13:25, "consolidate responsibilities, not names"): `_docs` and
  `_integer` must not be made public merely to satisfy the checker.
- **As built:**
  - The render-side state transitions moved with the model, so every caller of `_docs` and `_integer` is now in
    `compiler_receipt` and both stay private. The transitions are the state logic of `acknowledge_locked` and
    `reopen_locked`, with `_ticket_current` and `_pin_covers`.
  - They became the pure functions `acknowledge_pending` and `reopen_pending`.
  - `pending_invalidations` keeps the render lock, `RenderTicket`, `_read`, the ticket functions and the receipt
    rewrite: the I/O and locking around those transitions.
  - §3's proposed public names `pending_documents` and `is_counter` were therefore **not** introduced.
- **Names:**
  - The moved public functions take a `_pending` suffix (`load_pending`, `prepare_pending`, ...). `compiler_receipt`
    already defines `prepare(slugs, mode, raw_hash)`, so the move needs distinct names.
  - `VERSION` → `PENDING_SCHEMA`. `compiler_receipt.SCHEMA` already names the receipt's own schema.
  - `FIELD`/`FRAGMENT_BASE` → `ReceiptField.INVALIDATION_STATE` and `ReceiptField.MIHR_FRAGMENT_BASE`. They are named after
    their stored values like every other member of the enum, which is the place for "fields of the receipt read by
    more than one module". Stored spellings are unchanged.
