# Independent re-review: C6-g round 2 (`pyrightconfig.json` with review fixes)

Verdict: **ACCEPT**. S1, S2 and N2 are resolved. N1 is closed by an accepted rationale. No new findings.

## Scope
- Patch `S/cp8/deferred/c6g2/patch.patch`, sha256 03144948b260aad8e0ee3c64d0dedb566e291d65e6d50743af89580763ce132b.
- Base a074575c4bb9f9ac001183114cb6b59b1224cbf9. `git apply --check` is clean.
- The patch adds one file. `exclude` is now `["**/__pycache__", "**/.*", "tools/git/sha1_to_rev.py"]`. All other keys are unchanged from round 1.

## Method
- Applied the patch in a detached worktree of my own.
- Lock `MODE=suite`, never `measure`.
- Ran pyright 1.1.411 twice:
  - (i) `pyright --outputjson` with the patched config;
  - (ii) control: the same config with `extraPaths` deleted, placed temporarily in my own worktree root and run as `pyright -p <it>`, then moved to `S/trash/`.
- Counted the `reportMissingImports` diagnostics, and `filesAnalyzed` against the tracked `.py` files in the include set.
- Read `tests/translations/test_po_shortcuts.py:15-24`.
- Grepped for any consumer of `pyrightconfig`.
- Ran `git diff --check`.

## Results
| Run | files | errors | reportMissingImports |
|---|---|---|---|
| control (no extraPaths) | 282 | 1386 | 348 (tests 322, build_files 14, tools 7, manual 5) |
| project config | 282 | 1258 | **1**: `tests/translations/test_po_shortcuts.py:24` `po_shortcuts` |

These figures equal the author's `pyright-control.txt` exactly. The include set has 283 tracked `.py` files. 282 are analysed, and the only file excluded is `tools/git/sha1_to_rev.py`.

## Earlier findings
| ID | Status |
|---|---|
| C6g-S1 | **Resolved.** The 3 folder excludes are gone. `export_po_db.py` and the two `data/*/generate.py` are analysed again (282 = 283 − `sha1_to_rev.py`). |
| C6g-S2 | **Resolved.** `pyright-control.txt` now gives the tool and version, the tree, the scope, the command, the counting rule and both results (348 → 1, with the residual and its reason), and the raw JSON is kept. The commit message and the pre-commit review now say 348 → 1 and the 282-file / 1,258-error baseline. |
| C6g-N1 | **Closed with rationale.** I misstated the cause in round 1. The test resolves `po_shortcuts` because it puts `tools/translations` on `sys.path` itself (`test_po_shortcuts.py:17-22`), not through pytest's rootdir. The module is `tools/translations/po_shortcuts.py`. The author's reason holds: adding `tools/translations` to `extraPaths` would expose every translations module as a top-level name. Keeping it as the one documented residual is correct. |
| C6g-N2 | **Resolved.** `**/.*` is restored. |
| C6g-N3 | Unchanged. It is upstream `check_images.py:91`, already with the Conductor. |

## Other checks
- Still no consumer of `pyrightconfig` outside the evidence folders. `pyproject.toml` and `pytest.ini` are untouched.
- `git diff --check` is clean, and the file ends with `}\n`.
- One nit, not a finding: the control text says the round-1 figure was "346 -> 1 over 281 files". My round-1 run at b93a55a18 analysed 282 files without the config. This has no effect on this increment.
