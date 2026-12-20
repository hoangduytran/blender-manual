# CP8 C5 L5 (b9ad6c901): the retired REPEAT PKZ names are enforced

The PKZ pair (`<lang>/repeatable.pkl.gz` and `repeatable.fingerprint`) lost its writer and reader in 32710d5d2. The production files were quarantined at about 02:12 (LEDGER P133).

L5 changes no production code:
- 12 `RETIRED_SYMBOLS` entries (6 global, 6 module-qualified); the floor is now 47.
- Architecture check h now resolves attribute reads through bare and fully qualified extension imports (`_Resolver.ext_spelling`).
- The C5 inventory is corrected (FS-2, row 38, F-13).

Enforcement is at the symbol level only. Dynamic imports and file-name strings are outside a static check.

**Records**
- `architecture-review.md`, `pre-commit-review.md`, `commit-message.txt` and `files.txt`
- `full.txt`
- `negative-controls.*`, `mutants.*` and `reads-today.*`
- Independent review: `../../../audits/review-cp8-c5l5.md`, accepted after fixes S1, S2, N3 and N4; the fixes were verified.
- `b9ad6c901-exact.txt`: the exact-commit suite, 1554 passed, 2 skipped, 1556 collected.

**Not changed:** the old PKZ pairs still in the Reduced Manual master are inert. They are left for the owner's later cleanup proposal.
