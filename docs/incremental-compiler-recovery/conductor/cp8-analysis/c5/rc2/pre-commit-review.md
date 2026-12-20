# CP8 RC-2 / RC-3: render proof folders become owned scratch folders: pre-commit review

- **Base:** origin a0e684815 (code tree = 32135210a). Worktree `$S/cp8/c5l/RC2/wt`.
- **Patch:** `patch-a0e684815.patch`, sha256 1eaf5319c42e0924674024f8aa024442a2bfb719b0bd63170c80d6d3031e324a
  (`git diff` with the new test added `-N`). Files: `tools/translations/render_acknowledgement.py` +27/−4,
  `tests/translations/test_render_proof_scratch.py` +126 (new).
- **Architecture review:** `architecture-review.md`, written before the code (survey §1, fix §2, questions §3).

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Constant | `render_acknowledgement.RENDER_PROOF_PREFIX` | the literal `"manual-render-proof-"` was inline; the sweep and the creator must share it | — (replaces the inline literal) |
| Function | `render_acknowledgement.discard_abandoned_render_proofs` | once-per-process sweep of the proof folders | a thin, cached call of the existing `common.scratch.discard_abandoned_scratch`; no new rule |
| Test file | `tests/translations/test_render_proof_scratch.py` (3) | owned while rendering, removed after; killed folder swept, live and legacy kept; one sweep per process | no test covered a killed render's proof folder |

No new lock, switch, format, framework or sweeper rule. The owner lock is the L3 `OwnedScratch` lock (already in
`LOCKS`); `render_acknowledgement` makes no `flock` call of its own, so `LOCKS` is unchanged.

## Growth

- Production +27/−4 (docstring and comment lines included). Tests +126.
- Collected: 1697 = 1694 + 3.
- Catalogues: unchanged (no rename, no retirement, no new import edge outside existing `translations → common`).

## §3a seven fields

1. **Introduced:** `RENDER_PROOF_PREFIX`; `discard_abandoned_render_proofs` (cached); `run_sphinx`'s proof folder is
   `OwnedScratch(tempfile.gettempdir(), RENDER_PROOF_PREFIX)`; three tests.
2. **Superseded:** `TemporaryDirectory(prefix="manual-render-proof-")` in `run_sphinx`, which a killed process
   never removed.
3. **Removed:** the `TemporaryDirectory` import and the inline prefix literal. No alias.
4. **Remains, and why:**
   - Proof folders written before this change have no owner file. The L3 rule never removes those, so the 193
     current ones (Dec 18 to 20) go only through the 04:05 reversible quarantine (architecture review Q2).
   - The Sphinx child and the prewarmed workers write into the folder through `RENDER_PROOF_ENV` without the owner
     descriptor. Only the creating parent reads the proofs, so a sweep after the parent's death can only fail a
     surviving child's write. Nothing is acknowledged and the generation stays pending, so recovery is unchanged.
     (`launcher._run_render_process` already stops a failed renderer's workers before the folder goes.)
   - The existing native render tests run `run_sphinx` against the real system temp and therefore sweep it. The
     sweep removes only owned folders with a free lock (abandoned by definition, the production behaviour). The new
     tests point the temp directory at their own folder.
5. **Temporary or experimental code remaining:** none.
6. **Permanent behavioural coverage preserved:** yes.
   - Focused: 195 passed (architecture, new tests, `test_render_acknowledgement_native`, `test_common_scratch`,
     `test_mihr_reconciliation_native`, `test_mihr_multidoc_native`, `test_mihr_authoritative_faults`).
   - Full suite: see `full.txt`.
7. **Unnecessary complexity or duplication:** none. The proof folder uses the one owned-scratch mechanism the
   serving socket and Find snapshots use.

## Negative controls (`controls/controls.py`, `controls/controls.txt`)

| Control | Result |
|---|---|
| N1 `TemporaryDirectory` back (no owner) | killed |
| N2 no sweep before the render | killed |
| N3 sweep on every call (no cache) | killed |
| N4 sweep ignores the owner lock | killed (2 tests) |
| N5 owner lock released at creation | killed |

## RC-3 note

The 9 `/tmp/manual-view-*` folders without an owner file came from the logging-L2 interrupt qualification
(04:38–04:43, pre-L3 code). Current code removes its own control-socket folders: a 13:05 folder written by current
code was gone by the next `run_live` start. No code change is needed for them.
