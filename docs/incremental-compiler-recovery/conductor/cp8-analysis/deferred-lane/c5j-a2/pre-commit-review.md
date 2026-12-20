# Pre-commit review: CP8 C5j Group A, r2 (base 0e105b8bc)

- Base 0e105b8bc7b432d96850fcc9f82d087753d8571d (code fe364f92b). Worktree S/cp8/deferred/c5j-a2/wt (detached).
- Consumer inventory re-verified on fe364f92b; the independent review (r1) confirmed it (direct, internal,
  dynamic, string, sitecustomize, data, untracked, sibling repo).
- Retirement audit: the three names remain only as RETIRED_SYMBOLS keys, the LN-3 negative control and the C5J
  document; their keys are gone from PRIVATE_BASELINE and PRIVATE_BASELINE_DECIDED (21 -> 18). The empty
  "Small helpers" section header is removed.
- Review r1 (ACCEPT WITH FIXES), addressed:
  - S1: LN-3 now reads the inline tests (`<name> == 'x'` / `<name> in {...}` with `filename.endswith(...)`) as
    well as the tables, and the read audit's unsuffixed digest names (external ones recorded by owner and checked
    where they live: hashlib, sphinx.builders.html._assets). Suffixes starting at a tools/ package
    (`/search/section_map.py`) resolve under tools/.
  - S2: each name is checked by the semantics its profiler compares, read from the profiler (phase profiler:
    co_qualname through `name = code.co_qualname`; read audit: co_name through `function = code.co_name`).
  - N1: test_architecture line 250 re-wrapped (no line of the patch exceeds 120).
- Controls (controls-r2.txt, through `run-locked.sh build`): NC1 forwarder redefined -> test_h; NC2 forwarder
  called from incremental_compiler -> test_c + test_h; NC3 table entry missing -> LN-3; L4 `_validate_resource`
  renamed (inline target) -> LN-3; S2 `_write_cache` made a method -> LN-3 (and its own control). Restored (cmp).
- Focused: tests/architecture + test_gettext_identity_native + test_incremental_compiler_native +
  test_touch_recovery_native + test_compiler_receipt_native + test_old_compiler_pickles: 139 passed, 21 subtests.
  Collection 1796 -> 1801 (5 LN-3 tests).
- Process notes: r1 runs held no lock (before M7). At 16:01:33 a c5i-g run started while M7 held `measure`
  (reported; p00 pilot row marked contaminated by M7). Since R95-3 every run goes through `run-locked.sh build`.
- Commit-fields gate: gate.txt.
