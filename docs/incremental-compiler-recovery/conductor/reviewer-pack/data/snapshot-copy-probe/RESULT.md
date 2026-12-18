# Catalogue copy vs Git object (2026-12-18, Reduced Manual vi catalogue, 19,621,618 bytes)

Repository: APFS clone of live7/smoke/private/.../mihr.git. Ten runs each.

| Operation | median ms | P95 ms |
|---|---|---|
| copy file: write + fsync + rename + directory fsync | 8.3 | 10.3 |
| git hash-object -w (core.fsync=all) | 232.8 | 282.1 |
| copy file: read | 1.0 | |
| git cat-file blob (published catalogue) | 28.9 | |

Ten loose versions: 54.6 MiB loose (5.5 MB each) until repacked.
