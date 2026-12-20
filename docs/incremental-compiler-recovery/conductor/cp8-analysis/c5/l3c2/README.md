# CP8 C5 L3c-2 (60780cfae): the search-index write and the shared theme refresh are staged in owned folders

**Search index.** `index_builder.write_index` first sweeps abandoned `.search-index-stage-*` folders. It then writes its temporary inside an `OwnedScratch` stage in the index's own folder.
- Publication is unchanged: `guarded_publish`, with mode 0600.
- Old loose `.searchindex.pkl.gz.*` temporaries are left untouched.

**Shared theme files.** `shared_assets._sync_shared_theme_static` first sweeps abandoned `.shared-theme-stage-*` folders. It then publishes each changed theme file with `atomic_copy`, through a stage that is created only when a file actually needs refreshing.
- This replaces the old unlink-then-`copy2`, so a reader never sees a theme file missing or half-written.
- New constraint: if a shared `_static` folder were a link to another file system, the rename would now fail with EXDEV. No repository layout creates such a link.

**Records**
- `architecture-review.md`, `pre-commit-review.md`, `commit-message.txt`, `files.txt`
- `mutants.*`: all 11 controls and mutants are killed
- `overhead.*`: a microbenchmark only, not end-to-end save latency
- `qual/`: Reduced Manual clone runs. A writer killed with SIGKILL has its stage removed by the next build, and the theme file was never missing in 674 polls.
- `edge-probe/`
- Independent review: `../../../audits/review-cp8-l3c2.md`, accepted after fixes S1 (index mode test) and S2 (sweep when nothing changes); the fixes were verified.
  - The reviewer's concurrency probe ran 16,766 and then 9,191 polls with no failures.
  - Its kill-point probe at 7 points always left either the old index or the new one.
- `60780cfae-exact.txt`: the exact-commit suite, at a 5-minute load of 10.77 when it started. 1638 passed, 2 skipped, 1640 collected.

**Follow-up:** L3c-3 will route `_seed_or_link` and `_apply_overrides` through `atomic_copy`.
