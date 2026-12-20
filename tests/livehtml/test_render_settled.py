"""The startup gate without synchronized serving: serve only when no document awaits rendering."""

from types import SimpleNamespace

import pytest

from livehtml import serving
from translations import compiler_receipt, smart_mo_compile
from translations.compiler_keys import ReceiptField


@pytest.fixture()
def config():
    languages = {'en': SimpleNamespace(is_translated=False), 'vi': SimpleNamespace(is_translated=True)}
    return SimpleNamespace(for_language=languages.__getitem__)


@pytest.fixture()
def receipt(monkeypatch):
    """What read_previous returns for vi: (state, corrupt)."""
    current = {}
    monkeypatch.setattr(smart_mo_compile.ShardRunConfig, 'from_build_config', staticmethod(lambda config, code: code))
    monkeypatch.setattr(compiler_receipt, 'receipt_path', lambda cfg: cfg)
    monkeypatch.setattr(compiler_receipt, 'read_previous', lambda path, code: current['value'])
    return current


@pytest.mark.parametrize('value, settled', [
    (({ReceiptField.INVALIDATION_STATE: {'pending': {}}}, False), True),
    (({ReceiptField.INVALIDATION_STATE: {'pending': {'interface/undo_redo': 7}}}, False), False),  # a killed session's refused page
    (({}, False), True),  # a receipt from before pending documents were recorded
    ((None, False), False),  # no receipt yet: startup renders first
    (({ReceiptField.INVALIDATION_STATE: {'pending': {}}}, True), False),  # corrupt
])
def test_a_translated_language_is_settled_only_with_nothing_pending(config, receipt, value, settled):
    receipt['value'] = value
    assert serving.render_settled(config, 'vi') is settled


def test_the_source_language_is_always_settled(config, receipt):
    receipt['value'] = (None, True)
    assert serving.render_settled(config, 'en') is True
