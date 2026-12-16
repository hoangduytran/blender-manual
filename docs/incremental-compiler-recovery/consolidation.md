# Revision 2.1 · Managed Manual layout

The standard Manual layout stays in place. `manual/`, `locale/`, and `build_files/` keep the same roles. `Makefile` continues to call `tools/launcher.py`, and `tools/serve_docs.py` remains the HTTP entry point. `make.bat` keeps the native Windows Sphinx targets. The managed resource and LiveHTML commands rely on Unix file locks.

| Package | Responsibility |
| --- | --- |
| `tools/resources/` | English-first image, static and generated resources, plus their ownership and validation |
| `tools/livehtml/` | Watch events, source inventory, coordinated serving, browser fragment delivery and maintenance |
| `tools/incremental_build/` | Warm-build verification, tracked documents, and document removal |
| `tools/search/` | Heading cache, resident regex Find and the native index |
| `tools/translations/` | Gettext identity, MO shards, MIHR, durable receipts and recovery |

The historical preview commands have their own modules in the resources package. They retain their marker and ownership checks for old experiment roots. Current managed commands share the current resource producer, validation, and document paths. The Sphinx extension names serialized by old environments resolve through three small compatibility modules. Existing flags, output routes, cache filenames, locks and receipt schemas stay compatible.

The native document comparer and read profiler now follow the relocated functions. Corresponding tests live under `tests/resources/`, `tests/livehtml/`, `tests/incremental/`, `tests/search/` and `tests/translations/`.

## Disposable benchmark runs

Use a separate checkout and a marked managed build root. Set `BLENDER_DOC_EN` to that checkout and `CHROME_DOWNLOADS` to the parent for reports. The warm benchmark creates a private, uniquely named report directory for each run. Its cleanup restores only files whose expected fixture identity still matches and stops only the watcher it started. Keep the evidence directory for diagnosis if restoration reports a conflict. [Warm benchmark instructions](../../tests/README-warm-benchmark.md)

## Rollback

Keep the catalogs, shared resources, compiler receipts, environments, and the managed build directory together. Switch a disposable checkout back to `84bc86178` and run the regular managed build on the same root. A source-only rollback patch can also be checked and reversed in a clean checkout. Keep compatibility markers in place. Never combine independent Sphinx environments when recovering an experimental root.
