# CP8 C5 L4 (d9c8153fb): the full catalogue copy (`.po.snapshot`) is retired

Owner approval: 2026-12-20 02:03 §3, "subject to recovery qualification and Git-disabled operation". Conductor approval of option R-A: 04:55.

**What changed**
- In touching mode without usable per-document hashes (deleted or corrupt cache, rejected replay, identity migration), the snapshot-diff RST touch is replaced by `_touch_rsts_for_changed_shards`. It touches the RSTs of shards whose new bytes differ from those on disk, plus shards to be deleted.
- An unreadable shard counts as changed (review S1).
- A missing shard tree is rebuilt by `i18n_shards`, not by the touch.
- The writers, the reader, `ShardRunConfig.catalogue_in_git`/`snapshot_path`, the build_config field and the `persist` copy are removed. The 19.6 MB per-generation write, and its second parse, are gone.
- The retired names are guarded by `RETIRED_SYMBOLS` (floor 35).

**Remains**
`retire_po_snapshot` stays only to remove copies left by builds before L4. It can be retired once every production build root (build, build-managed, and any Reduced Manual roots in use) has run L4 once.

**Records**
- `architecture-review.md` (written before the code) and `pre-commit-review.md`
- `commit-message.txt` and `files.txt`
- `gap-test-on-base.txt`: the permanent gap test passes on the base, so it is not written for the new code
- Independent review: `../../../audits/review-cp8-c5l4.md`, accepted after fixes S1–S3, with the fixes verified. After the verification, the Conductor reworded the test module docstring and added a root-user `skipIf` to the chmod test.

**Tests**
- `d9c8153fb-exact.txt`: exact-commit suite, 1519 passed, 2 skipped, 1521 collected
- Mutants: `mutants*.txt`, 13 of 13 killed in round 3
- `negative-controls-s2.*`: the retired-symbol guards

**Qualification** (`qual*.py`, `qual*.out`, `evidence/`, Reduced Manual)
- Rows G0, LB and MB on the base. Rows G1–G3, L2, LG, R1 and R2 on L4.
- Row L is void and is repeated as L2. Run 1 is invalid and kept separately.
- The rows qualify the set of RSTs touched. The page outcome rests on the unit tests plus Sphinx's mtime rule and `i18n_shards`.
- Logs are renamed from `.log` to `.txt`. The private MIHR store copies are not committed.
