"""LiveHTML's side of English edits for a translated language (ENGLISH-RST §6h, increment T1)."""

from types import SimpleNamespace

import pytest

from livehtml import english_edits  # pyright: ignore
from translations import environment_authority  # pyright: ignore


class Renderer:
    code = 'vi'

    def __init__(self, status=0):
        self.status = status
        self.calls = []

    def run(self, doc, argv, env, *, check=False):
        self.calls.append((doc, argv, env, check))
        return self.status


@pytest.fixture
def prepared(monkeypatch):
    monkeypatch.setattr(environment_authority, 'needs_native_preparation', lambda cfg: False)


def test_the_edit_goes_through_the_translated_render_with_the_page(prepared):
    renderer, held, rendered = Renderer(), [], []

    def render(run):
        rendered.append(run)
        return run(['sphinx-build'], {'proof': 'p'})

    status = english_edits.publish_translation(renderer, ['interface/undo_redo.rst'], render, object(),
                                               hold=lambda: held.append(True))
    assert status == 0
    assert held == [True] and len(rendered) == 1
    assert renderer.calls == [('interface/undo_redo', ['sphinx-build'], {'proof': 'p'}, False)]


@pytest.mark.parametrize('sources', [['a.rst', 'b.rst'], ['conf.py'], []])
def test_anything_but_one_page_renders_natively(prepared, sources):
    def render(run):
        raise AssertionError('not rendered')

    assert english_edits.publish_translation(Renderer(), sources, render, object()) is None


def test_a_language_that_needs_native_preparation_renders_natively(monkeypatch):
    monkeypatch.setattr(environment_authority, 'needs_native_preparation', lambda cfg: True)
    held = []

    def render(run):
        raise AssertionError('not rendered')

    assert english_edits.publish_translation(Renderer(), ['a.rst'], render, object(),
                                             hold=lambda: held.append(True)) is None
    assert held == []


@pytest.mark.parametrize('failure', ['refused', 'raised'])
def test_a_refused_or_failed_edit_renders_natively(prepared, failure):
    renderer = Renderer(status=3)

    def render(run):
        if failure == 'raised':
            raise RuntimeError('Translated Sphinx build left requested documents pending')
        return run([], {})

    assert english_edits.publish_translation(renderer, ['a.rst'], render, object()) is None


def test_no_translated_renderer_starts_under_authoritative_environment_git():
    config = SimpleNamespace(environment_git_authoritative=True,
                             for_language=lambda code: SimpleNamespace(is_translated=True))

    class Launcher:
        @property
        def commands(self):
            raise AssertionError('not started')

    assert english_edits.start(config, Launcher(), 'vi') is None
