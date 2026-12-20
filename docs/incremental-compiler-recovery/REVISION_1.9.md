# Incremental compiler recovery · Revision 1.9

16 December 2026 · isolated `codex/mihr-durable`

Local checkpoint [`dfe0f26dc`](https://github.com/hoangduytran/blender-manual/commit/dfe0f26dc16e74f7a5fe27290faeb197b5c11df4) implements incremental compiler recovery from `cd46bfb0e`. It retains a verified catalogue projection and adds bounded generation data to the existing receipt. The master PO remains authoritative. The compiler syncs changed MO files before committing their proofs, and independently acknowledges durable rendering later. The accepted synchronized HTML and Find serving scheme remains in use.

The first warm control measured 988.4 ms median complete batch. Using compact recovery, the paired cohort measured 465.3 ms for complete batch, 125.8 ms HTML and 125.6 ms Find. All four saved generations matched, with 8.52–8.94 ms conservative full-response skew bounds. Qualification applies to the measured cohort.

[Format and recovery rules](#format-and-recovery-rules) · [Acceptance criteria](#acceptance-criteria) · [Native acceptance report](native-acceptance.md).

The subsequent warm rerun measured 118.8 ms HTML, 120.0 ms Find and 440.3 ms for both durable acknowledgement and complete batch. All page and Find generation tokens matched. Conservative complete-response bounds met 10 ms on three of four saves and reached 10.45 ms on the fourth. [Warm rerun measurements](measurements.md#uninstrumented-warm-rerun).

The final checkpoint passed cold watcher restart with stale Find recovery, HTTP-only reload, native one-shot reuse, bounded consolidation and restart after restoring the original PO. [Native checks](native-acceptance.md#native-restart-and-consolidation-on-the-final-checkpoint).

## Format and recovery rules

The opt-in `BF_LIVEHTML_INCREMENTAL_RECOVERY=1` uses the existing compiler receipt for recovery in the synchronized managed watcher. The current master PO is authoritative. The compiler holds the language lock while it checks the input, records intent, syncs changed MO files, and commits the new generation and compact recovery data. HTML and Find still consume the same accepted changes. Durable Sphinx acknowledgement remains separate.

> **Superseded (CP8 M4-b, `fe364f92b`, 2026-12-20; noted by M10).** `BF_LIVEHTML_INCREMENTAL_RECOVERY` is
> retired and ignored if set. Incremental compiler recovery is now part of `BF_LIVEHTML_MIHR=1`. See
> `conductor/cp8-analysis/report-switches.md` §5. The rest of this record is kept as written.

The receipt has a versioned recovery field bound to the root path and filesystem identity, language, compiler epoch, and full verified baseline projection. Each frame records the previous and new raw PO fingerprints, exact generation, gettext identities, both effective translation values, occurrences and owners, and the changed MO files' SHA-256 digests. A checksum covers the recovery field. Format and flag changes go through conventional parsing.

The first reserve retains the verified projection inode with a hard link. The existing exact PO snapshot stays available for the conventional compiler. Warm saves add recovery frames and update only the changed in-memory records. The phase that formerly wrote two full files and the final projection acknowledgement becomes a check of the receipt already synced before rendering.

The bound is 16 generations and 128 KiB of encoded recovery metadata. Consolidation writes and syncs one new immutable projection containing the previous committed state and accumulated shard proofs. The old baseline stays reachable until the synced receipt selects the new baseline. A replacement conventional projection and the PO snapshot are also synced before retirement of the prior compact baseline. Staging and cleanup run during active compiler work.

Cold replay checks the chain order, archive checksum, precise changes and latest shard bytes before using the recovered projection. Priming also verifies the current master PO and compares its parsed entries against replay. If an editor saves identical PO bytes under a new filesystem identity, native compilation refreshes the receipt signature and keeps the checked compact state. Missing, interrupted, incompatible, or corrupt recovery data sends the native compiler through conservative reconciliation. Format-only fallback preserves a verified Find fingerprint when the parsed projection is equal.

## Acceptance criteria

| Case | Pass condition |
| --- | --- |
| Qualified warm save | Accepted translation changes, owned shard digests and render obligations survive restart. The old full blobs retain identity and content. Normal MO output and Find match the control. |
| Interrupted writes | Recover from stops around intent, MO, synced receipt, serving publication and durable acknowledgement. Retain the latest generation and all known obligations. |
| Consolidation | The old baseline remains available through selection of the new synced baseline. Corruption of a shard proved by the older baseline forces reconciliation. |
| Cold reads | A fresh process verifies the compact projection, and the exact current source is used on priming. The watcher and native one-shot can use the recovered state. An HTTP-only restart preserves the live generation. |
| Other changes | Restore edits, overlap languages, exercise context and plurals, and handle fuzzy, obsolete and relocated records through conventional compilation. Formatting-only changes preserve Find readiness. |
| Measurements | Run the equivalent five-paragraph warm control and compact lanes, and audit actual bytes and replacements separately. Retain matched page, Find and QA evidence and report conservative bounds. |

## Source map

| Responsibility | Source | Entry point |
| --- | --- | --- |
| Archive, bounds and verified replay | [tools/translations/compiler_recovery.py](../../tools/translations/compiler_recovery.py) | `baseline`, `extend`, `verify_reference`, `replay`, `discard_superseded` |
| Shared accepted delta | [tools/translations/incremental_compiler.py](../../tools/translations/incremental_compiler.py) | `IncrementalCompiler._compile_locked`, `_updated_projection`, `DeferredCache.persist` |
| Intent, commit and durable obligations | [tools/translations/compiler_receipt.py](../../tools/translations/compiler_receipt.py), [tools/translations/pending_invalidations.py](../../tools/translations/pending_invalidations.py) | `Receipt.prepare`, `Receipt.finish`, `acknowledge_locked` |
| Cold compiler and Find callers | [tools/translations/smart_mo_compile.py](../../tools/translations/smart_mo_compile.py), [tools/search/index_builder.py](../../tools/search/index_builder.py), [tools/livehtml/serving.py](../../tools/livehtml/serving.py) | `_shard_locked_body`, `build_compiled_index`, `verified_search_seed` |
| Fault injection | [tests/translations/test_incremental_compiler_native.py](../../tests/translations/test_incremental_compiler_native.py), [tests/translations/test_mihr_multidoc_native.py](../../tests/translations/test_mihr_multidoc_native.py) | Compiler process exits, consolidation, corruption, native render exits around publication |
