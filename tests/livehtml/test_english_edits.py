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

    pickled = SimpleNamespace(build=SimpleNamespace(environment_git_authoritative=False))
    assert english_edits.publish_translation(Renderer(), ['a.rst'], render, pickled,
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


@pytest.mark.parametrize('pin, needed', [
    (dict(kind='complete'), False),
    (dict(kind='edit'), False),
    (dict(kind='partial'), True),
    (None, True),
    (ValueError('damaged'), True),
])
def test_under_authoritative_git_only_a_complete_or_edit_pin_avoids_native_preparation(monkeypatch, pin, needed):
    """T2: the renderer recovers the pinned environment; a guarded pickle without such a pin is prepared natively."""
    def read_pin(cfg):
        if isinstance(pin, Exception):
            raise pin
        return pin

    monkeypatch.setattr(environment_authority, 'needs_native_preparation', lambda cfg: True)
    monkeypatch.setattr(environment_authority, 'read_pin', read_pin)
    authoritative = SimpleNamespace(build=SimpleNamespace(environment_git_authoritative=True))
    assert environment_authority.needs_edit_preparation(authoritative) is needed


def test_without_a_guard_or_pin_no_preparation_is_needed(monkeypatch):
    monkeypatch.setattr(environment_authority, 'needs_native_preparation', lambda cfg: False)
    assert environment_authority.needs_edit_preparation(
        SimpleNamespace(build=SimpleNamespace(environment_git_authoritative=True))) is False


def test_a_baseline_is_refreshed_when_due_and_only_at_idle():
    due = {'en': 10.0, 'vi': 20.0}
    assert english_edits.due_baselines(due, 15.0, idle=False) == []
    assert english_edits.due_baselines(due, 15.0, idle=True) == ['en']
    assert due == {'vi': 20.0}
    assert english_edits.due_baselines(due, 25.0, idle=True) == ['vi'] and due == {}


@pytest.mark.parametrize('clean', [True, False])
def test_shutdown_refreshes_due_baselines_only_after_a_clean_exit(clean):
    """A failed or interrupted batch may leave a half-rendered environment: its baseline stays older."""
    due = {'vi': 1.0, 'en': 2.0}
    assert english_edits.shutdown_baselines(due, clean=clean) == (['en', 'vi'] if clean else [])
    assert due == {}
