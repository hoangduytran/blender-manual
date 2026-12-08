"""MO runtime-equivalence checks at the shard writer boundary."""

import io
from datetime import datetime, timezone

import pytest
from babel.messages.catalog import Catalog

from incremental.shards import serialize_catalog_to_bytes, write_shard_if_changed


def _catalog(locale="en"):
    catalog = Catalog(locale=locale)
    catalog.add("Open", "Open menu", context="verb")
    catalog.add(("item", "items"), ("one item", "many items"))
    return catalog


@pytest.mark.parametrize(("field", "value"), [
    ("revision_date", datetime(2026, 12, 8, tzinfo=timezone.utc)),
    ("creation_date", datetime(2025, 1, 1, tzinfo=timezone.utc)),
    ("last_translator", "Example Editor"),
    ("language_team", "Example Team"),
])
def test_provenance_only_changes_keep_mo_bytes(tmp_path, field, value):
    catalog = _catalog()
    original = serialize_catalog_to_bytes(catalog)
    target = tmp_path / "test.mo"
    target.write_bytes(original)
    before = target.stat()
    setattr(catalog, field, value)
    modified = serialize_catalog_to_bytes(catalog)
    assert modified != original
    assert not write_shard_if_changed(target, modified)
    assert target.read_bytes() == original and target.stat().st_mtime_ns == before.st_mtime_ns


@pytest.mark.parametrize("change", ["context", "plural", "plural-rules", "charset", "add", "remove", "corrupt"])
def test_runtime_changes_and_corruption_replace_mo(tmp_path, change):
    from gettext import GNUTranslations

    catalog = _catalog()
    target = tmp_path / "test.mo"
    target.write_bytes(serialize_catalog_to_bytes(catalog))
    if change == "context":
        catalog.get("Open", context="verb").string = "Changed"
    elif change == "plural":
        catalog.get("item").string = ("one item", "changed items")
    elif change == "plural-rules":
        catalog = _catalog("vi")
    elif change == "charset":
        catalog.charset = "iso-8859-1"
    elif change == "add":
        catalog.add("New", "Added")
    elif change == "remove":
        catalog.delete("Open", context="verb")
    else:
        target.write_bytes(b"bad catalog")
    expected = serialize_catalog_to_bytes(catalog)
    assert write_shard_if_changed(target, expected)
    assert target.read_bytes() == expected
    GNUTranslations(io.BytesIO(expected))
