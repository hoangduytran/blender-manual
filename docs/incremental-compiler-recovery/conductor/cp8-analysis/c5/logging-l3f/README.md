# CP8 C5 logging L3f: the environment Git failure is one stdout contract line; the renderer and index_builder log

Commit 534c13e92c1aff31d758e789aad2249319260907, whose parent is bd856ea98.

## Changes
- **Environment Git failure line.** It is one stdout line, `f'{level}: {message}'`, marked `# stdout-contract`. Its consumer is `soak.py:431`.
- **prewarmed_sphinx.** Its renderer failure is a stdlib WARNING with `exc_info`. The duplicate is accepted.
- **index_builder.** The four prints in `index_builder` are now `_logger.info`.
- **Pins.** Following review S1, N1 and N2, these are pinned:
  - the STAGE7 prefix;
  - the name and type of the renderer logger;
  - the parsed-from-PO INFO line.

## Evidence
- **Exact-commit run:**
  - run-suite.sh, with 0 uncommitted paths;
  - 1676 collected = 1674 passed + 2 skipped, exit 0.
- **check_prints:** 0 / 81 / 172.
- **Negative controls:** 12 of 12 fail.
- **Review:** `../../../audits/review-cp8-logging-l3f.md` (accepted at revision 2). Revision 4 differs only in offsets.
