# Per-document native fallback (decision 3, mandatory)

Hoang, 2026-12-18 09:26 UTC: one refused page must not force the others to
native. Partition the affected documents by safe boundary; MIHR renders the
eligible documents, native Sphinx renders the refused documents and their
necessary dependants; everything is reconciled into one consistent
generation.

## 1. Today (investigated 2026-12-18)

One PO save gives one compiler generation per language; its ticket lists
every affected document (`pending_invalidations.RenderTicket`). The
prewarmed child calls `mihr_multi_render.reconcile_generation` for the
whole ticket. It returns `False`, or raises, at the first refusal, and the
child exits 1; the coordinator (`watcher.render`) then runs native Sphinx
for the whole ticket, protected by the serving snapshot (`native_begin` …
`native_commit` in `livehtml/serving.py`).

Refusals seen in the Reduced Manual evidence logs (counts of log lines
over all runs, `BLENDER-REDUCED-MANUAL-EVIDENCE/**/*.log`):

| Refusal | Lines | Scope |
|---|---|---|
| At least one occurrence needs native processing in `<doc>` (9 documents) | 219 | one document |
| Missing Find anchor in the staged page `<doc>#<anchor>` | 85 | one document |
| Find and MIHR occurrence scopes differ | 57 | one message, its documents |
| Multi-document MIHR would change native search title terms | 51 | one document |
| Native REPEAT output has changed for `<doc>` | 35 | one document |
| Prewarmed worker incomplete response | 78 | process (not a page) |

Most refusals name one document, yet every one of them makes the whole
generation native (P39: a 47-page save took about 7.3 s native against
1.75 s with MIHR).

## 2. Design

### 2.1 Classify every document first

`reconcile_generation` evaluates each document independently (binding,
`prepare_document`, leaf replacement, reading hints, REPEAT records, search
title terms, Find anchors) and stages accepted documents as today. A refusal
is recorded against its document instead of ending the generation. Message
scope refusals (Find scope) refuse every document that owns the message.
Generation-wide preconditions (no baseline, PO or MO changed, environment
pin mismatch, worker failure) still refuse everything: there is no safe
smaller boundary for them.

Result: `eligible` (M) and `refused` (R, with one reason each).

### 2.2 Dependants

A refused document is rendered natively, and native Sphinx also rewrites
its dependants (toctree parents, pages that reference its titles or
labels). If a dependant is in M, MIHR must not publish its own version of
that page: the dependant moves to R. Dependants outside the ticket are
rewritten by native Sphinx as today.

### 2.3 One visible generation

1. `native_begin`: the serving process keeps the previous view of every
   page (it already copies them before any native write).
2. MIHR publishes M to disk without a serving commit (the non-synchronized
   path that exists today); doctrees, environment and the native index are
   updated as for an ordinary MIHR generation, and M's documents are
   acknowledged inside the ticket (partial acknowledgement already exists
   in `acknowledge_locked`).
3. Native Sphinx renders R (`filenames=R`). M is no longer out of date
   (its environment entries and doctrees are current), so Sphinx reads only
   R and writes R and their dependants, the environment and the search
   index.
4. `native_commit`: HTML and Find of the whole generation become visible
   together; the ticket is fully acknowledged.

If step 2 or 3 fails, the existing whole-generation native recovery runs,
still behind the same snapshot, so nothing partial is ever visible.

### 2.4 Authoritative Git environment

With `environment_git_authoritative`, MIHR records the environment in Git
and, before increment 3, a pin had to cover the whole ticket. The first
attempt (`partition-auth/run1.failed-native-part-unpinned`) showed why that
fails: the eligible acknowledgement was refused ("Git environment proof was
superseded"), so no pin was written and the native part rebuilt everything.

Increment 3 (implemented) reuses the existing pin, guard and native
recovery; there is no new state:

| State | Receipt | Environment |
| --- | --- | --- |
| N, verified | `rendered = compiled = N`, pin of N or none (native pickle) | Git revision of N, or the pickle |
| Intermediate (after step 2) | `compiled = N+1`, `rendered = N`, R pending; **partial pin** naming generation N+1 | Git revision: N plus M |
| N+1 (after step 3) | `rendered = compiled = N+1`, nothing pending, pin removed | native pickle, guard retired |

- `acknowledge_locked(..., partial=True)` accepts a pin when the acknowledged
  documents are pending and the rest stay pending (`not done <= pending` is
  refused). The rendered generation does not advance, so the intermediate
  state is recoverable and is never taken for a completed generation (the
  startup gate refuses to serve while R is pending).
- `receipt_pin` accepts a pin naming the compiled generation only while
  documents are pending.
- Step 3 is native recovery as it already existed: `needs_native_preparation`
  sees the pin, `prepare_native` materializes it, native Sphinx renders R
  against it, and `native_environment=True` removes the pin and the guard.
  MIHR and native Sphinx therefore contribute to one environment generation.
- A restart after the guard is marked but before a pin exists (killed at
  `partition_decided`) builds a fresh native environment. That environment
  cannot prove MIHR document state, because it learns each document's
  dependencies only by reading it. The durable MIHR request is dropped and
  the generation is acknowledged natively
  (`test_a_guard_without_a_pin_renders_pending_pages_from_a_fresh_environment`).
  Found by the kill-and-restart check, run 3.

**Pin kinds and the completed pin (P57, owner 17:05 UTC, review of 94ff5ff9c).**
Each pin in the receipt states its kind:

| Field | Complete pin (`environment_git`, `kind: complete`) | Partial pin (`environment_git`, `kind: partial`) | Completed pin (`environment_git_completed`) |
| --- | --- | --- | --- |
| Names | rendered generation | compiled generation | rendered generation |
| Valid while | always (until superseded) | `pending` equals the receipt's pending set exactly, and the eligible pages' sources are unchanged (`sources`) | its compiler identity is the rendered one |
| Commit | MIHR commit | MIHR commit of the eligible part | native baseline commit (`bootstrap` after a complete native render), kept under a pin ref |
| Written by | `acknowledge_locked` | `acknowledge_locked(partial=True)` (refused unless documents remain) | `record_completed`, after the native render is acknowledged |

The language, build root and store are bound by the store's ref prefix and
manifest identity, as before. `prepare_native` tries the receipt pin, then
the completed pin, and only then rebuilds the language. Restarting during
the partial window, after a second save or with a damaged or stale partial
pin therefore renders the pending documents natively from the last
completed environment. It no longer rebuilds the language. Retention protects both
pins (`protected_revisions`). Tests: `tests/translations/test_mihr_partial_pins.py`.

**Recovery from the completed pin reconciles the published pages (P58,
owner 17:19 UTC, review of 015cc5d1f).** The completed environment predates
the partial acknowledgement, while the eligible pages' HTML, doctrees and
Find records were already published from the abandoned partial
environment. Before the completed pin is materialized,
`_reopen_since_completed` puts those documents (the partial pin's `sources`)
back in the receipt's pending set (`pending_invalidations.reopen_locked`,
which only ever adds pending work), so native Sphinx renders them again with
the refused ones and acknowledges the generation natively (the MIHR proof is
dropped for that render). A receipt pin whose scope cannot be read refuses
the fallback, which then rebuilds the language. The log line names the
documents rendered again. Tests compare the recovered pages, doctrees, native search index,
titles, dependencies and tables of contents with a clean native build of the
same catalogue (`test_a_second_save_while_partial…`, `test_a_damaged_or_stale_partial_pin…`
for a damaged revision, a retired ref and changed sources), and assert that
the environment's record of each reopened document is newer than the
completed environment's and its page was written again. That comparison
alone does not tell a stale environment from a recovered one for a
plain-paragraph edit (review of 6fb3e49aa); the record and rewrite checks
do: with the reconciliation disabled, three of the four cases fail on them
(P59; the changed-source case re-reads the page through its source event).

### 2.5 Why native continuation commits a complete environment (owner 17:19 UTC, investigation)

**Question.** After the native part of a split save, the watcher commits
the whole native environment (`bootstrap`, the completed pin): 5.9 MB
submitted, about 0.65 MB stored, 160–195 ms of `git fast-import` per save
(run 9). Could it be an incremental update against the partial pin, reusing
the existing environment delta?

**The existing delta cannot express it.** The environment history stores
one native baseline pickle plus one freshness record per document
(`[doc, timestamp]`). A MIHR commit (`commit_authoritative`, `update`)
changes only freshness records, because MIHR's eligibility proves that the
document's structure is unchanged: text is opaque, so titles, tables of
contents, labels, dependencies and domain data stay as they were. The
native part exists precisely for the documents that proof refused; Sphinx
reads them again and may change any of that structure, as well as
environment-wide data. A record-only delta would describe a refused page by
its old structure, which is the inconsistency P58 fixed in recovery. So the
native part must persist real environment data, and the store has one
representation for that: the baseline pickle.

**Measured: consecutive baselines are almost identical, but the per-save
write cannot use that.** Two consecutive vi baselines from run 9 differ in
11,833 of 5,875,340 bytes; Git's delta between them is 4,186 bytes
compressed (`pack-objects`, scratch repository). But `git fast-import`
deltas only against objects in the pack it is writing, so each completed
commit stores the full compressed pickle (verified: re-submitting the
previous baseline in the same stream, or giving it as the parent, with
`--depth=50`, still writes 649,191 bytes). Git packs must be
self-contained, so a thin pack fixed for storage would append the base
again. Storage is reduced only when compaction repacks (retained baselines
in run 9: stored as deltas of 0.55–0.65 MB each, against poorly matched
bases, not 4 KB).

**Options, without a new persistence mechanism and without removing a
durability operation:**

1. Lower compression for the baseline blob only (`core.compression`
   for that `fast-import`): in a scratch repository level 1 takes 37 ms
   against 78 ms at the default, for 0.79 MB instead of 0.65 MB.
   Compaction recompresses later. **Measured live (run 10 against run 9,
   n = 10 each, same lane):** `fast-import` for the baseline 163 → 120 ms
   (vi median), stored bytes 651 → 788 KB, Git time per save 479 → 429 ms,
   but visible publication unchanged within noise (2,536 → 2,552 ms vi,
   2,867 → 2,879 ms fr) and durable acknowledgement unchanged (1,773 →
   1,804 ms). Not adopted: no visible gain for 21% more bytes per save.
   The experiment (levels passed to that one `fast-import`) was not
   committed; data `reviewer-pack/data/partition-auth-run10-compression1`.
2. Skip the 24 ms unpickle (P95 243 ms) in `bootstrap`: it loads the whole
   environment only to list `all_docs` for the freshness records.
3. Take the commit off the publication path. Tried in P59 and reverted:
   it consumed the idle second in which the discarded prewarmed renderer
   is primed again, so every later save in the run fell back to full
   native rendering. It needs the renderer prime decoupled first.
5. Commit the completed baseline lazily (review of 560af62ea..5e548f2dc):
   once, just before the next partial commit, instead of after every
   native render. Not a new format. It saves the write only for native
   renders that are not followed by a split save; it moves the write
   (about 0.24–0.45 s) into the next split save's acknowledgement path,
   where the owner's durable-acknowledgement target is measured; and the
   commit must still name the environment that native render produced, so
   the native pickle would have to stay untouched until then. In the
   qualification lane every save is split, so the lane cannot show a gain;
   measuring it needs a mixed workload (native-only saves between split
   saves). Recorded, not built.
6. A smaller environment representation (per-document environment data,
   or a binary delta between pickles) would be a new persistence format.
   **Removed from the roadmap by the owner (2026-12-18 18:53 UTC):** MIHR
   Git is the persistence infrastructure, and Sphinx's pickle stays the
   environment representation. Only Git's own object writing, packing,
   compaction and retention may be improved. The per-save storage overhead
   is accepted until measurements show a genuine operational problem.

## 3. Increments

1. Classification in `reconcile_generation`, logged as
   `MIHR partition <lang> generation <n> eligible=[…] refused={doc: reason}`;
   behaviour unchanged (any refusal still renders natively). Unit tests for
   each refusal kind.
2. Two-part render (2.2, 2.3) in native-environment mode, behind a switch
   until qualified; tests for: one refused page among three, refused page
   whose dependant is eligible, failure in either part, restart between the
   parts, Find and HTML visible together. Reduced Manual run against
   whole-generation native for the same workload.
3. Authoritative Git environment.
4. Default on after qualification; the switch remains for one release.

> **Superseded (CP8 M4-a, `ef521cb22`, LEDGER P169; noted by M10).** Step 4 went further than planned. The
> per-document fallback is always on wherever a serving endpoint exists, and its switch
> `BF_LIVEHTML_MIHR_PARTITION` was retired, not kept for a release (`mihr_multi_render.partition_possible`). Since
> M4-b, only the MIHR lane opens a serving endpoint. See `cp8-analysis/report-switches.md` §5.1.

## 4. Measures

For each run: documents per generation, |M|, |R|, reasons; save → HTTP and
save → Find for the generation; time of the MIHR part and the native part;
against the whole-generation native time for the same workload. Targets are
those of CP6 (median and P95 below 1 s per language).
