# Architecture review: CP8 C5j Group A retirement (base 0e105b8bc; code fe364f92b, after M4)

- Owner decision 13:25 (Option 1), conditions 4, 5 and 8: retire the three Group A forwarders
  (`smart_mo_compile._msgid_of`, `_msgstr_of`, `_is_effective_translation`) after verifying direct, indirect,
  dynamic and string consumers; verify sitecustomize patch targets; no wrapper, alias or abstraction.
- Files: tools/translations/smart_mo_compile.py, tools/translations/incremental_compiler.py,
  tests/translations/test_gettext_identity_native.py, tests/architecture/test_architecture.py,
  tests/architecture/test_profile_patch_targets.py (new), C5J-PRIVATE-API-EXCEPTIONS.md. M4 has landed, so
  incremental_compiler.py no longer crosses an active M-item.
- Ownership: `common.semantic_identity` already owns `message_key`, `message_value` and `effective_translation`
  (public). Callers call it directly; the forwarders bundled only the attribute access. No new name or module.
- Import graph: incremental_compiler already imported `common.semantic_identity` (`message_key`,
  `semantic_digest`); two names join that import. No new edge.
- Behaviour: each call computes the same value through the same function. The profilers time `_hash_catalog`,
  `_index_messages_by_id` and `semantic_digest`; the inlined calls run inside those, one Python frame fewer each.
- Persisted formats, locks, receipts, recovery, durability: unchanged.
- Collections: PRIVATE_BASELINE 21 -> 18 (CEILINGS, PRIVATE_BASELINE_DECIDED), RETIRED_SYMBOLS +3 qualified
  entries (floor 101 -> 104).
