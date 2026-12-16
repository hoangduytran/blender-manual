# Revision 2.2 · Performance preparation

The local performance branch starts from the accepted revision 2.1 at `b4c5e16e6`. Revision 2.1 is the benchmark control and rollback target for the performance work. Use a marked disposable Full Manual checkout with its own managed root for measurements, source edits, and interruptions.

## Qualified baseline

The prior Chrome cohort at runtime commit `dc4e6f5b5` used four Vietnamese five-paragraph saves and two tabs per save. The documentation-only follow-up at `b4c5e16e6` has the same runtime. Every eligible update used matching HTML, Find and DOM generations and no reload.

| Milestone | Qualified median |
| --- | ---: |
| HTTP HTML available | 133.42 ms |
| HTTP Find available | 137.07 ms |
| DOM updated | 135.94 ms |
| Presentation estimate | 147.44 ms |
| First matching Find hit | 141.94 ms |
| Complete Find overlay | 144.64 ms |
| Durable acknowledgement | 537.33 ms |
| Batch completed | 537.34 ms |

Five of eight tab presentation estimates were below 150 ms. The maximum was 174.24 ms. Durable acknowledgement reached 1,071.10 ms in one save. Environment serialization took 257.0–292.1 ms in the four render samples. The slow save also had the longest overall reconciliation, so the serialization measurement alone does not explain that outlier.

## First measurements

1. Re-run the same four saves for continuity, then collect repeated matched baseline and candidate runs with identical Sphinx, browser, language, and cache state. Record first-use work separately from warm runs. Report sample counts, median, p95, maximum, and the share under 150 ms. Include automatic save, restoration, and user-visible result checks in both runs.
2. Split the post-publication path into environment serialization, doctree and native index work, file and directory synchronization, compiler recovery writes, and receipt acknowledgement. Record time, CPU and bytes by phase before changing the dominant phase. Preserve the native artifact checks and verify restart after interruption at every changed durability boundary.
3. Measure save notification, first matching HTTP responses, browser notification, fragment fetch, DOM replacement, and the presentation window separately. Keep the two-frame estimate comparable with revision 2.1 and use a browser trace in a separate run to investigate slow frames. Measure the first matching Find hit and full overlay completion with open and closed panels, new and repeated queries, multiple tabs, and reconnects. Pin each observation to the applied generation.
4. Extend Full Manual coverage to Vietnamese and French, one and several documents, contiguous and spread edits, rapid saves, cold startup and recovery. Keep the current five-paragraph workload as the comparison control. Check native fallback, browser state preservation, no eligible reloads, and no new idle or whole-corpus work.
5. Trace the external REPEAT ZIP producer, invocation and consumer before considering changes to the workflow. Verify repository scripts, editor tooling and packaging steps against an actual generated artifact. Keep the native `repeatable.po` and `repeatable.pkl.gz` outputs and client-side REPEAT rendering in the qualification.

## Acceptance sequence

Start with durable acknowledgement. Change one measured phase at a time and re-run startup, interruption, and rollback checks. Then evaluate browser presentation and synchronized Find with the same fixture. Run broader production qualification after the incremental and native parity checks pass. Keep MIHR and SSE behind their documented flags during qualification.

[Browser setup and metrics](browser-dom.md#preview-setup) · [Earlier browser acceptance](browser-dom-acceptance.md) · [Existing native measurement protocol](measurements.md) · [Warm benchmark commands](../../tests/README-warm-benchmark.md)
