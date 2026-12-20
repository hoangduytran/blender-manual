# Pre-commit review: CP8 C5i-d, review fix B1 (base a074575c4, D-1 committed)

- Base: a074575c4bb9f9ac001183114cb6b59b1224cbf9. Worktree S/cp8/deferred/c5i-d2/wt (detached). The accepted
  production change (patch 71b8b946…) applied cleanly; files do not cross D-1 or D-2.
- B1 (blocking): new test `test_a_stale_change_is_refused_when_its_generation_bytes_come_back`: accept A->B,
  then B->A through the same `bytes` object, so `state.source is stale.baseline`; `accept(stale)` raises
  "stale" and `get('Add', context='Brush')` keeps the trusted string. The earlier test's docstring now says it
  is the baseline-check test.
- Reviewer's M1 rerun (message clause -> False, baseline kept): 1 failed, the new test (controls.txt).
  M2 (accept `get` without context): 3 failed. Source restored, cmp checked.
- N1 (E302 at test_po_io.py:127): fixed (two blank lines). pycodestyle E3 clean on both files; the one E501 at
  test_po_io.py:57 is pre-existing (91f0cd727), untouched.
- N2: comment now states both reasons (merge keeps the old msgstr; delete+set changes order). N3: a one-line
  note beside `_key_for` citing the same §15 exception.
- G-L check: owner `96229 build` at 13:49:04 (not measure); focused runs proceeded.
- Focused: test_po_io 14 passed; `tests/translations -k "po_delta or po_io or incremental_compiler"` plus
  test_po_io: 45 passed, 19 subtests. pyflakes clean.
- LN-2 collection: a074575c4 1703 -> 1705 (+2).
- §3a: commit-message.txt.
