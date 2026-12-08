# Sphinx routing handoff decision

Evidence checkpoint, not a runtime correction. Do not add a separate Sphinx
parse to ordinary PO edits. Latest GUI save delivery and missing/stale
translations are release blockers. Clipping precision can remain conservative
where the alternative risks missing a necessary translation.

1. **Document discovery.** Use `env.found_docs` from Sphinx discovery for
   the matching source/config generation. This is not the selected HTML
   write set. In the Alpha/Bravo fixture, changing only `exclude_patterns`
   left the previous pickle readable but stale until Sphinx rebuilt.
2. **Message membership.** Per-domain gettext POTs give extraction
   identity and domain. In the Vietnamese fixtures, `extract_messages()`
   on warm HTML doctrees matched each checked POT, including original RST
   markup, even where node text was Vietnamese. Prefer the actual extractor
   to visible node text. This covers the checked paragraph/title/markup
   messages, not all Sphinx nodes, builders, contexts, or plurals.
3. **Existing extraction.** `make gettext` and `update_po.py` select
   `legacy_gettext`. `manual/conf.py` sets one `blender_manual` domain;
   `sphinx-intl update` receives that already-aggregated template. There
   are no per-domain POTs in that standard output to recover later. Retain
   associations before aggregation during a scheduled extraction, or
   validate a capture during the normal HTML read phase.
4. **Freshness.** Bind observed membership to builder/tags, effective config,
   Sphinx/extensions, source root, and source/include generations. Reject old,
   incomplete, or interrupted observations. Capture original identity
   independently of current translations, including previously empty entries.
5. **Cold build.** Use existing conservative routing when authoritative data
   is absent. The first normal HTML parse can produce candidate evidence for
   subsequent builds; it cannot retroactively make the bootstrap exact.
   Excluded-shard cleanup on a completely cold build is not solved by this
   proposal alone.
6. **Source/config changes.** Invalidate before using old membership to omit a
   domain. Apply additions, removals, and exclusions only from current
   discovery. Capture before and after input generations to avoid publishing
   a mixed observation. A failed build must not certify the new state.
7. **Ordinary PO edit.** A validated membership map could feed the existing
   compiler indexes without reading RST contents or requiring a gettext
   subprocess. This path is proposed, not implemented or verified.
8. **Removal candidates.** For covered generations, skip global reference
   resolution and the reverse include scan. Keep the existing relationship
   indexes and fallback; do not remove them before cold/restart tests.
9. **Fallback.** Keep all potentially affected rendered domains when evidence
   is partial. Never drop a domain solely on a PO line number or file-level
   dependency. Validate context and plural identity separately before using
   negative membership as proof.
10. **Potential benefit.** Prior profiling measured about 2.35 s in reference
    resolution and 0.71 s in fragment-parent discovery. These are optimization
    targets, not a measured end-to-end saving; no fresh matched performance
    series was run.

```mermaid
flowchart LR
    RST --> G["Scheduled gettext extraction"]
    G --> POT["Legacy master POT"]
    POT --> PO["Master Vietnamese PO"]
    G -. "potential domain observations before aggregation" .-> V["Validate source and config generation"]
    V -. "if current" .-> R["Compiler routing indexes"]
    RST --> F["Conservative source routing"]
    F -. "cold or unverified" .-> R
    PO --> C["Compile affected MO shards"]
    R --> C
    C --> H["Normal Sphinx HTML build"]
    H -. "alternative: capture on normal reads" .-> V
```

The real Sepia over-route and synthetic excluded-domain defect are both
still open. This pass did not change compiler behavior or GUI scheduling and
does not claim new RED/GREEN for those defects. The review archive includes
the probes and a fresh run of the existing suite.
