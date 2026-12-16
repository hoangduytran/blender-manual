# Blender Manual incremental multilingual builds

The feature branch provides an opt-in shared build rooted at
`build-resource-preview-independent` by default. Managed commands also accept
`--build-root` or `BUILDDIR` for a dedicated directory directly beneath the
checkout. The launcher uses the owner marker and publication locks and
supports checkouts and source archives with or without Git metadata.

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

A catalog-only watcher render uses the prepared resource receipts. It checks
shared static metadata and validates images referenced by pages as it renders
them. The watcher owns freshness for assets under `manual/images` during this
render. Sphinx still checks ordinary source dependencies. Image dimensions
come from the prepared geometry record when the file signature matches.
Startup, source or asset events and unavailable override receipts use the
broader reconciliation path.

The search index reuses the compiler's parsed data and a section-heading cache.
It publishes replacement output atomically, verifies the PO source generation
and stores an independent acknowledgement. A missing or changed published file
forces verification or regeneration on the next applicable invocation.

## Operation

Run from the feature checkout with the same Python environment used for the
native tests.

```bash
cd "$BLENDER_DOC_EN" || exit 1
BF_MANAGED_BUILD=1 python tools/launcher.py build --build-root build-managed --langs en,vi --local
BF_SHARED_STAGE5D=1 python tools/launcher.py resources --lang vi --local
BF_SHARED_STAGE5D=1 python tools/launcher.py build --langs en,vi --local
BF_SHARED_STAGE6=1 python tools/launcher.py livehtml --lang vi --local
BF_SHARED_STAGE6=1 python tools/launcher.py liveall --langs en,vi --local
BF_SHARED_STAGE6=1 python tools/launcher.py stop
```

Use `build` for one-shot HTML and search output, `livehtml` for one language,
and `liveall` for the selected languages. Start one live command per checkout.
`--port` selects the local HTTP port, `--no-open` suppresses browser launch and
`--jobs` sets Sphinx parallelism. `--local` disables online intersphinx refresh
and enables verified warm startup. `BF_MANAGED_BUILD=1` selects the managed
producer for one-shot and live commands. The old `BF_SHARED_STAGE5D` and
`BF_SHARED_STAGE6` flags remain available. Live mode requires
`BF_NO_TOUCH_RST=1`, which is the default.

For a staged rollout, build into a new sibling output such as `build-managed`
and keep the regular `build` intact. Use the same explicit root for `stop`.
To return to the previous workflow, stop the managed watcher and use the
legacy launcher with its original root. An existing unmarked tree is refused
even if named `build`. A fresh `build` can be explicitly selected with
`BF_MANAGED_BUILD=1`; the ordinary launcher refuses to publish into it once
claimed. Existing legacy output requires a separately verified migration.

Place language overrides in `locale/<lang>/_images/` (or the historical
`images/` spelling) and `locale/<lang>/_static/`. Use one image spelling per
relative name and keep image overrides flat. Removing an override restores
the shared link. Generated assets such as `documentation_options.js` and
`pygments.css` stay in the owning language's output.

The managed root contains `shared/_images`, `shared/_static` and one HTML
directory per language. Under that same root, `.doctrees/<lang>` holds Sphinx
state, `.i18n_shards/locale/<lang>/LC_MESSAGES` holds document MO shards, and
`.translation_cache` holds compiler state and pending generations. Resource
manifests and warm-start receipts are stored beside those directories.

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

### Utility entry points

From the checkout root, use `python tools/launcher.py` for managed commands
and `python tools/serve_docs.py` for the HTTP server. These entry points
resolve imports from the checkout. For a relocated standalone utility, put
`tools` on Python's import path and run the packaged module.

```bash
PYTHONPATH="$PWD/tools${PYTHONPATH:+:$PYTHONPATH}" python -m resources.sphinx_static_assets --help
```

| Modules under `resources` | Use |
| --- | --- |
| `images`, `static_assets`, `generated_assets`, `legacy_preparation`, `legacy_acceptance` | Historical preview and acceptance utilities. Each accepts `--help` and checks the required checkout branch before writing. |
| `prepared_tree`, `sphinx_static_assets` | Standalone preparation utilities. Use a disposable checkout because these commands select their default output root. Use `launcher.py resources --build-root <root>` to select an explicit managed output root. |
| `direct_urls`, `sphinx_guard`, `sphinx_static_guard` | Historical standalone probes. These take no options and require the historical feature branch and its preview fixtures. |

Use the module forms in maintenance commands. The old top-level script
paths for the relocated utilities have retired. The three historical Sphinx
extension import names still resolve for existing environments.

### Test discovery

Use pytest for the relocated resource, LiveHTML, incremental and translation
tests. Pytest collects both the existing `unittest.TestCase` classes and the
plain pytest functions. The old stage-numbered `unittest discover` globs
collect zero tests after relocation.

```bash
python -m pytest --collect-only -q tests
python -m pytest -q tests
```

Use an isolated checkout with its own build root for a cold acceptance run and
for tests that edit a PO, source file or image override. Keep the original
catalog, build output and compiler receipts in the development checkout for
normal work.

Run the opt-in native English Makefile matrix in a disposable checkout.
It performs the cold build, an identical rerun, one reversible RST edit and
a rerun with `BF_CHECK_REPEATABLE=0`.

```bash
BLENDER_MANUAL_BUILD_TESTS=1 python -m pytest -q -s tests/build_config/test_incremental_matrix.py
```

### Windows

`make.bat` retains the native Sphinx targets. The managed resource and
LiveHTML commands use Unix file locks. This qualification covers macOS
and contains no native Windows run.

## Verify the managed acceptance criteria

Use `--local` with the same Python environment for the cold and warm
comparisons. Managed resource preparation creates the Vietnamese per-file
links on the first build. The English renderer uses the shared physical
paths. A managed `html --lang vi` consumes the published English assets and
rejects a missing or stale shared inventory.

A verified local warm build or watcher startup reuses its completed output.
It checks metadata for sources, tool inputs, declared external dependencies
and generated artifacts. A mismatch falls back to native incremental
freshness checks. Online startups continue to ask Sphinx to check their
dependencies. An active watcher waits for filesystem events.

Run the real Manual matrix against a disposable checkout containing the
Vietnamese catalog and a successful managed English and Vietnamese build.

```bash
touch "$ISOLATED_MANUAL/.manual-acceptance-fixture"
python tests/manual_shared_acceptance.py "$ISOLATED_MANUAL" full > manual-acceptance.jsonl
```

The JSON Lines trace records actual builds and output mutations alongside
expected document scope. It exercises an interruption of the isolated
Sphinx process and starts a new watcher to verify recovery with the same PO.

For filesystem read counts, enable the Python audit hooks in the same disposable
checkout. The `reads` suite covers a page without images, Node Wrangler and a
formatting-only catalog edit. Use a separate run without the hooks for timing.

```bash
BF_READ_AUDIT_LOG="$PWD/read-processes.jsonl" \
  PYTHONPATH="$PWD/tests/manual_read_audit${PYTHONPATH:+:$PYTHONPATH}" \
  python tests/manual_shared_acceptance.py "$ISOLATED_MANUAL" reads > read-cases.jsonl
```

The process log records resource directory enumeration, metadata checks,
content opens and hashing, geometry calls, and PO and RST parsing. Pair
the process rows with the monotonic timestamps from the scenario log. The
scenario log also records symlink replacements and other output changes.
Run the `resources` suite with `BF_READ_AUDIT_BATCHES=1` to get per-event
watcher records. Rows with scope `watcher_batch` are subsets of the watcher's
process totals.

### Remaining measured I/O

Same-geometry resource edits can publish a replacement without invoking
Sphinx. Native modification events for existing shared images use their
published ownership records and update only the affected physical files.
Additions, removals, replaced inodes, static or override events, and uncertain
receipts still use broad reconciliation. The watcher reconciles on startup
when its verified build receipt is stale. An event the OS never reports
cannot be detected during an idle session.
Genuine document renders still read static assets for templates and URL
checksums. A formatting-only catalog edit still parses the catalog once.
Verified startup scans metadata, and a return to one-shot mode after live
edits can run native freshness checks and refresh auxiliary outputs.

### Sphinx and theme compatibility

Native acceptance used Sphinx 9.1.0, Furo 2025.12.19 and watchfiles 1.2.0 on
macOS. Sphinx events register the build guards, page URL changes and
post-processing, while the HTML builder has no event that cancels only its
native image and static copies. The managed guard therefore replaces those
copy methods and validates the prepared output. It uses the asset-list and
dependency hooks only for watcher-owned images during PO rendering.
Ordinary source dependency checks still run. Doctree and HTML write proofs
remain tied to the rendering generation.

Furo's stylesheet callback runs after HTML generation. The managed build
requires the expected callback registration before disconnecting it, and
the static worker uses Furo's stylesheet functions in isolated output.
A missing private method or unexpected callback fails the managed build.
Re-run the resource, PO and recovery suites when changing Sphinx or Furo.

Translated renders run in their own process group. The launcher stops that
group after a render error so worker processes cannot keep writing HTML,
doctrees or proof markers after the parent has exited. On restart, the
compiler receipt still carries pending documents until a successful render
has been verified.

### Reacceptance measurements

The managed cold run populated 3,261 shared images and 38 shared static
files. English referenced those files directly and Vietnamese consumed 3,299
per-file links. Sphinx took 419.23 seconds for English and 459.25 seconds for
Vietnamese. The complete managed run took 902.00 seconds, including resources
and search publication. The stock English and Vietnamese launcher runs took
437.20 and 462.44 seconds respectively.

The next verified managed build took 0.46 seconds. A verified Vietnamese-only
build took 0.49 seconds. A warm live restart reached HTTP in 2.32 seconds
without invoking Sphinx or the compiler, replacing links, or writing asset,
HTML, doctree or index outputs.

A timestamp-preserving Vietnamese edit to the independent copyright page
changed one MO shard, parsed one RST document and rendered one document page
out of 2,451. Sphinx also published three auxiliary HTML pages, and the
Vietnamese search index refreshed. All shared resources and links retained
their identities. A separate Node Wrangler edit also rendered its parent
navigation page. The interruption replay recovered that Node Wrangler change
from its pending generation after a watcher restart.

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
