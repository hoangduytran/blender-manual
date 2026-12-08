# Phase 7 integration verification

Keep deployment on hold. No application or launcher code changed in the
integration checkpoint. GUI runtime `717972b3c`; Manual runtime
`3426caf63`. The test created a separate GUI project copy and scratch
HOME outside the user's experimental GUI worktree.

## Scope and scheduling

- Table Merge and explicit Build/Open both honor the displayed Selection,
  Page, or All setting in the current GUI. File mode reads and merges
  the editor's disk file as a whole, under its existing eligibility
  rules; the table scope control is disabled in file mode. Build/Open
  can legitimately schedule work with no PO delta and was not disabled.
- Real app: Selection and Page respected an Extra List filter; All still
  returned all four rows. Changed primary scopes reread 1, 2 and 4 docs.
  Switching to a second PO and back loaded the expected translations;
  a subsequent file-mode no-op preserved the master PO. The fixture
  also exercised an empty selection, multiple selection, and an unsaved
  translation-control edit. These are not exhaustive owner-panel,
  context/plural or editor-filter permutations.
- For each identical scope, wait 2.5 s before dispatch and 2.5 s after.
  The installed watchfiles default debounce is 1.6 s. File identity,
  detected watcher changes, pre-build compiler and Sphinx launch counts
  were unchanged. A no-op while A was paused likewise left the file
  and the in-flight build obligation alone.
- Explicit Build/Open using Selection, against an idle watcher, merged
  one changed row and caused one observed watcher cycle. Only the OS
  browser-launch calls were intercepted for this check. This does not
  prove deduplication across panels, Build/Open during watcher work,
  or recovery from an interrupted HTML write.

## Existing-browser reload

Used the real unified `serve_docs --live --no-find --no-search-html-rebuild`
and a separate real Sphinx Autobuild watcher. Opened Chromium once before
the rapid saves. After hashing A, the test gate allowed GUI B/C merges,
then A's compiler rejected the stale generation. The existing tab polled
`/__livereload` and changed to C without a test-triggered navigation or
manual reload. The instrumented fixture observed C-merge to visible in
2.377, 2.904 and 2.842 s; these are not production-scale or matched
speedup samples and include the controlled race and reload polling.

In a preliminary run, a merge made while HTML was already available but
before the watcher was ready did not get rendered before timeout. The
successful tests waited for the watcher listener itself, not just the
unified server. Startup synchronization remains a distinct concern.

Twelve focused GUI tests passed in this checkpoint; the prior
production-sized semantic and clean-build checks still apply to the
unchanged Manual runtime. Do not claim full release or performance
acceptance from these fixture results.

## Routing prototype: not adopted

The independent prototype extends the existing cache with a raw-reference
fingerprint and reuses its document index when the PO references and Manual
source stamp match. Stable-input fixture tests showed that this skips
reference resolution and parent discovery, but those fingerprints do not
prove that an out-of-tree alias still resolves to the same document.

The reviewer regression retargets a PO-relative symlink from A to B while
editing one translation. The raw reference and Manual source stamp stay
unchanged. The current compiler rescans, installs the new translation in B
and removes it from A. The prototype instead reuses the A route and misses B.
The regression passes on `3426caf63` and fails on the prototype. The
archive contains the rejected experimental patch, reproducible tree ID and
both test outputs. Do not apply it to the release candidate. Retain the
existing conservative routing for inputs whose resolution is not proven
stable, including this alias case. No speedup is claimed for the prototype.

## Matched warm full-size Make samples

Historical B `5cd702b45` and current runtime `3426caf63` received the
same Vietnamese PO seed, full-size RST content and shared asset snapshot.
The historical tree used the current `openpbr.rst` so tested RST content
matched; the only other Manual source-tree difference was a conf.py
comment. Both used Python 3.12, Sphinx 9.1, and parallel auto workers.
The two cold warm-ups were contended and excluded. Five warm rounds ran
sequentially with the revision order alternating.

| Make case | B median / worst | Current median / worst |
| --- | --- | --- |
| Unchanged | 9.18 s / 10.42 s | 3.99 s / 4.30 s |
| One body edit | 9.02 s / 10.21 s | 8.19 s / 8.60 s |

All ten edits wrote one MO shard, reread one document and ran one normal
Sphinx pass. This is a 0.83 s lower median than fresh B for this edit,
not a universal speedup or a Merge-to-browser benchmark. Current no-ops
hit compiler tier 1; B's prior fragment handling creates a bogus
`masking.rst.mo`, whose expected standalone `masking.rst.rst` is absent.
B's cheap output validation therefore falls through and verifies 2,452
shards despite writing none. Current has no such fragment domain.

A separate instrumented edit still resolved every reference for the
current runtime: 0.377 s for `entry_documents` including 0.136 s for
include-parent discovery. Parent discovery opened 2,452 sources and
read 5,975,056 UTF-8 payload bytes. Exclusive Path.stat calls were
4,510 for reference resolution, 3,034 for parent discovery and 4,906
across two source stamps (0.169 s). B's full-layout reference resolution
took 1.609 s in this profile, plus 0.005 s for its changed-entry lookup.
These are scoped observations from separate instrumented runs, not the
unprofiled Make samples above. No routing entries were reused.

Not completed: fresh deployed A, an accepted reuse candidate, matched
production-size GUI-to-browser timings, full cross-panel deduplication
and recovery/migration matrix. These remain release gates.
