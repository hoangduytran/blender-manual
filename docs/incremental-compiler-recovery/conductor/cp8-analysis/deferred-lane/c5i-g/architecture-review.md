# Architecture review: CP8 C5i-g (base: 0e105b8bc + c5j-a2, tree f0e23b12)

- Item: collision table row C5i-g: remove the `S = EnglishStage` alias in `translations/mihr_english.py`. Gated on
  M4's file list; M4 has landed, so it no longer crosses an active M-item.
- Files: tools/translations/mihr_english.py; tests/translations/test_mihr_english.py (a durability source pin
  matches the page-sync line by its text); tests/architecture/test_architecture.py (RETIRED_SYMBOLS).
- Owner: `translations.mihr_keys.EnglishStage` (a StrEnum, closed set: LN-1, stays an enum). The module names it
  directly; no new alias, wrapper or import edge.
- Behaviour, persisted formats, locks, durability order: unchanged (same members, same values, same statements).
- Stacked on c5j-a2 because both raise RETIRED_SYMBOLS_FLOOR (104 -> 105). Conductor accepted the stacking.
