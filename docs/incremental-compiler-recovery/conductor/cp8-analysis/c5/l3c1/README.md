# CP8 C5 L3c-1 (917e6a947): stale reload markers are removed

**The bug.** A `.serve_docs_reload` marker left behind by a killed listener, or a staged copy of one, was never removed.

**The fix.** The next listener removes the marker once it has checked three things:
- its PID is a decimal number from 1 to 2**31−1;
- the process with that PID is dead;
- the file is owned by the current uid.

Anything else is kept, with a warning. Staged names must match `durability.TEMPORARY_SUFFIX` exactly; that constant is now public, so the format has one owner.

**Records**
- `architecture-review.md`, `pre-commit-review.md` (v2), `commit-message.txt`, `files.txt`
- `controls.*`: 17 of 17 killed
- `qual.*`, `evidence/`
- Independent review: `../../../audits/review-cp8-l3c1.md`, accepted after R-1 to R-4; the fixes were verified.
- `917e6a947-exact.txt`: the exact-commit suite, at load 8.5 at its start. 1604 passed, 2 skipped, 1606 collected.

**Known limitations:** R-5 and R-7. **Follow-up:** `process_exists` hardening.
