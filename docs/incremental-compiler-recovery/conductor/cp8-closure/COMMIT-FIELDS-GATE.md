# Commit-message fields gate (auditor R92-1)

## The f00c82f4d correction (RC-6, M6)
f00c82f4d (`CP8 RC-6: the opt-in integration matrix can run on a disposable Reduced Manual clone`) carries the seven section 3a fields as a numbered list. Two of its labels are not the canonical ones. History is not rewritten, so this note is the record of what those two fields should have said:

- **Temporary or experimental code remaining:** none. The commit had `5. Temporary or experimental code: none.`
- **Permanent behavioural coverage preserved:** preserved. The assertions are unchanged, and the defaults behave identically: the derived default page equals the former literal. The commit had `6. Permanent behavioural coverage: preserved; …`.

The other five fields are present under their exact labels: Introduced, Superseded, Removed, "Remains, and why" and "Unnecessary complexity or duplication".

## The gate
`check-commit-fields.py` holds the seven canonical labels. A line may carry an optional `N. ` prefix. The Conductor runs the gate at two points:

- **Before every code commit:** `check-commit-fields.py <repo> --message <commit-message file>`. The commit does not happen if the script exits non-zero.
- **Before every push:** `check-commit-fields.py <repo> @{upstream}..HEAD`. The push does not happen if any code commit is missing a label.

A commit that touches only `docs/` is exempt; the script reports it as `docs-only`. Run on `675557e4e..fe6558890`, the gate flags f00c82f4d and passes every other commit.

## Evidence-hygiene rule (the .log incident at 15:10)
Never run `find … mv`, or any bulk rename or move, across the evidence folders (`docs/incremental-compiler-recovery/conductor/**`, `tests/project_files/**`).

To rename `*.log` to `.log.txt`, name each newly created evidence folder explicitly. Do this in the copy step, before the folder is ever added.

The 15:10 incident reached the git-ignored `.log` files under `reviewer-pack/` and `c4p2b/`. They were restored at once, and the auditor's round 92 confirmed that nothing tracked was modified.
