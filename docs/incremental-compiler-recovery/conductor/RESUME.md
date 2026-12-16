# Conductor resume record

Read this first when continuing the multilingual Manual development. Then read [LEDGER.md](LEDGER.md) and the master design package.

## Where things are (updated 2026-12-16)

| Item | Location / value |
| --- | --- |
| Design package rev 2.1 (gitignored) | `$BLENDER_DOC_EN/tests/project_files/new_make_for_all_languages_revision_2.1/` and `.zip` |
| Integrated checkout `$BLENDER_DOC_EN` | `/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual` (also via `/Volumes/1TB_BK/mini_sequoia/Dev/...` symlink), branch `feature/new_make_for_foreign_languages` at `b4c5e16e6`. User-owned dirt: `manual/getting_started/configuration/defaults.rst`, `build-managed/` — never touch |
| Conductor worktree | `/Volumes/1TB_BK/mini_sequoia/.codex/worktrees/conductor/blender-manual`, branch `claude/project-thread-yb9auj`, based on `d43b97570` |
| Push target | `origin claude/project-thread-yb9auj` (user allowed pushing changes to GitHub on 2026-12-16). Do not push `feature/new_make_for_foreign_languages` or `main` without explicit approval: pushing the feature branch would let GitHub mark draft PR #1 merged |
| Latest prior evidence | `~/Downloads/BLENDER-MIHR-QUAL.91KDOr/` |
| Rollback references | `codex/mihr-r21-local-rollback` (`daae19dc9`), `codex/mihr-r20-local-rollback`, `codex/mihr-r19-local-rollback`, `codex/mihr-stable-rollback`; `b4c5e16e6` is the rev 2.1 consolidation |

## Test commands

```bash
cd /Volumes/1TB_BK/mini_sequoia/.codex/worktrees/conductor/blender-manual
PYTHONPATH="$PWD/tools:$PWD/build_files/extensions" python3 -m pytest -q -n 6 -p no:cacheprovider tests
# Optional cold matrix (≈5 min, disposable checkout):
BLENDER_MANUAL_BUILD_TESTS=1 python3 -m pytest -q -s tests/build_config/test_incremental_matrix.py
```

## Pending user decisions

1. Integrate `d43b97570` (and later Conductor checkpoints) into the local feature branch by fast-forward. Attempted 2026-12-16; held for approval.
2. Git persistence activation (remains opt-in), and its retention window for `refs/mihr/pin-*`.
3. Physical power-loss testing (needs hardware procedure) or accept as documented limitation.

## Checkpoint plan (dependency order)

| # | Checkpoint | Ledger items | State |
| --- | --- | --- | --- |
| CP0 | Reconcile state, ledger, resume record | all | done 2026-12-16 |
| CP1 | Test-command hygiene (`conftest.py` import path), identify `sudo` line, doc drift fixes | L-OPS-1/2, B4, D1 | done (doc drift folded into rev 2.3 package) |
| CP2 | Find parity: NFC normalization, original-text snippets for tone-folded hits | E2, E3 | done; `/search.html` routing moved to CP6 |
| CP3 | Coverage gaps: tracked_documents unit, single-file rename, include add/remove, watcher removal same generation, 12/256/48k bounds, garbage pickle, idle zero-read assertion | L2–L6, M10, P3 | |
| CP4 | MIHR eligibility expansion I: punctuation-rich plain paragraphs, inline emphasis/strong/literal/kbd/abbr/external link inside standalone paragraphs, with native byte parity and DOM patch | M2, M3 | |
| CP5 | MIHR eligibility II: paragraphs inside list items/admonitions/definition terms via enclosing subtree; cheap selector | M4, M6, M7, M9 | |
| CP6 | Retire managed stemmer processing (guarded), single Find UI | E4, E6 | |
| CP7 | REPEAT exporter contract and verification | Q3 | |
| CP8 | Editor operations at scale (Selection/Page/All), performance, soak, cold matrix, Git retention, rev 2.3 package | O1, O6, P4–P5, S5–S6 | |

## Log

- 2026-12-16 CP0: independent suite rerun 560/1 skip/30 subtests; four read-only investigations (MIHR scope, Find/stemmer, lifecycle/recovery coverage, REPEAT exporter) folded into the ledger.
- 2026-12-16 CP1+CP2: tests/conftest.py; NFC query + original-span tone folding in index_searcher; suite 566 passed, 1 skipped, 30 subtests.
