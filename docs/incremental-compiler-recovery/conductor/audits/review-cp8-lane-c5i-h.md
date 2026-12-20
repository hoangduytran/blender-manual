# Independent review: C5i-h (`compiler_keys.CacheKey` from `(str, Enum)` to `StrEnum`)

Verdict: **ACCEPT**. No blocking findings. I checked pickle and cache compatibility against legacy *member-keyed* caches, and loading behaves exactly as at the base. The only behaviour change is `str()`/`format()` of a member, and no code formats a member. Three non-blocking notes follow.

## Scope
- Patch `S/cp8/deferred/c5i-h/patch.patch`, sha256 eab53b772d861f011de0e4a5ad9a8d7e7fc99488e953c779b81c0719766cdedb (verified).
- Base: origin 246b59f824513b7e7cc60d7081150c7b80717cb5, the same code as fe6558890. `git apply --check` is clean.
- Changes:
  - `tools/translations/compiler_keys.py`: `class CacheKey(StrEnum)`, the `import enum` dropped, and a docstring line.
  - `tests/translations/test_old_compiler_pickles.py`: the new `test_cache_keys_are_their_plain_spellings`.

## Method
Detached worktrees of my own:
- the patched tree;
- the base;
- `b78a2c8f8~1`, the last tree whose production writer stored **members** as keys (see below).

The lock was `build` or absent, never `measure`. Scratch pickles are in `S/cp8/review-lane/c5ih-pk/`.

## History: which caches can hold a member
`git log -G` and `git show` on `smart_mo_compile.py` show the following.
- From 1a0b50593 (2026-06-23) up to `b78a2c8f8~1`, `CacheKey(str, enum.Enum)` lived **in `smart_mo_compile`**, and the tier-cache writer built its payload with member keys (`{CacheKey.VERSION: …}`, `out[CacheKey.PO_MTIME_NS] = …`, `refreshed[CacheKey.RAW_HASH] = …`).
- So any `<lang>.pkl` written by those builds pickles `translations.smart_mo_compile.CacheKey` members.
- From b78a2c8f8 on, every writer uses `.value` (`smart_mo_compile.py:1639-1670, 2147-2148`, `incremental_compiler.py:422, 435`), and `compiler_receipt.py:777` normalizes `getattr(k, "value", k)`.
- No current writer stores a member. An AST scan of `tools/`, `build_files/` and `tests/` found no member used as a `Store` subscript, a dict-literal key, a dict-comprehension key or an `update` key.
- The 94efaefa3 fixtures (2026-12-19) hold plain `str` keys only.

## Compatibility controls (my runs)
I built legacy pickles in the `b78a2c8f8~1` tree by converting the plain 94efaefa3 `vi.pkl` keys to that tree's `CacheKey` members: 11 of 16 keys.
- `pkg.pkl` was pickled through `translations.smart_mo_compile`; it references `translations.smart_mo_compile` / `CacheKey`.
- `top.pkl` was pickled through a top-level `smart_mo_compile`, the CLI-script import path.

| Load in | `pkg.pkl` raw | `pkg.pkl` `_read_cache(allow_legacy=True)` | `top.pkl` |
|---|---|---|---|
| base `(str, Enum)` | loads; keys are `CacheKey` members | **equal to the plain fixture's result** | `ModuleNotFoundError`, so `_read_cache` returns None (fail-safe full rebuild) |
| patch `StrEnum` | loads; keys are `CacheKey` members | **equal to the plain fixture's result** | same as base |

- `Enum.__reduce_ex__` is `(cls, (value,))` in both versions. `pickle.dumps({k: 1 for k in CacheKey})` gives **identical bytes** at the base and with the patch (sha256 prefix `ced4f3fb1e7caeee`), so new pickles do not change either.
- Equality, hashing, dict lookup, `json.dumps` (`{"version": 1}`), iteration order and `sorted()` are unchanged.

## `str` / `format` / f-string
- Base: `str(m)`, `f'{m}'`, `'%s' % m`, `format(m)` all give `'CacheKey.VERSION'`.
- Patch: they give `'version'`. `repr` is unchanged.
- `min(CacheKey)` displays differently, but it is the same member.
- I searched every use for a formatting or path-building context with an AST scan. The uses break down as: subscript 34, `.value` 22, `dict.get` 14, call arguments 17 (`cache_map`, `_cache_str_map`, `_cache_str_set_map`, `list.append`), list or tuple literals 15, and the new test's `for` loop. There is **no** f-string, `str()`, `format`, `%`, logging or `Path` use of a member.
- Indirect formatting: `_CACHE_RECEIPT_FIELDS` is compared only with `!=` (`incremental_compiler.py:85`). `compiler_receipt.delta` sorts submap keys, not cache keys. The helpers that take a member as `key` only call `cache.get(key)`. So no log line, path or receipt text changes.

## Tests
- Focused set: `test_old_compiler_pickles`, `test_compiler_receipt_native`, `test_incremental_compiler_native`, `test_gettext_identity_native`, `test_touch_recovery_native` and `test_architecture` → **131 passed**, 21 subtests.
- pyflakes is clean and `git diff --check` is clean.
- **Old-base control:** I applied the new test alone to the base. It fails at `:49`: `('version', …, 'version') != (<CacheKey.VERSION: 'version'>, …, 'CacheKey.VERSION')`. This agrees with the author's NC1.

## Findings
| ID | Class | Where | Finding |
|---|---|---|---|
| C5ih-N1 | non-blocking | `tools/translations/compiler_keys.py:57` | E501 (125 > 120). The base file is clean at 120 columns. Re-wrap the docstring line. |
| C5ih-N2 | non-blocking (coverage) | `tests/translations/test_old_compiler_pickles.py` | The new test checks spelling and hashing, but no fixture contains a **member-keyed** legacy cache. That is the real compatibility case: caches written between 1a0b50593 and b78a2c8f8. My `pkg.pkl` control shows it loads, but nothing pins it. Suggest adding a member-keyed fixture written by `b78a2c8f8~1` (generator next to the 94efaefa3 one), asserting that `_read_cache(allow_legacy=True)` equals the plain fixture. Its negative control would be dropping the `CacheKey` re-export from `smart_mo_compile`. |
| C5ih-N3 | note (recovery dependency) | `tools/translations/smart_mo_compile.py:277-280` ("CacheKey moved to compiler_keys…; it stays importable"), and the `compiler_keys` module docstring | Legacy member-keyed caches unpickle through `translations.smart_mo_compile.CacheKey`, so that re-export is a load path for old caches, not dead code. An "unused import" clean-up would turn those caches into a silent full rebuild, which is fail-safe but costly. The `compiler_keys` docstring ("a pickle never references a class of this module") is true for current writers only. Worth one sentence stating that old caches reference `smart_mo_compile.CacheKey`. This predates the patch and is unchanged by it. |
