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
