# CP8 C5 inventory: server filesystem, private MIHR Git stores, pin restoration and quarantine

The inventory is read-only. It answers the owner's requirements of 23:25 (pin retention steps 1–4), 00:02 (retention inventory) and 01:00 (server filesystem consolidation), and auditor items FS-1 to FS-6. The decisions taken on it are the owner's of 2026-12-20 02:03.

## Documents
- **`filesystem-inventory.md`:** 61 file and directory types in the managed root and the private MIHR home. For each type it gives the writer, the readers, the class, the lifecycle, how it is recovered, kill and recovery behaviour, and growth.
  - **FS-1, FS-3:** the stale `.serve_docs_reload.<port>` markers and `.manual-warm-benchmark.lock` came from `tests/manual_warm_benchmark.py`, whose `--build-root` defaults to `build-managed`. It ran 12 times on 2026-12-15, before `serve_docs` gained its SIGTERM handler (9f51a7d83).
  - **FS-2:** the REPEAT PKZ pair is obsolete; nothing has written it since 32710d5d2, and nothing reads it. The production pairs were quarantined; L5 enforces the retired names through architecture check h.
  - **FS-4:** `.po.snapshot` is redundant, not a second authority. It was retired by L4 in every mode.
  - Unswept staging and temporary types are listed in the document.
- **`mihr-git-inventory.md` and `raw-listings/`:** the ref namespaces, mapped to the code that creates and deletes them. There is no production store, because Git persistence is off. Evidence stores were surveyed with read-only commands.
- **`measurements.md`:** the former 64-pin window never bounded object storage. The cost of each pin is one loose ref file, which `git pack-refs` removes without deleting anything. Packed refs do not bound object storage. The statement "every pin is an ancestor of HEAD" holds only for the stores surveyed.
- **`non-ancestor.md`:** after a receipt rollback, a completed pin can be reachable only through its own ref. The former count deletion followed by `repack -a -d` would have lost it. A permanent test is a C5 item.
- **`pin-restoration.md` and `restoration/`:**
  - `restoration/manifest.tsv.gz` lists 3,676 verified deleted pin refs: store and root commit, language, ref, SHA, generation, log evidence and child pin.
  - `restoration/unverified.tsv` lists the 9 attempt-5 pins, which are not classified as completed. Together the two lists hold the 3,685 pins.
  - `restoration/qualification.md` records restoration on disposable copies only. Exact SHAs, reachability and `fsck --full --strict` were checked with loose refs, after `pack-refs` and after `repack -a -d`. The original stores are unchanged: their digests are the same before and after.
- **`quarantine/`:** the one-time quarantine the owner approved at 02:03, of 15 files:
  - the 10 reload markers;
  - the benchmark lock;
  - the PKZ pairs in `build/vi` and `build-managed/vi`.

  Each file was checked for ownership, inactivity (no `lsof` holder, no listener on its port, its PID dead) and receipt references. It was then moved by explicit path, with sha256 checks, to `en-manual/quarantine-20261220/`. `RESTORE.md` gives the procedure, and `restore-test.log.gz` records a round trip. Nothing was deleted.

  All 136 `/tmp/manual-view-*` directories were skipped. A move across devices would destroy their socket nodes, and the count grows while tests run, so the test suite leaks them. They go to the C5 lifecycle fix.
- **`scripts/`:** the read-only collection and qualification scripts.
  - `scripts/measure_startup.py` (lines 28, 33, 36) and `../l1/evidence/measure_pack_refs.py` (lines 26, 28) call `EnvironmentGit._pins`, which C5 L3 retired. They ran against the code before L3 (and before L1) and are kept unchanged as the evidence of those runs; they do not run against later code.
