# Revision 2.1 · Managed Manual layout

The standard Manual layout stays in place. `manual/`, `locale/`, and `build_files/` keep the same roles. `Makefile` continues to call `tools/launcher.py`, and `tools/serve_docs.py` remains the HTTP entry point. `make.bat` keeps the native Windows Sphinx targets. The managed resource and LiveHTML commands rely on Unix file locks and were qualified on macOS. [Utility and test commands](../../tools/INCREMENTAL_MANUAL.md#development-and-testing)

| Package | Responsibility |
| --- | --- |
| `tools/resources/` | English-first image, static and generated resources, plus their ownership and validation |
| `tools/livehtml/` | Watch events, source inventory, coordinated serving, browser fragment delivery and maintenance |
| `tools/incremental_build/` | Warm-build verification, tracked documents, and document removal |
| `tools/search/` | Heading cache, resident regex Find and the native index |
| `tools/translations/` | Gettext identity, MO shards, MIHR, durable receipts and recovery |

The historical preview commands have their own modules in the resources package. They retain their marker and ownership checks for old experiment roots. Current managed commands share the current resource producer, validation, and document paths. The Sphinx extension names serialized by old environments resolve through three small compatibility modules. Existing flags, output routes, cache filenames, locks and receipt schemas stay compatible.

The native document comparer and read profiler now follow the relocated functions. Corresponding tests live under `tests/resources/`, `tests/livehtml/`, `tests/incremental/`, `tests/search/` and `tests/translations/`.

## Compatibility qualification

The two previously documented `unittest discover` patterns collected zero
tests after relocation. The supported pytest command collected 492 tests,
including 271 in the relocated resource, LiveHTML, incremental and
translation groups. The launcher and HTTP server still accept their
top-level script commands. All ten standalone resource module entry
points reached their help output or historical branch guard. A real
`python -m resources.sphinx_static_assets --languages en` run prepared
English assets in a disposable checkout and reported zero Sphinx document
builds.

The opt-in cold English `make html-direct` test passed in a disposable
checkout on macOS. It completed the fresh build in 247 s, an identical
rerun in 5 s, a single RST edit in 6 s, and the
`BF_CHECK_REPEATABLE=0` rerun in 4 s. The identical and toggle runs
required zero outdated source targets, and the edit affected exactly
one source target. The fixture restored the RST bytes after the test.
The translated native REPEAT output is now `repeatable.po` alone,
derived from the records in Sphinx's environment and in each MIHR
environment commit as JSON. The gzip pickle (`repeatable.pkl.gz`) was
retired on 2026-12-19 (commit 32710d5d; `conductor/REPEAT-JSON.md`).

## Disposable benchmark runs

Use a separate checkout and a marked managed build root. Set `BLENDER_DOC_EN` to that checkout and `CHROME_DOWNLOADS` to the parent for reports. The warm benchmark creates a private, uniquely named report directory for each run. Its cleanup restores only files whose expected fixture identity still matches and stops only the watcher it started. Keep the evidence directory for diagnosis if restoration reports a conflict. [Warm benchmark instructions](../../tests/README-warm-benchmark.md)

## Rollback

Keep the catalogs, shared resources, compiler receipts, environments, and the managed build directory together. Switch a disposable checkout back to `84bc86178` and run the regular managed build on the same root. A source-only rollback patch can also be checked and reversed in a clean checkout. Keep compatibility markers in place. Never combine independent Sphinx environments when recovering an experimental root.
