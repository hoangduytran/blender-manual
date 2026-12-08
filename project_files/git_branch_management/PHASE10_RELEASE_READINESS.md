# Phase 10 release readiness

**Hold deployment.** Keep the frozen Manual `0c102c286` and GUI `717972b3c` refs unchanged.

## Official RST checkout

The sibling worktree `blender-manual-wt-upstream-sync` checks out
`upstream-sync/main` at `62fafefa27d584840ac767eff3c5693e37014898`,
tracks `upstream/main`, and is clean. The checked-out tree equals
`upstream/main^{tree}`. From that checkout use:

```sh
git fetch --no-tags upstream
git merge --ff-only upstream/main
```

Recommend option B: leave `main` and `origin/main` as the customised
GitHub fork and leave the official checkout permanently upstream-only.
Existing paths, aliases, env vars, build scripts and GUI translation configuration
can stay on the fork. For work on official RST, use the new separate path.
Review and incorporate upstream changes deliberately on an integration branch;
do not treat tests of bare upstream sources as tests of the fork. Option A
would repurpose the local main name, disrupt tools that expect fork features on
main, and require a separate decision for GitHub's deployed main and automation.

Main and origin/main remain at `384545e59`. The preservation ref
`backup/custom-main-20261208` points there too. The verified
`custom-main.bundle` contains all three refs. The two untracked repeatable-PO
Python files were archived separately and compared byte-for-byte. Untracked
`build_test/` (1.3 GB) was left in place, not treated as disposable and not
included in the reviewer archive. No branch or worktree was removed. The
attached 88-commit log includes first-parent changes on merges. `git cherry`
found no patch-equivalent match among the 73 non-merge commits against the
current official upstream; the other 15 are merges. Do not infer that a merge
is disposable from its subject. Relative to the upstream merge base, the one
net official RST modification is `manual/render/shader_nodes/shader/openpbr.rst`;
review it explicitly when integrating new upstream RST. Custom history also
contains translation tooling, build orchestration, incremental LiveHTML, shared
assets, Find, REPEAT pills and GitHub sync changes.

## GUI transaction and atomic writes

`fix/gui-master-po-transaction` at `acd2053d5` retains the POSIX lock
across the read, update and atomic save; all three Manual merge helpers reuse
the PO Editor writer. The real target of a symlink is replaced, and ordinary
mode bits and header fields are preserved. Temporary output is synced before
rename. Unchanged merges do not replace the target. A failed write leaves the
master unchanged and cleans up temporary output. A forcibly killed writer can
leave an ignored sibling temporary file, but it cannot expose partial bytes at
the master path. The OS releases its lock. This is process-crash protection,
not a guarantee about filesystem power-loss durability, ACLs or file ownership.
Existing hardlink aliases are rejected. Other programs, direct editor saves
and external scripts that do not use this transaction lock still need separate
coordination. Actual conflicting changes to the same entry are last applied
change wins; unrelated entries remain in the catalogue.

93 related GUI tests passed, 3 skipped. A native two-panel scratch run kept
both updates and served both translations through the corrected watcher.

## Preparing the watcher dependency

Upstream tag `2025.08.25` resolves to
`fd726c54b3610e5f3393e7098af972a6cf163e69`. Current upstream source
retains the initial build before filesystem observation. The build helper
checks the tag's exact revision and the Phase 9 patch, and builds a normal
wheel with local version `2025.8.25+manual.1`. It does not edit or install
anything into the invoking environment. For a new, disposable venv:

```sh
python3.12 -m venv /path/to/new-venv
/path/to/new-venv/bin/python -m pip install -r requirements.txt watchfiles==1.2.0
PYTHON=/path/to/new-venv/bin/python sh tools/build_observe_first_autobuild.sh /path/to/wheels
/path/to/new-venv/bin/python -m pip install --no-deps /path/to/wheels/sphinx_autobuild-2025.8.25+manual.1-py3-none-any.whl
/path/to/new-venv/bin/python -m pip show sphinx-autobuild
```

Put this venv first on PATH when running the candidate Manual. The test venv
used the wheel locally and borrowed unchanged libraries from the existing
Python installation; the production installation itself was not altered.
The Manual also excludes PO sibling temporaries from watch events, without
excluding the committed rename. Roll back by stopping the candidate and
switching to the previous Manual/GUI/environment with separate output paths;
do not roll back the saved master PO. To undo only the wheel in a test venv,
reinstall stock `sphinx-autobuild==2025.8.25` with
`--force-reinstall --no-deps`.

The installed wheel passed the gated startup save test in an existing Chromium
tab: the initial stale generation was rejected, and live reload displayed the
latest atomic save without manual refresh. Scratch also covered zero rereads on
current startup, offline edit, MO ahead of HTML, and pending-navigation recovery
that did not repeat. Follow the raw logs for exact tested cases.

## Outstanding before acceptance

Do not advance the frozen release refs on this evidence alone. The full-size
17-document masking check, clean HTML comparison, full concurrent scope and
startup fault matrices, full-size migration/interruption tests and matched
latency measurements on the corrected pair remain open. Phase 8 medians
(8.02 s ordinary, 4.05 s unchanged, 9.487 s Merge-to-browser) are references
only. Release candidate integration and deployment remain on hold.
