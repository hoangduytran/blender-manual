# CP8 C5k (9a9ce9345): a managed search-index on a fresh root creates no build root

**The bug.** A managed `search-index` or `snapshot` run on a root that did not exist created an unmarked build root while writing its snapshots. A later `build` then refused that root ("Refusing unmarked").

**The fix.** The managed path writes its snapshots with `create_root=False`, which goes through `write_snapshots` to `to_json(create_parents=False)`. If the root is missing, nothing is written and no root is created. If the root exists, any `FileNotFoundError` still propagates (T6). Every other caller keeps the old default.

**Growth (auditor R64-1).** `build_config.py` grows by net +19 lines. It owns `to_json` and `write_snapshots`, so it is the only place that can stop the `mkdir`. A one-keyword form is recorded as an option and was not taken.

**Records**
- `architecture-review.md`, `pre-commit-review.md` (v2), `commit-message.txt`, `files.txt`
- `mutants*`: 8 of 8 killed
- `qual2.*`, `evidence/`: Reduced Manual qualification on a synced clone
- Independent review: `../../../audits/review-cp8-c5k.md`, accepted after N1, S1, S2 and S3; the fixes were verified.
- `9a9ce9345-exact.txt`: the exact-commit suite, at load 9.9 at its start. 1566 passed, 2 skipped, 1568 collected.
