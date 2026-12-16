# Private Git repositories for LiveHTML environment records

## Opt-in configuration

Set `BF_LIVEHTML_ENVIRONMENT_GIT=1` on the managed `make livehtml` or `make liveall` invocation. The existing MIHR flags control the fast paragraph path. The repository bootstrap runs for every language selected by that invocation, including English in a multilingual build.

The centralized setting is `path_for_private_git_livehtml = "../livehtml_git_repo"` in `tools/common/build_config.py`. The environment override is `BF_PATH_FOR_PRIVATE_GIT_LIVEHTML`. Relative paths are rooted at the Manual checkout. Absolute paths work as supplied after canonicalization. These runtime settings preserve the existing Sphinx environment and HTML fingerprints.

For example, use a disposable Manual checkout and build root.

```sh
BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_ENVIRONMENT_GIT=1 \
  make liveall BUILDDIR=build-managed BF_LANGS=en,vi,fr
```

The default is a sibling of the Manual checkout. The bare repositories are stored under `<parent>/<checkout-name>-<identity>/<build-name>-<identity>/<language>.git`. The two identities include canonical locations and directory identities. Different checkouts, linked Git worktrees, build roots and replacement build directories receive independent histories even if they share the same configured parent. Ordinary build-directory cleanup preserves the external history. A recreated build directory starts a new namespace. Directory identities may also change after a volume is remounted.

Git gets an explicit repository path, isolated configuration and no repository templates, hooks, network protocol access or remote. Directory permissions and ownership are checked before use. Per-language file locks serialize writers and maintenance. The source repository is independent of those operations.

## Persistence boundary

1. After managed startup has verified its warm outputs or finished native rendering, the watcher imports the verified native Sphinx pickle as an immutable baseline. Generation 0 also contains JSON freshness records for each document, sharded by name hash. Checkouts can contain Unicode and nested docnames without using them as Git input paths. An unchanged native artifact signature on restart reuses the existing head. A stale but readable repository can append a replacement baseline from the verified native state while retaining its previous commits.
2. A qualified MIHR edit mirrors only the affected document freshness values that Sphinx already assigned in memory. The native object graph owns dependencies, domain references and extension state in this prototype. A native edit outside that scope re-anchors the graph from the verified native environment. RST additions, removals, reference topology and extension mutations remain native operations.
3. Git fast-import receives changed inline blobs and a manifest in one command. It reuses unaffected trees from the current commit and performs no checkout or index refresh. A separate Git reference pins the staged pack during persistence. The protocol explicitly synchronizes the resulting pack, pack index and pack directory, advances the current ref with an expected-parent comparison, then synchronizes the ref and parent directory. Git uses `core.fsync=all` and `core.fsyncMethod=fsync`. [Git fast-import protocol](https://git-scm.com/docs/git-fast-import) · [Git fsync configuration](https://git-scm.com/docs/git-config#Documentation/git-config.txt-corefsync) · [Git reference update contract](https://git-scm.com/docs/git-update-ref)
4. The returned Git SHA names the resulting environment generation. Its manifest includes the native artifact signature, exact compiler epoch, generation and PO fingerprint, and the serving token shared by HTML and Find when available. A bootstrap manifest has no compiler ticket. The candidate ref mirrors an already verified native proof. The native compiler receipt still decides if the generation was acknowledged. A future authoritative integration must pin the exact Git SHA in that receipt and recover from its pinned state. A staged candidate, a moving head, or a live serving token alone provides insufficient acknowledgement evidence.

Recovery can read an explicitly selected historical SHA and materialize a complete Sphinx-compatible pickle with a synchronized atomic replacement. The mirror leaves the existing native fallback active when a repository is missing, stale, corrupt, incompatible, or inaccessible. A missing repository can be seeded from the verified native cache. A damaged environment repository is preserved for inspection. Git storage stays independent of automatic PO edits and the source history.

Startup can refresh a stale multi-pack index once a repository reaches 128 packs. Mirroring disables automatic maintenance during saves. The prototype retains commit and staging history and performs zero pruning. A future retention policy should account for all compiler receipt pins before retiring history or abandoned stage refs.

## Qualification boundary

The prototype exercises actual Git and the native fallback together. It leaves authoritative environment reads, acknowledgement, and production defaults on the existing native path. The separated storage benchmark compares the possible replacement path. Process-exit tests establish which commit is recoverable at each tested boundary. A power-cut test and integrated receipt-pinned recovery remain required before enabling Git as the only authoritative persistence path.

## Full Manual storage measurements

The benchmark used saved Vietnamese and French Full Manual environments containing 2,451 documents each. Six matched trials per language and size replayed timestamp changes in 1, 5, 10 and 50 distinct document owners. The forked workers used the same collector freeze as the existing MIHR renderer. This measures persistence of an already applied semantic change separately from PO compilation, rendering and native index writes. CPU combines the benchmark worker and the Git subprocesses it waited for. File volumes are the replacement pickle or the new Git pack and index, excluding the small ref files and scratch pack-edge record.

| Language | Changed owners | Native wall median / P95 | Git wall median / P95 | Native / Git median CPU | Native / Git bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| vi | 1 | 219.0 / 289.3 ms | 110.8 / 129.9 ms | 197.3 / 42.5 ms | 17,861,827 / 8,738 |
| vi | 5 | 214.8 / 233.2 ms | 111.3 / 191.5 ms | 192.4 / 40.5 ms | 17,861,827 / 12,214 |
| vi | 10 | 230.0 / 243.4 ms | 101.3 / 128.7 ms | 204.4 / 41.4 ms | 17,861,827 / 16,486 |
| vi | 50 | 217.3 / 242.2 ms | 104.2 / 168.7 ms | 196.4 / 43.1 ms | 17,861,827 / 46,883 |
| fr | 1 | 207.4 / 212.3 ms | 95.3 / 99.8 ms | 186.8 / 36.8 ms | 16,604,381 / 8,722 |
| fr | 5 | 205.9 / 214.7 ms | 100.6 / 104.3 ms | 185.5 / 37.3 ms | 16,604,381 / 12,210 |
| fr | 10 | 206.2 / 209.4 ms | 102.8 / 112.2 ms | 185.9 / 39.2 ms | 16,604,381 / 16,490 |
| fr | 50 | 205.0 / 209.0 ms | 102.2 / 112.4 ms | 185.0 / 41.9 ms | 16,604,381 / 46,894 |

P95 equals the maximum with six trials. The measured Git path was about twice as fast as a full native write. The existing LiveHTML mirror still performs both writes during qualification.

| Language | Cold initialization | Warm reuse | Native pickle load median range | Git materialization median range |
| --- | ---: | ---: | ---: | ---: |
| vi | 790.1 ms | 19.3 ms | 196.8–211.3 ms | 526.2–535.4 ms |
| fr | 679.4 ms | 19.9 ms | 193.5–195.0 ms | 505.6–509.3 ms |

Warm native persistence peaked at roughly 170–176 MiB median worker RSS. The Git persistence workers peaked at roughly 14–15 MiB resident, with separate Git subprocess peaks around 9 MiB. Materialization peaked near 266–270 MiB in the worker because it loads a complete environment before writing a compatible pickle. These are per-process resident peaks measured in forked workers. They do not measure the service’s total resident or physical memory.

All eight final per-size comparisons matched freshness timestamps, dependencies, inclusion data, metadata, domain projections and extension records. The native fixture reused the materialized environment with zero documents out of date. The reserialized pickle streams differed in bytes and the compatibility checks compare Sphinx state and reuse.

## Managed LiveHTML rehearsal

The marked disposable Full Manual checkout initialized three bare repositories in one `liveall` startup. English, Vietnamese and French bootstrap took 733, 739 and 802 ms. The watcher later opened all three existing histories in 19, 18 and 17 ms respectively while holding the saved Vietnamese translation. The Vietnamese head after restart matched the exact pre-restart SHA. English and French retained their original SHAs.

Two verified Vietnamese MIHR edits added 8,835 and 8,829 bytes of pack and index data. Each commit changed exactly one document record and the manifest. The compiler epoch, input fingerprint, generation and shared HTML/Find token matched the accepted live save. These edits and the restarted watcher retained the correct HTML and Find generation.

The first restoration after restart used native fallback. The fast-path measurement wrapper flagged its serialized Find index write because the wrapper expects a warm incremental save. A separate artifact check verified that the fallback finished with a clean compiler receipt, the original PO bytes, the retained HTML/Find state and a new Git baseline anchored to the exact native environment. All three bare repositories passed `git fsck`. The rehearsal also verified the disposable fixture’s original warm-root identity and PO and RST hashes after restoration.

The process-exit tests cover termination immediately before and immediately after ref publication. They verify recovery of the previous exact revision even when a newer candidate is staged or committed. Focused tests also cover namespace isolation, unavailable or damaged Git state, stale native baselines, rollback, and native Sphinx reuse. The final regression run passed 498 tests and 30 subtests in 137.43 seconds. The optional cold-build matrix was skipped.

## Reproduce the storage measurement

Run the benchmark from the development checkout with a trusted native Sphinx pickle and an existing disposable scratch directory.

```sh
PYTHONPATH="$PWD/tools:$PWD/build_files/extensions" python3 -B \
  tests/benchmark_environment_git.py vi /path/to/vi/environment.pickle \
  --scratch-parent /path/to/disposable-scratch --repeats 6
```

Use the same command for French with `fr` and its matching pickle. The benchmark creates and removes its own private scratch directory. It reports matched samples, process CPU and peak RSS, pack and index volume, initial bootstrap, warm reopen, native load and on-demand materialization.
