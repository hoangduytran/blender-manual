"""LiveHTML's side of English edits for a translated language (ENGLISH-RST §6h, increment T1)."""

from types import SimpleNamespace

import pytest

from livehtml import english_edits  # pyright: ignore
from translations import environment_authority  # pyright: ignore
from translations.catalogue_capture import Capture  # pyright: ignore

# The watcher's two captures of the edited page (CP8 C4d).
OLD = Capture(b'Old text.\n', (1, 2, 10, 3_000, 3_000), 4_000)
NEW = Capture(b'New text.\n', (1, 3, 10, 5_000, 5_000), 6_000)


class Renderer:
    code = 'vi'

    def __init__(self, status=0):
        self.status = status
        self.calls = []

    def run(self, doc, old, new, argv, env, *, old_published, check=False):
        self.calls.append((doc, old, new, old_published, argv, env, check))
        return self.status


@pytest.fixture
def prepared(monkeypatch):
    monkeypatch.setattr(environment_authority, 'needs_native_preparation', lambda cfg: False)


def test_the_edit_goes_through_the_translated_render_with_the_page(prepared):
    renderer, held, rendered = Renderer(), [], []

    def render(run):
        rendered.append(run)
        return run(['sphinx-build'], {'proof': 'p'})

    status = english_edits.publish_translation(renderer, ['interface/undo_redo.rst'], OLD, NEW, render, object(),
                                               old_published=True, hold=lambda: held.append(True))
    assert status == 0
    assert held == [True] and len(rendered) == 1
    assert renderer.calls == [('interface/undo_redo', OLD, NEW, True, ['sphinx-build'], {'proof': 'p'}, False)]


@pytest.mark.parametrize('sources', [['a.rst', 'b.rst'], ['conf.py'], []])
def test_anything_but_one_page_renders_natively(prepared, sources):
    def render(run):
        raise AssertionError('not rendered')

    assert english_edits.publish_translation(Renderer(), sources, OLD, NEW, render, object(),
                                             old_published=False) is None


def test_a_language_that_needs_native_preparation_renders_natively(monkeypatch):
    monkeypatch.setattr(environment_authority, 'needs_native_preparation', lambda cfg: True)
    held = []

    def render(run):
        raise AssertionError('not rendered')

    pickled = SimpleNamespace(build=SimpleNamespace(environment_git_authoritative=False))
    assert english_edits.publish_translation(Renderer(), ['a.rst'], OLD, NEW, render, pickled,
                                             old_published=False, hold=lambda: held.append(True)) is None
    assert held == []


@pytest.mark.parametrize('failure', ['refused', 'raised'])
def test_a_refused_or_failed_edit_renders_natively(prepared, failure):
    renderer = Renderer(status=3)

    def render(run):
        if failure == 'raised':
            raise RuntimeError('Translated Sphinx build left requested documents pending')
        return run([], {})

    assert english_edits.publish_translation(renderer, ['a.rst'], OLD, NEW, render, object(),
                                             old_published=False) is None


class English(Renderer):
    """The English language's renderer (``EnglishRenderer.publish``)."""

    code = 'en'

    def publish(self, doc, old, new, *, old_published):
        self.calls.append((doc, old, new, old_published))
        return self.status


@pytest.mark.parametrize('old, new, reason', [(None, NEW, 'no previous source'),
                                              (OLD, None, 'no capture of the saved source')])
def test_without_both_captures_the_edit_is_not_attempted(prepared, capsys, old, new, reason):
    """CP8 C4d, test 6: no hold, no request to the renderer: the page renders natively."""
    held, renderer, english = [], Renderer(), English()

    def render(run):
        raise AssertionError('not rendered')

    assert english_edits.publish_translation(renderer, ['a.rst'], old, new, render, object(), old_published=True,
                                             hold=lambda: held.append(True)) is None
    assert english_edits.publish(english, ['a.rst'], old, new, old_published=True,
                                 hold=lambda: held.append(True), before_ack=lambda: held.append('ack')) is None
    assert held == [] and renderer.calls == [] and english.calls == []
    out = capsys.readouterr().out
    assert f'MIHR English edit not attempted for vi: {reason}' in out
    assert f'MIHR English edit not attempted for en: {reason}' in out


def test_the_english_edit_sends_both_captures_and_their_provenance():
    held, english = [], English()
    assert english_edits.publish(english, ['a.rst'], OLD, NEW, old_published=False, hold=lambda: held.append('hold'),
                                 before_ack=lambda: held.append('ack')) == 0
    assert english.calls == [('a', OLD, NEW, False)] and held == ['hold', 'ack']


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
