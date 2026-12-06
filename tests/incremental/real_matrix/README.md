# Real incremental matrix (A3): opt-in and isolated

Not collected by pytest. It runs real `tools/launcher.py` builds of the whole Manual, English and Vietnamese, in **independent copies**, and compares each incremental build with a clean full build of the same state. The existing `tests/build_config/test_incremental_matrix.py` is unchanged. That test is opt-in, English-only, edits an RST file in place and waits with `sleep`; this matrix supplements it with Vietnamese, Find on and off, the server path, structural changes, resources and timing.

Nothing outside `<root>` is written. Every copy is extracted from `git archive HEAD` and gets a plain copy of `locale/vi` (`shutil.copytree`, no links). The live PO is only read. Each copy has its own build root, doctrees, shard cache and snapshot.

| Copy | Role |
| --- | --- |
| `chainF` | incremental chain, Find on: `html en`, `html vi`, `search-index` |
| `chainN` | incremental chain, Find off: `html en`, `html vi` |
| `ref` | the same states, each built clean into a fresh `build_<step>` |

## Cases

Each step applies the same mutation to all three copies.

1. Full clean build.
2. No change.
3. One translation changed.
4. Several translations on one page.
5. Translations across pages.
6. Fuzzy flag removed.
7. Translation cleared.
8. English RST modified.
9. Document renamed. This case is superseded by 9a–9e; see "Run history".
10. Shared image changed.
11. `locale/vi/_images` override added.
12. Shard cache corrupted.
13. Three edits, two of them arriving while the first rebuild runs. Server path: `RebuildScheduler` + `rebuild_html`.
14. Compile failure (PO unreadable), then recovery. Server path.

The structural cases select their targets case-sensitively from the directory listings and verify each mutation before any build:

- **9a**: document removed from its toctree (file kept).
- **9b**: source document deleted.
- **9c**: document renamed, every toctree and `:doc:` reference updated.
- **9d**: new document added to a toctree.
- **9e**: document moved to another section's toctree.

**R** is the checkpoint step:
- revert the mis-selected step 9;
- sync the tools;
- make the chain POs byte-identical to the reference.

**10r–14r** rerun cases 10–14 from that checkpoint, with new image targets.

## Commands

```bash
python3 driver.py <root> <worktree> <live vi PO> setup
python3 driver.py <root> <worktree> <live vi PO> run 1 14
python3 driver.py <root> <worktree> <live vi PO> structural <tools revision>   # R, 9a-9e
python3 driver.py <root> <worktree> <live vi PO> rerun 10 14                     # 10r-14r
python3 driver.py <root> <worktree> <live vi PO> series 3                        # comparable-load timing
python3 summarise.py <root>
python3 resource_content.py <build_root> <project_root> [--json out.json]
```

Chain phases with `&&` so that a failed phase never starts the next one. Each structural step checks its prerequisites and stops with an assertion before building:
- identical `manual/` digests in all three copies after the mutation;
- identical PO bytes at the checkpoint;
- the mutation verified case-sensitively.

## Outputs

- `<root>/results.jsonl`: one row per step, chain and language. A row records:
  - Sphinx's counts;
  - HTML, doctrees, MO and assets written, compared by mtime and by content;
  - removed pages;
  - the equivalence result against the clean build;
  - resource integrity (validator and chain-vs-clean resolution);
  - load, foreign builds and provenance.
- `<root>/logs/`: every build log and samples of HTML differences.
- `A3_DURABLE`: a durable copy after every step.

## Run history (2026-12-06)

- **Step 9 (first run): harness defect.** The target was matched case-insensitively (`Basics` vs `basics.rst`), so a heading was edited instead of the toctree entry. It also exposed the stale-navigation defect, fixed in bfb2eb6f2.
- **Steps 13 and 14 (first run): harness defect.** `live_case.py` called a launcher function that does not exist. They were rerun as 13r and 14r.
- **Step R, English comparison: harness defect.** The fresh English clean build was skipped, so English was compared against an older reference. English equality is shown by 9a instead.
- **Interrupted rerun.** A rerun started on unreconciled state was stopped by PID, along with its orphaned Sphinx workers. See the find-replace issue note on the build process lifecycle.

Cost: about 2 hours for steps 1–14 on a 10-core machine (each clean full build takes about 4–5 min). The structural cases and reruns take about 2.5 hours, and the series about 1 hour.
