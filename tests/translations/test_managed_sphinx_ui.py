"""The managed Sphinx UI catalog never writes into locale source directories."""
from gettext import GNUTranslations
from pathlib import Path
from types import SimpleNamespace

import pytest

from shared_resource_only_preview import MARKER, generated_names
from translations.sphinx_ui import _initialize


def test_french_interface_uses_owned_build_catalog(tmp_path, monkeypatch):
    source = tmp_path / 'manual'
    source.mkdir()
    messages = tmp_path / 'locale' / 'fr' / 'LC_MESSAGES'
    messages.mkdir(parents=True)
    po = messages / 'sphinx.po'
    po.write_text('msgid "Search"\nmsgstr "Recherche locale"\n', encoding='utf-8')
    root = tmp_path / 'custom-output'
    root.mkdir()
    (root / MARKER).touch()
    locale_dirs = ['../custom-output/.i18n_shards/locale', '../locale/']
    config = SimpleNamespace(language='fr', locale_dirs=locale_dirs,
                             gettext_allow_fuzzy_translations=False)
    app = SimpleNamespace(srcdir=source, outdir=root/'fr', config=config,
                          tags=SimpleNamespace(has=lambda tag: tag == 'shared_stage5d'))
    output = root / '.sphinx-ui' / 'fr' / 'LC_MESSAGES' / 'sphinx.mo'

    def initialize(current):
        assert current.config.locale_dirs == [str(root/'.sphinx-ui')]
        with output.open('rb') as stream:
            return GNUTranslations(stream).gettext('Search')

    assert _initialize(app, initialize) == 'Recherche locale'
    first = output.stat()
    assert _initialize(app, initialize) == 'Recherche locale'
    assert output.stat().st_mtime_ns == first.st_mtime_ns
    assert config.locale_dirs is locale_dirs
    assert sorted(p.name for p in messages.iterdir()) == ['sphinx.po']

    monkeypatch.setattr(
        'translations.sphinx_ui._source_version',
        lambda path: (0, 0, path.stat().st_size, first.st_mtime_ns + 1, 0),
    )
    po.write_text('msgid "Search"\nmsgstr "Autre recherche"\n', encoding='utf-8')
    assert _initialize(app, initialize) == 'Autre recherche'

    output.unlink()
    unrelated = tmp_path / 'unrelated.mo'
    unrelated.write_bytes(b'user files')
    output.symlink_to(unrelated)
    with pytest.raises(ValueError, match='Unsafe'):
        _initialize(app, initialize)
    assert unrelated.read_bytes() == b'user files'
    po.unlink()

    def compiled_interface_fallback(current):
        assert current.config.locale_dirs == ['../locale/']

    _initialize(app, compiled_interface_fallback)
    assert config.locale_dirs is locale_dirs


def test_installed_sphinx_stemmers_are_managed_assets():
    assert 'french-stemmer.js' in generated_names()
    assert 'not-a-shipped-stemmer.js' not in generated_names()
