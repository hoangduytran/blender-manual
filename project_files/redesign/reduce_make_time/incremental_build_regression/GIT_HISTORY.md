# Git history

The include correction builds on Phase 5 checkpoint `b127eb2a0`. It retains `ec6775050` and replaces `f1d98b080`'s expected failures with passing rendered-output assertions.

Phase 5 starts at `db8bf208a` and separates the fast-path correctness fix, Sphinx include reproductions, and status documentation. Historical B `5cd702b45` has not been freshly benchmarked for Phase 5.

| Revision | Evidence |
|---|---|
| `13f132c47` | Introduced sharded live builds, inherited catalog headers, byte-only shard comparison, and deliberate local version-switch interception. |
| `b0860a6bf` | Extracted the shard implementation to `tools/incremental`; did not introduce the byte-only comparison. |
| `bfb2eb6f2` | Added structural navigation invalidation and interruption recovery. It queues HTML writes, not document rereads. |
| `5cd702b45` | Historical warm matrix. The compiler, shards, outdated hook and navigation files are identical to their deployed versions. |
| `a6c2c2b34` | Bumped Repeatable environment version, which can cause one-time rereads of old environments. Not established as the incident trigger. |
| `384545e59` | Deployed four-feature merge and reproduction baseline A. |
| `d3c0bdad8` | Separate asset-idempotency line, not the served revision. Do not conflate its fixes or timings with deployment. |

Phase 2: GUI checkout `df2110a01` contains the PO Editor/HTML Visualisation
handoff. The separate Manual branch already has the `masking.rst.frag` routing
corrections (`5b107c6d6`, `5bf3b93b1`, `12eabcc79`). They should be evaluated
as a targeted integration, not assumed to be on production.

Phase 3 integrates those corrections as `17fb75e49`, `4381f90fb` and
`49f1c2da3`, plus nested/rename tests as `d0bdef8f6`, into the investigation
branch only. `b5614a548` clarifies the inventory banner.

Phase 4: `34cec5d9d` corrects the PO cache defects, `b4f09ba9c` reduces
duplicate include stamp work, and `aff04ad3b` exercises nested root-relative
fragment includes.
