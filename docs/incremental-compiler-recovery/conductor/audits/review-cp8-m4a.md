# Independent review: CP8 M4-a (C5c part 1, mandatory item M4)

**Verdict: ACCEPT WITH FIXES.** The code is correct and I found no code defect. Two record corrections are needed
before the commit (F-1 and F-2). The remaining findings are notes.

## Scope

| Item | Value |
|---|---|
| Patch | `R/tests/project_files/m4/a/patch.patch` |
| Patch sha256 | 691cef3a4b02391e1633512f9bef46d94161a2063842555d379b04bc4680bbd3 (verified) |
| Files changed | 16 |
| Base | 675557e4e5853d1219509119babfd25f17b47793 |
| Records read | `m4/architecture-review.md` (§1–§11 and §Q, rulings D1–D4); `m4/a/pre-commit-review.md`, `commit-message.txt`, `controls.txt` |
| Rules applied | the owner's terms of 15:04 |

## Method

- **Worktrees:** `S/cp8/review-m4a/{base,new,mut}`, detached. The `new` and `mut` trees have the patch applied with
  `git apply --index`.
- **Mode table:** I evaluated `ManagedBuildOptions.from_environment` in base and new over every combination of five
  variables (1,024 combinations). Each variable took one of `''`, `'1'`, `'0'` or `'true'`. The variables were
  `BF_MANAGED_BUILD`, `BF_SHARED_STAGE5D`, `BF_SHARED_STAGE6`, `BF_LIVEHTML_MIHR` and `BF_LIVEHTML_MIHR_PARTITION`.
  For each combination I compared the derived `(managed, live, one_shot, mihr)`.
- **Greps:** for every retired name, alias, `BuildSwitchEnv` member access and Sphinx tag. I also extracted every
  `STAGE5D…` and `STAGE6…` literal under `tools/` and `build_files/`, in both trees.
- **Collection per file**, base against new.
- **Focused run:** `tests/build_config`, `tests/livehtml`, `tests/search`, `tests/resources/test_managed_command.py`,
  `tests/architecture`, `tests/test_logging_setup.py` and
  `tests/translations/test_{mihr_partition,mihr_multidoc_native,search_invalidation_native,incremental_compiler_native,prewarmed_sphinx}.py`,
  run with `-n 4`. The suite lock was in `suite` mode.
- **Six mutants of my own** (`S/cp8/review-m4a/mutants.py`), run in the disposable `mut` worktree, which was
  restored afterwards (`git diff --quiet`).

## Results

### Mode mapping

- **Where the mapping changes:** 336 of the 1,024 combinations change. **Every** change is a combination in which
  `BF_SHARED_STAGE5D` or `BF_SHARED_STAGE6` is `'1'` and `BF_MANAGED_BUILD` is not `'1'`.
  - 192 cases: `(live, one_shot)` goes from `(T, T)` to `(F, F)`.
  - 144 cases: `one_shot` goes from `T` to `F`.
- **No other change:** no combination with `BF_MANAGED_BUILD=1` changes, and neither does any combination without
  the aliases. `mihr` is identical everywhere (`managed and BF_LIVEHTML_MIHR == '1'`).
- **The three modes:**
  - static/offline = not managed;
  - LiveHTML without MIHR = `managed`, live command, no MIHR;
  - LiveHTML with MIHR = `managed` and `mihr`.
  - `launcher.main`, `run_live` and `index_builder` each read only `managed` or `mihr`.
  - MIHR stays opt-in. `BF_LIVEHTML_MIHR=1` without `BF_MANAGED_BUILD` gives `mihr=False`, and the new tests and
    control A2 cover it.
- **Retired names are ignored safely:**
  - A stage alias set alone now selects the unmanaged path.
  - A marked managed root without `BF_MANAGED_BUILD` is still refused (`launcher.py:561-565`,
    "managed build root requires BF_MANAGED_BUILD=1"), so an old alias cannot run unmanaged code in a managed tree.
  - The partition variable has no reader.
- **No product reader of a retired switch:**
  - `git grep` finds no `SHARED_STAGE5D`, `SHARED_STAGE6`, `MIHR_PARTITION`, `one_shot` or `options.live` under
    `tools/`, `build_files/`, the Makefile or `manual/conf.py`, apart from prose in `INCREMENTAL_MANUAL.md:69`.
  - `BuildSwitchEnv` is reached only through attributes, and the attributes used are the kept members. There is no
    `getattr(BuildSwitchEnv, …)` or `BuildSwitchEnv[…]`.
  - The Sphinx tags `shared_stage5d`/`shared_stage6` (`sphinx_ui.SharedStageTag`, `conf.py:705-745`) are different
    names, and none of them derives from the environment switches.

### Validation

- **Rules and messages:** `ManagedBuildOptions.validate` (`build_config.py:676-689`) holds the three rules with their
  messages unchanged, in the original order: destructive options, then environment Git without a managed build,
  then authoritative Git without MIHR.
- **Order inside `run_live`:**
  - The old code interleaved `english_edits.enabled(...)` between the second and third rules. That function is pure
    and never raises, so no refusal is reordered.
  - The HTML-builder and `no_touch_rst` checks still come first.
  - The SYNC/DOM/RECOVERY checks still come after the three rules (`test_live_validation` row 1, which my mutant Y6
    kills).
- **Nothing lost:**
  - `DESTRUCTIVE_SERVER_OPTIONS` has the same value, now in `build_config`, and the watcher copy is retired through
    check h.
  - `run_live` still refuses before opening its root (A1d and Y6).

### Partition

- **The switch is gone:** `partition_possible` is now `bool(endpoint and not single_early_page)`
  (`mihr_multi_render.py:101`).
- **When the endpoint exists:** only while synchronized Find is on (`watcher.py:1411-1416`). So in M4-a every
  managed MIHR session with synchronized Find partitions a mixed generation. Without the socket, the startup
  generation and the singleton early page still decline the generation.
- **Default flip:** this is a change of **default**, not a no-op (F-1).

### Output contracts

- **The literals are unchanged:** the `STAGE5D…` and `STAGE6…` literals under `tools/` and `build_files/` are
  identical in both trees (34 each). This includes `STAGE5D: zero native image copies`, `… static copies`,
  `… reuse generated OpenSearch XML` and `… prepared resource metadata unchanged` (`managed_sphinx_hook.py:347-413`),
  and every `STAGE6 …` line.
- **Consumers:**
  - `tests/conductor/soak.py` (`STAGE6 batch started/complete`);
  - `tests/conductor/partition_interrupt.py:66` (`STAGE6 render acknowledged vi`);
  - `tests/manual_acceptance_metrics.py` (`STAGE6 resources`, `prewarmed render accepted`, `incremental compiler`,
    `batch complete`);
  - `english_edit.py`, `override_lifecycle.py`, `manual_livehtml_lifecycle.py`, `manual_warm_benchmark.py`,
    `tests/livehtml/test_watcher.py` and `tests/incremental/test_tracked_documents.py`;
  - `common/process_logging.py:23`, which names the lines a protocol.
- **Where the lines still print:** under `BF_MANAGED_BUILD=1`, exactly as before.
  - `STAGE5D:` lines no longer appear under `BF_SHARED_STAGE5D=1` alone, because that alias no longer selects the
    managed hook. That is the intended retirement, and none of the consumers sets the alias.

### Tests

- **Count:** base 1712, new 1732. Per file, the only differences are `test_architecture.py` 56 → 57 and the new
  `test_managed_build_options.py` (+19: 9 functions, parametrized). `test_mihr_partition.py` keeps its count. This
  reconciles 1712 + 20 = 1732.
- **Focused run:** **624 passed, 1 skipped, 26 subtests passed**, exit 0 (`S/cp8/review-m4a/focused.txt`).
- **pyflakes:** identical results on all changed files, base against new. The new file is clean.
- **Author's controls:** 8/8 recorded as killed.

| My mutant | Result |
|---|---|
| Y1 `partition_possible` gated on an environment variable again | KILLED (`test_mihr_partition::test_eligible_pages_wait_behind_the_view…`): the default-on partition is pinned |
| Y2 `validate` order: authoritative before environment Git | KILLED (`test_the_refusals_come_in_their_order`) |
| Y3 one-word message drift in the destructive refusal | KILLED (`test_destructive_server_options_are_refused`) |
| Y4 launcher never selects managed live | KILLED (`test_managed_live_resolves_its_build_root_as_resources`) |
| Y5 `index_builder` stops validating the managed root under `BF_MANAGED_BUILD` | KILLED (`test_managed_search_refuses_unmarked_and_linked_ownership`) |
| Y6 `run_live` no longer calls `validate` | KILLED (`test_live_validation[-True-Authoritative…]`) |

## Findings

### F-1 · should-fix before commit (records) · `tools/translations/mihr_multi_render.py:88-101`; `architecture-review.md` §2 and §4; `commit-message.txt`

**Problem.** Retiring `BF_LIVEHTML_MIHR_PARTITION` **turns the per-document fallback on by default**. Before, it was
off by default:

- at base, only the opt-in variable enabled it (`mihr_multi_render.py:100` at 675557e4e);
- the qualified soak lane did not set it: `tests/conductor/soak.py:45-47` `FLAGS` has no PARTITION;
- `PER-DOCUMENT-FALLBACK.md` §3 lists "4. Default on after qualification" as its own step.

The records describe the change only as "mandatory (decision 3)" and "keeps its structural terms". Nowhere do they
say that every managed MIHR session with synchronized Find now splits a mixed generation where it used to render the
whole generation natively.

**Assessment.** The owner's term makes the change intended. The decision-3 mechanism is qualified for correctness
(LEDGER P49, P52, P55). But the M4-a plan rows Q3 and Q4 have no refused page, so the qualification would not run the
path that is now the default.

**Failure scenario.** A Q3 run passes with only eligible edits. The first production save that contains an ineligible
page then takes the two-part render, which no M4 run has exercised under the default flags.

**Remedy.** Record the default flip in the commit message and in §2/§4, citing P49, P52 and P55. Then either:

- add a refused page to Q3 (or Q4), under the default flags with no PARTITION export, and expect
  `MIHR partition … refused=` and then `STAGE6 render acknowledged`; or
- run `partition_interrupt.py` once on the Reduced Manual without the export, which it no longer requires.

### F-2 · should-fix (ledger note accuracy) · `m4/a/pre-commit-review.md:28-30`, about `tests/manual_shared_acceptance.py`

**Problem.** The record calls the tool "a manual acceptance tool of the resource-preview era (it needs a
`build-resource-preview-independent` root)". That is inaccurate in two ways.

- **The root and marker are current.** `build-resource-preview-independent` and `.resource-only-v1` are today's
  default managed root and owner marker (`tools/resources/prepared_tree.py:40-41`, `managed_root`;
  `INCREMENTAL_MANUAL.md:4`). The tool is also still cited as evidence for `LEDGER.md` R2 ("VERIFIED").
- **The swap changes the lane the tool measures.** Replacing `BF_SHARED_STAGE6=1` with `BF_MANAGED_BUILD=1` is not a
  pure rename:
  - the old lane was `live=True, managed=False`: no tracked document inventory (`watcher.py:1593`
    `track_documents=options.managed and …`), environment Git refused, and the default root dropped in the launcher
    (`launcher.py:540`);
  - the new lane is the managed one, with all of those differences.

**Failure scenario.** Someone reruns the tool to re-verify R2. Its "unchanged watcher cycle → no Sphinx, no HTML"
assertions now measure the tracked-inventory lane, and the evidence is read as unchanged.

**Remedy.** The ledger entry should say:

- the tool was not run;
- it targets the current default managed root;
- with `BF_MANAGED_BUILD=1` it now measures the managed lane, not the former `managed=False` STAGE6 lane;
- its R2 evidence predates M4-a.

### F-3 · note · silent ignore of the stage aliases

**Problem.** `BF_SHARED_STAGE6=1 launcher.py livehtml` on an unmarked root now starts the unmanaged `cmd_livehtml`
session, with no message. The record and C3f's precedent for `BF_LIVEHTML_MIHR_MARKERS` say "ignored", so this is as
designed.

**Option.** A one-line notice could be added. Doing so would add a read of a retired name in `tools/` and fail check g,
so it would need its own justification. Left as a note.

### F-4 · note · harness lists still name retired names

`soak.py` `FLAGS`, `repository_sessions.py` and `oracle_check.py` still set `BF_LIVEHTML_FAST` and the other M4-b
names. These are harmless exports, and M4-b removes them per §6. No PARTITION or STAGE export remains outside the
historical `reviewer-pack/scripts`.

## The owner's 15:04 terms

| Term | Status |
|---|---|
| Three modes | Met |
| MIHR opt-in | Met |
| Mode resolved once (`ManagedBuildOptions.from_environment` for launcher, watcher and indexer; child reads deferred under D2) | Met |
| Partition always on where it applies | Met in code; the records need to say it is a new default (F-1) |

No forwarding wrapper or alias was added. `validate` is a method on the existing owner that holds the moved rules.
`RETIRED_SYMBOLS` gains 5 entries (64 → 69), which I counted in the diff: 3 qualified in `build_config`,
`ENV_MIHR_PARTITION` and `watcher::DESTRUCTIVE_SERVER_OPTIONS`.
