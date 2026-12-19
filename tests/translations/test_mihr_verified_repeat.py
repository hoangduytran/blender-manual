"""An environment commit carries only REPEAT records MIHR checked against the doctree it published.

A checked page's commit is covered end to end in ``test_mihr_multidoc_native``
(the Git commit of a generation); English edit commits by the live Reduced
Manual run in the Git lane (LEDGER P104).
"""

from types import SimpleNamespace

import pytest

from translations.mihr_authoritative import verified_repeat


class App:
    def __init__(self, records):
        self.env = SimpleNamespace(**({} if records is None else {'repeatable_records': records}))


def test_a_page_published_without_the_check_cannot_be_committed():
    app = App({'page': ('record',)})
    with pytest.raises(RuntimeError, match='REPEAT records of page were not checked'):
        verified_repeat(app, ['page'])


def test_a_build_without_repeat_records_commits_none():
    assert verified_repeat(App(None), ['page']) is None


def test_a_check_is_used_by_one_commit_only(monkeypatch):
    from translations import mihr_authoritative

    app = App({'page': ('record',)})
    app.extensions = {'repeatable_builder': None}
    app.config = SimpleNamespace(language='vi')
    app.builder = SimpleNamespace(format='html', name='html')
    monkeypatch.setattr('_doctree_extract.is_html_builder', lambda app: True)
    monkeypatch.setattr('repeatable_builder.extract_repeatable_records', lambda tree, context: ('record',))
    monkeypatch.setattr('repeatable_builder._build_context', lambda app, doc: None)
    assert mihr_authoritative.repeat_unchanged(app, 'page', None)
    assert verified_repeat(app, ['page']) == {'page': ('record',)}
    with pytest.raises(RuntimeError, match='were not checked'):
        verified_repeat(app, ['page'])
