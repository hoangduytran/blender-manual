# Pre-commit review: CP8 C6-g with review fixes (base a074575c4)

- Base a074575c4bb9f9ac001183114cb6b59b1224cbf9; worktree S/cp8/deferred/c6g2/wt (detached). One new file,
  pyrightconfig.json. No code or test changed; collection unchanged.
- S1: exclude is now `["**/__pycache__", "**/.*", "tools/git/sha1_to_rev.py"]`; the three folder excludes that
  only dropped Python scripts are gone (N2's `**/.*` added). The architecture review addendum records why.
- S2: pyright-control.txt records the tool version, tree, scope, exact command and counting rule.
  Whole include set: reportMissingImports 348 (control, no extraPaths) -> 1 (project config); the residual is
  test_po_shortcuts.py:24, with the reason it stays. New baseline: 282 files, 1,258 errors (pyright-proj.json).
- G-L check: owner `96313 build` at 13:51:01 (not measure); pyright ran under run_bounded.py.
- The control rewrote pyrightconfig.json temporarily; it was restored and checked with cmp before the patch.
- §3a: commit-message.txt.
