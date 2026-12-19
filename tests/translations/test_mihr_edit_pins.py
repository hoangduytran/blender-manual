"""English edits of a translation under authoritative environment Git: edit pins (ENGLISH-RST §6h-4, T2).

An English edit keeps the compiler generation and leaves nothing pending.
Its environment is committed to Git, the native pickle is dropped, the
page, doctree and index are replaced, and the receipt records the commit
as an edit pin last. The pin is used while its sources match; otherwise
recovery starts from its base and native Sphinx reads the page again.
Each case ends equal to a clean native build of the same sources.
"""

from dataclasses import replace
import json
import os
from pathlib import Path
import pickle
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from common.constants import ENV_LIVEHTML_MIHR, ENV_MIHR_MARKERS
from common import build_commands
from translations import catalogue_capture
from translations import environment_authority as authority
from translations.compiler_receipt import receipt_path
from translations.environment_authority import edit_pin_base_locked
from translations.pending_invalidations import FIELD, RenderTicket, render_lock, ticket

from test_mihr_multidoc_native import DISTINCT, NativeWorkspace, git_workspace
from unittest.mock import patch

UNTRANSLATED = 'An untranslated English paragraph.'
OTHER = 'Another untranslated English paragraph.'
EDITED = 'An untranslated English paragraph, now edited.'
AGAIN = 'An untranslated English paragraph, edited twice.'
CLOCK_TICK = catalogue_capture.CLOCK_TICK_FLOOR_NS / 1e9 + 0.005
REFUSED = 3
# Receipts written by the edit-pin code of 5ea90b0e2, before CP8 C4b moved it (``generate.py`` beside them).
OLD_RECEIPTS = Path(__file__).resolve().parent / 'data' / 'edit_pin_receipts_5ea90b0e2'

_EDIT = '''
import os
from pathlib import Path
import pickle
import sys
from tempfile import TemporaryDirectory
from common.build_config import MultiLanguageBuildConfig
from common.constants import ENV_BUILD_CONFIG
from sphinx.application import Sphinx
from sphinx.util.docutils import docutils_namespace, patch_docutils
from translations import catalogue_capture
from translations import environment_authority as authority
from translations.mihr_english import EnvironmentEdit, publish_edit
from translations.mihr_rst_edit import Refused
from translations.pending_invalidations import render_lock, ticket_locked
from translations.smart_mo_compile import ShardRunConfig

config = MultiLanguageBuildConfig.from_json(os.environ[ENV_BUILD_CONFIG])
lang = config.for_language('vi')
cfg = ShardRunConfig.from_build_config(config, 'vi')
doc, old, mode, provenance = sys.argv[1:5]
seed = authority.read_pin(cfg)
if mode == 'kill-before-commit':
    EnvironmentEdit.commit = lambda *args: os._exit(83)
elif mode == 'kill-before-receipt':
    EnvironmentEdit.acknowledge = lambda *args: os._exit(83)


class Recovered(Sphinx):
    def _init_env(self, freshenv):
        if seed is None:
            return super()._init_env(freshenv)
        env = authority.store_for_pin(cfg, seed).recover(seed['revision'])
        env.setup(self)
        self._fresh_env_used = False
        return env


with TemporaryDirectory(prefix='.english-edit-', dir=lang.doctree_dir) as stage, \\
        patch_docutils(config.source_dir), docutils_namespace():
    app = Recovered(config.source_dir, config.source_dir, lang.output_dir, lang.doctree_dir, 'html',
                    confoverrides={'language': 'vi'}, parallel=1)
    new = catalogue_capture.read(Path(app.env.doc2path(doc)))
    try:
        with render_lock(cfg):
            edit = EnvironmentEdit(cfg, seed, ticket_locked(cfg))
            publish_edit(app, doc, pickle.loads(Path(old).read_bytes()), new, Path(stage),
                         lang.doctree_dir / 'environment.pickle', edit,
                         old_published=provenance == 'published')
    except Refused as exc:
        print(f'refused: {exc}')
        sys.exit(3)
'''


class EditWorkspace(NativeWorkspace):
    __test__ = False
    EXTRA = {'y': (UNTRANSLATED + '\n', {}), 'w': (OTHER + '\n', {})}


@pytest.fixture
def pinned(tmp_path):
    """A complete pin of a catalogue generation published through MIHR, with nothing pending."""
    state = EditWorkspace()
    with patch.dict(os.environ, {ENV_LIVEHTML_MIHR: '1', ENV_MIHR_MARKERS: '1'}):
        try:
            state.setUp()
            store, native = git_workspace(state)
            assert authority.record_completed(state.cfg, store, store._head()) is not None
            compiled = state.change({DISTINCT[0]: 'Đoạn đầu đã được dịch lại.'})
            state.render('git-direct')
            assert compiled.persist()
            pin = authority.read_pin(state.cfg)
            assert pin['kind'] == authority.PIN_COMPLETE and not native.exists() and not ticket(state.cfg).documents
            state.scratch = tmp_path
            yield state, store, native, pin
        finally:
            state.doCleanups()


def receipt(state):
    return json.loads(receipt_path(state.cfg).read_bytes())


def save(state, old, new, doc='y'):
    """The writer's save of *doc*; returns the capture of the source before it (the warm renderer's)."""
    source = state.src / f'{doc}.rst'
    captured = state.scratch / f'capture-{time.monotonic_ns()}'
    captured.write_bytes(pickle.dumps(catalogue_capture.read(source)))
    text = source.read_text(encoding='utf-8').replace(old, new, 1)
    staged = source.with_suffix('.tmp')
    staged.write_text(text, encoding='utf-8')
    staged.replace(source)
    time.sleep(CLOCK_TICK)  # LiveHTML reads a save after its debounce, past the racy window
    return captured


def edit(state, captured, mode='publish', status=0, doc='y', *, published=False):
    """Publish the save from *captured*: observed after a native build, or *published* by the previous edit."""
    env = build_commands.child_environment(state.config, 'vi')
    provenance = 'published' if published else 'observed'
    process = subprocess.run([sys.executable, '-B', '-c', _EDIT, doc, str(captured), mode, provenance], env=env,
                             capture_output=True, text=True)
    state.log = process.stdout + process.stderr
    assert process.returncode == status, state.log
    return state.log


def page(state):
    return (state.record.output_dir / 'y.html').read_bytes()


def published(state, native):
    """Pages, doctrees, the native search index and the environment's read state."""
    env = pickle.loads(native.read_bytes())
    out, trees = state.record.output_dir, state.record.doctree_dir
    return dict(
        html={doc: (out / f'{doc}.html').read_bytes() for doc in ('x', 'y', 'z', 'w')},
        doctrees={doc: pickle.loads((trees / f'{doc}.doctree').read_bytes()).pformat() for doc in ('y', 'z', 'w')},
        titles={doc: env.titles[doc].astext() for doc in sorted(env.all_docs)},
        search_index=(out / 'searchindex.js').read_bytes())


def clean_native(state, native):
    """The same sources and catalogue rendered by native Sphinx from nothing (the oracle)."""
    state.config = replace(state.config, environment_git=False, environment_git_authoritative=False)
    state.cfg = replace(state.cfg, build=state.config)
    state.config.write_snapshots()
    native.unlink()
    for path in (*state.record.doctree_dir.glob('*.doctree'), *state.record.output_dir.glob('*.html'),
                 state.record.output_dir / 'searchindex.js'):
        path.unlink()
    state.render(durable=False)
    return published(state, native)


def test_an_english_edit_is_committed_and_recorded_as_an_edit_pin(pinned):
    state, store, native, parent = pinned
    edit(state, save(state, UNTRANSLATED, EDITED))
    assert EDITED.encode() in page(state)
    pin = authority.read_pin(state.cfg)
    assert pin['kind'] == authority.PIN_EDIT and list(pin['sources']) == ['y']
    assert pin['base'] == dict(parent, kind=authority.PIN_COMPLETE) and pin['compiler'] == parent['compiler']
    store.verify_authoritative(pin)
    assert not native.exists()
    # The edit leaves the generation acknowledged and nothing pending.
    state_after = receipt(state)[FIELD]
    assert not state_after['pending'] and state_after['rendered_generation'] == state_after['compiled_generation']
    assert pin['base']['revision'] in authority.protected_revisions(state.cfg)


def test_a_native_render_after_the_edit_reads_nothing_again_and_equals_a_clean_build(pinned, capsys):
    state, store, native, _ = pinned
    edit(state, save(state, UNTRANSLATED, EDITED))
    state.render()
    log = capsys.readouterr().out + state.log
    assert 'edit pin materialized' in log and 'edit pin base materialized' not in log
    assert '0 added, 0 changed, 0 removed' in state.log
    assert published(state, native) == clean_native(state, native)


def test_after_a_later_save_recovery_starts_from_the_base_and_reads_the_page_again(pinned, capsys):
    state, store, native, _ = pinned
    edit(state, save(state, UNTRANSLATED, EDITED))
    save(state, EDITED, AGAIN)  # not published: the renderer refused or the watcher stopped
    state.render()
    log = capsys.readouterr().out + state.log
    assert "edit pin base materialized" in log and "pages read again: ['y']" in log
    assert '0 added, 1 changed, 0 removed' in state.log
    assert AGAIN.encode() in page(state)
    assert published(state, native) == clean_native(state, native)


def test_a_second_edit_accumulates_its_sources_over_the_same_base(pinned):
    state, store, native, parent = pinned
    edit(state, save(state, UNTRANSLATED, EDITED))
    first = authority.read_pin(state.cfg)
    edit(state, save(state, EDITED, AGAIN), published=True)
    second = authority.read_pin(state.cfg)
    assert second['base'] == first['base'] and second['revision'] != first['revision']
    assert second['sources']['y'] != first['sources']['y']
    assert AGAIN.encode() in page(state)
    state.render()
    assert '0 added, 0 changed, 0 removed' in state.log
    assert published(state, native) == clean_native(state, native)


@pytest.mark.parametrize('mode', ['kill-before-commit', 'kill-before-receipt'])
def test_a_kill_during_the_edit_leaves_the_parent_pin_and_native_sphinx_reads_the_page(pinned, mode, capsys):
    state, store, native, parent = pinned
    before = receipt(state)
    edit(state, save(state, UNTRANSLATED, EDITED), mode, status=83)
    assert receipt(state) == before and authority.read_pin(state.cfg) == parent
    state.render()
    log = capsys.readouterr().out + state.log
    assert 'complete pin materialized' in log and '0 added, 1 changed, 0 removed' in state.log
    assert EDITED.encode() in page(state)
    assert published(state, native) == clean_native(state, native)


def test_an_edit_is_refused_while_a_catalogue_generation_is_pending(pinned):
    state, store, native, parent = pinned
    state.change({DISTINCT[1]: 'Một thay đổi danh mục đang chờ.'})
    pending = ticket(state.cfg)
    files = {path: path.read_bytes() for path in state.record.output_dir.glob('*.html')}
    captured = save(state, UNTRANSLATED, EDITED)
    assert 'refused: No edit pin can be recorded' in edit(state, captured, status=REFUSED)
    assert {path: path.read_bytes() for path in files} == files
    assert authority.read_pin(state.cfg) is None or authority.read_pin(state.cfg) == parent
    assert ticket(state.cfg) == pending


def test_an_edit_pin_needs_the_acknowledged_generation(pinned):
    state, store, native, parent = pinned
    current = ticket(state.cfg)
    older = RenderTicket(current.language, current.epoch, current.generation - 1, current.fingerprint, ())
    with render_lock(state.cfg), pytest.raises(RuntimeError, match='acknowledged generation'):
        edit_pin_base_locked(state.cfg, older, parent)
    with render_lock(state.cfg), pytest.raises(RuntimeError, match='pin changed'):
        edit_pin_base_locked(state.cfg, current, None)
    with render_lock(state.cfg):
        assert edit_pin_base_locked(state.cfg, current, parent)[1] == dict(parent, kind=authority.PIN_COMPLETE)


def test_a_catalogue_change_after_an_edit_renders_from_the_edit_pin_without_a_full_rebuild(pinned, capsys):
    """The edit pin stays valid while the next generation is pending, as a complete pin does (review of e485d97a)."""
    state, store, native, _ = pinned
    edit(state, save(state, UNTRANSLATED, EDITED))
    state.change({DISTINCT[1]: 'Một thay đổi danh mục sau khi sửa.'})
    assert authority.read_pin(state.cfg)['kind'] == authority.PIN_EDIT
    state.render()
    log = capsys.readouterr().out + state.log
    assert 'edit pin materialized' in log and 'fresh native build' not in log
    assert '0 added, 1 changed, 0 removed' in state.log  # z only: y is current in the edit pin
    assert not ticket(state.cfg).documents
    assert published(state, native) == clean_native(state, native)


def test_a_catalogue_change_after_an_edit_and_a_later_save_recovers_from_the_base(pinned, capsys):
    state, store, native, _ = pinned
    edit(state, save(state, UNTRANSLATED, EDITED))
    save(state, EDITED, AGAIN)
    state.change({DISTINCT[1]: 'Một thay đổi danh mục sau khi sửa.'})
    state.render()
    log = capsys.readouterr().out + state.log
    assert 'edit pin base materialized' in log and 'fresh native build' not in log
    assert '0 added, 2 changed, 0 removed' in state.log
    assert published(state, native) == clean_native(state, native)


def test_an_edit_of_the_native_environment_drops_it_and_takes_the_completed_pin_as_base(pinned, capsys):
    """After a native render the pickle is the environment: the edit commits from its baseline."""
    state, store, native, _ = pinned
    state.render()  # native: the receipt pin is cleared and the pickle is authoritative again
    assert authority.read_pin(state.cfg) is None and native.exists()
    revision, _ = store.bootstrap(native)  # as the watcher does after a native render
    completed = authority.record_completed(state.cfg, store, revision)
    assert completed is not None
    edit(state, save(state, UNTRANSLATED, EDITED))
    pin = authority.read_pin(state.cfg)
    assert pin['kind'] == authority.PIN_EDIT and pin['base'] == completed
    assert not native.exists() and authority.guarded(state.record.doctree_dir)
    save(state, EDITED, AGAIN)
    state.render()
    log = capsys.readouterr().out + state.log
    assert 'edit pin base materialized' in log and '0 added, 1 changed, 0 removed' in state.log
    assert published(state, native) == clean_native(state, native)


def test_an_edit_of_the_native_environment_needs_its_completed_pin(pinned):
    state, store, native, _ = pinned
    state.render()
    assert authority.read_pin(state.cfg) is None
    files = {path: path.read_bytes() for path in (*state.record.output_dir.glob('*.html'), native)}
    captured = save(state, UNTRANSLATED, EDITED)
    assert 'needs its completed pin' in edit(state, captured, status=REFUSED)
    assert {path: path.read_bytes() for path in files} == files



def test_a_second_edit_of_another_page_keeps_both_pages_sources(pinned, capsys):
    state, store, native, _ = pinned
    edit(state, save(state, UNTRANSLATED, EDITED))
    edit(state, save(state, OTHER, OTHER.replace('paragraph', 'paragraph, edited'), 'w'), doc='w')
    pin = authority.read_pin(state.cfg)
    assert sorted(pin['sources']) == ['w', 'y']
    state.render()
    assert 'edit pin materialized' in capsys.readouterr().out + state.log
    assert '0 added, 0 changed, 0 removed' in state.log
    assert published(state, native) == clean_native(state, native)


def test_after_two_pages_a_later_save_of_one_recovers_both_from_the_base(pinned, capsys):
    state, store, native, _ = pinned
    edit(state, save(state, UNTRANSLATED, EDITED))
    edit(state, save(state, OTHER, OTHER.replace('paragraph', 'paragraph, edited'), 'w'), doc='w')
    save(state, EDITED, AGAIN)
    state.render()
    assert 'edit pin base materialized' in capsys.readouterr().out + state.log
    assert '0 added, 2 changed, 0 removed' in state.log
    assert published(state, native) == clean_native(state, native)


@pytest.mark.parametrize('mode', ['kill-before-commit', 'kill-before-receipt'])
def test_a_kill_during_an_edit_of_the_native_environment_recovers_a_correct_build(pinned, mode, capsys):
    state, store, native, _ = pinned
    state.render()
    revision, _ = store.bootstrap(native)
    assert authority.record_completed(state.cfg, store, revision) is not None
    before = receipt(state)
    edit(state, save(state, UNTRANSLATED, EDITED), mode, status=83)
    assert receipt(state) == before and authority.read_pin(state.cfg) is None
    # Before the commit nothing changed; after it the pickle is dropped and
    # the guard set, so recovery starts from the completed pin.
    assert native.exists() == (mode == 'kill-before-commit')
    state.render(durable=False)  # nothing pending: no document proof, as LiveHTML renders an English save
    log = capsys.readouterr().out + state.log
    assert 'fresh native build' not in log and '0 added, 1 changed, 0 removed' in state.log
    if mode == 'kill-before-receipt':
        assert 'completed pin materialized' in log
    assert EDITED.encode() in page(state)
    assert published(state, native) == clean_native(state, native)


def test_an_old_receipt_holding_an_edit_pin_loads_and_is_recorded_with_identical_bytes(tmp_path):
    """CP8 C4b (plan §4 test 12): moving the edit-pin rules changed no receipt byte.

    ``after.json`` holds an edit pin written by ``record_edit_pin_locked`` of
    5ea90b0e2 into ``before.json``. Loaded by the moved rules, it gives its
    base and sources back and stays byte-identical; recording the same edit
    into ``before.json`` again writes exactly ``after.json``.
    """
    inputs = json.loads((OLD_RECEIPTS / 'inputs.json').read_text())
    old = (OLD_RECEIPTS / 'after.json').read_bytes()
    cfg = SimpleNamespace(language='vi', cache_dir=tmp_path)
    path = receipt_path(cfg)
    path.write_bytes(old)
    stored = json.loads(old)[authority.RECEIPT_PIN]
    current = ticket(cfg)
    assert authority.read_pin(cfg) == stored and stored['kind'] == authority.PIN_EDIT
    with render_lock(cfg):
        _, base, earlier = edit_pin_base_locked(cfg, current, stored)
    assert base == inputs['parent'] and earlier == inputs['sources']
    assert path.read_bytes() == old
    path.write_bytes((OLD_RECEIPTS / 'before.json').read_bytes())
    with render_lock(cfg):
        authority.record_edit_pin_locked(cfg, current, inputs['parent'], inputs['pin'], inputs['sources'])
    assert path.read_bytes() == old
