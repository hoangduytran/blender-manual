# Release-critical verification

Runtime revision tested: `03858c2ce`. This checkpoint changes reports only.
It adds no parser, membership cache, or launcher change. Retain conservative
include routing where message membership cannot be proven safely.

## Required behaviour

- **Ordinary and nested includes, PO generation, runtime metadata and
  interrupted writes:** the fresh fixture run passed 204 tests, including
  actual Vietnamese HTML assertions, deterministic compiler races, and
  interrupted Sphinx write recovery. This is not an exhaustive production
  crash/restart matrix.
- **Full-size Vietnamese semantic test:** archived the experimental revision
  into scratch and copied an already isolated Vietnamese PO. Changed one
  effective message with two source locations (masking fragment and the
  standalone Mask page). The edit selected PARTIAL, wrote 17 MO shards,
  reread 17 documents and ran one Sphinx HTML command, with no all-page
  navigation rewrite. All 17 expected pages contained the new Vietnamese
  text and neither the old translation nor the English source text. No other
  page showed the new text. 23 HTML files were rewritten, 17 changed bytes.
  The subsequent unchanged build hit tier 1 and reread zero documents.
- **Production-sized clean comparison:** 2,454 warm and 2,454 clean
  Vietnamese HTML files, zero mismatches, with the same final PO. The
  reference reused only published English shared assets and recreated
  Vietnamese MO, doctrees and HTML. The shell wrapper returned a parse
  error after printing the comparison because its file was edited during
  execution. The saved wrapper passed a syntax check, and rerunning the
  comparator independently returned zero with the same result.
- **Rapid saves:** the isolated real Sphinx Autobuild watcher served C after
  rapid A/B/C saves. In a separate deterministic replay, A had finished
  hashing before B and C were saved; the real pre-build compiler returned
  1 on generation mismatch. The watcher then ran the compiler again,
  reread one page, and served C without another save. This covers the
  tested watcher/compile race, not every delivery window or live GUI action.
- **GUI:** the actual Selection/Page/All paths were not driven through the
  live GUI. Both copied merge helpers rewrote a byte-identical PO on no-op;
  the no-op gate is not met. No production GUI was started or edited.

## Timing and decision

The shared-message build took 23.80 s, the following unchanged build
4.35 s, and the independent clean Vietnamese build 281.43 s. These are
single observations, not a matched performance benchmark
or ordinary single-page latency claim.

Hold deployment pending live GUI latest-save and scope verification and
remaining release checks. The exact Sepia clipping and excluded-shard
corrections were not implemented. A conservative extra clipped-page rebuild
is not a blocker by itself; missing or stale translations are. No second
Sphinx pass is required for an ordinary warm edit in the verified path.
