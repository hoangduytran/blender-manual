# Blender Manual incremental multilingual builds

The feature branch provides an opt-in shared build rooted at
`build-resource-preview-independent`. The launcher verifies the owner marker
and keeps the regular `build` tree outside the shared coordinator.

## Resource ownership

The English configuration produces the shared image and static asset tree.
Per-language overrides continue to take precedence. The coordinator prepares
resources before document builds and holds the shared publication lock during
Sphinx work. Image geometry changes use the recorded document references.
Resource preparation runs independently of RST parsing and HTML generation.

## Translation compilation and rendering

The compiler compares effective gettext messages using source text, context and
plural identity. Its per-language receipt records a generation and the affected
documents before changing MO shards. Pending documents remain eligible for
rendering on subsequent invocations, including an unchanged-catalog cache hit.

Sphinx reads pending documents while holding the language lock. Its transient
proof records completed HTML output per document. The parent acknowledges only
those proofs after a successful process exit. The generation check allows a
newer invalidation to survive an older acknowledgement. Missing or damaged
state is reconciled from the compiler inputs and outputs.

## Live events and search

The watch coordinator forwards concrete RST source paths alongside Sphinx's
normal dependency discovery. A catalog-only change uses the pending receipt to
decide whether to invoke Sphinx. Translation processing does not touch RST.

The search index reuses the compiler's parsed data and a section-heading cache.
It publishes replacement output atomically, verifies the PO source generation
and stores an independent acknowledgement. A missing or changed published file
forces verification or regeneration on the next applicable invocation.

## Operation

Run from the feature checkout with the same Python environment used for the
native tests.

```bash
cd "$BLENDER_DOC_EN" || exit 1
BF_SHARED_STAGE6=1 python tools/launcher.py liveall --langs en,vi --local
BF_SHARED_STAGE6=1 python tools/launcher.py stop
```

Restart the same command after an interruption to reconcile pending work.
Preserve the resource directory and its receipt files for diagnosis. Use the
regular launcher without the opt-in flag to return to the existing build tree.

## Included fragments and image metadata

Sphinx records which documents depend on included source fragments. The
compiler uses these owners when a PO reference names a fragment. A cold
standalone translated build discovers standard include directives before the
first Sphinx dependency report exists. When migrating older caches, a pending
domain can be retired after a successful build establishes that Sphinx has no
such document and no output remains.

One-shot and live modes use the same Sphinx extensions in the managed build.
The image geometry cache stores numeric DPI independently of Pillow's
in-memory representation. Cached geometry prevents repeated header reads.
HTTP asset requests use conditional weak ETags. A shared resource edit can
advance both locale reload tokens. An override advances the owning locale's
token.

On a warm run, the search index acknowledgement matches the compiler input,
the effective heading map and the published file. A startup heading
reconciliation can reuse that index when these inputs agree. Sphinx itself
still performs its native startup freshness checks, including checks for
dependencies outside the direct document list.

## Development and testing

The shared resource launcher is an opt-in path on the feature branch.
Use `BF_SHARED_STAGE5D=1` for a managed one-shot build and
`BF_SHARED_STAGE6=1` for the live coordinator.

```bash
python -m unittest discover -s tests -p 'test_shared_*_preview.py'
python -m unittest discover -s tests/translations -p 'test_stage7b_*_native.py'
```

Use an isolated checkout with its own build root for a cold acceptance run and
for tests that edit a PO, source file or image override. Keep the original
catalog, build output and compiler receipts in the development checkout for
normal work.

## Native Manual acceptance

The macOS trial ran Sphinx 9.1.0 with four jobs in an isolated checkout of the
English and Vietnamese Manual.

| Scenario | Time | Observed changes |
| --- | ---: | --- |
| Cold baseline | 849.39 s | 4,908 HTML files and 4,902 doctrees across both languages |
| Warm managed build | 11.62 s | Sphinx reported zero outdated document targets |
| Warm live startup | 10.61 s | Zero document doctree or MO writes and no Vietnamese search-index publication |
| One Vietnamese PO edit | 7.63 s to HTTP | One MO shard and one doctree; English reload token unchanged |
| Nonsemantic PO edit | 3.31 s | Zero HTML, doctree, shard or search-index writes |
| One RST edit | 9.86 s to HTTP | One doctree per language and dependency-related HTML |
| Vietnamese CSS override | 0.77 s to HTTP | One CSS link and no HTML, doctree or MO writes |

The cold baseline preceded the final cache and resource fixes. It supplied the
existing caches for the live migration. Warm Sphinx invocation still emits
auxiliary pages such as the general index, search page and 404 page. The English
search index is generated by Sphinx. The final live trial verified HTTP 304
validation, all 16 owner shards for the masking fragment, and an empty pending
queue on startup. Eight watcher batches completed successfully.
