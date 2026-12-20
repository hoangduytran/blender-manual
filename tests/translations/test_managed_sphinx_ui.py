"""The managed Sphinx UI catalog never writes into locale source directories."""
from gettext import GNUTranslations
from hashlib import sha256
from types import SimpleNamespace

import pytest

from resources.prepared_tree import MARKER, generated_names
from translations.sphinx_ui import _initialize


def test_french_interface_uses_owned_build_catalog(tmp_path):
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

    # A changed catalogue is compiled again, whatever the file times say.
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


def _fuzzy_interface(tmp_path, fuzzy):
    """A managed French build whose ``sphinx.po`` holds one fuzzy translation of "Search"."""
    source = tmp_path / 'manual'
    source.mkdir()
    messages = tmp_path / 'locale' / 'fr' / 'LC_MESSAGES'
    messages.mkdir(parents=True)
    (messages / 'sphinx.po').write_text('#, fuzzy\nmsgid "Search"\nmsgstr "Recherche floue"\n', encoding='utf-8')
    root = tmp_path / 'custom-output'
    root.mkdir()
    (root / MARKER).touch()
    config = SimpleNamespace(language='fr', locale_dirs=['../locale/'], gettext_allow_fuzzy_translations=fuzzy)
    app = SimpleNamespace(srcdir=source, outdir=root/'fr', config=config,
                          tags=SimpleNamespace(has=lambda tag: tag == 'shared_stage5d'))
    return app, root / '.sphinx-ui' / 'fr' / 'LC_MESSAGES' / 'sphinx.mo'


def _search_label(output):
    """An ``_init_i18n`` stand-in returning the compiled catalogue's translation of "Search"."""
    def initialize(_current):
        with output.open('rb') as stream:
            return GNUTranslations(stream).gettext('Search')
    return initialize


def test_fuzzy_setting_change_recompiles_the_interface_catalog(tmp_path):
    """Toggling ``gettext_allow_fuzzy_translations`` alone changes the compiled bytes and the fingerprint.

    The source PO is not touched between the builds, so a reuse decided by
    file times would keep the catalogue compiled under the previous setting.
    """
    app, output = _fuzzy_interface(tmp_path, fuzzy=False)
    initialize = _search_label(output)
    assert _initialize(app, initialize) == 'Search'
    without_fuzzy = app.managed_ui_fingerprint
    assert without_fuzzy == sha256(output.read_bytes()).hexdigest()

    app.config.gettext_allow_fuzzy_translations = True
    assert _initialize(app, initialize) == 'Recherche floue'
    assert app.managed_ui_fingerprint == sha256(output.read_bytes()).hexdigest() != without_fuzzy

    app.config.gettext_allow_fuzzy_translations = False
    assert _initialize(app, initialize) == 'Search'
    assert app.managed_ui_fingerprint == without_fuzzy


def test_unchanged_interface_catalog_is_not_rewritten(tmp_path):
    """Same source and setting: the compiled file keeps its inode and modification time."""
    app, output = _fuzzy_interface(tmp_path, fuzzy=True)
    initialize = _search_label(output)
    assert _initialize(app, initialize) == 'Recherche floue'
    first, fingerprint = output.stat(), app.managed_ui_fingerprint
    assert _initialize(app, initialize) == 'Recherche floue'
    second = output.stat()
    assert (second.st_ino, second.st_mtime_ns) == (first.st_ino, first.st_mtime_ns)
    assert app.managed_ui_fingerprint == fingerprint == sha256(output.read_bytes()).hexdigest()


def test_installed_sphinx_stemmers_are_managed_assets():
    assert 'french-stemmer.js' in generated_names()
    assert 'not-a-shipped-stemmer.js' not in generated_names()
