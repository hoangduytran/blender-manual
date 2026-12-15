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

Use \`--langs en,vi,fr\` when the checkout has a French catalogue. The benchmark checks
each selected language's Object Align translation, the affected document and MO scope,
and the published search results. It times the reload endpoint separately from page
availability. Run \`--source-only\` to compare the shared RST edit without other scenarios.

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
