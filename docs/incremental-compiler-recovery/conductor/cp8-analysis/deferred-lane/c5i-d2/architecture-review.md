# C5i-d: po_delta reads Babel's catalogue through its public `Catalog.get`. Architecture review (before code)

Base origin c1c7ef8c3. Deferred lane C5i (plan §5 C5i: "Babel catalog._messages: reads through the public
Catalog.get. The duplicate-preserving write stays under the recorded §15 exception, with the reason written next
to it"). LN-1 (enum to constant) is not applicable: no enum is involved.
Lock check: the owner file was absent (no lock held) at each run.
Problem: `translations.po_delta.CatalogueState` read the trusted message from Babel's private `_messages`
  table in `inspect` and `accept`, although Babel's public `Catalog.get(id, context)` returns exactly
  `_messages.get(_key_for(id, context))` (Babel 2.18.0+blender.3, checked from its source). The write in
  `accept` must stay private: `Catalog.__setitem__` merges into an existing message (locations, comments, flags;
  and for a non-plural message it keeps the old string) instead of replacing it. That reason was not written
  next to it.
Existing implementation(s) found: Babel `Catalog.get` (public). No project helper; none added.
Authoritative owner: translations.po_delta (unchanged). §15 recorded exception (Hoang 2026-12-18).
Callers / imports: none changed. `_key_for` stays (its key also indexes `duplicates`, and `Change.key`).
  The `CatalogueWithDuplicates` subclass's own use of `_messages` is a subclass internal and is unchanged.
Equivalence: `inspect` uses `get(previous.id, previous.context)`, the same key as `_key_for(previous.id,
  previous.context)`. `accept` uses `get(change.before.id, change.before.context)`; `change.before` is the
  accepted message whose `_signature` (including id and context) equalled `previous`, so the key is
  `change.key`.
Persisted format change: none. Concurrency / recovery: none (single coordinator thread; unchanged).
New switch / concepts: none.
Tests: test_po_io (12 tests) plus a new `test_a_change_inspected_before_a_newer_accepted_generation_is_refused`
  (accept's stale check had no direct test). Negative controls in negative-controls-run.txt.
Crossing: po_delta.py and test_po_io.py are in no active M-item (incremental_compiler imports po_delta; M3/M4 do
  not edit it).
