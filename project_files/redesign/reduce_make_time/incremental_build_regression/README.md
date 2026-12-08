# Incremental Manual reread investigation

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

```mermaid
flowchart LR
  H[Historical narrow run] --> P[Partial shard emission] --> R[Read affected pages]
  I[Full compiler pass with updated header] --> M[Replace every MO] --> G[Mass reread]
  C[Candidate full compiler pass] --> E[Keep equivalent runtime catalogs] --> R
  R --> N{Navigation really changed or recovery pending?}
  N -->|No| W[Write affected HTML plus Sphinx auxiliary outputs]
  N -->|Yes| F[Write required full navigation output]
```
