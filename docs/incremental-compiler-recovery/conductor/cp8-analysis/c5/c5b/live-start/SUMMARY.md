# C5b R44-1: one real cold LiveHTML start with the C5b patch (auditor round 44)

Date: 2026-12-20 (UTC 02:12). Base f75f32827 plus the uncommitted C5b patch (`../patch.patch`, sha256 4a7e1735c6a01329).

## Setup

- Disposable copy: `/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5b/rm`. It was rsync'd from
  `/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test` without `build/`, `.superseded`,
  `.sync-removed` or `__pycache__`, so it started cold. I then ran the copy's own `tools/reduced_manual/fixture.py sync`
  with `--target <copy> --production <main checkout>`, which carries the patched implementation over
  (`fixture-sync.json`). After the sync the copy's `sphinx_static_assets.py` is byte-identical to the patched one and
  has no `configure`. The test fixture itself, the real `build-managed/` and the main checkout were not touched (the
  C5b diff still equals `patch.patch` byte for byte).
- Command (`command.txt`): `BF_MANAGED_BUILD=1 BF_LIVEHTML_MIHR=1 BF_NO_TOUCH_RST=1 launcher.py liveall --build-root build/tests --langs en,vi,fr --jobs auto --local --no-open --port 18533`.
  Driver: `live_start.py`, the item-4 `cold_live.py` cut down to one cold phase. It stops the session with
  `launcher.py stop`.
- Probe (`probe/sitecustomize.py`): it is on `PYTHONPATH` only for this run, and the copy holds no probe code. It first
  runs the interpreter's own sitecustomize. It then wraps, without changing behaviour:
  - `MultiLanguageBuildConfig.from_environment`
  - `MultiLanguageBuildConfig.derive`
  - `resources.sphinx_static_assets.prepare_actual`

  It writes `probe.jsonl`. Inside the native worker process it copies the file named by `BF_BUILD_CONFIG` byte for
  byte (`worker-<lang>-<pid>-.build_config.<fp>.json`).

## Results

| Claim | Evidence | Result |
|---|---|---|
| Cold start reached ready | `report.json` | ready in 26.74 s (item 4 at C4p-4: 26.77 s) |
| Pages served | `report.json`, `liveall-cold.log.gz` | `/en/`, `/vi/`, `/fr/index.html` all 200. Each language has 59 HTML pages. The three 404s are `getting_started/index.html`, a page the Reduced Manual does not contain (a wrong probe path, not a failure) |
| Configuration resolved once by the session | `probe.jsonl` | the liveall process (pid 18842) calls `from_environment` once (fingerprint `ca09a9446195`, object 4313134768). The only other call is `launcher stop` (pid 19243), a separate command |
| `prepare_actual` ran once per session | `probe.jsonl` | one `prepare_actual:start` and one `prepare_actual:end`, with `sphinx_invocations` 3 and `sphinx_build_calls` 0 |
| It received the session's own configuration | `probe.jsonl`, `comparison.json` | received fingerprint `ca09a9446195873b…` = the session's snapshot `build/tests/.build_config.ca09a9446195.json` (`received_is_session: true`). Same object id as the session's resolution |
| No re-resolution | `probe.jsonl` | `from_environment` was called 0 times during `prepare_actual` (`during_prepare` false on every call), and the launcher was never re-parsed. Each worker's configuration comes from `derive` on the received object (`source.object_id` 4313134768) |
| The worker read the session's configuration, derived | `worker-*.json`, `comparison.json` | the en, vi and fr workers read `.actual-static-*/.build_config.{a63f2dfee15f, ba740f2b4731, 0726dadf2812}.json`. Each file equals byte for byte the snapshot of `session.derive(build_root=<that scratch>, languages=[en, vi, fr], **BUILD_LOCAL)` (`equals_session_derivation: true`) |
| What differs from the session, and nothing else | `comparison.json` | the stored inputs differ only in `build_root` (the scratch) and `live` (False; `BUILD_LOCAL`). `no_intersphinx` is already True through `--local`. PO statistics are equal. Sphinx values differ only in `locale_dirs`, whose first entry is the scratch's own `.i18n_shards/locale` instead of `build/tests/...`. That is the same root-relative path `configure()` produced from `--build-root <scratch>` |
| Worker fingerprints differ from the session's | expected | the invocation fingerprint covers `build_root`, so a scratch root gives a different one. The configuration the worker reads is the session's, derived. It is not a second resolution |
| Clean shutdown | `stop.log`, `report.json`, `liveall-cold.log.gz` | `launcher stop` rc 0, liveall exit 0 after 0.42 s, `STAGE6 counters` show 0 failed batches. The log has no traceback and no `error`. After the stop nothing listens on 18533 and no process references the copy. The single `stray_processes` entry is the driver itself, whose argv names the copy. No `.actual-static-*` scratch dir was left |

## Cleanup

`cleanup.sh` is conservative. It refuses unless the path is exactly the C5b copy, the copy carries
`.reduced-manual-owned`, no process uses it, and port 18533 is free. It then moves the copy (it does not delete it)
to `/private/tmp/claude-501/s/796286061145/scratchpad/trash/c5b-live-start-rm-20261220T021305`, as `cleanup.log`
shows. The uncompressed log went to `…/scratchpad/trash/c5b-liveall-cold.log`. The kept files are selected only:
the gzip log, the probe lines, the worker snapshots, the comparison, the report and the scripts.
