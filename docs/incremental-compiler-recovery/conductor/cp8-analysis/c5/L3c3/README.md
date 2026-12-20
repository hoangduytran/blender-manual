# CP8 C5 L3c-3: seed and override copies are staged in OwnedScratch and renamed into place

Commit 9aa951936d3a83da0c9ac48c680735f13e4b488f, whose parent is da7a8a307. Its code tree is identical to 0ab5f056d, which was the same patch committed on 7bc5d4d18 and re-made so that history stays a fast-forward.

## What changed
- **Seeding.** Seeding the shared base and applying language overrides now copy into a staged file and rename it into place. A shared file is therefore either absent or complete. A language file is always either the link or the override.
- **Overrides.** An override never writes through the target's own entry. A dangling link at a shared path is replaced, and an INFO record says so.
- **Stage prefix.** The stage prefix is renamed, which retires `SHARED_THEME_STAGE_PREFIX`. The RETIRED floor goes from 53 to 54.

## Files in this folder
- `architecture-review.md`, `pre-commit-review.md`, and `commit-message.txt` (with the seven §3a fields).
- `files.txt`, `controls.py`, `negative-controls.txt`, and `qual/` (the qualification probe and its result).
- `full.txt` and `full-load.txt`: the author's runs on earlier bases, for reference.
- `exact-commit-suite.txt`: the run through `run-suite.sh`.
  - HEAD 9aa951936, 0 uncommitted paths.
  - 1663 collected = 1661 passed + 2 skipped, exit 0.
  - The 5-minute load was 5.19 at the start.
  - That is the parent's 1655 plus 8: the reviewed six, S1 and N1.
- The independent review is in `../../../audits/review-cp8-l3c3.md`.
  - Verdict: accept after S1 and S2. Both are fixed: the R1 mutant is killed, and the claim is narrowed to the target's own entry.

## Remains
- A link on a parent directory into shared (S2) is a pre-existing limitation. No supported layout produces one.
- A kill between unlink and `link_or_copy` leaves the language file missing until Sphinx's static copy or the image self-heal restores it (N3).
- N2: one stage per operation is not pinned by a test.
- N4: a stage abandoned by an override is swept only the next time that language applies overrides.
