# Warm Blender Manual HTTP benchmark

The harness measures source-save to first correct HTTP response independently
from source-save to full watcher-batch completion. It uses the full warm multilingual managed build under `$BLENDER_DOC_EN/build-managed`, the
project's existing launcher and acceptance metrics, and the active Python
environment. Tests run sequentially. The default is three repetitions of each
edit and restoration, plus one warm build, one warm startup and an idle window.

## Run the executable ZIP

Export `BLENDER_DOC_EN` and `CHROME_DOWNLOADS`, and activate the same Python
environment used to create the warm build. The shell wrapper uses `python3`
or the executable in `PYTHON`.

```bash
benchmark_dir="$(mktemp -d)"
unzip "$CHROME_DOWNLOADS/blender-manual-warm-benchmark.zip" -d "$benchmark_dir"
cd "$benchmark_dir/blender-manual-warm-benchmark" || exit 1
bash run.sh
```

For a shorter timing run use `bash run.sh --repeats 1 --idle 15`.
To run the safety checks without touching the Manual, use
`${PYTHON:-python3} -m unittest -v test_manual_warm_benchmark.py` from the
extracted directory.

The preflight verifies the managed marker, the English and Vietnamese doctree
inventories, and the launcher's warm receipt under `--local --jobs auto`.
It declines a live session already holding the output lock because benchmark
cases need a clean batch log and exclusive control of their edits. Stop a
running managed session yourself before running the benchmark. A receipt
mismatch stops before launching Sphinx or saving source changes.

## Run separate I/O measurements

Repeat the existing managed one-shot build using the same interpreter and build
options if the warm receipt needs reconciliation after the timing run. Preserve
all caches and do not pass Sphinx options that force a rebuild. Then run a
separate, usually single-repetition, instrumented pass.

```bash
cd "$BLENDER_DOC_EN" || exit 1
BF_MANAGED_BUILD=1 "${PYTHON:-python3}" tools/launcher.py build \
    --build-root build-managed --langs en,vi --jobs auto --local
cd "$benchmark_dir/blender-manual-warm-benchmark" || exit 1
bash run.sh --audit --repeats 1 --idle 15
```

Use `--langs en,vi,fr` when the checkout has a French catalogue. The benchmark checks
each selected language's Object Align translation, the affected document and MO scope,
and the published search results. It times the reload endpoint separately from page
availability. Run `--source-only` to compare the shared RST edit without other scenarios.

## Time the subsecond target

Use a disposable, warm, full Manual checkout. In the project Python environment, run
the benchmark from the checkout root with `BLENDER_DOC_EN` and `CHROME_DOWNLOADS` set.

```bash
python3 -B tests/manual_warm_benchmark.py --build-root author-preview \
    --langs en,vi,fr --po-only --repeats 25 --poll-ms 10
```

This schedules 100 saves across two languages. Each save is an edit or exact restoration.
Timing starts after writing the PO and ends at receipt of a complete verified HTTP response.
A stable output file version and the expected visible translation are required. The probe
verifies the output scope against the original Sphinx toctree dependencies. The report
shows minimum, median, nearest-rank P95 and maximum. Failed or missing saves cannot pass.
The reload endpoint, search results and batch acknowledgement have separate timestamps.

Use `--po-supplemental --repeats 1` for an independent document and a translation shared by
two pages. Add `--phase-profile` in a separate, short run to time selected CPython call
boundaries. Save-to-watcher delivery includes native event detection and debounce. The
phase profile requires CPython 3.12 or later and has instrumentation overhead.

## Opt into the prewarmed renderer

Set `BF_LIVEHTML_FAST=1` when starting a managed, local LiveHTML session on an
already marked build root. Opt-in runs retain the conventional compiler and Sphinx
commands for ineligible changes and recovery. The worker checks its interpreter,
Sphinx version and warm configuration before using its preinitialized state.

```sh
BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_FAST=1 \
    make local liveall BUILDDIR=author-preview BF_LANGS=en,vi,fr
```

Use `--fast-livehtml` on the benchmark command to time this mode. A run without
that flag uses the conventional baseline. Per-save results count successful
prewarmed renders and record render acknowledgement and deferred cache persistence
separately. Use `--po-burst --repeats 3` to save the restoration as soon as each
edited page appears while the earlier generation's maintenance may still be active.

The audit records Python filesystem calls and parser entries, and timestamps
watcher dispatch and compiler, resources, Sphinx and search phases. Phase times
include audit overhead. Per-batch CPU seconds describe the watcher and its
completed children, and peak RSS is a cumulative high-water mark. These
observations do not measure disk traffic or OS page-cache activity. Ordinary
timing runs have no Python profiling. Successful HTTP responses are sampled at
roughly 100 ms plus request duration. Near-simultaneous edit and batch events
can therefore have the same observation time.

## Outputs and recovery

The report is `$CHROME_DOWNLOADS/BLENDER-WARM-BENCHMARK-YYYYMMDD-HHMMSS.md`.
A same-named directory retains JSON Lines results, watcher output, original
source bytes and metadata, and the audit trace when requested. A non-zero run
status means at least one assertion or cleanup check failed. Cases with a
non-unique PO entry are marked skipped. Startup and idle results are reported
separately. A formatting-only save has no changed HTTP content to time.

The benchmark creates an orphan RST page, leaving existing navigation sources
alone. It verifies the published page, doctrees, and their removal, and checks
the search indexes for stale document entries. If Sphinx leaves a stale
benchmark page or doctree, cleanup can quarantine the exact artifact created
by the benchmark when its identity still matches. It records the original
removal failure even when quarantine succeeds. It never removes pre-existing
generated files.

The source guard compares the last written file identity and bytes before each
restoration. A conflicting edit leaves the current source and its backup for
inspection. Hitting Ctrl-C or sending SIGTERM invokes cleanup and stops only
the benchmark's own watcher. A forcible kill can bypass cleanup. In that case,
inspect the retained backups before restoring a source file. The benchmark
does not reset timestamps or commit changes.

## Qualify MIHR durable render acknowledgement

Use an isolated full Manual checkout and its own managed build root. See
`tests/project_files/mihr-production-design.md` for the local design record.
`BF_LIVEHTML_MIHR=1` enables this checkpoint on the managed LiveHTML watcher.
Use the same environment and build root for the warm preflight and the HTTP run.

```bash
cd "$BLENDER_DOC_EN" || exit 1
export BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1
python3 -B tools/launcher.py build --build-root author-preview \
    --langs en,vi,fr --jobs auto --local
BF_LIVEHTML_MIHR=1 python3 -B tests/manual_warm_benchmark.py \
    --build-root author-preview --langs en,vi,fr --fast-livehtml \
    --po-only --repeats 1 --poll-ms 10
```

The checkpoint uses native Sphinx for an existing page with one pending
generation. The compiler records the published MO version in its existing
receipt. The renderer proves that Sphinx consumed that shard, wrote the page
and any dependent pages it selected, and synchronized the new translated
doctree and environment. The coordinator compares the proof and current
ticket under the language lock before clearing pending rendering. A failed
proof keeps the ticket pending. Native recovery may retry once after it has
reestablished the dependency set. Search keeps its separate acknowledgement.

Check the watcher log for one `MIHR durable document state acknowledged` line
per edit or restoration. The HTTP response can arrive earlier. Keep timing
HTTP, acknowledgement and search separately. This checkpoint uses native
full-document rendering and the browser's existing JavaScript REPEAT pills.
Fragment and subtree rendering, occurrence selection, and DOM patches are
subsequent integration checkpoints.

## Compare a safe MIHR paragraph with native rendering

Run this from a disposable full Manual checkout with a warm `author-preview`
root. Keep the normal durable gate enabled in both runs. The fragment option
adds early publication for one plain-text paragraph. Its first eligible
native render records the paragraph and page versions so the next save can
use them. Later saves fall back to native rendering if the identity, source,
cached outputs, or compiler generation differs.

```bash
export BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1
for fragment in 0 1; do
    python3 -B tools/launcher.py build --build-root author-preview \
        --langs en,vi,fr --jobs auto --local || break
    BF_LIVEHTML_MIHR_FRAGMENT="$fragment" python3 -B tests/manual_warm_benchmark.py \
        --build-root author-preview --langs en,vi,fr --fast-livehtml \
        --mihr-paragraph --repeats 5 --poll-ms 10 || break
done
```

Compare the same edit and exact restoration from trial 2 onward. Check the
watcher log for `MIHR fragment published` and
`MIHR native page matches published fragment`. The JSON results contain
those counts, the final page SHA-256, HTTP time, reload signal time, durable
render acknowledgement, and search time. The native page bytes must match
across modes. This workload measures a single Vietnamese paragraph on Align
Objects. It qualifies only that safe class of edit.

## Compare authoritative MIHR with native and early rendering

Use the same disposable warm Manual checkout and build root for all three
modes. Keep `BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1` set
for the comparison. Refresh the managed warm receipt before switching modes.

| Mode | Extra flags |
| --- | --- |
| Scoped native | `BF_LIVEHTML_MIHR_FRAGMENT=0 BF_LIVEHTML_MIHR_AUTHORITATIVE=0` |
| Early fragment, native reconciliation | `BF_LIVEHTML_MIHR_FRAGMENT=1 BF_LIVEHTML_MIHR_AUTHORITATIVE=0` |
| Authoritative fragment | `BF_LIVEHTML_MIHR_FRAGMENT=1 BF_LIVEHTML_MIHR_AUTHORITATIVE=1` |

Run `tests/manual_warm_benchmark.py --fast-livehtml --mihr-paragraph` with
the owned build root and configured languages. The first qualified native
render seeds the paragraph, page proof, and native index version. In direct
mode look for `MIHR authoritative document state published` followed by
`MIHR durable document state acknowledged`. Exclude the cold seed pair
when comparing warm repeats. Keep full-page byte, native search, managed
Find, QA and later ordinary-build checks alongside timing observations.

A direct save writes the changed doctree and the native environment atomically.
It updates Sphinx's body-term search projection, while managed Find publishes
through its existing independent acknowledgement. An unsupported page or an
unproven artifact uses the existing native reconciliation path. Clear
`BF_LIVEHTML_MIHR_AUTHORITATIVE` to return to the previous early fragment
mode in the same checkout.

## Grouped authoritative MIHR

Set `BF_LIVEHTML_MIHR_GROUPED=1` alongside the three MIHR flags for the
authoritative mode. Use a disposable managed root. A native render records
safe paragraph boundaries for the target document. Save an eligible
selection a second time to measure the direct path. Use the prior
authoritative mode with the grouped flag cleared as the single-message
control.

The grouped path requires 1–50 changed messages with the same document
owner and a currently verified baseline. It checks all members before
publishing one complete page and persisting the document and environment.
A save containing an unsupported node, an uncertain PO record or a
different document uses native reconciliation. The watcher log includes
counts for changed fragments, updated nodes, HTML and doctree writes,
environment serialization and native index replacement.

Run the isolated native parity and recovery tests with the project's
configured Python.

```bash
export PYTHONPATH="$PWD/tools:$PWD/build_files/extensions"
python3 -B -m pytest -q tests/translations/test_mihr_one_document_native.py -k group
```

Clear `BF_LIVEHTML_MIHR_GROUPED` to restore the previous single-paragraph
authoritative mode. The next save can establish a native seed in that mode
if the saved paragraph proof belongs to grouped mode.

## Multi-document authoritative MIHR

Use `BF_LIVEHTML_MIHR_MULTIDOC=1` with the existing MIHR, fragment,
authoritative and grouped flags in a disposable managed root. Compare with
the same grouped flags and the multi-document flag cleared. Use a separate
scoped native lane for the exact same edits and restorations.

The bounded fast path covers up to 50 changed records and 12 document
owners in a language generation. The initial native save establishes the
occurrence map for the affected scope. Use the same seeded document pool
for timing. Later direct saves can edit subsets of that pool. A native
revalidation establishes a fresh pool. An unproved occurrence, untrusted
dependency or mismatched output takes native processing for the complete
generation.

The watcher logs `MIHR multi-document state published` and
`MIHR multi-document timings` with fragment, document and publication
counts. The verification uses the full current compiler ticket. The
coordinator acknowledges only after all pages, doctrees, the native index
and the shared language environment are verified. HTTP readers can observe
different revisions of individual pages during the brief publication loop.

Clear the multi-document flag to return to the previous grouped
single-document renderer. It may require a fresh native baseline after
switching modes. Keep the pending receipt and build root in place if a
publication was interrupted.

## Synchronized HTML and resident Find

In a disposable managed root, opt in with `BF_LIVEHTML_MIHR_SYNC_FIND=1` in addition
to the MIHR, authoritative paragraph, grouped and multi-document settings
above. The ordinary launcher serves its existing HTML and Find routes.

The watcher prepares the resident Find delta from the accepted compiler group.
The renderer releases the verified page set and matching Find view together
before writing the durable Sphinx environment. The HTTP responses expose the
same `X-Manual-Generation` value. Find links carry that generation, so an
expired result offers a fresh Find request with its original options.
Already running searches keep their pinned view.

For the matched warm Vietnamese test, use the Geometry Nodes Performance
five-paragraph contiguous and spread cases from the prior grouped checkpoint.
Seed the authoritative baseline first. Probe page and Find in parallel, verify
the returned text and generation and record both response times. Also record
the shared switch, durable acknowledgement, and complete batch. The existing
compiler projection still has separate durable work. The timed Find query can
take longer than the publication switch. Record that difference and the
observer resolution before qualifying the proposed 10 ms tolerance.

Conventional fallback takes an owned snapshot of the current HTML while it
prepares native output and a verified Find index. It replaces the visible
pair only once both are ready. After interruption the launcher verifies its
Find seed before accepting HTTP. The build root stays locked until any surviving
preview processes exit. Clear the synchronized Find flag to use the previous
serving path. Retain all compiler receipts and build output for recovery.
Run interruption and native route-lifecycle checks alongside the timing test.

## Incremental compiler recovery

[Design revision 1.9](../docs/incremental-compiler-recovery/REVISION_1.9.md) · [Native acceptance report](../docs/incremental-compiler-recovery/native-acceptance.md).

In a disposable synchronized Find root, enable
`BF_LIVEHTML_INCREMENTAL_RECOVERY=1`. The compiler records the accepted
change in the existing receipt after it syncs the affected MO files.
The normal intent and render acknowledgement remain separate. Compare
a run with the flag disabled to a run with it enabled from equivalent
warm roots. Report complete batch time and a separate filesystem audit.

The compiler keeps up to 16 generations and 128 KiB of encoded recovery
data over a checked projection. At the bound it installs a new immutable
projection before the receipt selects it. A cold replay checks exact
identities, locations and MO digests. The master PO supplies the current
source bytes and is checked again during compiler priming. A bad or
outdated recovery record causes native reconciliation.
