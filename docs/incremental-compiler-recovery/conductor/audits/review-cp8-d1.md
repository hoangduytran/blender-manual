# Independent review: CP8 D-1 (sphinx.mo staleness under the fuzzy setting)

**Verdict: ACCEPT.** No blocking findings. Three non-blocking notes follow. One of them answers the `RETIRED_SYMBOLS` question: add the entry.

## Scope
- Patch `S/cp8/deferred/D1/patch.patch`, sha256 ac545815b72c3001a6c9d86e1c5f8695bcafc0b8c51088314e513d9a56b79797 (checked). Base c1c7ef8c3.
- c1c7ef8c3 and a0e684815 differ only by `C5J-PRIVATE-API-EXCEPTIONS.md` (`git diff --stat`).
- Files: `tools/translations/sphinx_ui.py` and `tests/translations/test_managed_sphinx_ui.py`.

## Method
I worked in a reviewer worktree, `S/cp8/review-rc2-d1/d1` (c1c7ef8c3 + patch), and wrote my own mutants (`S/cp8/review-rc2-d1/tools/d1_mutants.py`, output `d1-controls.txt`).

I read:
- `sphinx_ui.py` in full.
- `common.durability.replace_file`.
- `manual/conf.py:229` (`gettext_allow_fuzzy_translations = False`) and `conf.py:750`, which feeds `managed_ui_fingerprint` into an html config value, so a changed fingerprint invalidates the environment.

## Gate items, each run myself

| Item | Evidence | Result |
|---|---|---|
| (a) A fuzzy toggle changes both the MO and `managed_ui_fingerprint` | `test_fuzzy_setting_change_recompiles_the_interface_catalog`. The toggle is False→True→False. Each step checks the translated label, that the fingerprint equals sha256 of the bytes on disk, and that the fingerprint returns to the original value. | pass |
| (b) Identical bytes are not rewritten | `test_unchanged_interface_catalog_is_not_rewritten` (inode and `st_mtime_ns` equal) | pass |
| (c) Negative control: restoring the mtime reuse fails (a) | My C1 (below) | killed (a) |

The focused run (`test_managed_sphinx_ui.py` plus `tests/architecture`) gave 59 passed. Collection count: 1696 with the patch, against 1694 at base, so +2.

### Mutants

| Control | Mutation | Killed by |
|---|---|---|
| C1 | mtime reuse restored (`target mtime ≥ max(source mtime, ctime)` → reuse) | (a) |
| C2 | reuse whenever the target exists | (a) and the existing changed-PO test |
| C3 | always rewrite (no byte comparison) | (b) and the existing test |
| C4 | `use_fuzzy` ignored | (a) and (b) |
| C5 | fingerprint taken from the previous bytes | (a) |

All five were killed, and the source was restored afterwards (checked).

## Callers and removed symbols
- I grepped the whole worktree: `tools`, `build_files`, `tests`, `docs` and `manual/conf.py`, including string monkeypatch targets.
- `_prepare` has one caller, `sphinx_ui._initialize` (line 152).
- `_source_changed_ns` has no remaining reference anywhere.
- The base test's string patch `'translations.sphinx_ui._source_version'` was removed by the patch. `_source_version` itself remains, used for the changed-while-compiling check.
- `docs/.../cp8-analysis/c2-notes.md:53` mentions `_source_version` only as history; no change is needed.

## Concurrency
- `replace_file` writes a uniquely named temporary sibling (`mkstemp`), then `os.replace`, with fsync before and after.
- Two processes preparing the same language with the same setting both compile identical bytes. Each either skips the write or atomically replaces it with identical content. A reader sees the old or the new complete file, never a torn one.

## Exception fidelity
- `load_po` and `write_mo` errors now propagate on every Sphinx init, not only when the times say the source changed. A broken `sphinx.po` is reported at every build instead of being masked by a stale MO. I consider that correct.
- `RuntimeError` (source changed while compiling) and `ValueError` (unsafe target) are unchanged, and both are raised before any write.

## Cost
- Only `locale/vi/LC_MESSAGES/sphinx.po` exists (2683 bytes).
- My indicative measurement of `_prepare` on unchanged bytes: n=100, median 0.323 ms, p90 0.332 ms, max 0.455 ms. This agrees with the author's 0.34 ms. It is indicative, not measured under the measurement lock, and negligible per Sphinx init.

## Findings

**D1-1 · non-blocking (should-fix, cheap) · tests/architecture/test_architecture.py `RETIRED_SYMBOLS`**
- **Recommendation:** add `_source_changed_ns`, owner `translations.sphinx_ui`, reason "CP8 D-1: mtime reuse of sphinx.mo retired; always compile, replace on byte change". Raise `RETIRED_SYMBOLS_FLOOR` from 61 to 62.
- **Precedent:** `mark_seed_discarded`, a private helper of `render_acknowledgement`, is listed the same way.
- **Caveat:** the name guard is weak. A reintroduced mtime reuse under another name would pass it. The real guard is test (a), which my C1 shows kills that reuse.

**D1-2 · non-blocking (note) · sphinx_ui.py:79-90 `_prepare` / :152-163 `_initialize`**
- **Precondition:** two builds of the same language share one managed root (`<root>/.sphinx-ui/<lang>/LC_MESSAGES/sphinx.mo`) at the same time, with different fuzzy settings (for example one run with `-D gettext_allow_fuzzy_translations=1`).
- **Failure scenario:**
  1. A compiles the fuzzy MO and replaces the file.
  2. B compiles the non-fuzzy MO and replaces the file.
  3. A's Sphinx `_init_i18n` then opens B's file, while `A.managed_ui_fingerprint` records A's hash.
- **Effect:** A's environment fingerprint and its translator disagree until the next build.
- **Why it is not blocking:**
  - Before the patch, the same setup was wrong deterministically: the reuse kept whichever MO came first.
  - `conf.py` fixes the setting to False, so no current workflow mixes settings.
  - The docstring already states that concurrent callers race.
- **Possible hardening:** if mixed settings ever become a workflow, key the interface directory by setting.

**D1-3 · non-blocking (note) · sphinx_ui.py:89 `replace_file(target, payload)`**
- `durable=True` is no longer needed for correctness. A target torn or empty after a crash is now compared and rewritten by the next build, because there is no longer any reuse by time.
- Keeping it costs one fsync, and only when the bytes change. The new comment ("Atomic and durable…") is accurate.
- The MO file is created mode 0600 (`mkstemp`), which is unchanged from base.
