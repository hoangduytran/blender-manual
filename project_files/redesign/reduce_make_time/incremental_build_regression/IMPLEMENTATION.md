# Minimal candidate

Only the shard writer and regression tests are changed. The writer preserves
the raw byte fast path and only parses catalogs after bytes differ.

```python
# Previous: write_shard_if_changed(), after reading the existing MO.
if existing == new_bytes:
    return False
```

```python
# Candidate: the same fast path, followed by runtime comparison.
if existing == new_bytes:
    return False
if existing is not None:
    try:
        if _runtime_catalog(existing) == _runtime_catalog(new_bytes):
            return False
    except (OSError, ValueError, LookupError, struct.error):
        pass  # Replace an unreadable existing shard.
```

`_runtime_catalog()` uses GNU gettext's decoded entries, preserving context
and plural indexes. It compares catalog metadata except the explicit
translator, team and creation/revision date fields. Encoding and plural
rules still participate. No new cache, manifest, configuration or launcher
path is introduced. Existing readable shards with equivalent payload keep
their bytes and mtimes; provenance-only header metadata may remain old.
