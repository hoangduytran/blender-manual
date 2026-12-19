# CP8 C5a evidence: resources.image_geometry

Commits (made on a worktree based on a986a089f; reapplied onto the branch after C4p-2):

- 82e6f52ca, C5a: geometry and resource-report ownership moved out of livehtml.watcher.
- fa0d9c025, C5a-b: review fixes, plus the owner's 18:05 conditions.
- 02dbe847b, C5a-c: single-writer guard as an allow-list of record sites (review V1).

Owner approval of the new module: 2026-12-19 18:05 (§Q). Review: `../../../audits/review-cp8-c5a.md`.
Verdict: accepted after fixes; the fix verification accepts fa0d9c025 with V1 as should-fix, and 02dbe847b addresses V1.

| Check | File | Result |
|---|---|---|
| Exact-commit suite 82e6f52ca | exact-82e6f52ca.txt | 1353 passed, 2 skipped |
| Full suite after V1 (working tree = 02dbe847b) | full3.txt | 1366 passed, 2 skipped |
| Equivalence with a986a089f | equiv/ | 55/55 outputs identical (signatures scrubbed) |
| Manifest bytes, both directions | equiv/, cross_version*.txt | byte-identical (1,333 B; 01123540e fixture 1,036 B) |
| 8 untested behaviours (M2 M4 M5 M6 M10 M11 M13 M14) | f1_mutations.txt | all killed |
| Single writer, shared rule, normalisation | r12_mutations.txt, v1_mutations.txt, v1_sites.txt | all killed; 7 listed sites |
| Original protections | protection_off.txt | 10/10 fail when disabled |
| Architecture | architecture*.txt, arch_*.txt | SCC [2,14,4] unchanged; ceilings 6/30/3/4 |
| Import cost of sphinx_documents | importtime.txt | back near base after lazy imports |
| Pyright | pyright_compare.txt | 46 → 45 errors in changed files, none new |
| Reviewer mutations | mutations*.txt, review-scripts/ | |
| Line accounting | measure/, STATUS.md | watcher −250 physical / −156 executable; executable statements 2,035 → 2,035 |

Exact-commit suites for the reapplied commits will be recorded with the branch commits.

## Branch commits (reapplied by cherry-pick onto 7f06f88f1)

| Worktree commit | Branch commit | Exact-commit suite |
|---|---|---|
| 82e6f52ca | 1e17882db | 1e17882db-exact.txt: 1396 passed, 2 skipped |
| fa0d9c025 | 4cd6dfeaf | 4cd6dfeaf-exact.txt: 1406 passed, 2 skipped |
| 02dbe847b | 11f9f810f | 11f9f810f-exact.txt: 1406 passed, 2 skipped |
| 3196222ad | b2f8ac636 | documentation only |

The cherry-pick applied without conflicts. The worktree commits were never pushed.
