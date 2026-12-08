# Phase 6 GUI merge checkpoint

## Real GUI continuation

GUI candidate: `717972b3c`, including overlap guard `f70bdb396`;
Manual runtime unchanged. Local Git history found all-table merge at
`3c14d38d5`, but not the requested merge scope UI. Table mode now offers
Selection, Page and All in the PO Editor host. File mode retains its prior
whole-file behavior and the scope selector is disabled. The editor resolves
selected row indices, filtered page rows or the full current file using
its existing model; the consumer checks request ID, owner, reason and scope.

The scratch harness launched FindReplaceApp with a real PO Editor, real
Translation Tools widgets and pub/sub, and an isolated Sphinx Autobuild
watcher using the real compiler. Only input events and a hash timing gate
were injected. It exercised one-row and multi-row selection, empty
selection, second-page and whole-file merges, and repeated unchanged
merges for every scope. A changed Selection, Page and All caused 1, 2 and
4 page rereads respectively. The three no-ops preserved checksum, size,
mtime and inode and did not start another compiler during the observation
window. Twelve focused tests passed.

In the gated replay the user-side controls merged A, B and C. The compiler
returned 1 for A after its hash became stale; another automatic watcher
build rendered C. A headless Chromium instance loaded the served page
and verified that only C was visible. A preliminary HTTP poll hit an
incomplete response during an in-progress write; the probe now retries
such reads and checks final output. GUI and watcher were stopped afterward.

Fixture samples were roughly one second from post-merge polling to the
expected HTTP text. These are not matched end-to-end or production-scale
benchmark results. Hold deployment: cross-panel and explicit-build
scheduling, pending interrupted-build recovery through the GUI, scope
transitions with filters/source switches, and a repeatable timing matrix
remain open. The old controlled-responder checkpoint is retained below.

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
