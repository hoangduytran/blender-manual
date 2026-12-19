"""The watcher's per-language renders as a component (``watcher.LanguageRenders``).

The whole sequence of one translation for a one-page English save, with a
fake launcher, serving process and renderer: the served view's hold, the
English edit published through the translated render, its acknowledgement,
the language's Find update, then one commit of page and Find (ENGLISH-RST
§6h-2). A refused edit renders natively under the same hold. Also the rule
for which warm renderers a batch keeps.

CP8 C4d: the previous version an edit needs is each language's entry in
``LanguageRenders.rendered_sources``, kept by the watcher across renderer
restarts, and the saved source is the watcher's one capture of the batch.
CP8 C4e: with environment Git, a page's first edit after a restart takes it
from the language's exact startup snapshot in the private MIHR repository.
"""

import os
from pathlib import Path
import shutil
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from livehtml import watcher  # pyright: ignore
from livehtml.source_snapshots import LiveSnapshots  # pyright: ignore
from livehtml.source_inventory import SourceInventory  # pyright: ignore
from livehtml.watcher import LanguageRenders, SearchUpdate  # pyright: ignore
from translations import catalogue_capture  # pyright: ignore
from translations import environment_authority, pending_invalidations, smart_mo_compile  # pyright: ignore
from translations.catalogue_capture import Capture  # pyright: ignore
from translations.mihr_repository import MihrRepository  # pyright: ignore

DOC = 'interface/selecting'
NAME = f'{DOC}.rst'
INCLUDES = {'includes': 'same'}
# A capture of an earlier revision of the page, observed by native Sphinx.
OLD = Capture(b'Old revision.\n', (1, 2, 14, 1_000, 1_000), 2_000)
CLOCK_TICK = catalogue_capture.CLOCK_TICK_FLOOR_NS / 1e9 + 0.005


def revise(path: Path, text: str) -> Capture:
    """Save *text* into *path*, as a writer's save the watcher reads after its debounce (not racy)."""
    path.write_text(text, encoding='utf-8')
    past = time.time_ns() - 10 * 10**9
    os.utime(path, ns=(past, past))
    time.sleep(CLOCK_TICK)  # the change time utime set
    return catalogue_capture.read(path)


class Renderer:
    code = 'vi'

    def __init__(self, events, status, change=None):
        self.events, self.status, self.closed, self.change = events, status, False, change
        self.sent = []

    def run(self, doc, old, new, argv, env, *, old_published, check=False):
        self.events.append(('english edit', doc))
        self.sent.append((old, new, old_published))
        if self.change is not None:
            self.change()
        return self.status

    def close(self):
        self.closed = True


class EnglishRenderer(Renderer):
    """The English language's own renderer (``EnglishRenderer.publish``)."""

    code = 'en'

    def publish(self, doc, old, new, *, old_published):
        return self.run(doc, old, new, None, None, old_published=old_published)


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
    english = SimpleNamespace(is_translated=False, po_path=None, doctree_dir=doctrees, output_dir=tmp_path / 'html')
    config = SimpleNamespace(source_dir=source, environment_git=False,
                             for_language=lambda code: english if code == 'en' else record)
    monkeypatch.setattr(smart_mo_compile.ShardRunConfig, 'from_build_config',
                        classmethod(lambda cls, config, code: SimpleNamespace(shard_lc_dir=shards)))
    monkeypatch.setattr(pending_invalidations, 'ticket',
                        lambda cfg, require_persisted_cache=False: SimpleNamespace(documents=()))
    monkeypatch.setattr(environment_authority, 'needs_native_preparation', lambda cfg: False)
    monkeypatch.setattr(watcher, 'serving_call', lambda endpoint, verb, **kw: events.append((verb, kw['language'])))
    monkeypatch.setattr(watcher, 'verified_search_seed', lambda config, code: True)

    def run_child(argv, env, check=False):
        events.append(('child', argv[0]))
        return int(argv[:2] == ['sphinx-build', 'fr'])  # fr's native render fails

    renders = LanguageRenders(config=config, launcher=Launcher(events), codes=['en', 'vi', 'fr'], root=tmp_path,
                              endpoint='/socket', run_child=run_child, fast=True, mihr=True,
                              english=True, quiet=True, read_includes=lambda directory: INCLUDES)
    renders.startup_search = False
    renders.compiled_includes.update(dict.fromkeys(['vi', 'fr'], INCLUDES))
    renders.page = source / NAME
    renders.new = revise(renders.page, 'New revision.\n')
    for code in renders.codes:
        renders.rendered_sources[code][NAME] = (OLD, False)
    return renders, events


def save(renders, code='vi', new=None):
    """One batch of the page's save for *code*, with the watcher's capture *new* (default: the fixture's)."""
    update = renders.build(code, None, sources=[NAME], captures={NAME: new or renders.new},
                           before_ack=lambda: renders.launcher.events.append(('acknowledged', code)))
    if code == 'en':
        return
    assert isinstance(update, SearchUpdate)
    assert renders.publish_search(code, update)


def test_a_published_edit_holds_the_view_until_page_and_find_commit_together(session):
    renders, events = session
    renders.edit_renderers['vi'] = renderer = Renderer(events, 0)
    save(renders)
    assert renderer.sent == [(OLD, renders.new, False)]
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


def test_a_restarted_renderer_publishes_the_next_save_from_the_kept_previous_version(session):
    """CP8 C4d, test 1 (§M run 34): v1 → v2 published, the renderer discarded, v3 published from v2.

    The previous version lives in the watcher, so a new renderer gets it; the
    builds read no source (the watcher's capture is the one read).
    """
    renders, events = session
    renders.edit_renderers['vi'] = first = Renderer(events, 0)
    reads = catalogue_capture.counts()[catalogue_capture.CaptureCount.READS]
    save(renders)
    assert renders.rendered_sources['vi'][NAME] == (renders.new, True)
    renders.discard_renderer('vi')
    assert first.closed and 'vi' not in renders.edit_renderers
    renders.edit_renderers['vi'] = second = Renderer(events, 0)
    v2 = renders.new
    v3 = revise(renders.page, 'Third revision.\n')
    reads += 1  # the test's own read of v3, standing for the watcher's
    save(renders, new=v3)
    assert second.sent == [(v2, v3, True)]
    assert renders.rendered_sources['vi'][NAME] == (v3, True)
    assert catalogue_capture.counts()[catalogue_capture.CaptureCount.READS] == reads


def test_each_language_keeps_its_own_previous_version(session):
    """CP8 C4d, test 3: en publishes v2, vi is refused and renders v2 natively, fr's native render fails.

    The next save sends each language its own previous version: en the v2 it
    published, vi the v2 native Sphinx read (observed). fr's failed render
    may have read v2 or not, so it has no previous version: its next save
    renders natively without asking its renderer.
    """
    renders, events = session
    renders.renderers['en'] = english = EnglishRenderer(events, 0)
    renders.edit_renderers['vi'] = vietnamese = Renderer(events, 3)
    renders.edit_renderers['fr'] = french = Renderer(events, 3)  # refused, then the native render fails
    french.code = 'fr'
    v2 = renders.new
    save(renders, 'en')
    save(renders, 'vi')
    with pytest.raises(RuntimeError, match='Sphinx fr exited 1'):
        renders.build('fr', None, sources=[NAME], captures={NAME: v2})
    assert renders.rendered_sources['en'][NAME] == (v2, True)
    assert renders.rendered_sources['vi'][NAME] == (v2, False)
    assert NAME not in renders.rendered_sources['fr']
    assert french.sent == [(OLD, v2, False)]

    v3 = revise(renders.page, 'Third revision.\n')
    renders.edit_renderers['vi'] = vietnamese = Renderer(events, 0)
    save(renders, 'en', v3)
    save(renders, 'vi', v3)
    events.clear()
    with pytest.raises(RuntimeError):
        renders.build('fr', None, sources=[NAME], captures={NAME: v3})
    assert english.sent[-1] == (v2, v3, True)
    assert vietnamese.sent == [(v2, v3, False)]
    assert len(french.sent) == 1 and ('english edit', DOC) not in events


@pytest.mark.parametrize('case', ['changed during the render', 'racy', 'taken after the render started'])
def test_a_capture_not_proven_read_by_the_render_is_not_kept(session, case):
    """CP8 C4d, test 4: verify-after, the racy guard and the capture's time before the render."""
    renders, events = session
    new = renders.new
    change = None
    if case == 'changed during the render':
        change = lambda: renders.page.write_text('Saved again during the render.\n', encoding='utf-8')
    elif case == 'racy':
        new = Capture(new.data, new.signature, new.signature[catalogue_capture.IdentityField.MODIFIED_NS] + 1)
        assert new.racy()
    else:
        new = Capture(new.data, new.signature, time.time_ns() + 10**12)
    renders.edit_renderers['vi'] = renderer = Renderer(events, 0, change)
    save(renders, new=new)
    assert renderer.sent == [(OLD, new, False)]
    assert NAME not in renders.rendered_sources['vi']


def test_without_a_previous_version_the_edit_is_not_attempted(session, capsys):
    """CP8 C4d, test 6: no round trip to the renderer, no hold before it; the page renders natively."""
    renders, events = session
    renders.rendered_sources['vi'].clear()
    renders.edit_renderers['vi'] = renderer = Renderer(events, 0)
    save(renders)
    assert renderer.sent == []
    assert events == [('native_begin', 'vi'), ('child', 'sphinx-build'), ('render', 'native', 0),
                      ('acknowledged', 'vi'), ('child', 'index-builder'), ('native_commit', 'vi')]
    assert 'MIHR English edit not attempted for vi: no previous source' in capsys.readouterr().out
    assert renders.rendered_sources['vi'][NAME] == (renders.new, False)  # what native Sphinx read


@pytest.mark.parametrize('environment_git', [False, True])
def test_startup_reads_every_english_page_once_for_all_languages(session, environment_git):
    """CP8 C4d, tests 8 and Q1: one read per page, shared by every language, as an observed source.

    The population itself does not depend on environment Git; ``run_live``
    runs it only without it (CP8 C4e: with it, ``bind_startup_snapshots``).
    A page saved since its inventory version, and a source that is not a
    page, are not kept.
    """
    renders, events = session
    renders.config.environment_git = environment_git
    for code in renders.codes:
        renders.rendered_sources[code].clear()
    source = renders.config.source_dir
    other, include, saved = source / 'other.rst', source / 'part.inc', source / 'saved.rst'
    for path in (other, include, saved):
        revise(path, f'{path.name}\n')
    inventory = SourceInventory(source, {name: catalogue_capture.signature(source / name)
                                         for name in (NAME, 'other.rst', 'part.inc', 'saved.rst')})
    revise(saved, 'Saved after startup.\n')
    reads = catalogue_capture.counts()[catalogue_capture.CaptureCount.READS]
    assert renders.observe_english_sources(inventory) == 2
    assert catalogue_capture.counts()[catalogue_capture.CaptureCount.READS] == reads + 3
    kept = renders.rendered_sources['en']
    assert sorted(kept) == [NAME, 'other.rst'] and all(published is False for _, published in kept.values())
    assert all(renders.rendered_sources[code] == kept for code in renders.codes)
    assert renders.rendered_sources['vi'][NAME][0] is kept[NAME][0]  # one object, shared
    renders.edit_renderers['vi'] = renderer = Renderer(events, 0)
    v2 = revise(renders.page, 'Edited after startup.\n')
    save(renders, new=v2)
    assert renderer.sent == [(kept[NAME][0], v2, False)]


def test_an_english_edit_batch_writes_no_catalogue(session):
    """CP8 C4d, test 10: the English path never writes a PO file (R9)."""
    renders, events = session
    po = renders.config.for_language('vi').po_path
    before = (po.read_bytes(), catalogue_capture.signature(po))
    renders.renderers['en'] = EnglishRenderer(events, 0)
    renders.edit_renderers['vi'] = Renderer(events, 0)
    save(renders, 'en')
    save(renders, 'vi')
    renders.edit_renderers['vi'] = Renderer(events, 3)  # refused: the native fallback too
    save(renders, 'vi', revise(renders.page, 'Third revision.\n'))
    assert (po.read_bytes(), catalogue_capture.signature(po)) == before


@pytest.mark.parametrize('outcome', ['succeeds', 'fails'])
def test_a_page_saved_during_another_batchs_render_loses_its_previous_version(session, outcome):
    """Review of 97957bdf2, B1: a native render may read every out-of-date page, not only its batch's.

    Page P is saved while another batch's page Q renders natively in vi.
    That render can read P's new bytes, so P's entry (v1) no longer names
    what vi's doctree holds: it is dropped, whether the render succeeds or
    fails, and P's next save renders natively instead of being sent v1. An
    entry whose file did not change stays.
    """
    renders, events = session
    source = renders.config.source_dir
    other, still = source / 'other.rst', source / 'still.rst'
    q = revise(other, 'Q, saved.\n')
    doctrees = renders.config.for_language('vi').doctree_dir
    for compiled in (doctrees / 'other.doctree', renders.root / 'shards' / 'other.mo'):
        compiled.write_text('x', encoding='utf-8')  # Q is compiled: a source-only batch
    kept = revise(still, 'Unchanged page.\n')
    v1 = renders.new
    rendered = renders.rendered_sources['vi']
    rendered.update({NAME: (v1, True), 'still.rst': (kept, False)})
    run_child = renders.run_child

    def native_render_while_p_is_saved(argv, env, check=False):
        renders.page.write_text('P, saved during the render of Q.\n', encoding='utf-8')
        status = run_child(argv, env, check)
        return 1 if outcome == 'fails' and argv[0] == 'sphinx-build' else status

    renders.run_child = native_render_while_p_is_saved
    if outcome == 'fails':
        with pytest.raises(RuntimeError):
            renders.build('vi', None, sources=['other.rst'], captures={'other.rst': q})
    else:
        renders.build('vi', None, sources=['other.rst'], captures={'other.rst': q})
    assert NAME not in rendered
    assert rendered['still.rst'] == (kept, False)
    assert ('other.rst' in rendered) is (outcome == 'succeeds')

    renders.run_child = run_child
    renders.edit_renderers['vi'] = renderer = Renderer(events, 0)
    save(renders, new=revise(renders.page, 'P, saved again.\n'))
    assert renderer.sent == []  # not sent v1: rendered natively


needs_git = pytest.mark.skipif(shutil.which('git') is None, reason='Git is required for the private store')


@pytest.fixture
def restart(session, tmp_path_factory):
    """Start a session again with environment Git: ``restart(during_startup=None, during_staging=None)`` -> ``(repository, bound)``.

    The association is empty, as after a restart. The startup inputs are
    staged (*during_staging* runs once Git has staged the English sources,
    before ``stage`` returns), the page's version is taken after the staging
    (``warm.inputs``, as ``run_live`` orders them), *during_startup* runs
    (while the startup generation renders), the startup records are queued,
    and every page is bound to the exact startup snapshots with that version.
    """
    renders, events = session
    config = renders.config  # the environment Git baselines are another test's (environment_git stays False)
    config.project_root, config.build_root = renders.root, renders.root
    config.path_for_private_git_livehtml = tmp_path_factory.mktemp('private').resolve()
    repository = MihrRepository(config.path_for_private_git_livehtml, config.project_root)
    lines, sessions = [], []
    stage = repository.stage

    def start(during_startup=None, during_staging=None):
        live = LiveSnapshots(config, repository, log=lambda line, **_: lines.append(line))
        sessions.append(live)
        renders.snapshots = live
        for code in renders.codes:
            renders.rendered_sources[code].clear()

        def stage_and_save(language, paths):
            staged = stage(language, paths)
            during_staging()
            return staged

        with patch.object(repository, 'stage', stage_and_save if during_staging else stage):
            handles = live.begin(renders.codes)
        versions = {NAME: catalogue_capture.signature(renders.page)}
        if during_startup is not None:
            during_startup()
        live.published(handles, renders.codes, startup=True)
        return repository, renders.bind_startup_snapshots(SourceInventory(config.source_dir, versions))

    yield start
    for live in sessions:
        live.close()


@needs_git
def test_the_first_edit_after_a_restart_reads_the_startup_snapshot_once(session, restart):
    """CP8 C4e, test 7: the previous version after a restart is the startup commit's; Git is read once.

    The first edit is sent the page as the language's exact startup snapshot
    holds it, captured under its startup version, observed (no startup state
    proves a MIHR publication). The second edit is sent the first edit's
    capture, from the association: no second Git read.
    """
    renders, events = session
    startup = renders.new  # the page the startup generation rendered
    repository, bound = restart()
    assert bound == ['en', 'fr', 'vi']
    assert all(renders.startup_sources[code] == {NAME: startup.signature} for code in renders.codes)
    renders.edit_renderers['vi'] = renderer = Renderer(events, 0)
    with patch.object(repository, 'blob', wraps=repository.blob) as blob:
        v2 = revise(renders.page, 'Edited after the restart.\n')
        save(renders, new=v2)
        (old, new, old_published), = renderer.sent
        assert (old.data, old.signature, old_published, new) == (startup.data, startup.signature, False, v2)
        assert old.read_ns > startup.read_ns and not old.racy()
        assert blob.call_count == 1
        assert renders.rendered_sources['vi'][NAME] == (v2, True) and NAME not in renders.startup_sources['vi']
        v3 = revise(renders.page, 'Edited again.\n')
        save(renders, new=v3)
        assert renderer.sent[1] == (v2, v3, True)
        assert blob.call_count == 1
    assert renders.startup_sources['fr'] == {NAME: startup.signature}  # each language binds its own


@needs_git
def test_a_startup_snapshot_that_was_not_exact_gives_a_native_first_edit(session, restart, capsys):
    """CP8 C4e, test 7: a language whose startup inputs changed during startup has no startup snapshot.

    vi's catalogue (also fr's in this fixture) is saved while the startup
    generation renders, so their startup snapshots are not exact: their first
    edit is not attempted and renders natively. English stays bound.
    """
    renders, events = session
    po = renders.config.for_language('vi').po_path
    repository, bound = restart(during_startup=lambda: po.write_text('saved during startup', encoding='utf-8'))
    assert bound == ['en']
    assert renders.startup_sources['vi'] == renders.startup_sources['fr'] == {}
    renders.edit_renderers['vi'] = renderer = Renderer(events, 0)
    with patch.object(repository, 'blob', wraps=repository.blob) as blob:
        save(renders, new=revise(renders.page, 'Edited after the restart.\n'))
    assert renderer.sent == [] and blob.call_count == 0
    assert 'MIHR English edit not attempted for vi: no previous source' in capsys.readouterr().out


@needs_git
def test_a_page_saved_during_another_batchs_render_loses_its_startup_binding(session, restart):
    """Review of 97957bdf2, B1, for the startup bindings (CP8 C4e).

    Page P is saved while another batch's page Q renders in vi; that render
    may read P's new bytes, so P's startup snapshot no longer names what vi's
    doctree holds. P's binding is dropped and its next save renders natively
    without a Git read; another language's binding stays.
    """
    renders, events = session
    source = renders.config.source_dir
    q = revise(source / 'other.rst', 'Q, saved.\n')
    doctrees = renders.config.for_language('vi').doctree_dir
    for compiled in (doctrees / 'other.doctree', renders.root / 'shards' / 'other.mo'):
        compiled.write_text('x', encoding='utf-8')  # Q is compiled: a source-only batch
    repository, bound = restart()
    assert NAME in renders.startup_sources['vi']
    run_child = renders.run_child

    def native_render_while_p_is_saved(argv, env, check=False):
        renders.page.write_text('P, saved during the render of Q.\n', encoding='utf-8')
        return run_child(argv, env, check)

    renders.run_child = native_render_while_p_is_saved
    renders.build('vi', None, sources=['other.rst'], captures={'other.rst': q})
    assert NAME not in renders.startup_sources['vi'] and NAME in renders.startup_sources['fr']
    renders.run_child = run_child
    renders.edit_renderers['vi'] = renderer = Renderer(events, 0)
    with patch.object(repository, 'blob', wraps=repository.blob) as blob:
        save(renders, new=revise(renders.page, 'P, saved again.\n'))
    assert renderer.sent == [] and blob.call_count == 0


@needs_git
def test_a_save_during_the_startup_staging_gives_a_racy_first_previous_version(session, restart):
    """Review of 3a760471a, B1 (the reviewer's probe): a save while the startup inputs are staged.

    Git has read the page when it is saved (the rest of a large staging
    still runs), so the version ``warm.inputs`` takes names the saved bytes;
    the save is undone before the startup record, which is therefore exact
    and holds the original bytes. The first edit is sent those bytes under
    the saved version: the capture must be racy (its read time precedes the
    staging), so that ``publish_edit`` refuses it and the page renders
    natively, never a capture that claims bytes the version does not name.
    """
    renders, events = session
    original = renders.page.read_bytes()
    times = {}

    def save_during_staging():
        renders.page.write_bytes(b'Saved while Git staged the startup inputs.\n')
        times['saved'] = catalogue_capture.signature(renders.page)
        time.sleep(CLOCK_TICK)  # the rest of the staging (longer than the clock floor)

    def undo_before_the_record():
        time.sleep(CLOCK_TICK)
        renders.page.write_bytes(original)

    repository, bound = restart(during_startup=undo_before_the_record, during_staging=save_during_staging)
    assert bound == ['en', 'fr', 'vi'] and renders.startup_sources['vi'] == {NAME: times['saved']}
    renders.edit_renderers['vi'] = renderer = Renderer(events, 0)
    save(renders, new=revise(renders.page, 'Edited after the restart.\n'))
    (old, new, old_published), = renderer.sent
    assert (old.data, old.signature, old_published) == (original, times['saved'], False)
    assert old.racy()


@needs_git
def test_a_failed_git_read_of_the_startup_snapshot_renders_natively(session, restart, capsys):
    """Review of 3a760471a, S2 (M16): Git cannot read the page from the startup commit.

    The error is reported and the edit renders natively; the batch does not
    fail, and the binding is spent.
    """
    renders, events = session
    repository, bound = restart()
    renders.edit_renderers['vi'] = renderer = Renderer(events, 0)
    with patch.object(repository, 'blob', side_effect=RuntimeError('git cat-file failed')):
        save(renders, new=revise(renders.page, 'Edited after the restart.\n'))
    assert renderer.sent == [] and NAME not in renders.startup_sources['vi']
    out = capsys.readouterr().out
    assert f'MIHR English previous version unavailable for vi {NAME}: git cat-file failed' in out
    assert 'MIHR English edit not attempted for vi: no previous source' in out


@needs_git
def test_the_startup_binding_is_the_trusted_inventory_version(session, restart):
    """Review of 3a760471a, S2 (M18): a page is bound with its inventory version, not its current status.

    The trusted inventory names the version every environment read; the
    page's status at binding time may differ (a touch), and is not what the
    startup render read.
    """
    renders, events = session
    restart()
    current = catalogue_capture.signature(renders.page)
    inventory_version = (*current[:-2], current[-2] - 10**9, current[-1] - 10**9)
    bound = renders.bind_startup_snapshots(SourceInventory(renders.config.source_dir, {NAME: inventory_version}))
    assert bound == ['en', 'fr', 'vi']
    assert all(renders.startup_sources[code] == {NAME: inventory_version} for code in renders.codes)
