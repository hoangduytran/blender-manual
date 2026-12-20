# CP8 C5 PE-1 (ae01872e9): process_exists answers "keep" when it cannot test a process id

`common.scratch.process_exists` now returns True ("cannot tell, so keep") in two cases where it used to fail:

- **pid ≤ 0.** `kill(-N, 0)` against a missing process group used to read as "dead".
- **`OverflowError`.** `os.kill` raises this for ids ≥ 2**31. A file named with a 20-digit id used to stop the whole sweep in `mihr_repository` and `prewarmed_sphinx`.

Every caller treats True as "skip". No production caller waits while the answer is True.

**Records**
- `architecture-review.md`, `pre-commit-review.md`, `commit-message.txt`, `files.txt`
- `negative-controls.txt`
- `full*.txt`
- Independent review: `../../../audits/review-cp8-pe1.md`, accepted.
- `ae01872e9-exact.txt`: the exact-commit suite, 1617 passed, 2 skipped, 1619 collected.

**Remains (review F-2).** `prewarmed_sphinx._stage_owner_alive` parses with `str.isdigit()`:
- `'²'` passes `isdigit()` but makes `int()` raise.
- `'٣'` passes and is read as 3.

One ASCII-digit parse fixes both. It is scheduled in C5e-1.
