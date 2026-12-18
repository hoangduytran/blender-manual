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

## 4. Measures

For each run: documents per generation, |M|, |R|, reasons; save → HTTP and
save → Find for the generation; time of the MIHR part and the native part;
against the whole-generation native time for the same workload. Targets are
those of CP6 (median and P95 below 1 s per language).
