# Pre-commit review: CP8 C6-c wording follow-up (base 18e50140a)

- Base 18e50140af365faea2dae58f8bf8f84671080290; worktree S/cp8/deferred/c6c3/wt (detached). Documentation only:
  tests/conductor/README.md, 4 lines changed.
- C6c2-N5: both rows now say "retire only together with that test / those tests (code-retirement §4)", matching
  line 8 and the skill. The commit message no longer says "never retire".
- C6c-N3: the upgrade_rollback_rehearsal.sh purpose is the docstring's full first sentence (script lines 2-3); the
  column definition says "first sentence" accordingly.
- architecture-review.md now names its bases: drafted on c1c7ef8c3, round 2 on a074575c4, landed as aa30ccb49 on
  f48393fb6, and this follow-up on 18e50140a.
- C6c-N4 (scope sentence for sitecustomize, export_po_db and generate.py) is still open and was not in this
  request, so it is left as a note.
- `git diff --check` clean. No code or test changed: no run or lock check needed; collection 1750 unchanged.
- §3a: commit-message.txt.
