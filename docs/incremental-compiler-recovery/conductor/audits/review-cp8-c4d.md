# Independent review: CP8 C4d (97957bdf2)

```
Scope:   97957bdf2 (parent 99d0ebe2f), local and unpushed. 13 files:
         tools/livehtml/{english_edits,source_inventory,watcher}.py,
         tools/translations/{catalogue_capture,mihr_english,prewarmed_sphinx}.py,
         six test files, conductor/ENGLISH-RST.md.
Method:  I read the whole diff, plus LanguageRenders.build, Coordinator.process, run_live startup,
         mihr_english.publish_edit, mihr_rst_edit.paragraph_patches, mihr_rst_index.ParagraphIndex,
         catalogue_capture and tracked_documents. I compared the work with plan §2, §4 and §7.
         Scratch copy: git archive of 97957bdf2 in
         /private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4d-review/src, run with
         PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3 and no bytecode written.
         - Focused suites (test_english_edits, test_language_renders, test_watcher, test_mihr_edit_pins,
           test_mihr_english, test_mihr_english_translated, test_catalogue_capture,
           test_source_snapshots): 169 passed, 1 skipped.
         - tests/architecture: 29 passed.
         - My own fault demonstration: c4d-review/src/tests/translations/test_review_c4d_stale.py.
         - My own mutation script and its output: c4d-review/tools/mutate.py and
           c4d-review/mutations.txt. These are not the implementer's negctl.py.
         I did not run the full suite or the Reduced Manual. Repository and Git untouched.
```

## Verdict: accept after fixes (1 blocking)

## Findings

### B1 · blocking · watcher.py `LanguageRenders.build` / `rendered_sources`: a native render that re-reads a page outside its batch leaves that page's association stale, and MIHR then publishes a wrong page

**Problem.** `build` pops and replaces entries only for the names in its own `sources`. A native Sphinx
render that is not tracked reads *every* out-of-date page. Two other routes also read every out-of-date
page: a render after a resource, document or configuration change, and the retry after a scoped render
fails. Before C4d, a translation's prewarmed PO render did the same; at this commit that is inferred, not
checked. So a page P saved while another batch renders can be read at v2 by that render, while its
event still waits in the queue.

The entry `rendered_sources[c][P]` still holds v1, published or observed. At P's own batch the renderer
gets `old=v1`. `_cached_doctree_is_capture(v1, read_us_of_v2)` passes: v1's time is older than the v2
read, with or without the clock floor. So the time check is necessary but not sufficient.

- **When v3 is not an undo of part of v2:** `ParagraphIndex` refuses, because the changed paragraph's v2
  rawsource is not found in the v1 lines.
- **When v3 undoes part of v2 and changes something else:** for example, edit X and save, then undo X,
  edit Y and save. The diff from v1 to v3 touches only Y. The doctree's X stays at its v2 text, and the
  environment's read time hides it from native Sphinx. **The served page is silently wrong**, and
  `ParagraphIndex` does not validate headings or directives at all.

**Regression.** Before C4d, each renderer took its captures at start, against the environment it had
loaded and the file as it was then (`_english_captures`: Sphinx's rule plus identity). A native render
also changed the environment stamp, so `inputs.current()` refused. The association was therefore always
tied to the loaded environment. ENGLISH-RST line 236 names this binding: "the read-time check plus the
capture-before/verify-after rule". C4d applies verify-after only to the render that *records* an entry,
never to later renders that may re-read the page.

**Evidence.** `c4d-review/src/tests/translations/test_review_c4d_stale.py` builds v1 and captures it. It
saves v2 and runs a native incremental build (the other batch's render). It then saves v3, which undoes
X and edits the last paragraph, and calls `publish_edit(old=v1, new=v3)`. With
`old_published=False` and with `True`, it **publishes** (no refusal), and `page.html` differs from a
native build of v3 at byte 1313: the first paragraph shows v2's text. Both tests FAILED.

How this is reached in the watcher is argued from the code: only `sources` are popped (watcher.py
~1275), and an untracked render runs a native outdated scan. I did not reproduce it in a live run.

**Fix (suggested).** After every render attempt in `build` that may have run Sphinx (native, prewarmed or
retried; success or failure; in a `finally`), drop every entry of that language whose file no longer has
the capture's identity: `catalogue_capture.signature(source_dir/name) != capture.signature`, or missing.

This is sound because:
- Sphinx re-reads a page only after it changes;
- any write changes `ctime_ns`, which is part of the identity and cannot be set back;
- so a page with an unchanged identity at the end of the render was not read as different bytes.

The cost is one `lstat` per entry per render. Add a `LanguageRenders` regression test (batch Q is
rendered natively while P is saved; P's next edit must not receive v1), with a negative control.

### S1 · should-fix · plan test 3 deviation: sound, and the plan's version was not

Dropping the entries of the batch's `sources` before the render, and recording only a verified success
(`_is_rendered_capture`: read before the render, not racy, identity unchanged after it), is correct. The
plan's "fr fails and keeps v1" would be unsound. Sphinx pickles the environment after its read phase, so
a render that fails in its write phase can leave P read at v2. That is the same hazard as B1.

My mutation M12 confirms the tests pin the drop: restoring "keep v1" fails 4 tests. **Recommendation:**
amend plan §4 test 3 to match the deviation, and extend the same reasoning to non-batch pages (B1).

### S2 · should-fix · protective code no test covers (my mutations survived)

- **M3:** `Coordinator.process` keeps `source_captures` when the inventory becomes uncertain.
- **M4:** it keeps the capture of a removed source.
- **M6:** `_work_english` accepts a provenance that is not a bool.

Today all three are harmless, because later checks catch them:
- `publish_edit` refuses when `signature(source) != new.signature`;
- `_is_rendered_capture` verifies identity;
- the watcher always sends a bool.

They are still unpinned contract code. Add a test for each, or remove the ones judged redundant.

The other mutations were killed:
- M1 and M2: the read-before-render and racy checks after the render;
- M5: decoding a malformed identity;
- M7, M11 and M13: observation (non-RST pages, provenance, inventory version);
- M8: the read without a trusted inventory;
- M9: an edit attempted without *new*;
- M10: a native render recorded as published.

### N1 · note · provenance and the clock floor (questions 1a–1f): sound, apart from B1

- **Same-tick saves:** `publish_edit` refuses a racy *new*, and `_is_rendered_capture` refuses a racy
  capture. So a published entry's time is more than a tick old, and a later save gets a later time. The
  comparison without the floor is safe for a published entry: `record_publication` sets the read time to
  the capture's own time.
- **Racy observed captures:** refused (`clock_floor and old.racy()`). Tested, and the negative control
  passes.
- **Verify-after:** present, and covered by tests (the three `test_a_capture_not_proven_read…` cases).
- **A native render that re-reads a newer file:** if this happens *during* the render of P's own batch,
  the identity changes and no entry is recorded. Sound. For other pages, see B1.
- **Failed render:** the entry is dropped (S1). If an exception is raised before the pop (MO compile),
  Sphinx did not run, so that is safe.
- **Lost acknowledgement after a fork that published:** the native fallback does not re-read the page,
  and the entry is recorded as observed. The next edit is refused by the floor, because the read time
  equals the capture's time. Conservative.
- **Startup population racing a save:** `observe_english_sources` keeps a page only when its signature
  equals the inventory version, and runs only when `verified and not source_links` (no startup build
  happened). The `EventStream` is opened before startup settles, so a later save is queued as a batch.
  Sound, apart from B1 once batches start.

### N2 · note · threads: the claims hold

- `rendered_sources` is used in `build` and `observe_english_sources` only.
- The parallel path (`ThreadPoolExecutor`) runs only when `are_catalogue_only` holds, that is
  `files == [] and not sources`. `build` then pops and writes nothing; it only reads the outer mapping,
  whose size is fixed in `__init__`.
- `source_captures` is written only in `process`. `run()` reads it in workers only over an empty
  `sources`.
- `prime` (including its call before observation in `run_live`) starts subprocesses and touches neither
  mapping.
- The compaction thread does not touch them.
- Docstrings: `LanguageRenders`, `Coordinator` and `SourceInventory` state the lock strategy (PEP 257).

### N3 · note · recovery

- **Renderer discard or restart:** the association survives (the test and the `discard_renderer`
  negative control are in place).
- **Watcher kill:** the association is lost. It is repopulated only when the restart is verified with a
  trusted inventory. Otherwise the first edit of each page renders natively. In the tally,
  `rm-auth-restart` shows a restart observing 62 pages.
- **No previous version:** `_is_attempted` sends no hold and no request. The native render repopulates
  the entry afterwards.

### N4 · note · protocol

- Base64 in ASCII, so the JSON line carries no newline. The identity is a list of five ints;
  `type(v) is int` rejects bools and strings.
- `b64decode(validate=True)` raises `binascii.Error`, a subclass of `ValueError`. The worker catches
  `KeyError`, `TypeError` and `ValueError` and refuses.
- The round trip is exact (tested with all 256 byte values, CRLF and non-ASCII text).
- Requests are read without a bound, as the plan says. A request is about 2.7× the page size.
- Pre-existing: a missing `STAGE`, or a request that is not valid JSON, still raises outside the
  `try`, so the worker exits and the watcher falls back.

### N5 · note · `classify`

- `RuntimeError` is mapped to `ValueError`; the negative control fails as it should.
- Link, non-regular and replaced-between-stat-and-read cases are tested.
- `catalogue_capture.read` opens with `O_NOFOLLOW` and `signature` uses `lstat`.
- The 3-tuple return is used correctly at its one production caller (`watcher.py` ~684) and in the
  tests.
- Side effect: every English read now also lands in `catalogue_capture._LATEST`. That keeps one capture
  per page for the whole session: the same objects the association holds, so no copy. It is unbounded
  by design; record it.

### N6 · note · no PO writes

None of the C4d changes writes a PO file. Watcher-level and `publish_edit`-level tests guard this, each
with a negative control.

### N7 · note · architecture

- The walker shows 427 → 429 runtime edges (`source_inventory→catalogue_capture`; the catalogue import
  in `prewarmed_sphinx` and `watcher` is now top-level). The SCCs are unchanged: [3, 14, 4].
- The private cross-module count is unchanged (30). No private production name crosses a module; the
  tests use `_encode_capture` and `_cached_doctree_is_capture`.
- Nothing was added to the walker.

### N8 · note · ENGLISH-RST.md

- Line 231 still says the capture-before and verify-after wiring is "to be tested with the wiring".
  Point it to the C4d tests.
- Line 236 states the binding that B1 breaks. Update it with the B1 fix.
- I found no other stale mention of `_english_captures`, `CAPTURED` or "captured N pages" in `tools/`
  or `tests/`.

### N9 · note · the one-tick sleep in the `make()` fixtures does not hide a defect

The tests now call `publish_edit` with an observed old version, so the clock floor applies. The sleep
(`CLOCK_TICK_FLOOR_NS`, 20 ms, plus 5 ms) makes the fixture's native read come later than the save, as
in LiveHTML. There the gap is at least the watch step plus the Sphinx start, and the debounce limit is
300 ms. The existing `edit()` helper already slept the same way.

Consequence to record: on a whole-second volume (tick 2 s), an observed entry whose native read came
within 2 s of the save is always refused at its next edit. This is a cost in speed, not in
correctness, like the existing §6e limitation. The volumes here are APFS.

## Earlier findings

None was carried into C4d. The C4a–C4c review fixes are in 0dd7a3bd5 and outside this scope.

## Fix verification: 448494db8 (parent 97957bdf2)

```
Method:  I read the diff of 448494db8 (watcher.py, three test files, ENGLISH-RST.md, and the review
         copy added under audits/).
         Scratch copy: c4d-review/src2, a git archive of 448494db8.
         - Focused suites plus tests/architecture: 205 passed, 1 skipped.
         - My own mutations: c4d-review/tools/mutate2.py, output in c4d-review/mutations2.txt.
         Repository and Git untouched.
Verdict: accept. B1 is closed; S2 is closed. Two notes remain, neither blocking.
```

**B1 · closed.**
- **The fix:** `LanguageRenders._forgetting_changed_sources(code)` wraps the whole render block of
  `build`, starting at the same `with` as the render lock. In a `finally`, it drops each of *code*'s
  entries whose file is missing or no longer has the capture's identity. This is the rule I suggested.
- **Sphinx runs inside the wrapped block only.** Each route runs inside it: native, prewarmed, edit
  renderer, the retry after a failed reconciliation, and the scoped retry. `publish_search` runs only
  the index builder, which neither runs a Sphinx read nor pickles the environment.
- **My repro, driven through `LanguageRenders`:**
  `test_a_page_saved_during_another_batchs_render_loses_its_previous_version[succeeds|fails]`.
  - P is saved while vi renders Q natively, and P's entry is dropped.
  - An unchanged page keeps its entry.
  - P's next save sends nothing to the renderer (`renderer.sent == []`), so it renders natively and
    no stale old version reaches `publish_edit`.
  - `test_a_previous_version_read_over_by_another_render_is_not_detected_here` keeps my
    `publish_edit`-level reproduction as a documented limit: the function trusts its *old*. Its
    assertion `signature != v1.signature` ties that case to the watcher's drop rule.
- **Mutations:**
  - **M14** (no sweep) kills both cases.
  - **M15** (sweep only on success) kills the `fails` case.

**Scope limited to the language being rendered · sound.**
- **Only a language's own build changes its environment.** Each language has its own doctree folder
  and environment. All paths that run Sphinx for language c (native, prewarmed, the English-edit fork)
  run inside `build(c)`.
- **So between two builds of c, c's environment does not change.** At the end of c's last build, every
  entry left had its file at the capture's identity. That build therefore read either nothing new or
  exactly those bytes.
- **No language can send another language's stale entry.** Language d's entries are compared with d's
  own environment, and d is not affected by c's render. Example: en renders Q, then vi renders Q while P
  is saved. vi drops its P entry. en keeps v1, and en's environment still holds v1: consistent.
- **Cost:** in a burst, a pending save also costs the other languages MIHR for that page's next edit.
  The sweep is conservative; this is a speed cost, not a correctness one.

**S2 · closed.** Each of the three mutations is now killed by a new test:
- **M3:** `test_an_uncertain_inventory_drops_the_kept_captures`.
- **M4:** `test_a_removed_source_loses_its_capture`.
- **M6:** `test_the_english_worker_reads_no_source[yes]`.

**N8 · closed.** ENGLISH-RST:
- Line 231 now names `_is_rendered_capture` and its three tests.
- Line 236 now states the extra binding (`_forgetting_changed_sources`, success or failure) and names
  both tests.

**New notes (not blocking):**
- **F1 · note (docstring).** The `LanguageRenders` docstring still says "Parallel builds … touch no
  entry". In fact the sweep now runs in the `language-build` worker threads, which delete entries from
  their own language's dictionary. This is safe: each thread uses only its own language's dictionary,
  and the main thread waits in the executor. Reword the docstring to "each touches only its own
  language's dictionary".
- **F2 · note (coverage).** My mutation M16 survives: a missing file treated as unchanged (`except` →
  keep). It is harmless today. A re-created file gets a new identity, and the batch that adds it pops
  the entry. Still, no test covers the "missing" branch. Consider a one-line case in the new regression
  test.
