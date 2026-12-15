from io import StringIO
from pathlib import Path
import sys

import pytest
from sphinx.application import Sphinx
from sphinx.util.docutils import docutils_namespace, patch_docutils

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))

from translations.sidebar_cache import SidebarCache, _FURO_OPTIONS


def _root(*documents):
    options = '   :caption: Navigation\n\n'
    return 'Manual\n======\n\n.. toctree::\n' + options + ''.join(f'   {doc}\n' for doc in documents)


@pytest.mark.parametrize('change', ['body', 'title', 'heading', 'unlisted', 'removed', 'rename',
                                    'created', 'hierarchy', 'theme', 'language'])
def test_reloaded_native_navigation_matches_or_falls_back(tmp_path, change):
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'guide').mkdir()
    (source / 'conf.py').write_text("html_theme = 'furo'\n", encoding='utf-8')
    root = source / 'index.rst'
    page = source / 'guide/page.rst'
    peer = source / 'peer.rst'
    body = 'First body text.\n'
    root.write_text(_root('guide/page', 'peer'), encoding='utf-8')
    page.write_text('Guide\n=====\n\nHeading\n-------\n\n' + body, encoding='utf-8')
    peer.write_text('Peer\n====\n\nOther text.\n', encoding='utf-8')

    def render():
        app = Sphinx(source, source, tmp_path / 'html', tmp_path / 'doctrees', 'html',
                     status=StringIO(), warning=StringIO())
        app.build()
        assert app.statuscode == 0
        return app

    with patch_docutils(source), docutils_namespace():
        warmed = render()
        cache = SidebarCache(warmed)
        cache.warm(('guide/page', 'peer'))
        guide, other = cache.entries['guide/page'], cache.entries['peer']
        assert 'href="../peer.html"' in guide
        assert 'href="guide/page.html"' in other
        assert guide != other

        if change == 'body':
            page.write_text(page.read_text().replace(body, 'A longer edited paragraph.\n'))
        elif change == 'title':
            page.write_text(page.read_text().replace('Guide\n=====', 'New guide\n========='))
        elif change == 'heading':
            page.write_text(page.read_text().replace('Heading\n-------', 'Different heading\n-----------------'))
        elif change in ('unlisted', 'removed'):
            root.write_text(_root('guide/page'), encoding='utf-8')
            if change == 'removed':
                peer.unlink()
        elif change == 'rename':
            root.write_text(_root('guide/page', 'renamed'), encoding='utf-8')
            peer.rename(source / 'renamed.rst')
        elif change == 'created':
            root.write_text(_root('guide/page', 'peer', 'new'), encoding='utf-8')
            (source / 'new.rst').write_text('New\n===\n\nNew content.\n', encoding='utf-8')
        elif change == 'hierarchy':
            root.write_text(_root('guide/page'), encoding='utf-8')
            page.write_text(page.read_text() + '\n.. toctree::\n\n   ../peer\n', encoding='utf-8')

        reloaded = render()
        warmed.env = warmed.builder.env = reloaded.env
        if change == 'theme':
            warmed.config.html_theme_options['sidebar_hide_name'] = True
        elif change == 'language':
            warmed.config.language = 'fr'
        native = warmed.builder._get_local_toctree
        expected = native('guide/page', **_FURO_OPTIONS)
        cache.install()
        assert warmed.builder._get_local_toctree('guide/page', **_FURO_OPTIONS) == expected
        assert cache.hits == int(change == 'body')


def test_warm_leaves_the_root_doctree_uncached(tmp_path):
    (tmp_path / 'conf.py').write_text("html_theme = 'furo'\n", encoding='utf-8')
    (tmp_path / 'index.rst').write_text(_root('page'), encoding='utf-8')
    (tmp_path / 'page.rst').write_text('Page\n====\n\nBody.\n', encoding='utf-8')
    with patch_docutils(tmp_path), docutils_namespace():
        app = Sphinx(tmp_path, tmp_path, tmp_path / 'html', tmp_path / 'doctrees', 'html',
                     status=StringIO(), warning=StringIO())
        app.build()
        app.env.__dict__.pop('master_doctree', None)
        app.env._pickled_doctree_cache.pop('index', None)
        SidebarCache(app).warm(('page',))
        assert 'master_doctree' not in app.env.__dict__
        assert 'index' not in app.env._pickled_doctree_cache
