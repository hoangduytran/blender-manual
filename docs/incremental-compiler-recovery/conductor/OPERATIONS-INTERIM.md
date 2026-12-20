# Interim build server operation (daily translation workflow)

Status: 2026-12-20, owner's credit-conservation priority (23:24 UTC). CP8 is not fully closed. This page is the
safe interim operating procedure. Full details: `tools/INCREMENTAL_MANUAL.md` (Operation, Modes) and
`docs/incremental-compiler-recovery/environment-git-authoritative.md` (Git persistence and rollback).

## 1. Commit to use

`e2afbaff0` (code) on `feature/new_make_for_foreign_languages`, plus the docs commit that adds this page.
It contains the F2 managed-root lock fix (`93050e2d1`, independently reviewed: ACCEPT, with server-kill and
live-kill controls; full suite 1824 passed + 2 skipped of 1826) and the F1 configuration error (`77c53167b`,
`e2afbaff0`, reviewed earlier, owner option 1). The previous stable commit was `b0ae8f1e3`.

To move a running checkout to it: stop the server (§4), make sure nothing is left, then

```bash
cd "$BLENDER_DOC_EN" && git fetch origin && git switch feature/new_make_for_foreign_languages && git merge --ff-only origin/feature/new_make_for_foreign_languages
```

Use the Python environment the tests use (`/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3`).

## 2. Environment variables

| Variable | Value | Effect |
|---|---|---|
| `BF_MANAGED_BUILD` | `1` | Required. Selects the managed producer: shared `_images`/`_static`, one coordinator. |
| `BF_NO_TOUCH_RST` | `1` (default) | Required for live mode; the source RST is never touched. |
| `BF_LIVEHTML_MIHR` | `1` | Optional. In-place incremental rendering, synchronized Find and live browser updates. Native Sphinx stays as the fallback. |
| `BF_LIVEHTML_ENVIRONMENT_GIT` | `1` | Optional. Native rendering plus a best-effort Git mirror of the Sphinx environment. |
| `BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE` | `1` | Optional, opt-in. Git becomes authoritative for the environment. Requires `BF_LIVEHTML_MIHR=1`. |
| `BF_PATH_FOR_PRIVATE_GIT_LIVEHTML` | path | Location of the private `mihr.git` repository. The default is `../livehtml_git_repo`, outside the source tree. |
| `BF_DURABILITY` | `standard` (default) or `strict` | `strict` uses `F_FULLFSYNC`. An unknown value is an error. |

Do not set the retired switches (`BF_SHARED_STAGE5D`, `BF_SHARED_STAGE6`, `BF_LIVEHTML_MIHR_*`).

Git persistence is opt-in. Since `77c53167b`, an environment-Git switch without `BF_MANAGED_BUILD=1` is a
configuration error (exit 2, before any lock or file is created), and other switches an unmanaged session does
not apply are named once in a warning (`e2afbaff0`).

## 3. Start the server and generate English and Vietnamese HTML

Use one build root for the managed workflow (`build-managed`). Keep the regular `build/` untouched.

Set the interpreter once per shell (the commands below use it):

```bash
cd "$BLENDER_DOC_EN" && PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
```

Daily command (owner's choice: shared resources, MIHR, synchronized Find, authoritative Git):

```bash
BF_MANAGED_BUILD=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE=1 "$PY" tools/launcher.py liveall --build-root build-managed --langs en,vi --local
```

The arguments were checked against `launcher.py --help` on this Mac; the command itself was not run by Conductor
(it renders the whole Manual for en and vi, which needs the owner). Notes for the first start:
`build-managed/` already exists (en, vi, shared; written 2026-12-15 by older code), so the first start may
re-render en and vi natively once; later starts are warm. No private Git parent exists yet
(`../livehtml_git_repo` is absent), so the first Git start creates it; there are no earlier production pins to
preserve.

Other forms:

```bash
# One-shot HTML for en and vi:
BF_MANAGED_BUILD=1 "$PY" tools/launcher.py build --build-root build-managed --langs en,vi --local
```

```bash
# Live server for en and vi (recommended daily mode, with MIHR):
BF_MANAGED_BUILD=1 BF_LIVEHTML_MIHR=1 "$PY" tools/launcher.py liveall --build-root build-managed --langs en,vi --local
```

```bash
# With authoritative Git persistence (opt-in):
BF_MANAGED_BUILD=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE=1 "$PY" tools/launcher.py liveall --build-root build-managed --langs en,vi --local
```

`--port` sets the HTTP port, `--no-open` stops the browser from opening, and `--jobs` sets the Sphinx
parallelism. Edit the PO files as usual; each save is rendered and served.

## 4. Stop and restart safely

```bash
BF_MANAGED_BUILD=1 "$PY" tools/launcher.py stop --build-root build-managed
```

Ctrl-C in the launcher terminal also stops it. Before you start again, make sure the old launcher and all of
its children have gone:

```bash
/bin/ps -axo pid,command | grep -E "launcher.py|serve_docs|prewarmed_sphinx|index_builder|sphinx-build" | grep -v grep
```

Then start the same command again. Use the same `--build-root` and the same switches.

## 5. Recover from an interrupted build

1. Make sure nothing from the old session is running (§4).
2. Run the same command again with the same root. On startup it reconciles pending work. Pending generations and
   receipts are kept under `build-managed/.translation_cache`. With Git, an unverifiable pin falls back to a
   fresh native build from the current sources. It never restores outdated translations.
3. If records were lost in a Git lane after an interruption, the next session repairs them. This was qualified
   in M11 F3G1g.
4. Do not delete `.translation_cache`, the receipts or the private `mihr.git`. Keep them for diagnosis.

## 6. Roll back to conventional Sphinx

- **Conventional, unmanaged:** stop the managed server, then use the regular launcher without
  `BF_MANAGED_BUILD` against the original `build/` (for example `make livehtml BF_LANG=vi`). The managed root
  `build-managed` is not touched.
- **From Git persistence to native persistence on the same root:** stop the server, then run the managed `build`
  once with both environment-Git switches unset. It materializes the acknowledged environment, or rebuilds from
  the current inputs.
- **From MIHR to native rendering:** unset `BF_LIVEHTML_MIHR`.

## 7. What is qualified (reused evidence)

- The full suite passes at each pushed code commit (1804 collected at `b0ae8f1e3`).
- M11 on the Reduced Manual:
  - S1–S8 PASSED.
  - Recovery and restart rows (M1–M6, M8–M10) PASSED. In M2, M4 and M5 the receipt pin is NOT TESTED.
  - The G1 interruption repair passed (F3G1g).
  - F3G2a and F3G0s passed. F3G2s is NOT TESTED by construction.
- Shared resources, the per-language overrides, native fallback, and native rollback with the HTML and doctrees
  retained were qualified in CP1–CP5.

## 8. Known limitations and outstanding qualification

1. **One managed session per build root (F2, fixed in `93050e2d1`).** A second managed session or
   `search-index` on the same root is refused while any holder (the launcher, the server, an orphaned child)
   still runs; the refusal names the processes. Stop them yourself (§4); nothing is killed automatically. At
   `b0ae8f1e3` and earlier the protection is missing: keep the §4 check there. Should-fix, not blocking: no unit
   test (only a clone control) checks that the server passes the lock to its rebuild children.
2. **Ctrl-C and Git (F3).** A terminal Ctrl-C can kill an in-flight Git write of the G1 mirror, the source
   snapshots or the environment bootstrap. The next session repairs it. Under authoritative Git the save commit
   runs in a worker's own process group. A SIGINT to that worker mid-commit passed (F3G2w-int); a crash (SIGKILL,
   F3G2w-kill) is NOT RUN, so the G2 block stays open.
3. The F2 orphan-launcher qualification cells of M11 (S8, an F1 stop cell) were not re-run at the new commit; the
   fix rests on its unit tests, the clone controls and the review.
4. **M7 (logging latency, LG-1): outstanding, not passed.** The native C3 latency is a separate S4 issue.
5. **M11 outstanding (not passed):** MP1–MP3, the f1q cells, F3G2w-kill, the final M11 report and
   known-limitations file, and the independent negative controls for the criterion
   corrections C1, C2, C4, C6, C9 and C11. C7 is approved; all seven corrections (C1, C2, C4, C6, C7, C9, C11) keep their original verdicts on record.
6. A stop during a search rebuild is logged as "Search index failed" (cosmetic; the next session recovers).
7. Physical power loss and APFS journal replay are unverified.
8. **Not authorized:** Full Manual qualification (CP9), production cutover, merge into `main`. Deferred: CP6
   Find JSON.

## 9. Resume

`tests/project_files/CONDUCTOR-RESUME-PROGRAM.md` (§Q, the 23:22 and 23:24 owner addenda),
`tests/project_files/m11/RESUME-M11.md`, `LEDGER.md` and `DEFERRED-MAINTENANCE.md`. Uncommitted, reviewed
patches are in `tests/project_files/deferred/{m11-f2s,m11-f1,m11-f1-warn}/`.
