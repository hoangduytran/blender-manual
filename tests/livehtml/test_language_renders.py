"""The watcher's per-language renders as a component (``watcher.LanguageRenders``).

The whole sequence of one translation for a one-page English save, with a
fake launcher, serving process and renderer: the served view's hold, the
English edit published through the translated render, its acknowledgement,
the language's Find update, then one commit of page and Find (ENGLISH-RST
§6h-2). A refused edit renders natively under the same hold. Also the rule
for which warm renderers a batch keeps.
"""

from types import SimpleNamespace

import pytest

from livehtml import watcher  # pyright: ignore
from livehtml.watcher import LanguageRenders, SearchUpdate  # pyright: ignore
from translations import environment_authority, pending_invalidations, smart_mo_compile  # pyright: ignore

DOC = 'interface/selecting'
INCLUDES = {'includes': 'same'}


class Renderer:
    code = 'vi'

    def __init__(self, events, status):
        self.events, self.status, self.closed = events, status, False

    def run(self, doc, argv, env, *, check=False):
        self.events.append(('english edit', doc))
        return self.status

    def close(self):
        self.closed = True


class Commands:
    ENV_SOURCE_EVENTS = 'BF_SPHINX_SOURCE_EVENTS'

    def __init__(self, events):
        self.events = events

    def child_environment(self, config, code, source_events=()):
        return {self.ENV_SOURCE_EVENTS: '1'} if source_events else {}

    def sphinx_build_argv(self, config, code, **kwargs):
        return ['sphinx-build', code]

    def index_builder_argv(self, config, code):
        return ['index-builder', code]


class Launcher:
    def __init__(self, events):
        self.events = events
        self.commands = Commands(events)

    def run_sphinx(self, config, code, argv, env, run, *, before_ack=None, **kwargs):
        status = run(argv, env)
        self.events.append(('render', 'edit' if isinstance(run, type(lambda: 0)) and run.__name__ == '<lambda>'
                            else 'native', status))
        if not status and before_ack is not None:
            before_ack()
        return status


@pytest.fixture
def session(tmp_path, monkeypatch):
    events = []
    source, doctrees, shards = tmp_path / 'src', tmp_path / 'doctrees', tmp_path / 'shards'
    for path in (source / f'{DOC}.rst', doctrees / f'{DOC}.doctree', shards / f'{DOC}.mo', tmp_path / 'vi.po'):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('x', encoding='utf-8')
    record = SimpleNamespace(is_translated=True, po_path=tmp_path / 'vi.po', doctree_dir=doctrees,
                             output_dir=tmp_path / 'html')
    config = SimpleNamespace(source_dir=source, environment_git=False, for_language=lambda code: record)
    monkeypatch.setattr(smart_mo_compile.ShardRunConfig, 'from_build_config',
                        classmethod(lambda cls, config, code: SimpleNamespace(shard_lc_dir=shards)))
    monkeypatch.setattr(pending_invalidations, 'ticket',
                        lambda cfg, require_persisted_cache=False: SimpleNamespace(documents=()))
    monkeypatch.setattr(environment_authority, 'needs_native_preparation', lambda cfg: False)
    monkeypatch.setattr(watcher, 'serving_call', lambda endpoint, verb, **kw: events.append((verb, kw['language'])))
    monkeypatch.setattr(watcher, 'verified_search_seed', lambda config, code: True)

    def run_child(argv, env, check=False):
        events.append(('child', argv[0]))
        return 0

    renders = LanguageRenders(config=config, launcher=Launcher(events), codes=['en', 'vi'], root=tmp_path,
                              endpoint='/socket', run_child=run_child, fast=True, mihr=True,
                              english=True, quiet=True, read_includes=lambda directory: INCLUDES)
    renders.startup_search = False
    renders.compiled_includes['vi'] = INCLUDES
    return renders, events


def save(renders):
    update = renders.build('vi', [DOC], sources=[f'{DOC}.rst'], before_ack=lambda: renders.launcher.events.append(
        ('acknowledged', 'vi')))
    assert isinstance(update, SearchUpdate)
    assert renders.publish_search('vi', update)


def test_a_published_edit_holds_the_view_until_page_and_find_commit_together(session):
    renders, events = session
    renders.edit_renderers['vi'] = renderer = Renderer(events, 0)
    save(renders)
    assert events == [
        ('native_begin', 'vi'),           # the served view is held
        ('english edit', DOC),            # the page is published
        ('render', 'edit', 0),            # through the translated render's ticket
        ('acknowledged', 'vi'),
        ('child', 'index-builder'),       # the language's Find, from PO and sources
        ('native_commit', 'vi'),          # page and Find become visible together
    ]
    assert renders.edit_renderers['vi'] is renderer and not renderer.closed
    assert 'vi' in renders.baseline_due or not renders.config.environment_git


def test_a_refused_edit_renders_natively_under_the_same_hold(session):
    renders, events = session
    renders.edit_renderers['vi'] = renderer = Renderer(events, 3)
    save(renders)
    assert events == [
        ('native_begin', 'vi'),
        ('english edit', DOC),
        ('render', 'edit', 3),            # refused
        ('native_begin', 'vi'),           # still held (idempotent) before the native render
        ('child', 'sphinx-build'),
        ('render', 'native', 0),
        ('acknowledged', 'vi'),
        ('child', 'index-builder'),
        ('native_commit', 'vi'),
    ]
    assert renderer.closed and 'vi' not in renders.edit_renderers and 'vi' in renders.needs_prime


def test_without_a_warm_edit_renderer_the_page_renders_natively(session):
    renders, events = session
    save(renders)
    assert [event for event in events if event[0] in {'english edit', 'render'}] == [('render', 'native', 0)]
    assert events[0] == ('native_begin', 'vi') and events[-1] == ('native_commit', 'vi')


@pytest.mark.parametrize('one_source, english, closed, closed_edits', [
    (True, True, ['vi', 'fr'], []),                  # one page: English and edit renderers stay
    (True, False, ['en', 'vi', 'fr'], []),
    (False, True, ['en', 'vi', 'fr'], ['vi', 'fr']),  # anything else closes them all
])
def test_which_warm_renderers_a_batch_closes(one_source, english, closed, closed_edits):
    renderers = dict.fromkeys(['en', 'vi', 'fr'])
    edits = dict.fromkeys(['vi', 'fr'])
    assert LanguageRenders.batch_discards(renderers, edits, one_source=one_source, english=english) == (
        closed, closed_edits)


def test_a_one_page_batch_keeps_the_translations_edit_renderers(session):
    """The defect run22 found: a one-page batch closed the edit renderer with the PO renderer."""
    renders, events = session
    po_renderer, edit_renderer = Renderer(events, 0), Renderer(events, 0)
    renders.renderers['vi'] = po_renderer
    renders.edit_renderers['vi'] = edit_renderer
    renders.invalidate_warm(one_source=True)
    assert po_renderer.closed and not edit_renderer.closed and renders.edit_renderers == {'vi': edit_renderer}
    renders.invalidate_warm(one_source=False)
    assert edit_renderer.closed and renders.edit_renderers == {}


@pytest.mark.parametrize('startup', [False, True])
def test_a_native_render_records_the_environment_baseline_only_after_startup(session, monkeypatch, startup):
    """After a native render of a language without a warm renderer, ``build`` refreshes its environment Git
    baseline with the language's shard, as an upkeep after startup (CP8 C4c review S2). During startup
    ``run_live`` records the baselines itself, after every language has settled.
    """
    renders, events = session
    calls = []
    monkeypatch.setattr(environment_authority, 'bootstrap',
                        lambda config, code, shard, *, startup: calls.append((code, shard, startup)))
    renders.config.environment_git = renders.config.environment_git_authoritative = True
    shard = SimpleNamespace(language='vi')
    renders.environment_shards = {'vi': shard}
    renders.startup_search = startup
    renders.build('vi', [DOC], sources=[f'{DOC}.rst'])
    assert calls == ([] if startup else [('vi', shard, False)])
