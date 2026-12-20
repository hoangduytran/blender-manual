# Architecture review: CP8 C5i-h (base fe6558890, after M3)

Item (collision table): `translations/mihr_keys.py` (`NativeBaseline` + `BaselineKey`) and
`translations/compiler_keys.py` (`CacheKey(str, Enum)` -> StrEnum). Persisted pickles/JSON must stay byte-identical.

- Files: tools/translations/compiler_keys.py, tests/translations/test_old_compiler_pickles.py. M4-b crossing: none
  (neither file is among watcher, launcher, build_config, serving, the search coordinator or
  incremental_compiler.py; incremental_compiler imports compiler_keys but is not edited). C5d's only edit of
  compiler_keys (+4 lines, ReceiptField) is in the base.
- **CacheKey -> StrEnum.** It was the only `(str, enum.Enum)` vocabulary in a module whose other seven
  vocabularies are StrEnum (and the module docstring promises one serialization rule). Equality, hashing, dict
  lookup, JSON encoding, sorting and pickling are the same for both bases: an Enum member pickles as
  `(CacheKey, ('version',))` either way, and no writer pickles a member (writers store `.value`; pinned by
  PickledPayloadKeyTests and test_old_compiler_pickles). The one difference is `str()`/`format()`: 'version'
  instead of 'CacheKey.VERSION'. No production code formats a CacheKey (grep of tools/, build_files/, tests/ for
  f-strings, %, str(), format(), logging with CacheKey: none). So persisted bytes cannot change, and old pickles
  read as before.
- **BaselineKey / NativeBaseline: keep, no change (LN-1).** BaselineKey is the closed set of persisted JSON field
  names of the native baseline in the compiler receipt (`to_dict`/`from_dict`, field order of earlier receipts).
  A persisted spelling stays an enum (LN-1, [OWNER-06:02] persisted schemas). `to_dict` writing `.value` keeps the
  JSON dict's keys plain `str`, as every writer of this vocabulary family does; dropping it would change nothing on
  disk and only the in-memory key type, so it is left.
- No lock, recovery or durability path changes; receipt and cache formats unchanged.
