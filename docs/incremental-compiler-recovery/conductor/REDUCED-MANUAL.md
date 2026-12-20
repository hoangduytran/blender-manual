# Reduced Manual test environment (blender-manual-test)

Status: in use from Checkpoint 2 close-out (17 Dec 2026). Policy (Hoang, 17 Dec): unit fixtures for
algorithms and fault injection; the Reduced Manual for routine integration, recovery, retention and
soak; the Full Manual only for corpus-dependent performance and major acceptance. Reduced Manual
results never certify Full Manual latency.

## Location and layout

`/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test` — a different volume
from `$BLENDER_DOC_EN` (device 16777266 vs 16777244).

| Path | Content |
| --- | --- |
| `config.py` | `TEST_MODE = True`, `TEST_DATA_DIR = "tests/manual"`, `TEST_SOURCE_DIRS = ("addons",)`, `TEST_BUILD_DIR = "build/tests"`, `TEST_LOCALE_DIR = "tests/locale"` (read by `tools/common/build_config.py` with `ast`, never executed) |
| `Makefile`, `tools/`, `build_files/`, `pyproject.toml`, `requirements.txt` | byte copies of `$BLENDER_DOC_EN` (checked with `diff -r`) |
| `tests/manual/` | the 19 `addons/` documents, 31 supporting documents (direct `:doc:`/`:ref:` targets, `copyright`, `versions`, `glossary/index`), a generated `index.rst`, `conf.py` (identical to production), 168 images |
| `tests/locale/{vi,fr}/` | complete independent copies of the catalogues (no links): vi 48,406 messages, 19,621,618 bytes, sha256 `9e4533ba…`; fr 45,246 messages, 18,364,102 bytes, sha256 `188190c5…` (from the Full Manual benchmark fixture: production has no French catalogue) |
| `build/tests/{en,vi,fr,shared}` | build root: shared resources, doctrees, MO shards, receipts |
| `fixture_manifest.json` | source commit, selection, pruned toctree entries, out-of-scope references, catalogue checksums and counts |
| `sync_from_production.py` | runs `tools/reduced_manual/fixture.py sync` |

`TEST_BUILD_DIR` is `build/tests` (output under `build/tests/{en,vi,fr}` as instructed), not the
resolver's default `tests/build`; the project's `config.py` sets it.

## Production code paths

One resolver: `build_config.project_layout()` returns production (`manual/`, `locale/`, `build`) unless
`TEST_MODE` is set in the project's `config.py` or `BF_TEST_MODE=1`; snapshots carry `test_mode` only
when on, so production snapshots are byte-identical. `conf.py` finds the project root from its own
path, so its production values are unchanged (79 values compared). The watcher, resource preparation,
Sphinx UI catalogue and managed build-root checks take the source and catalogue roots from the layout.
A nested build root is accepted only in test mode and never inside a source, catalogue or tool tree.

## Fixture rules (`tools/reduced_manual/fixture.py`)

- `prepare` refuses a target inside production or a non-empty directory it did not prepare.
- `sync` copies a file only when its bytes differ (keeping the production mtime), so unchanged files
  keep warm caches valid; it never touches `tests/locale`; files gone from production are moved to
  `.sync-removed/<time>/`, never deleted.
- Supporting documents (never the selected `addons/` documents) lose toctree entries naming documents
  outside the Reduced Manual: Sphinx marks a document whose toctree names a missing document "reread
  always", which disables LiveHTML's tracked-document path for the whole project. Four documents,
  recorded in the manifest.
- Catalogues are neither filtered nor regenerated.

## Measured (17 Dec 2026, Sphinx 9.1.0, Python 3.14.10)

| | Reduced Manual | Full Manual |
| --- | --- | --- |
| RST documents | 51 | 2,451 |
| Cold en/vi/fr build | 22.0 s | 839.5 s (soak fixture normalization) |
| Unchanged warm build | 0.14 s (stages skipped) | 0.59 s |
| Build root | 178 MB | about 5 GB |
| `environment.pickle` en / vi / fr | 6.1 / 5.8 / 5.7 MB | 23.2 / 19.6 / 16.7 MB |
| Pages per language | 54 | — |
| LiveHTML startup | 3.8 s | 23–109 s |

Warnings on a cold build: 838, all from supporting documents and the glossary (unresolved references
to pages outside the reduced set); none from `addons/`. Warnings are not suppressed.

Shared resources (cold build): `shared/_images` 168 files, `shared/_static` 39 files; `en/_images`
empty (English pages reference `../../shared/_images/` directly); `vi` and `fr` each 168 image links
and 39 static links plus 9 language-generated static files; no duplicated physical copies.

## Known differences that make it unrepresentative

1. **Unresolved source references** (finding P17, fixed): 63,673 catalogue references name pages
   outside the reduced set. They used to be stored in every receipt (9.9 MB); since `5d65532cc` they
   live in one content-addressed record beside it, classified against `tests/full_source_inventory.json`
   (the fixture writes it), and are reused without I/O within a process. Durable receipt step 27.6 ms;
   single MIHR saves vi 483 / fr 478 ms.
2. **French catalogue locations are stale for 5 pages** (it was extracted against older RST):
   node_wrangler 151/166 reference sets, scene_gltf2 287/306, vr_scene_inspection 94/107,
   rigify/metarigs 12/65, rigify/rig_types/spines 16/34. MIHR's synchronized Find check correctly
   refuses saves on those pages; soak workloads use `addons/rigify/bone_positioning`.
3. Workloads must come from MIHR's own stored occurrence table (`tests/conductor/reduced_workloads.py
   --baseline`, or `marker_workloads.py`). Since CP8 C3f that table is bound by markers (the paragraph
   table and `BF_LIVEHTML_MIHR_MARKERS` are retired; older evidence that exports the variable used the
   same marker path).

Native-fallback attribution, run by run: `~/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/native-fallback-attribution.md`.

## Adding real documents (`--add-document`)

`fixture.py prepare|sync --add-document DOC` adds one Manual document, with the same direct-dependency
closure as the selected subtrees; the manifest keeps the list, so later syncs keep them. Used in CP-2 for
the shared-message case: `modeling/curves/selecting` and `modeling/curves_new/selecting` (3 shared plain
sentences; +3 supporting documents, +16 images). Catalogues are never touched.

## Conventional-build oracle

`tests/conductor/oracle_check.py CHECKOUT BENCH OUT --page A,B --workloads W.json` saves through LiveHTML
(the last save is MIHR), then builds the same sources and edited catalogues with the project's ordinary
build into `build/oracle` and compares each page's article HTML byte for byte and its doctree. It
restores the catalogues in `cleanup()`.
