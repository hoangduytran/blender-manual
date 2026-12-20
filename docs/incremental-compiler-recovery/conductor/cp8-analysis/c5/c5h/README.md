# CP8 C5h: staged files are published through one identity-checked owner in `common.durability`

Commit ae31affe4884f8b685cdea158e4988c7aa03df84, on top of the logging tip 56f692ffd.

## Changes
- **New functions in `common.durability`:**
  - `stage_file`: exclusive create, the destination's permission bits, data synced.
  - `publish_staged`: checks the version and device, then renames.
    - The stage is only `lstat`-ed (the C5h-0 `/var` lesson).
    - An absent target is accepted only if its parent resolves to itself (review SF-1).
- **Old private helpers retired:** the English and multi-document MIHR lanes now use the new functions. These are retired by qualified name:
  - `mihr_english._stage`, `_replace` and `_stat`;
  - `mihr_multi_render._sync` and `_publish`;
  - `mihr_keys.PERMISSION_BITS`. `durability.PERMISSION_BITS` is now the single owner (review N1).
- **`replace_file`** takes `nofollow`. `write_native_environment` uses it, which takes it out of RENAMES.
- **Counters:** RENAMES 24 → 21. RETIRED floor 55 → 61.

## Evidence
- **Exact-commit run** (`exact-commit-suite.txt`):
  - run-suite.sh, 0 uncommitted paths;
  - 1694 collected = 1692 passed + 2 skipped, exit 0;
  - that is the parent's 1685 + 9.
- **Negative controls:** M1–M17 all killed, re-run on the rebased tree (`controls-56f692ffd.txt`).
- **D3 proof:** `architecture-review.md` §5a, with `d3_probe.py` and `d3-probe.txt`. All five English targets are canonical when the build is reached through a linked checkout.
- **Live Reduced Manual qualification:**
  - Ran under `run-locked.sh build` on a disposable clone reached through a link.
  - Four rows: English and multi-document edits, each with authoritative Git and with `--non-authoritative`.
    - `--non-authoritative` means the pickled environment. Git cannot be fully off while MIHR is on.
  - Outputs: every one was a regular, canonical file, identical through the link. No stages were left behind, and RST and PO were unchanged.
  - Files: `qual/qual.txt`, `qual/check.py`, `qual/qual.zsh`. The raw run logs are in `qual/runs-and-logs.tar.gz`, which also holds the pre-fix code's run.
  - The first attempt was refused because a linked managed build root is rejected by `prepared_tree`. That refusal is the reason the linked-checkout layout was used instead.
  - Load was 3.5–5.6 (build mode), so no timing claims are made.
- **Review:** `../../../audits/review-cp8-c5h.md`.
  - Revision 1: accept after SF-1 and SF-2.
  - Revision 2: accepted. R1, R2, R7, R8, R12 and the new R17 are killed.
- `full*.txt` are the author's runs on earlier bases.

## Remains
- **N4:** a missing multi-document destination is now a `RuntimeError` at publication, not a `FileNotFoundError` at staging. No caller depends on the old type.
- **N5:** the profile phase `sync_staged_file` is renamed to `stage_file`. Only historical run logs use the old name.
