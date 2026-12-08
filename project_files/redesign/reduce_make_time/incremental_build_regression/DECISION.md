# Decision

Phase 7 maintains the deployment hold. Existing-tab reload, GUI quiescent
no-ops, and a fresh historical-B comparison passed their targeted checks.
The routing-reuse prototype failed a deterministic alias-retargeting
regression and was not adopted. See `PHASE7_INTEGRATION.md` for pending gates.

Release verification now includes a production-sized Vietnamese masking edit
with a byte-identical clean reference, and automatic C delivery from the
isolated watcher after an in-flight stale compiler exit. These do not close
the live GUI Selection/Page/All and no-op gates. Hold deployment.

The include audit confirms over-routing in the real clipped Sepia example
and an excluded-domain mismatch in a synthetic fixture. Do not use PO
line numbers as clipping offsets or deploy before the remaining release gates.

**Hold deployment.** Both confirmed include failures now pass, including real Manual examples. Exact graph behavior for excluded sources, clipped section membership, and custom RST directives remains open. Cross-build reuse and other performance work remain deferred. No fresh historical-B, isolated live GUI, or production-sized release matrix was run.

**Phase 5: hold deployment.** Accept the fast-path compiler fix for review only. Still open: correct ordinary and nested include routing (including real Manual examples, exclusion and literal behavior); matched five-run A/B/E/F/G benchmarks and profiling; isolated live GUI/watcher replay and Selection/Page/All checks; GUI no-op and latest-save scheduling; production-sized clean HTML comparison; migration restart and interrupted-build matrix; independent review. The original incident's exact trigger remains unverified.

Review the experimental shard-writer fix; do not deploy it yet. The matched
replay eliminates 2,451 unnecessary shard writes without filtering any
outdated-page results. It does not establish the precise trigger for the
original compiler fallback or the original navigation delta.

Keep navigation recovery, true navigation invalidation and asset isolation.
No Git revert is justified by the current evidence. The separate candidate
branch's previously tested asset work remains separate. The next benchmark
should compare identical warmed source/PO states across full builds, including
the actual frontend save path and both body-only and structural edits.

Phase 2 recommendation: retain the shard-writer defense, the narrower duplicate
resolution removal, and the diagnostics. Do not claim a restored production
latency or the exact historical fallback cause. The confirmed invalid
fragment-slug gate is a strong reason to test integrating the existing
fragment fix rather than disabling integrity checks. The matched A/C/D warm
Make replay confirms the partial path but no speedup over A in that case.
The historical B rerun, live GUI watcher replay, broader matrix and
production-sized clean-build comparison remain release gates.

Phase 3 recommendation: retain E for review. It removes the confirmed bad
fragment fallback, but not the original incident's still-unconfirmed trigger.
Do not adopt a launcher skip based only on PO tier hits; independent source,
asset, shared publication, recovery, and output availability affect safety.
Do not remove static detachment without protecting every downstream writer.
The faster warm no-op is measured; a faster ordinary edit, zero asset churn,
complete live GUI scope/watcher tests, and full A/B/C/D/E clean comparison
are not demonstrated.

Phase 4: retain the confirmed correctness fixes separately from performance
work. Do not skip general builds on a PO-only tier hit. A GUI no-op path
needs to compare effective changes before saving, honor explicitly requested
header edits, and leave independent source/asset/recovery work eligible.
No GUI, launcher, Sphinx scheduling or shared-asset safeguards changed in F.
