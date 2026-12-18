# Reviewer pack: single MIHR repository, per-document fallback, and the audit corrections

This pack is for a reviewer who can read only GitHub. It covers the commits
from `0bc846605` to the commit that adds this folder, on
`feature/new_make_for_foreign_languages`.

| File | What it gives |
|---|---|
| `FINDINGS-RESOLUTION.md` | For each finding of the independent standards audit of `11d69a198` (the baseline): the correction, the guarding test, the resolving commit, and what is still open |
| `STANDARDS-COMPLIANCE.md` | Each rule of the owner's private coding standards (`.cursor/skills`, git-ignored), in a short paraphrase, checked against P44 and P45. It is a superseded self-assessment: its errata list what it got wrong |
| `BENCHMARKS.md` | Measured save-to-acknowledgement times, native Sphinx against MIHR, on the Reduced Manual, with the exact commands to run them again |
| `data/` | Raw data: one JSON line per save (`rounds.jsonl`), each run's summary, conventional-build oracle results, the maintenance-kill results, the sessions qualification, the PO checksum checks and the standards scan |
| `scripts/` | The run scripts used, as run (with this machine's absolute paths), the two benchmark helpers that `tests/conductor/soak.py` loads, and the AST scan used for the standards report |

## What this pack does not show

- **The `.cursor` folder itself.** It is private by the owner's rule. The
  report paraphrases each rule it checks.
- **Full Manual performance.** All numbers come from the Reduced Manual
  (56 RST documents, complete vi and fr catalogues). The Full Manual runs
  only at the final acceptance checkpoint (CP9), with the owner's approval.
  Reduced Manual results do not certify Full Manual latency.
- **Physical power loss.** Durability tests simulate process kills
  (SIGKILL) and storage damage. They are not proof of durability through a
  real power loss or an APFS journal replay.
- **The French catalogue.** It comes from a local benchmark fixture and is
  not in the repository, so an outside reproduction needs its own French
  catalogue, or can run Vietnamese only (`--langs en,vi`).

## Where the design and decisions are

- `../MIHR-REPOSITORY.md`: the single private repository. Section 9 covers
  the environment histories, section 10 the snapshot copies that were kept,
  and section 11 the qualification across sessions.
- `../PER-DOCUMENT-FALLBACK.md`: decision 3 (one refused page must not make
  the others native). The design, and the increments.
- `../LEDGER.md`: every requirement, finding and piece of technical debt
  (TD-1 to TD-4).
- `../RESUME.md`: the permanent rules and the current state.
