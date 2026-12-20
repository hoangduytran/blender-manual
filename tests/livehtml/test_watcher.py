import ast
import contextlib
import io
import json
import logging
import queue
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools'))
from resources.prepared_tree import lock, session
from livehtml.watcher import (Routing,Coordinator,SearchUpdate,EventStream,CONTROL,ROOT,MARKER,request_stop)
from resources.prepared_tree import STABLE_LAYOUT, override_inventory, prepare
from resources.image_geometry import REFS
from resources.images import signature
from livehtml.sphinx_documents import referenced_images


def svg(w=10,h=10,color='red'):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}"><rect width="{w}" height="{h}" fill="{color}"/></svg>'


class Stage6Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.repo=Path(self.tmp.name).resolve(); self.root=self.repo/ROOT
        self.root.mkdir(); (self.root/MARKER).touch(); (self.root/STABLE_LAYOUT).touch(); (self.root/CONTROL).mkdir()
        self.images=self.repo/'manual/images'; self.images.mkdir(parents=True)
        self.theme=self.repo/'build_files/theme'; self.theme.mkdir(parents=True)
        self.own=self.repo/'locale/vi/images'; self.own.mkdir(parents=True)
        self.static=self.repo/'locale/vi/_static'; self.static.mkdir(parents=True)
        self.po=self.repo/'locale/vi/LC_MESSAGES/a.po'; self.po.parent.mkdir(); self.po.write_text('po')
        (self.repo/'tools').mkdir()
        self.a=self.images/'a.svg'; self.a.write_text(svg()); (self.images/'b.svg').write_text(svg())
        for n in ('theme.css','script.js','font.woff2','icon.svg'): (self.theme/n).write_text('one')
        self.rst=self.repo/'manual/index.rst'; self.rst.write_text('Fixture')
        self.reports=[]; self.builds=[]; self.reloads=[]; self.source_builds=[]
        self.router=Routing(self.repo,['en','vi'],[])
        self.prepare()
        for c in ['en','vi']:
            (self.root/c/REFS).write_text(json.dumps({'a.svg':['index'],'b.svg':['nested/page']}))
        self.html=self.root/'en/index.html'; self.html.write_text('existing')
        self.doctree=self.root/'.doctrees/en/index.doctree'; self.doctree.parent.mkdir(parents=True); self.doctree.write_text('existing')
        self.before=[signature(self.html),signature(self.doctree)]
        self.c=Coordinator(self.router,self.prepare,self.build,reload=lambda:self.reloads.append(1))
        self.reports.clear()
    def prepare(self):
        r=prepare(self.repo,['vi','en'],roots=[]);r['sphinx_build_calls']=0;self.reports.append(r);return r
    def build(self,code,docs,po,sources):
        self.builds.append((code,docs,po))
        self.source_builds.append((code,list(sources)))
    def event(self,*paths):
        with contextlib.redirect_stdout(io.StringIO()): self.assertTrue(self.c.process(set(paths)))
    def test_scoped_build_requires_an_unambiguous_source_event(self):
        build = Mock()
        coordinator = Coordinator(self.router, self.prepare, build, track_documents=True,
                                  initial_images=self.c.images)
        fragment = self.repo/'manual/figure.txt'
        for files, modified, tracked in (
            ({self.rst}, {self.rst}, True),
            ({self.rst}, set(), False),
            ({self.rst, fragment}, {self.rst, fragment}, False),
            ({self.rst, self.po}, {self.rst, self.po}, False),
            ({self.po}, set(), True),
        ):
            with self.subTest(files=files, modified=modified), contextlib.redirect_stdout(io.StringIO()):
                build.reset_mock()
                self.assertTrue(coordinator.process(files, modifications=modified))
                self.assertTrue(build.called)
                self.assertTrue(all(call.kwargs['tracked'] is tracked for call in build.call_args_list))

    def test_shared_modify_same_geometry_and_static(self):
        p=self.root/'shared/_images/b.svg'; before=signature(p)
        self.a.write_text(svg(color='blue')); self.event(self.a)
        self.assertEqual(self.reports[-1]['shared']['_images']['copied'],1)
        self.assertEqual(signature(p),before);self.assertFalse(self.builds)
        for name in ('theme.css','script.js','font.woff2','icon.svg'):
            f=self.theme/name; f.write_text('two');self.event(f)
            self.assertEqual(self.reports[-1]['shared']['_static']['copied'],1)
        self.assertFalse(self.builds);self.assertEqual(self.before,[signature(self.html),signature(self.doctree)])
    def test_shared_static_modified_event_uses_existing_ownership(self):
        stylesheet = self.theme/'theme.css'
        stylesheet.write_text('new version')
        self.c.prepare = Mock(side_effect=AssertionError('Unexpected full preparation'))
        self.assertTrue(self.c.process({stylesheet}, modifications={stylesheet}))
        self.assertEqual((self.root/'shared/_static/theme.css').read_text(), 'new version')
        self.assertEqual(self.reloads, [1])
        self.assertFalse(self.builds)

    def test_shared_add_remove_rename_and_dimensions(self):
        new=self.images/'new.svg';new.write_text(svg());self.event(new)
        self.assertFalse(self.builds);self.assertTrue((self.root/'vi/_images/new.svg').is_file())
        moved=self.images/'renamed.svg';new.rename(moved);self.event(new,moved)
        self.assertFalse((self.root/'vi/_images/new.svg').is_symlink());self.assertTrue((self.root/'vi/_images/renamed.svg').is_file())
        self.a.write_text(svg(20));self.event(self.a)
        self.assertEqual(self.builds,[('en',['index'],False),('vi',['index'],False)])
        self.a.unlink();self.event(self.a);self.assertFalse((self.root/'vi/_images/a.svg').is_symlink());self.assertEqual(len(self.builds),2)
    def test_override_lifecycle_only_one_link_and_no_build_same_size(self):
        a=self.own/'a.svg'; b=self.root/'vi/_images/b.svg'; old=b.lstat().st_ino
        a.write_text(svg(color='green'));self.event(a)
        self.assertEqual(self.reports[-1]['per_language']['vi']['links_changed'],1)
        link=self.root/'vi/_images/a.svg';self.assertEqual(link.resolve(),a)
        inode=link.lstat().st_ino;a.write_text(svg(color='yellow'));self.event(a)
        self.assertEqual(link.lstat().st_ino,inode);self.assertFalse(self.builds)
        a.write_text(svg(25));self.event(a);self.assertEqual(self.builds,[('vi',['index'],False)])
        a.unlink();self.event(a);self.assertEqual(link.resolve(),self.root/'shared/_images/a.svg');self.assertEqual(b.lstat().st_ino,old)
        self.assertEqual(self.reports[-1]['per_language']['vi']['links_changed'],1)
        self.assertEqual(self.builds[-1],('vi',['index'],False))
    def test_static_override_and_alias_conflict(self):
        p=self.static/'theme.css';p.write_text('vi');self.event(p)
        self.assertEqual((self.root/'vi/_static/theme.css').resolve(),p)
        p.unlink();self.event(p);self.assertEqual((self.root/'vi/_static/theme.css').resolve(),self.root/'shared/_static/theme.css')
        self.assertFalse(self.builds)
        (self.own/'a.svg').write_text(svg());q=self.own.parent/'_images';q.mkdir();(q/'a.svg').write_text(svg())
        with self.assertRaises(ValueError): override_inventory(self.repo,'vi','_images')
    def test_simultaneous_and_po_only(self):
        self.a.write_text(svg(color='green')); self.event(self.a,self.rst,self.po)
        self.assertEqual(len(self.reports),1);self.assertEqual(self.builds,[('en',None,False),('vi',None,True)])
        self.assertEqual(self.source_builds,[('en',['index.rst']),('vi',['index.rst'])])
        self.builds.clear();self.event(self.po)
        self.assertEqual(self.builds,[('vi',[],True)]);self.assertEqual(len(self.reports),1)
        self.assertEqual(self.source_builds[-1],('vi',[]))
    def _two_catalogues(self, build):
        fr = self.repo/'locale/fr/LC_MESSAGES/a.po'; fr.parent.mkdir(parents=True); fr.write_text('po')
        router = Routing(self.repo, ['en', 'vi', 'fr'], [])
        coordinator = Coordinator(router, self.prepare, build, initial_images=self.c.images)
        return coordinator, fr

    def test_parallel_languages_render_a_catalogue_only_batch_at_the_same_time(self):
        barrier = threading.Barrier(2, timeout=5)
        seen = []

        def build(code, docs, po, sources):
            seen.append((code, docs, po))
            barrier.wait()          # both languages are inside build at once, or this times out

        coordinator, fr = self._two_catalogues(build)
        with patch.dict('os.environ', {'BF_LIVEHTML_PARALLEL_LANGUAGES': '1'}), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(coordinator.process({self.po, fr}))
        self.assertEqual(sorted(seen), [('fr', [], True), ('vi', [], True)])
        self.assertEqual(coordinator.counters['failed_batches'], 0)
        self.assertFalse(coordinator.pending_po)

    def test_parallel_languages_keep_only_the_failed_language_pending(self):
        def build(code, docs, po, sources):
            if code == 'vi':
                raise RuntimeError('fixture failure: vi')

        coordinator, fr = self._two_catalogues(build)
        with patch.dict('os.environ', {'BF_LIVEHTML_PARALLEL_LANGUAGES': '1'}), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(coordinator.process({self.po, fr}))
        self.assertEqual(coordinator.counters['failed_batches'], 1)
        self.assertEqual(coordinator.pending_po, {'vi'})

    class _Snapshots:
        def __init__(self):
            self.calls = []

        def begin(self, codes):
            self.calls.append(('begin', list(codes)))
            return {code: code for code in codes}

        def published(self, handles, codes):
            self.calls.append(('published', [code for code in codes if code in handles]))
            for code in codes:
                handles.pop(code, None)

        def abandon(self, handles):
            self.calls.append(('abandon', sorted(handles)))
            handles.clear()

    def test_repository_snapshots_are_published_after_a_successful_batch(self):
        snapshots = self._Snapshots()
        coordinator = Coordinator(self.router, self.prepare, lambda *args, **kwargs: None,
                                  initial_images=self.c.images, snapshots=snapshots)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(coordinator.process({self.po}))
        self.assertEqual(snapshots.calls, [('begin', ['vi']), ('published', ['vi'])])

    def test_repository_snapshots_stay_observed_after_a_failed_batch(self):
        snapshots = self._Snapshots()

        def build(*args, **kwargs):
            raise RuntimeError('fixture failure')

        coordinator = Coordinator(self.router, self.prepare, build, initial_images=self.c.images,
                                  snapshots=snapshots)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(coordinator.process({self.po}))
        self.assertEqual(snapshots.calls, [('begin', ['vi']), ('abandon', ['vi'])])
        self.assertEqual(coordinator.pending_po, {'vi'})

    def test_failure_recovery_without_idle_retry(self):
        old=self.c.prepare; self.c.prepare=Mock(side_effect=RuntimeError('fixture failure'))
        self.event(self.a,self.rst);self.assertFalse(self.builds);self.assertEqual(self.c.counters['failed_batches'],1)
        self.c.prepare=old;self.event(self.a)
        self.assertEqual(self.builds,[('en',None,False),('vi',None,False)])
        self.assertEqual(self.source_builds,[('en',['index.rst']),('vi',['index.rst'])])
        self.assertFalse(self.c.pending)

    def test_search_failure_keeps_only_unfinished_language_sources_pending(self):
        build = self.c.build

        def fail_vietnamese_search(code, docs, po, sources):
            build(code, docs, po, sources)
            if code == 'vi':
                raise RuntimeError('Search index failed: vi')

        self.c.build = fail_vietnamese_search
        self.event(self.rst)
        self.assertEqual(self.c.counters['failed_batches'], 1)
        self.assertEqual(self.c.pending_sources, {'en': set(), 'vi': {'index.rst'}})

        self.c.build = build
        self.event(self.po)
        self.assertEqual(self.source_builds, [
            ('en', ['index.rst']), ('vi', ['index.rst']), ('vi', ['index.rst']),
        ])
        self.assertFalse(any(self.c.pending_sources.values()))
        self.assertFalse(self.c.pending_po)

    def test_search_publishes_after_render_and_retries_without_rendering(self):
        order = []
        fail_once = True

        def render(code, docs, po, sources):
            order.append(('render', code, tuple(sources)))
            if code == 'vi':
                return SearchUpdate(tuple(sources))
            return None

        def publish(code, update):
            nonlocal fail_once
            order.append(('search', code, update.source_events))
            if fail_once:
                fail_once = False
                raise RuntimeError('Search publication failed')

        self.c.build = render
        self.c.publish_search = publish
        self.event(self.rst)
        self.assertEqual(order, [
            ('render', 'en', ('index.rst',)),
            ('render', 'vi', ('index.rst',)),
            ('search', 'vi', ('index.rst',)),
        ])
        self.assertFalse(any(self.c.pending_sources.values()))
        self.assertEqual(self.c.pending_search, {'vi': SearchUpdate(('index.rst',))})
        self.event(self.repo/'locale/vi/LC_MESSAGES/unrelated.mo')
        self.assertEqual(order[-1], ('search', 'vi', ('index.rst',)))
        self.assertEqual(len(order), 4)
        self.assertFalse(self.c.pending_search)

    def test_search_merges_unpublished_sources_after_another_edit(self):
        other = self.repo/'manual'/'another.rst'
        other.write_text('Another document.')
        published = []
        self.c.build = lambda code, docs, po, events: SearchUpdate(tuple(events)) if code == 'vi' else None

        def publish(code, update):
            published.append(update.source_events)
            if len(published) == 1:
                raise RuntimeError('Search publication failed')

        self.c.publish_search = publish
        self.event(self.rst)
        self.event(other)
        self.assertEqual(published, [('index.rst',), ('another.rst', 'index.rst')])
        self.assertFalse(self.c.pending_search)

    def test_watcher_coalesces_edits_without_losing_structural_events(self):
        from watchfiles import Change

        stream = EventStream(self.router)
        for _ in range(200):
            stream._record([(Change.modified, self.rst)])
        stream._record([(Change.deleted, self.rst), (Change.modified, self.po)])
        stream._record([(Change.added, self.rst), (Change.modified, self.rst)])
        self.assertEqual(stream.available.qsize(), 1)
        self.assertEqual(stream.get(timeout=0), {
            self.rst: {Change.modified, Change.deleted, Change.added}, self.po: {Change.modified},
        })
        with self.assertRaises(queue.Empty):
            stream.get(timeout=0)
        stream.MAX_PENDING_PATHS = 1
        with self.assertRaisesRegex(RuntimeError, 'restart to reconcile'):
            stream._record([(Change.modified, self.rst), (Change.modified, self.po)])
        self.assertFalse(stream.pending)

    def test_atomic_rst_save_and_duplicate_events_preserve_identity(self):
        from watchfiles import Change
        from common.durability import file_stamp
        from livehtml.source_inventory import SourceInventory

        inventory = SourceInventory(self.repo/'manual', {'index.rst': file_stamp(self.rst.stat())})
        build = Mock()
        coordinator = Coordinator(self.router, self.prepare, build, track_documents=True,
                                  source_inventory=inventory, initial_images=self.c.images)
        stage = self.rst.with_name('.editor.rst')
        stage.write_text('Changed content')
        stage.replace(self.rst)
        events = {self.rst: {Change.added, Change.deleted}, stage: {Change.added, Change.deleted}}
        with contextlib.redirect_stdout(io.StringIO()):
            coordinator.process(events)
            self.assertEqual(build.call_count, 2)
            self.assertTrue(all(call.kwargs['tracked'] for call in build.call_args_list))
            self.assertTrue(all(call.args[3] == ['index.rst'] for call in build.call_args_list))
            self.assertIn('index.rst', inventory.files)
            coordinator.process(events)
            stage.write_text('Changed content')
            stage.replace(self.rst)
            coordinator.process(events)
        self.assertEqual(build.call_count, 2)

    def test_directory_lifecycle_and_include_restoration_are_classified(self):
        from common.durability import file_stamp
        from livehtml.source_inventory import SourceInventory

        manual = self.repo/'manual'
        directory = manual/'chapter.v1'
        directory.mkdir()
        chapter = directory/'topic.rst'
        chapter.write_text('Topic')
        include = manual/'fragment.data'
        include.write_text('Original bytes')
        inventory = SourceInventory(manual, {'chapter.v1/topic.rst': file_stamp(chapter.stat()),
                                             'fragment.data': file_stamp(include.stat())})
        relocated = manual/'moved'
        directory.rename(relocated)
        directory.write_text('An editor temporary path can reuse the directory name.')
        include.unlink()
        effective, changes, _ = inventory.classify({'chapter.v1', 'moved/', 'fragment.data'}, {},
                                                {'chapter.v1', 'moved/', 'fragment.data'})
        self.assertEqual(effective, {'chapter.v1/topic.rst', 'moved/topic.rst', 'fragment.data'})
        self.assertIsNone(changes['chapter.v1/topic.rst'])
        inventory.commit(changes)
        include.write_text('Restored bytes')
        effective, changes, _ = inventory.classify({'fragment.data'}, {}, {'fragment.data'})
        self.assertEqual(effective, {'fragment.data'})
        self.assertIsNotNone(changes['fragment.data'])

    def _rename_coordinator(self, *, inventory=True):
        from common.durability import file_stamp
        from livehtml.source_inventory import SourceInventory

        self.old = self.repo/'manual/old.rst'
        self.old.write_text('Old\n===\n\nRenamed page.\n')
        source = SourceInventory(self.repo/'manual', {'index.rst': file_stamp(self.rst.stat()),
                                                      'old.rst': file_stamp(self.old.stat())}) if inventory else None
        build = Mock(return_value=None)
        coordinator = Coordinator(self.router, self.prepare, build, track_documents=True,
                                  source_inventory=source, initial_images=self.c.images)
        return coordinator, build, source

    def test_single_file_rename_reconciles_old_and_new_paths_in_one_batch(self):
        from watchfiles import Change

        coordinator, build, inventory = self._rename_coordinator()
        new = self.repo/'manual/new.rst'
        self.old.rename(new)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(coordinator.process({self.old: {Change.deleted}, new: {Change.added}}))
        # One tracked build per language carries both halves, so the removal
        # and the addition land in the same Sphinx generation.
        self.assertEqual([call.args for call in build.call_args_list],
                         [('en', None, False, ['new.rst', 'old.rst']), ('vi', None, False, ['new.rst', 'old.rst'])])
        self.assertTrue(all(call.kwargs['tracked'] for call in build.call_args_list))
        self.assertEqual(set(inventory.files), {'index.rst', 'new.rst'})
        self.assertFalse(inventory.missing_includes)
        # A late duplicate of either half is already reconciled.
        build.reset_mock()
        with contextlib.redirect_stdout(io.StringIO()):
            coordinator.process({self.old: {Change.deleted}, new: {Change.added}})
        build.assert_not_called()

    def _saved_page(self):
        """The index page saved by an editor, read by the watcher after its debounce (not racy)."""
        import os
        from translations import catalogue_capture

        self.rst.write_text('Edited fixture.\n')
        past = time.time_ns() - 10 * 10**9
        os.utime(self.rst, ns=(past, past))
        time.sleep(catalogue_capture.CLOCK_TICK_FLOOR_NS / 1e9 + 0.005)

    def test_one_save_is_read_once_and_shared_by_every_language(self):
        """CP8 C4d, test 2: an en+vi+fr save reads the page once (before C4d, 1 + one per renderer)."""
        from watchfiles import Change
        from common.durability import file_stamp
        from livehtml.source_inventory import SourceInventory
        from translations import catalogue_capture

        fr = self.repo/'locale/fr/LC_MESSAGES/a.po'; fr.parent.mkdir(parents=True); fr.write_text('po')
        router = Routing(self.repo, ['en', 'vi', 'fr'], [])
        inventory = SourceInventory(self.repo/'manual', {'index.rst': file_stamp(self.rst.stat())})
        build = Mock(return_value=None)
        coordinator = Coordinator(router, self.prepare, build, track_documents=True, source_inventory=inventory,
                                  initial_images=self.c.images)
        self._saved_page()
        reads = catalogue_capture.counts()[catalogue_capture.CaptureCount.READS]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(coordinator.process({self.rst: {Change.modified}}))
        self.assertEqual(catalogue_capture.counts()[catalogue_capture.CaptureCount.READS], reads + 1)
        self.assertEqual(sorted(call.args[0] for call in build.call_args_list), ['en', 'fr', 'vi'])
        shared = {id(call.kwargs['captures']['index.rst']) for call in build.call_args_list}
        self.assertEqual(len(shared), 1)
        capture = build.call_args_list[0].kwargs['captures']['index.rst']
        self.assertEqual(capture.data, self.rst.read_bytes())
        self.assertEqual(capture.signature, catalogue_capture.signature(self.rst))
        self.assertEqual(coordinator.source_captures, {})  # cleared with the source updates

    def test_without_a_trusted_inventory_one_modified_page_is_read_once(self):
        """CP8 C4d: the untrusted one-page case makes the one read in ``Coordinator.process``."""
        from translations import catalogue_capture

        build = Mock(return_value=None)
        coordinator = Coordinator(self.router, self.prepare, build, initial_images=self.c.images)
        self._saved_page()
        reads = catalogue_capture.counts()[catalogue_capture.CaptureCount.READS]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(coordinator.process({self.rst}, modifications={self.rst}))
        self.assertEqual(catalogue_capture.counts()[catalogue_capture.CaptureCount.READS], reads + 1)
        captures = [call.kwargs['captures']['index.rst'] for call in build.call_args_list]
        self.assertEqual(len(captures), 2)
        self.assertIs(captures[0], captures[1])
        build.reset_mock()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(coordinator.process({self.rst, self.po}, modifications={self.rst, self.po}))
        self.assertTrue(all('captures' not in call.kwargs for call in build.call_args_list))

    def _failing_inventory_coordinator(self):
        """A coordinator with a trusted inventory of the index page whose builds always fail (captures are kept)."""
        from common.durability import file_stamp
        from livehtml.source_inventory import SourceInventory

        inventory = SourceInventory(self.repo/'manual', {'index.rst': file_stamp(self.rst.stat())})
        build = Mock(side_effect=RuntimeError('fixture failure'))
        coordinator = Coordinator(self.router, self.prepare, build, track_documents=True,
                                  source_inventory=inventory, initial_images=self.c.images)
        return coordinator, build

    def test_a_removed_source_loses_its_capture(self):
        """Review of 97957bdf2, S2 (M4): a capture kept by a failed batch goes when its source is removed."""
        from watchfiles import Change

        coordinator, build = self._failing_inventory_coordinator()
        self._saved_page()
        with contextlib.redirect_stdout(io.StringIO()):
            coordinator.process({self.rst: {Change.modified}})
            self.assertIn('index.rst', coordinator.source_captures)  # kept for the retry
            build.reset_mock()
            self.rst.unlink()
            coordinator.process({self.rst: {Change.deleted}})
        self.assertNotIn('index.rst', coordinator.source_captures)
        self.assertTrue(build.called)
        self.assertTrue(all('captures' not in call.kwargs for call in build.call_args_list))

    def test_an_uncertain_inventory_drops_the_kept_captures(self):
        """Review of 97957bdf2, S2 (M3): when the inventory becomes uncertain, its captures go with its updates."""
        from watchfiles import Change

        coordinator, build = self._failing_inventory_coordinator()
        self._saved_page()
        with contextlib.redirect_stdout(io.StringIO()):
            coordinator.process({self.rst: {Change.modified}})
            self.assertIn('index.rst', coordinator.source_captures)
            build.reset_mock()
            linked = self.repo/'manual/linked.rst'
            linked.symlink_to(self.rst)
            coordinator.process({linked: {Change.added}})
        self.assertIsNone(coordinator.source_inventory)
        self.assertEqual(coordinator.source_captures, {})
        self.assertTrue(build.called)
        self.assertTrue(all('captures' not in call.kwargs for call in build.call_args_list))

    def test_rename_halves_in_separate_batches_each_reconcile_exactly(self):
        from watchfiles import Change

        coordinator, build, inventory = self._rename_coordinator()
        new = self.repo/'manual/new.rst'
        self.old.rename(new)
        with contextlib.redirect_stdout(io.StringIO()):
            coordinator.process({self.old: {Change.deleted}})
            self.assertEqual({tuple(call.args[3]) for call in build.call_args_list}, {('old.rst',)})
            self.assertNotIn('old.rst', inventory.files)
            build.reset_mock()
            coordinator.process({new: {Change.added}})
        self.assertEqual({tuple(call.args[3]) for call in build.call_args_list}, {('new.rst',)})
        self.assertTrue(all(call.kwargs['tracked'] for call in build.call_args_list))
        self.assertIn('new.rst', inventory.files)

    def test_unpaired_rename_widens_scope_to_native_discovery(self):
        from watchfiles import Change

        # Without typed events and a trusted inventory a rename is not one
        # modified RST file, so the build is not tracked.
        coordinator, build, _ = self._rename_coordinator(inventory=False)
        new = self.repo/'manual/new.rst'
        self.old.rename(new)
        with contextlib.redirect_stdout(io.StringIO()):
            coordinator.process({self.old, new})
        self.assertEqual(build.call_count, 2)
        self.assertTrue(all(call.kwargs['tracked'] is False for call in build.call_args_list))

        # A rename whose destination cannot be proven a regular file drops the
        # inventory: this batch and every later one use native discovery.
        coordinator, build, inventory = self._rename_coordinator()
        target = self.repo/'outside.rst'
        self.old.rename(target)
        linked = self.repo/'manual/linked.rst'
        linked.symlink_to(target)
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            coordinator.process({self.old: {Change.deleted}, linked: {Change.added}})
        self.assertIn('source inventory uncertain', log.getvalue())
        self.assertIsNone(coordinator.source_inventory)
        self.assertFalse(coordinator.track_documents)
        self.assertEqual({tuple(call.args[3]) for call in build.call_args_list}, {('linked.rst', 'old.rst')})
        self.assertTrue(all('tracked' not in call.kwargs for call in build.call_args_list))
        self.assertIn('old.rst', inventory.files)

    def test_rename_into_new_directory_walks_the_reported_directory(self):
        from watchfiles import Change

        coordinator, build, inventory = self._rename_coordinator()
        folder = self.repo/'manual/chapter'
        folder.mkdir()
        self.old.rename(folder/'new.rst')
        with contextlib.redirect_stdout(io.StringIO()):
            coordinator.process({self.old: {Change.deleted}, folder: {Change.added}})
        self.assertEqual({tuple(call.args[3]) for call in build.call_args_list}, {('chapter/new.rst', 'old.rst')})
        self.assertEqual(set(inventory.files), {'index.rst', 'chapter/new.rst'})

    def test_idle_loop_performs_no_filesystem_enumeration_stat_or_open(self):
        import os

        repo = str(self.repo)
        counts = {}
        counting = threading.Event()

        def record(kind, path):
            if counting.is_set():
                try:
                    name = os.fsdecode(path)
                except TypeError:
                    name = str(path)
                if isinstance(path, int) or name.startswith(repo) or not os.path.isabs(name):
                    counts[kind] = counts.get(kind, 0) + 1

        def audit(event, args):
            if event in {'open', 'os.scandir', 'os.listdir', 'os.walk', 'os.fwalk'} and args:
                record(event, args[0])

        sys.addaudithook(audit)
        real = {name: getattr(os, name) for name in ('stat', 'lstat')}

        def wrap(name):
            def counted(path, *args, **kwargs):
                record(name, path)
                return real[name](path, *args, **kwargs)
            return counted

        Coordinator(self.router, self.prepare, Mock(), track_documents=True,
                    initial_images=self.c.images, publish_search=Mock())
        with EventStream(self.router, debounce=150, step=30) as stream, \
                patch.object(os, 'stat', wrap('stat')), patch.object(os, 'lstat', wrap('lstat')):
            # The same shape as run_live's idle loop: wait for events for
            # several native watcher timeouts.
            counting.set()
            deadline = time.monotonic() + 2.5
            while time.monotonic() < deadline:
                with self.assertRaises(queue.Empty):
                    stream.get(timeout=0.5)
            counting.clear()
            idle = dict(counts)
            # Positive control: the same instrumentation sees ordinary access.
            counting.set()
            self.rst.stat()
            self.rst.lstat()
            with open(self.rst, 'rb'):
                pass
            with os.scandir(self.repo/'manual'):
                pass
            counting.clear()
        self.assertEqual(idle, {})
        self.assertEqual(set(counts), {'stat', 'lstat', 'open', 'os.scandir'})
        self.assertFalse(self.builds)

    def test_actual_native_events_idle_burst_feedback_restart(self):
        # Real watchfiles backend, not a mock. No polling fallback requested.
        for run in range(2):
            with EventStream(self.router,debounce=150,step=30) as stream:
                start=time.process_time()
                with self.assertRaises(queue.Empty): stream.get(timeout=1.2)
                self.assertLess(time.process_time()-start,0.5)
                self.assertFalse(self.builds)
                self.html.write_text('output only')
                with self.assertRaises(queue.Empty): stream.get(timeout=.4)
                for color in ('red','blue','green'): self.a.write_text(svg(color=color))
                batch=stream.get(timeout=5);self.assertIn(self.a,batch)
                self.event(*batch)
                self.assertFalse(self.builds)
            self.assertFalse(stream.thread.is_alive())
    def test_session_and_resource_lock(self):
        with session(self.repo):
            with self.assertRaises(RuntimeError):
                with session(self.repo): pass
            self.assertEqual(request_stop(self.repo),0)
            self.assertTrue((self.root/CONTROL/'stop').exists())
        with session(self.repo): pass
        with lock(self.root/'.lock',shared=True):
            with self.assertRaises(RuntimeError):
                with lock(self.root/'.lock',nonblocking=True): pass
    def test_dependency_index_includes_missing(self):
        from types import SimpleNamespace
        e=SimpleNamespace(images={'images/a.svg':({'index'},'a.svg')},dependencies={'nested/page':{'images/missing.png'}})
        self.assertEqual(referenced_images(e),{'a.svg':['index'],'missing.png':['nested/page']})
    def test_reload_markers_are_touched_and_never_written_through_a_link(self):
        from livehtml.reload_response import RELOAD, resource_token, touch_reload_markers
        touch_reload_markers(self.root, {'vi', 'en'})
        self.assertTrue(all(resource_token(self.root, code) for code in ('en', 'vi')))
        target = self.repo/'elsewhere'
        (self.root/'vi'/RELOAD).unlink(); (self.root/'vi'/RELOAD).symlink_to(target)
        with self.assertRaisesRegex(ValueError, 'Linked resource reload marker'):
            touch_reload_markers(self.root, ['vi'])
        self.assertFalse(target.exists())
    def test_shared_http_route_rejects_traversal_and_symlinks(self):
        from livehtml.reload_response import shared_path
        self.assertEqual(shared_path(self.root,'/shared/_images/a.svg'),self.root/'shared/_images/a.svg')
        for path in ('/shared/.images.json','/shared/_images/../_static/theme.css','/shared/_images/%2e%2e/%2e%2e/.images.json','/shared/_images/a.svg%00'):
            self.assertIsNone(shared_path(self.root,path))
        (self.root/'shared/_images/leak.svg').symlink_to(self.rst)
        self.assertIsNone(shared_path(self.root,'/shared/_images/leak.svg'))

    def test_shared_http_route_accepts_a_linked_parent_of_the_root(self):
        """D1 fix: a link above the marked root (macOS /tmp) no longer 404s every shared asset."""
        from livehtml.reload_response import shared_path
        with tempfile.TemporaryDirectory() as other:
            linked = Path(other).resolve()/'linked-repo'
            linked.symlink_to(self.repo)
            root = linked/ROOT
            self.assertEqual(shared_path(root,'/shared/_images/a.svg'),root/'shared/_images/a.svg')
            (self.root/'shared/_images/leak.svg').symlink_to(self.rst)
            self.assertIsNone(shared_path(root,'/shared/_images/leak.svg'))

    def test_vanished_asset_is_answered_404_through_the_public_handler_interface(self):
        """D1 fix: no call to the server's private ``_send_404``; a plain 404 without a body."""
        from livehtml.reload_response import serve_revalidated_asset
        handler = Mock(spec=['headers','send_response','send_header','end_headers','wfile'], headers={})
        serve_revalidated_asset(handler, self.root/'shared/_images/gone.svg', 'image/svg+xml')
        handler.send_response.assert_called_once_with(404)
        handler.end_headers.assert_called_once_with()
        handler.wfile.write.assert_not_called()

    def test_asset_revalidation_changes_after_replacement(self):
        from livehtml.reload_response import serve_revalidated_asset

        asset = self.root/'shared/_images/a.svg'
        handler = Mock(headers={})
        serve_revalidated_asset(handler, asset, 'image/svg+xml')
        handler.send_response.assert_called_once_with(200)
        tag = next(args[1] for args, _ in handler.send_header.call_args_list if args[0] == 'ETag')
        handler.wfile.write.assert_called_once_with(asset.read_bytes())
        handler.reset_mock()
        handler.headers = {'If-None-Match': tag}
        serve_revalidated_asset(handler, asset, 'image/svg+xml')
        handler.send_response.assert_called_once_with(304)
        handler.wfile.write.assert_not_called()
        handler.reset_mock()
        replacement = asset.with_suffix('.new')
        replacement.write_bytes(b'new image')
        replacement.replace(asset)
        serve_revalidated_asset(handler, asset, 'image/svg+xml')
        handler.send_response.assert_called_once_with(200)
        handler.wfile.write.assert_called_once_with(b'new image')

    def test_resource_reload_is_scoped_to_changed_consumers(self):
        from livehtml.reload_response import resource_token

        self.c.reload = None
        override = self.static/'theme.css'
        override.write_text('Vietnamese override')
        self.event(override)
        vi_token = resource_token(self.root, 'vi')
        self.assertGreater(vi_token, 0)
        self.assertEqual(resource_token(self.root, 'en'), 0)
        self.event(self.a)
        self.assertEqual(resource_token(self.root, 'vi'), vi_token)
        self.assertEqual(resource_token(self.root, 'en'), 0)
        self.a.write_text(svg(color='blue'))
        self.event(self.a)
        self.assertGreater(resource_token(self.root, 'en'), 0)
        self.assertGreater(resource_token(self.root, 'vi'), vi_token)

    def test_resource_reset_survives_failure_after_publication_and_a_po_retry(self):
        asset = self.theme / 'theme.css'
        asset.write_text('changed CSS')
        versions = {'en': None, 'vi': 'previous-native'}
        events = []

        def control(endpoint, operation, **values):
            self.assertEqual(endpoint, 'private')
            if 'baseline' in values:
                values['baseline'] = values['baseline'].copy()
            events.append((operation, values))
            if operation == 'resource_versions':
                return versions

        def failed_prepare():
            events.append(('published CSS', {}))
            self.prepare()
            raise RuntimeError('interrupted after resource copy')

        self.c.reload = None
        self.c.browser_endpoint = 'private'
        self.c.prepare = failed_prepare
        with patch('livehtml.watcher.serving_call', side_effect=control):
            self.event(asset, self.po)
            self.assertEqual(self.c.pending_resource_reload, versions)
            self.assertEqual([name for name, _ in events], ['resource_versions', 'published CSS'])
            self.assertEqual((self.root/'shared/_static/theme.css').read_text(), 'changed CSS')
            self.c.prepare = self.prepare
            self.event(self.po)
        self.assertEqual(self.builds, [('vi', [], True)])
        self.assertEqual(events[-1], ('resource_commit', {'languages': ['en', 'vi'], 'baseline': versions}))
        self.assertFalse(self.c.pending_resource_reload)

    def test_ignored_outputs_and_configuration(self):
        b=self.router.route([self.root/'en/index.html',self.repo/'locale/vi/LC_MESSAGES/a.mo',self.repo/'tools/__pycache__/foo.pyc'])
        self.assertFalse(b.resources or b.documents or b.po)
        b=self.router.route([self.repo/'manual/conf.py']);self.assertTrue(b.configuration);self.assertEqual(b.documents,{'en','vi'})

    def test_geometry_is_committed_after_document_retry(self):
        self.a.write_text(svg(25))
        self.c.build = Mock(side_effect=RuntimeError('interrupted render'))
        with patch('livehtml.watcher.save_geometry_changes') as save:
            self.event(self.a)
            save.assert_not_called()
            self.c.build = self.build
            self.event(self.a)
            save.assert_called_once()

if __name__=='__main__':unittest.main()


def _inventory(tmp_path, name='page.rst'):
    from common.durability import file_stamp
    from livehtml.source_inventory import SourceInventory

    page = tmp_path / name
    page.write_text('Original.\n')
    return SourceInventory(tmp_path, {name: file_stamp(page.lstat())}), page


def test_a_source_that_keeps_changing_while_it_is_read_is_uncertain(tmp_path, monkeypatch):
    """CP8 C4d, test 5 (R1): ``catalogue_capture.read``'s RuntimeError is the inventory's ValueError."""
    import pytest
    from livehtml import source_inventory

    inventory, page = _inventory(tmp_path)
    page.write_text('Saved.\n')

    def unstable(path):
        raise RuntimeError(f'File kept changing while it was read: {path}')

    monkeypatch.setattr(source_inventory.catalogue_capture, 'read', unstable)
    with pytest.raises(ValueError, match='changed while classifying'):
        inventory.classify({'page.rst'}, {})


def test_a_source_replaced_between_its_stat_and_its_read_is_uncertain(tmp_path, monkeypatch):
    """CP8 C4d, test 5: the capture must have the version the classification saw."""
    import dataclasses
    import pytest
    from livehtml import source_inventory

    inventory, page = _inventory(tmp_path)
    page.write_text('Saved.\n')
    read = source_inventory.catalogue_capture.read

    def replaced(path):
        capture = read(path)
        return dataclasses.replace(capture, signature=(*capture.signature[:-1], capture.signature[-1] + 1))

    monkeypatch.setattr(source_inventory.catalogue_capture, 'read', replaced)
    with pytest.raises(ValueError, match='changed while classifying'):
        inventory.classify({'page.rst'}, {})


def test_a_linked_or_non_regular_source_is_uncertain(tmp_path):
    """CP8 C4d, test 5: a symbolic link and a FIFO each raise ValueError, before any read."""
    import os
    import pytest

    inventory, page = _inventory(tmp_path)
    target = tmp_path / 'elsewhere.rst'
    target.write_text('Linked.\n')
    page.unlink()
    page.symlink_to(target)
    with pytest.raises(ValueError, match='Linked or non-regular source'):
        inventory.classify({'page.rst'}, {})
    page.unlink()
    os.mkfifo(page)
    with pytest.raises(ValueError, match='Linked or non-regular source'):
        inventory.classify({'page.rst'}, {})


def test_a_changed_source_is_classified_from_its_one_capture(tmp_path):
    """The record's digest is the SHA-256 of the capture's bytes, and the capture is returned."""
    from hashlib import sha256

    inventory, page = _inventory(tmp_path)
    page.write_text('Saved.\n')
    effective, updates, captures = inventory.classify({'page.rst'}, {})
    assert effective == {'page.rst'}
    assert captures['page.rst'].data == b'Saved.\n'
    assert updates['page.rst'] == (captures['page.rst'].signature, sha256(b'Saved.\n').digest())


def startup_publication_order(source):
    """Return the names of the publication calls in ``run_live``, in source order.

    :param source: Source text of ``livehtml/watcher.py``.
    :returns: Names among ``publish_geometry`` and ``publish_client_documents``, ordered by position.
    """
    tree = ast.parse(source)
    run_live = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'run_live')
    names = {'publish_geometry', 'publish_client_documents'}
    calls = []
    for node in ast.walk(run_live):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, 'id', None)
            if name in names:
                calls.append((node.lineno, node.col_offset, name))
    return [name for _, _, name in sorted(calls)]


def resource_preparation_configs(source):
    """Return, for each ``prepare_actual`` call in ``run_live``, its configuration argument as source text,
    and whether ``run_live`` rebinds its ``config`` parameter.

    :param source: Source text of ``livehtml/watcher.py``.
    """
    tree = ast.parse(source)
    run_live = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'run_live')
    calls = [node for node in ast.walk(run_live) if isinstance(node, ast.Call)
             and getattr(node.func, 'id', None) == 'prepare_actual']
    arguments = [ast.unparse(call.args[2]) if len(call.args) > 2 else
                 next((ast.unparse(k.value) for k in call.keywords if k.arg == 'config'), None) for call in calls]
    rebound = any(isinstance(node, ast.Name) and node.id == 'config' and isinstance(node.ctx, ast.Store)
                  for node in ast.walk(run_live))
    return arguments, rebound


class LiveResourcePreparationTests(unittest.TestCase):
    """CP8 C5b (review-c5b S3): the live session prepares resources with the configuration it was given.

    ``run_live``'s preparation runs only deep inside a live session, so its call is checked in the source,
    as the startup publication order is.
    """

    WATCHER = Path(__file__).resolve().parents[2] / 'tools' / 'livehtml' / 'watcher.py'

    def test_run_live_passes_its_resolved_configuration(self):
        arguments, rebound = resource_preparation_configs(self.WATCHER.read_text(encoding='utf-8'))
        self.assertEqual(['config'], arguments)
        self.assertFalse(rebound)

    def test_the_check_rejects_another_configuration(self):
        for body in ('    prepare_actual(repo, codes, None, roots=roots)\n',
                     '    config = None\n    prepare_actual(repo, codes, config)\n'):
            arguments, rebound = resource_preparation_configs('def run_live(args, config, launcher):\n' + body)
            self.assertTrue(arguments != ['config'] or rebound, body)


class LiveStartupPublicationTests(unittest.TestCase):
    """A cold live start publishes the client documents into the outputs it has just rendered (review-c4p2b Y3)."""

    WATCHER = Path(__file__).resolve().parents[2] / 'tools' / 'livehtml' / 'watcher.py'

    def test_run_live_publishes_client_documents_after_the_startup_geometry(self):
        order = startup_publication_order(self.WATCHER.read_text(encoding='utf-8'))
        self.assertIn('publish_client_documents', order)
        self.assertEqual(order.index('publish_client_documents'), order.index('publish_geometry') + 1)

    def test_the_order_check_rejects_a_missing_publication(self):
        source = ('def run_live(args, config, launcher):\n'
                  '    publish_geometry(root, *geometry)\n')
        self.assertNotIn('publish_client_documents', startup_publication_order(source))


class BatchFailureLoggingTests(unittest.TestCase):
    """Logging L3d (owner 03:06: complete exception information): every failed batch keeps its stdout contract line
    and logs its traceback, in every mode; after-batch upkeep failures are WARNING records, not protocol lines."""

    setUp, prepare, build = Stage6Tests.setUp, Stage6Tests.prepare, Stage6Tests.build

    def _process(self, coordinator, *paths):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertLogs('livehtml.watcher', 'DEBUG') as logs:
            self.assertTrue(coordinator.process(set(paths)))
        return out.getvalue(), logs.records

    def test_a_failed_batch_logs_its_traceback(self):
        from livehtml.watcher import BATCH_TRACEBACK_MESSAGE, FAILED_BATCH_MESSAGE
        failure = RuntimeError('fixture failure')
        self.c.prepare = Mock(side_effect=failure)
        out, records = self._process(self.c, self.a, self.rst)
        self.assertIn(f'{FAILED_BATCH_MESSAGE}fixture failure\n', out)
        (record,) = records
        self.assertEqual((record.levelno, record.msg), (logging.ERROR, BATCH_TRACEBACK_MESSAGE))
        self.assertIs(record.exc_info[1], failure)
        self.assertNotIn('failed batch', record.getMessage().lower())

    def test_a_failed_search_publication_logs_the_original_exception(self):
        """Transferred from the retired background publication (CP8 C5g2): the foreground publication's failure
        is the batch's contract line and an ERROR record whose exception keeps the original as its cause (the
        owner's rule: original exceptions are preserved); the update is kept."""
        from livehtml.watcher import FAILED_BATCH_MESSAGE
        failure = RuntimeError('Search index failed: vi')

        def build(code, _docs, _po, sources):
            return SearchUpdate(tuple(sources))

        coordinator = Coordinator(self.router, self.prepare, build, publish_search=Mock(side_effect=failure))
        out, records = self._process(coordinator, self.po)
        self.assertIn(f'{FAILED_BATCH_MESSAGE}Search index failed: vi\n', out)
        self.assertNotIn('STAGE6 batch complete', out)
        (record,) = records
        self.assertEqual(record.levelno, logging.ERROR)
        self.assertEqual(str(record.exc_info[1]), str(failure))
        self.assertIs(record.exc_info[1].__cause__, failure)
        self.assertEqual(coordinator.counters['failed_batches'], 1)
        self.assertIn('vi', coordinator.pending_search)

    def test_failed_publications_of_several_languages_keep_every_original_exception(self):
        """Each language's original exception stays attached (an exception group as the cause); the contract
        line names them all."""
        from livehtml.watcher import FAILED_BATCH_MESSAGE
        failures = {'en': RuntimeError('en index failed'), 'vi': OSError('vi index failed')}

        def build(code, _docs, _po, sources):
            return SearchUpdate(tuple(sources))

        def publish(code, update):
            raise failures[code]

        coordinator = Coordinator(self.router, self.prepare, build, publish_search=publish)
        coordinator.pending_search.update({code: SearchUpdate(()) for code in failures})
        out, records = self._process(coordinator, self.rst)
        (record,) = records
        cause = record.exc_info[1].__cause__
        self.assertIsInstance(cause, ExceptionGroup)
        self.assertEqual(set(map(id, cause.exceptions)), set(map(id, failures.values())))
        self.assertIn(FAILED_BATCH_MESSAGE, out)
        self.assertIn('en index failed | vi index failed', out)

    def test_a_superseded_search_publication_keeps_its_update_and_recompiles_the_po(self):
        """Transferred from the retired background publication (CP8 C5g2): ``publish_search`` returning ``False``
        (a newer PO arrived while the index was built) fails the batch, keeps the update and marks the PO pending;
        the next batch publishes it."""
        from livehtml.watcher import FAILED_BATCH_MESSAGE
        results = [False, True]
        published = []

        def build(code, _docs, _po, sources):
            return SearchUpdate(tuple(sources))

        def publish(code, update):
            published.append(code)
            return results.pop(0)

        coordinator = Coordinator(self.router, self.prepare, build, publish_search=publish)
        out, _records = self._process(coordinator, self.po)
        self.assertIn(f'{FAILED_BATCH_MESSAGE}Newer input superseded search publication for vi\n', out)
        self.assertIn('vi', coordinator.pending_search)
        self.assertIn('vi', coordinator.pending_po)
        self.assertEqual(coordinator.counters['failed_batches'], 1)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertTrue(coordinator.process({self.po}))
        self.assertIn('STAGE6 batch complete', out.getvalue())
        self.assertEqual(published, ['vi', 'vi'])
        self.assertFalse(coordinator.pending_search)

    def test_an_after_batch_upkeep_failure_is_a_warning_record_not_a_protocol_line(self):
        failure = OSError('compaction failed')
        coordinator = Coordinator(self.router, self.prepare, self.build, after_batch=Mock(side_effect=failure))
        out, records = self._process(coordinator, self.rst)
        self.assertIn('STAGE6 batch complete\n', out)
        self.assertNotIn('upkeep', out)
        (record,) = records
        self.assertEqual(record.levelno, logging.WARNING)
        self.assertIs(record.exc_info[1], failure)
        self.assertEqual(record.getMessage(), 'After-batch upkeep failed (the batch completed): compaction failed')

    def test_the_merged_log_parser_still_counts_each_failure_once(self):
        """The record lands in the same merged log as the contract line (tests/manual_warm_benchmark.py)."""
        from manual_warm_benchmark import watcher_failures
        from livehtml.watcher import FAILED_BATCH_MESSAGE
        self.c.prepare = Mock(side_effect=RuntimeError('fixture failure'))
        out, records = self._process(self.c, self.a, self.rst)
        formatted = '\n'.join(logging.Formatter('%(levelname)s %(name)s: %(message)s').format(r) for r in records)
        self.assertEqual(watcher_failures(out + formatted), [f'{FAILED_BATCH_MESSAGE}fixture failure'])

    def test_a_failure_is_counted_even_when_abandoning_its_snapshots_raises(self):
        """The counter order of the base is kept: the failure is counted before the snapshots are abandoned, so a
        raising abandon (which propagates, as before) leaves the failure counted."""
        abandoned = OSError('abandon failed')

        class _RaisingSnapshots(Stage6Tests._Snapshots):
            def abandon(self, handles):
                super().abandon(handles)
                raise abandoned

        def build(*args, **kwargs):
            raise RuntimeError('fixture failure')

        coordinator = Coordinator(self.router, self.prepare, build, initial_images=self.c.images,
                                  snapshots=_RaisingSnapshots())
        with contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(OSError) as raised:
            coordinator.process({self.po})
        self.assertIs(raised.exception, abandoned)
        self.assertEqual(coordinator.counters['failed_batches'], 1)
        self.assertNotIn('STAGE6 failed batch', out.getvalue())
