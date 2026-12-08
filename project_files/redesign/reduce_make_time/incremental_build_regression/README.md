# Incremental Manual reread investigation

See [Phase 7 integration verification](PHASE7_INTEGRATION.md) for standalone
watcher plus unified-browser reload verification, the historical benchmark,
and the rejected routing prototype.

See [Phase 6 GUI merge checkpoint](PHASE6_GUI_MERGE.md) for the separate
Translation Tools branch, native panel evidence, and remaining GUI gates.

See [Release-critical verification](RELEASE_CRITICAL_VERIFICATION.md) for the
full-size Vietnamese check and isolated watcher replay.

See [Sphinx handoff decision](SPHINX_HANDOFF.md) for the gettext and warm
doctree observations and the proposed no-extra-parse handoff.

See [Include routing audit](INCLUDE_ROUTING_AUDIT.md) for the current Sphinx
evidence checkpoint. No compiler behavior changed in that audit.

Phase 5 continuation fixes both include-routing reproductions. See `REGRESSION_TESTS.md` for rendered assertions and `DECISION.md` for remaining limitations and release gates.

Phase 5 is a partial correctness checkpoint, not accepted Variant G. See `DECISION.md` for open gates and `REGRESSION_TESTS.md` for reproductions.

The investigated server was running from the en-manual checkout at
`384545e59`, not the newer asset-idempotency branch. No live files were modified.
The outer worktree had untracked tools/tests; the nested locale worktree had
modified Vietnamese translations, deleted French files, and untracked assets.

The confirmed defect is mass MO replacement on a full compiler pass after
translator metadata changes. The minimal candidate stops these replacements
without changing Sphinx invalidation, navigation, or shared-asset ownership.
See [ROOT_CAUSE](ROOT_CAUSE.md) and [BENCHMARKS](BENCHMARKS.md).

Phase 2 confirmed that ordinary msgstr changes already take the partial path
when the effective routing fingerprint and cache indexes are usable. The
initial incident's full-path trigger remains unproven. A specific bad fragment
slug in the surviving cache explains a separate repeatable warm-tier miss.

## Reviewer packages

Phase 4 compares F against E (`648cd0ee0`). Both correctness findings
reproduced: runtime plural-rule changes bypassed shard emission, and an
independent PO save could make tier 1 trust stale shards. F repairs both
without changing the launcher or production.

For every new candidate, generate the archive with `package_review.py`.
Provide the original deployment baseline, the previous reviewed commit, the
new candidate, and a curated evidence directory containing `benchmarks/`,
`tests/`, and `environment/`. Do not include live PO data, secrets, or build
caches. The packager verifies ancestry and applies the cumulative patch in
a disposable baseline worktree, then checks that the resulting Git tree is
identical to the candidate.

```sh
python project_files/redesign/reduce_make_time/incremental_build_regression/package_review.py \
  --baseline 384545e59 --previous 64234f63c --candidate HEAD \
  --evidence /path/to/curated-evidence --output /path/to/review.zip
```

The archive includes complete before/after source files, cumulative,
incremental and per-commit patches, raw evidence and SHA-256 checksums. Treat
the benchmark scripts as scratch harnesses, not production commands.

```mermaid
flowchart LR
  H[Historical narrow run] --> P[Partial shard emission] --> R[Read affected pages]
  I[Full compiler pass with updated header] --> M[Replace every MO] --> G[Mass reread]
  C[Candidate full compiler pass] --> E[Keep equivalent runtime catalogs] --> R
  R --> N{Navigation really changed or recovery pending?}
  N -->|No| W[Write affected HTML plus Sphinx auxiliary outputs]
  N -->|Yes| F[Write required full navigation output]
```
