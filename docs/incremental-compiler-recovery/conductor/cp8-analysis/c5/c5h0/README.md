# CP8 C5h-0 (4d6f37164): the staged English page is synced before its rename

**The gap.** On the English MIHR path, Sphinx writes `stage/page`, and `mihr_english._replace` then renames it into place. The page's data was never synced first. Every other staged artefact on that path was already synced.

**The fix.** `publish_edit` calls `private_git.fsync_path(stage / S.PAGE)` straight after `_write_page`. The `RENAMES` reason text is corrected; no entry or ceiling changes.

`durable_version` was not used. It refuses a stage reached through a linked parent such as `/var`, which would have broken English saves under a linked build path. That finding is recorded as a precondition (D3) for the C5h refactor.

**What this does not claim.** The test proves only that the page's data is synced before its rename. It makes no claim about physical power loss.

**Cost.** The sync adds a p50 of 4.3 ms per save under the strict policy and 0.037 ms under the standard policy (`bench/`; indicative only).

**Records**
- `architecture-review.md`, `pre-commit-review.md`, `commit-message.txt`, `files.txt`
- `controls.*`: v2 controls W1, W2 and W3 keep the sync line and are killed by the order check
- `full*.txt`
- Independent review: `../../../audits/review-cp8-c5h0.md`, accepted; the S1 fix to the controls was made before the commit.
- `4d6f37164-exact.txt`: the exact-commit suite, at load 7.0 at its start. 1606 passed, 2 skipped, 1608 collected.
