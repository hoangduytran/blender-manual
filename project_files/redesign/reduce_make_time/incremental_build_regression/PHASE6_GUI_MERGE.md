# Phase 6 GUI merge checkpoint

Hold deployment. Manual runtime unchanged from `3858450e4`.
Translation Tools: `codex/gui-merge-noop`, base `df2110a01`,
candidate `15893d2ea`. Both production checkouts were left unchanged.

## No-op correction

`html_visualisation/panel.py`: file mode consumes usable, non-fuzzy file
translations; table mode requests rows via `GET_ALL_TABLE_CONTENT` and
treats cleared translations as authoritative. Both paths previously called
`write_po_file` unconditionally. They now compare the final updates to the
target strings and fuzzy state before invoking the writer. This preserves
last-row-wins semantics and does not rewrite a catalogue when duplicate
updates cancel. Header policy processing still applies to actual writes;
ordinary no-ops do not regenerate headers. Explicit metadata workflows and
the separate Review single-row merge were not changed.

The ordinary Merge button does not dispatch Make or touch RST files; the
PO write is the watcher trigger. Separate Build/Open behavior is unchanged
and pending recovery was not tested through the GUI.

## Verification

- Actual helpers: 3 RED, 3 passing on base; 6 passing on the candidate.
  Tests verify checksum, size, mtime, inode, clearing, fuzzy transitions,
  cancellation of duplicate updates and preservation of a custom header.
  Run the focused tests without the repository conftest, which requires an
  initialized app state; the tests use temporary files only.
- Native wx panel: real Merge button event, worker, PO helpers and pub/sub
  ran against scratch files. The editor reply and app state were supplied by
  a fixture. File/table no-ops and a repeated changed-table merge preserved
  checksum, size, mtime and inode. The first changed merge persisted; recorded
  Make and RST touch calls were zero. No real watcher was attached to this
  particular probe.
- Scope: this checkout's HTML Visualisation exposes file/table source modes
  and sends a single all-table request, not Selection/Page/All scope. The
  PO Editor reply is populated from `_displayed_rows`. The panel probe is
  not evidence of complete PO Editor scope behavior or GUI A/B/C delivery.
  The prior isolated watcher replay is still disk-to-browser evidence only.
- Full live editor acceptance, scoped pub/sub changes, metadata-only
  acceptance, no-op during recovery, and end-to-end timing remain open.

The GUI patch is cumulative from its experimental branch base (also its
incremental baseline); applying it to that base reproduced the candidate
Git tree. No compiler, launcher or routing optimization was introduced.
