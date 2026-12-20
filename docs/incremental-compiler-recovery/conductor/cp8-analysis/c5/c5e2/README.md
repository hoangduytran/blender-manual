# CP8 C5e-2: the control protocol moves to `common`, the patch builder to `translations`

Commit 11de7ad559e2f4ba2e04592a74441d3b1ec1d95a, on top of c1c7ef8c3. Item M1 of the CP8 closure checklist.

## Changes
- **New module `common/serving_control.py`:** the one owner of the LiveHTML control protocol, which sits below both of its ends. The names were moved byte-identically out of `livehtml/serving.py`.
- **`fragments` moves:** `livehtml/fragments.py` → `translations/fragments.py` (100 % rename).
- **Retired:** `livehtml.serving::serving_call`. RETIRED floor 61 → 62.
- **`search.index_loader`:** switched to a stdlib logger (Option A). It is outside `conf`'s import closure, which goes from 74 to 69 modules (static analysis and runtime check in `review-cp8-c5e2.md`).
- **`LAYER_BASELINE`:** 3 → 0.

## Evidence
- **Exact-commit run** (`exact-suite-11de7ad55.txt`):
  - run-suite.sh, 0 uncommitted paths;
  - 1698 collected = 1696 passed + 2 skipped, exit 0;
  - that is 1694 + 4 (new `tests/test_common_serving_control.py`).
- **Controls:** C1–C8 (`controls.txt`, `controls-client.txt`).
- **Live Reduced Manual qualification:**
  - Three rows (English with Git, multi DOM with and without Git), all with exit 0.
  - `native` was false in every measured round.
  - Files: `qual/qual.txt`, `qual/check.py`, `qual/qual.zsh`, and `qual/runs-and-logs.tar.gz`. The private MIHR stores and lock files are excluded from the archive.
- **Independent review:** `../../../audits/review-cp8-c5e2.md`. The verdict was accept after fixes.
  - **SF1** (a stale `index_loader` comment) is fixed in the committed patch, revision 2.
  - **SF2** (mislabelled C1, and the surviving R2 "re-created `livehtml/fragments.py`" control) is corrected in `pre-commit-review.md`. R2 is now in DEFERRED-MAINTENANCE.md.
  - N1, N3 and N4 are deferred or fixed in the ledger.
