import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
from resources.managed_command import select,run_managed
from resources.managed_sphinx_hook import (
    _reuse_stylesheet_checksums, fingerprint, finish, install, prepared, warm_resources,
)
from resources.prepared_tree import ROOT,MARKER
from resources.images import signature
import launcher

class IntegrationTests(unittest.TestCase):
    def fixture(self, repo):
        root=repo/ROOT; root.mkdir(); (root/MARKER).touch()
        (repo/'manual').mkdir()
        for kind,name in [('_images','p.svg'),('_static','theme.css')]:
            shared=root/'shared'/kind/name; shared.parent.mkdir(parents=True); shared.write_text('asset')
            (root/('.'+kind[1:]+'.json')).write_text(json.dumps({name:[signature(shared),signature(shared)]}))
        for code in ('en','vi'):
            out=root/code; (out/'_images').mkdir(parents=True); (out/'_static').mkdir()
            direct=['_images/p.svg','_static/theme.css'] if code=='en' else []
            (out/'.direct-common.json').write_text(json.dumps(direct))
            if code=='vi':
                for name in ['_images/p.svg','_static/theme.css']:
                    (out/name).symlink_to(root/'shared'/name)
            names=['documentation_options.js','pygments.css','opensearch.xml']
            for n in names: (out/'_static'/n).write_text(code)
            (out/'.actual-static.json').write_text(json.dumps({'names':names,'files':{n:signature(out/'_static'/n) for n in names}}))
        return root
    def app(self,repo,root,code='en'):
        builder=NS(outdir=root/code,name='html',images={'p':'p.svg'},handle_page=Mock())
        return NS(builder=builder,srcdir=repo/'manual',config=NS(language=code,html_theme='basic',shared_assets_enabled=False))
    def test_scope_and_guard(self):
        with tempfile.TemporaryDirectory() as t:
            repo=Path(t).resolve(); root=self.fixture(repo)
            for code in ('en','vi'):
                app=self.app(repo,root,code); install(app)
                app.builder.copy_static_files(); app.builder.copy_image_files()
                original=app.builder.handle_page
                original('opensearch',{},'opensearch.xml',outfilename=root/code/'_static/opensearch.xml')
                finish(app,None)
                app.config.shared_assets_enabled=True
                with self.assertRaises(RuntimeError): prepared(app)
    def test_late_write_and_missing_image_detected(self):
        with tempfile.TemporaryDirectory() as t:
            repo=Path(t).resolve(); root=self.fixture(repo); app=self.app(repo,root); install(app)
            app.builder.images={'x':'unknown.svg'}
            with self.assertRaises(RuntimeError): app.builder.copy_image_files()
            (root/'en/_static/pygments.css').write_text('modified')
            with self.assertRaises(RuntimeError): finish(app,None)

    def test_warm_checksum_tracks_current_asset_signature(self):
        from sphinx.builders import html
        from sphinx.builders.html._assets import _file_checksum_inner

        with tempfile.TemporaryDirectory() as t:
            repo = Path(t).resolve()
            root = self.fixture(repo)
            app = self.app(repo, root, 'vi')
            out = app.builder.outdir
            name = '_static/pygments.css'
            stylesheet = out / name
            app.builder._css_files = [NS(filename=name)]
            app.builder._js_files = []
            warm_resources(app)
            original = app._stage5d_warm_checksums[name][1]
            native = html._file_checksum
            self.addCleanup(_file_checksum_inner.cache_clear)
            try:
                stylesheet.write_text('new CSS')
                _reuse_stylesheet_checksums(app, {name: stylesheet}, fingerprint([stylesheet]))
                self.assertNotEqual(html._file_checksum(out, name), original)
                self.assertEqual(html._file_checksum(out, name), native(out, name))
            finally:
                html._file_checksum = native

    def test_direct_english_resource_has_no_local_checksum(self):
        from sphinx.builders import html

        with tempfile.TemporaryDirectory() as t:
            repo = Path(t).resolve()
            app = self.app(repo, self.fixture(repo))
            expected = prepared(app)
            name = '_static/theme.css'
            native = html._file_checksum
            try:
                html._file_checksum = fallback = Mock(wraps=native)
                _reuse_stylesheet_checksums(app, expected, fingerprint(expected.values()))
                self.assertEqual(html._file_checksum(app.builder.outdir, name), '')
                fallback.assert_not_called()
            finally:
                html._file_checksum = native

    def test_new_override_waits_for_resource_publication(self):
        with tempfile.TemporaryDirectory() as t:
            repo = Path(t).resolve()
            root = self.fixture(repo)
            app = self.app(repo, root, 'vi')
            install(app)
            override = repo/'locale/vi/_images/p.svg'
            override.parent.mkdir(parents=True)
            override.write_text('new override')
            finish(app, None)
            (root/'vi/_static/unexpected.css').touch()
            with self.assertRaises(RuntimeError):
                finish(app, None)

    def test_po_only_checks_images_on_demand(self):
        from unittest.mock import patch
        from resources.managed_sphinx_hook import TARGETED_RESOURCES, check_rendered_image

        with tempfile.TemporaryDirectory() as t:
            repo = Path(t).resolve()
            root = self.fixture(repo)
            app = self.app(repo, root, 'vi')
            app.builder.get_asset_paths = lambda: ['_static']
            (root/'vi/.prepared-overrides.json').write_text('{"_images": {}, "_static": {}}')
            image = root/'shared/_images/p.svg'
            image.unlink()
            with patch.dict(os.environ, {TARGETED_RESOURCES: '1'}):
                install(app)
                self.assertEqual(app.builder.get_asset_paths(), ['_static', 'images'])
                app.builder.copy_image_files()
                finish(app, None)
                with self.assertRaisesRegex(RuntimeError, 'Unprepared shared resource'):
                    check_rendered_image(app, '_images/p.svg')

    def test_only_watched_image_dependencies_are_deferred(self):
        from resources.managed_sphinx_hook import _defer_watched_image_dependencies

        class Environment:
            dependencies = {'example': {'images/cube.png', 'example.rst', '../outside.png'}}

            def get_outdated_files(self, config_changed):
                return self.dependencies

        env = Environment()
        original = env.dependencies
        _defer_watched_image_dependencies(env, Path('/manual'))
        self.assertEqual(env.get_outdated_files(False),
                         {'example': {'example.rst', '../outside.png'}})
        self.assertIs(env.dependencies, original)
        self.assertIs(env.get_outdated_files(False), original)

    def test_scaled_render_uses_prepared_dimensions(self):
        from docutils import nodes
        from unittest.mock import patch
        from livehtml.sphinx_documents import dimensions

        with tempfile.TemporaryDirectory() as t:
            repo = Path(t).resolve()
            root = self.fixture(repo)
            app = self.app(repo, root, 'vi')
            install(app)
            path = root/'vi/_images/p.svg'
            (root/'.stage6-image-geometry.json').write_text(json.dumps({
                '/p.svg': {'signature': signature(path), 'render_size': [400, 300]},
            }))
            image = nodes.image(uri='p', scale=50)
            with patch('sphinx.util.images.get_image_size',
                       side_effect=AssertionError('cached image was reopened')):
                dimensions(app, image, 'example')
            self.assertEqual((image['width'], image['height']), ('400', '300'))

    def test_override_link(self):
        with tempfile.TemporaryDirectory() as t:
            repo=Path(t).resolve(); root=self.fixture(repo); app=self.app(repo,root,'vi')
            p=repo/'locale/vi/_images/p.svg'; p.parent.mkdir(parents=True); p.write_text('override')
            with self.assertRaises(RuntimeError): prepared(app)
            link=root/'vi/_images/p.svg'; link.unlink(); link.symlink_to(p)
            self.assertEqual(prepared(app)['_images/p.svg'],link)
    def test_override_of_a_nested_test_layout_root_is_found_in_the_project(self):
        # The test layout nests the managed root (build/tests) and keeps the
        # locale overrides in the project, so root.parent is not the project.
        from unittest.mock import patch
        import resources.managed_sphinx_hook as hook
        with tempfile.TemporaryDirectory() as t:
            repo=Path(t).resolve(); flat=self.fixture(repo)
            nested=repo/'build'/'tests'; nested.parent.mkdir(); flat.rename(nested)
            for code in ('vi',):
                for name in ['_images/p.svg','_static/theme.css']:
                    link=nested/code/name; link.unlink(); link.symlink_to(nested/'shared'/name)
            app=self.app(repo,nested,'vi')
            p=repo/'locale/vi/_images/p.svg'; p.parent.mkdir(parents=True); p.write_text('override')
            link=nested/'vi/_images/p.svg'; link.unlink(); link.symlink_to(p)
            with patch.object(hook,'_managed_root_of_project',return_value=True), \
                 patch.object(hook,'override_inventory',wraps=hook.override_inventory) as inventory:
                self.assertEqual(prepared(app)['_images/p.svg'],link)
            self.assertEqual({call.args[0] for call in inventory.call_args_list},{repo})
    def test_opt_in_scope(self):
        with tempfile.TemporaryDirectory() as t:
            repo=Path(t).resolve(); a=NS(command='html',build_root='build')
            self.assertFalse(select(a,repo,False)); self.assertEqual(a.build_root,'build')
            self.assertTrue(select(a,repo,True)); self.assertEqual(a.build_root,str(repo/'build'))
            self.assertFalse((repo/'build').exists())
            with self.assertRaises(ValueError): select(NS(command='liveall',build_root=None),repo,True)
            custom = NS(command='resources', build_root='custom')
            self.assertTrue(select(custom, repo, False))
            self.assertEqual(custom.build_root, str(repo/'custom'))
            with self.assertRaises(ValueError):
                select(NS(command='resources', build_root='../outside'), repo, False)
            (repo/'linked').symlink_to(repo/'custom', target_is_directory=True)
            with self.assertRaises(ValueError):
                select(NS(command='resources', build_root='linked'), repo, False)
            (repo/'build').mkdir()
            with self.assertRaises(ValueError): select(a,repo,True)
    def test_http_restart_accepts_only_owned_managed_roots(self):
        with tempfile.TemporaryDirectory() as name:
            repo = Path(name).resolve()
            root = self.fixture(repo)
            restart = NS(command='restart-server', build_root=root.name)
            self.assertTrue(select(restart, repo, True))
            self.assertEqual(restart.build_root, str(root))
            (repo/'unowned').mkdir()
            with self.assertRaises(ValueError):
                select(NS(command='restart-server', build_root='unowned'), repo, True)
    def test_dispatch_order_and_no_document_resources(self):
        with tempfile.TemporaryDirectory() as t:
            repo=Path(t).resolve(); root=repo/ROOT; events=[]
            config=NS(build_root=root,builder='html',publish_client_documents=Mock(),language_codes=('en','vi'),sphinx_values=lambda c:{'language':c},for_language=lambda c:NS(is_translated=c!='en',output_dir=root/c,po_path=repo/'locale'/c/'LC_MESSAGES'/'blender_manual.po'))
            commands=NS(child_environment=lambda cfg,c:{'code':c},smart_mo_argv=lambda cfg,c:['mo',c],sphinx_build_argv=lambda cfg,c,**kw:['html',c,*kw['tags']])
            launcher=NS(PROJECT_ROOT=repo,commands=commands,single_language=lambda a,c:'vi',announce=Mock(),run=lambda argv,env,**kwargs:events.append(argv),cmd_search_index=Mock())
            def prepare(repo,codes,received,**kw):
                self.assertIs(received,config)   # the caller's resolved configuration (review-c5b S3)
                events.append(['resources',*codes]); return {'producer':'en','languages':codes,'sphinx_build_calls':0}
            for cmd in ('resources','html','build'):
                events.clear(); args=NS(command=cmd,quiet=False)
                with contextlib.redirect_stdout(io.StringIO()): run_managed(args,config,launcher,prepare_fn=prepare)
                self.assertEqual(events[0],['resources','en','vi'])
                if cmd=='resources': self.assertEqual(len(events),1)
                elif cmd=='html': self.assertEqual([e[:2] for e in events[1:]],[['mo','vi'],['html','vi']])
                else: self.assertEqual([e[:2] for e in events[1:]],[['html','en'],['mo','vi'],['html','vi']])
            events.clear()
            def failure(*a,**k): raise RuntimeError('English failed')
            with self.assertRaises(RuntimeError): run_managed(NS(command='html',quiet=False),config,launcher,prepare_fn=failure)
            self.assertEqual(events,[])
    def test_managed_live_resolves_its_build_root_as_resources(self):
        """Review F1 M11: launcher.main hands run_live the build root resolved as for ``resources``."""
        with tempfile.TemporaryDirectory() as t:
            repo = Path(t).resolve()
            seen = {}

            def run_live(args, config, module):
                seen['build_root'] = args.build_root
                return 0
            options = NS(managed=True, mihr=False)
            with patch.object(launcher, 'PROJECT_ROOT', repo), \
                 patch.object(launcher.ManagedBuildOptions, 'from_environment', return_value=options), \
                 patch.object(launcher, 'resolve', return_value=NS()), \
                 patch('livehtml.watcher.run_live', side_effect=run_live):
                self.assertEqual(launcher.main(['livehtml', '--build-root', 'live-root']), 0)
            self.assertEqual(seen['build_root'], str(repo / 'live-root'))
    def _live(self, command, *, managed, git, switches=None):
        """launcher.main(command) with environment Git on or off: (exit, stderr, legacy calls, run_live calls).

        The legacy calls include ``announce`` (the snapshot write), in the order they happen.
        *switches*: the run_live switches set in the environment (all others unset).
        """
        from livehtml.watcher import UNMANAGED_LIVE_SWITCHES
        environ = {name: value for name, value in os.environ.items() if name not in UNMANAGED_LIVE_SWITCHES}
        environ.update(switches or {})
        legacy, live = [], []
        with tempfile.TemporaryDirectory() as t:
            config = NS(build_root=Path(t) / 'build', environment_git=git, environment_git_authoritative=False)
            options = launcher.ManagedBuildOptions(managed=managed, mihr=False)
            stderr = io.StringIO()
            with patch.object(launcher.ManagedBuildOptions, 'from_environment', return_value=options), \
                 patch.object(launcher, 'resolve', return_value=config), \
                 patch('resources.managed_command.select', return_value=False), \
                 patch.object(launcher, 'announce', side_effect=lambda *a, **k: legacy.append('announce')), \
                 patch.object(launcher, 'cmd_liveall', side_effect=lambda *a: legacy.append('liveall')), \
                 patch.object(launcher, 'cmd_livehtml', side_effect=lambda *a: legacy.append('livehtml')), \
                 patch.object(launcher, 'single_language', return_value='vi'), \
                 patch.object(launcher, 'cmd_stop', side_effect=lambda *a: legacy.append('stop')), \
                 patch('livehtml.watcher.run_live', side_effect=lambda *a: live.append(command) or 0), \
                 patch.dict(os.environ, environ, clear=True), \
                 contextlib.redirect_stderr(stderr):
                status = launcher.main([command])
        return status, stderr.getvalue(), legacy, live
    def test_an_unmanaged_live_session_refuses_environment_git(self):
        """M11-F1: the legacy live path would ignore BF_LIVEHTML_ENVIRONMENT_GIT; refused before anything starts.

        Nothing is called: not the snapshot write (announce), not the legacy servers, not run_live.
        """
        status, stderr, legacy, live = self._live('liveall', managed=False, git=True)
        self.assertEqual(status, launcher.LauncherExit.USAGE)
        self.assertIn('launcher: Private environment Git requires managed LiveHTML (BF_MANAGED_BUILD=1)', stderr)
        self.assertEqual((legacy, live), ([], []))
    def test_live_sessions_without_the_refusal_are_unchanged(self):
        """Unmanaged without environment Git, managed with it, and stop: as before M11-F1."""
        unmanaged = self._live('liveall', managed=False, git=False)
        self.assertEqual(unmanaged, (launcher.LauncherExit.OK, '', ['announce', 'liveall'], []))
        self.assertEqual(self._live('liveall', managed=True, git=True), (0, '', [], ['liveall']))
        self.assertEqual(self._live('stop', managed=False, git=True),
                         (launcher.LauncherExit.OK, '', ['announce', 'stop'], []))
    EVERY_SWITCH = {'BF_LIVEHTML_MIHR': '1', 'BF_LIVEHTML_MIHR_ENGLISH': '1', 'BF_LIVEHTML_MIHR_PROFILE': '1',
                    'BF_LIVEHTML_PARALLEL_LANGUAGES': '1', 'BF_LIVEHTML_SERVING_TRACE': '/tmp/trace.jsonl'}
    NOT_APPLIED = ("BF_LIVEHTML_MIHR applies only to the MO compile's receipt (pending-MO stamps), not to rendering; "
                   'BF_LIVEHTML_MIHR_ENGLISH is not applied; BF_LIVEHTML_MIHR_PROFILE {profile}; '
                   'BF_LIVEHTML_PARALLEL_LANGUAGES is not applied')
    ENSURE_ONLY = 'applies only when the initial ensure builds a missing translated language, not to the live rebuilds'
    def test_an_unmanaged_live_session_warns_once_of_what_it_does_not_apply(self):
        """M11-F1 option (1): one WARNING, true for each switch named; the session still starts.

        liveall's unified server (serve_docs) applies the serving trace, so it is not named there; livehtml's
        sphinx-autobuild does not, so it is. liveall's initial ensure profiles a language it builds; livehtml never.
        """
        prefix = 'launcher: WARNING: without BF_MANAGED_BUILD=1, '
        status, stderr, legacy, live = self._live('liveall', managed=False, git=False, switches=self.EVERY_SWITCH)
        self.assertEqual((status, stderr, legacy, live),
                         (launcher.LauncherExit.OK, prefix + self.NOT_APPLIED.format(profile=self.ENSURE_ONLY) + '\n',
                          ['announce', 'liveall'], []))
        status, stderr, legacy, live = self._live('livehtml', managed=False, git=False, switches=self.EVERY_SWITCH)
        self.assertEqual((status, stderr, legacy, live), (
            launcher.LauncherExit.OK,
            prefix + self.NOT_APPLIED.format(profile='is not applied') + '; BF_LIVEHTML_SERVING_TRACE is not applied\n',
            ['announce', 'livehtml'], []))
    def test_no_warning_when_unset_off_managed_or_for_stop(self):
        """Off is what the readers take as off: a flag other than 1; for the trace path, empty or 0 (N1)."""
        off = {'BF_LIVEHTML_MIHR': '0', 'BF_LIVEHTML_MIHR_ENGLISH': '', 'BF_LIVEHTML_MIHR_PROFILE': 'yes',
               'BF_LIVEHTML_PARALLEL_LANGUAGES': '0', 'BF_LIVEHTML_SERVING_TRACE': '0'}
        for switches in (None, off):
            self.assertEqual(self._live('livehtml', managed=False, git=False, switches=switches),
                             (launcher.LauncherExit.OK, '', ['announce', 'livehtml'], []))
        self.assertEqual(self._live('liveall', managed=True, git=False, switches=self.EVERY_SWITCH),
                         (0, '', [], ['liveall']))
        self.assertEqual(self._live('stop', managed=False, git=False, switches=self.EVERY_SWITCH),
                         (launcher.LauncherExit.OK, '', ['announce', 'stop'], []))
    # Every module that reads a run_live switch (by its constant, or the trace's own module), as the
    # UNMANAGED_LIVE_SWITCHES comment in livehtml/watcher.py states them. A new reader changes this pin, and the
    # classification must be checked again.
    READERS = {
        'ENV_LIVEHTML_MIHR': {'common/build_config.py', 'translations/compiler_receipt.py',
                              'translations/incremental_compiler.py', 'translations/prewarmed_sphinx.py'},
        'ENV_MIHR_ENGLISH': {'livehtml/english_edits.py'},
        'ENV_MIHR_PROFILE': {'common/build_config.py'},
        'ENV_PARALLEL_LANGUAGES': {'livehtml/watcher.py'},
        'ENV_SERVING_TRACE': {'livehtml/serving_trace.py'},
    }
    # The functions through which a switch is read (r2-S1): every module naming one. A new caller (a module that
    # could reach the switch another way) fails until the classification is checked.
    INDIRECT = {
        'mihr_profiling_enabled': {'translations/mihr_profile.py'},
        'RenderProfile': {'translations/mihr_multi_render.py', 'translations/prewarmed_sphinx.py',
                          'translations/render_acknowledgement.py'},
        'run_sphinx': {'launcher.py', 'livehtml/watcher.py', 'resources/managed_command.py'},
        'english_edits.enabled': {'livehtml/watcher.py'},
    }
    def test_every_livehtml_switch_is_classified_and_its_readers_are_the_documented_ones(self):
        """Pin: a new BF_LIVEHTML_* switch is classified (UNMANAGED_LIVE_SWITCHES) or refused (environment Git);
        a new reader of a classified switch fails until its classification is checked."""
        import ast
        from common import constants
        from common.build_config import BuildSwitchEnv
        from livehtml import serving_trace
        from livehtml.watcher import UNMANAGED_LIVE_SWITCHES
        tools = Path(launcher.__file__).resolve().parent
        trees = {path.relative_to(tools).as_posix(): ast.parse(path.read_text(encoding='utf-8'))
                 for path in tools.rglob('*.py')}
        defined = {node.value for tree in trees.values() for node in ast.walk(tree)
                   if isinstance(node, ast.Constant) and isinstance(node.value, str)
                   and node.value.startswith('BF_LIVEHTML_') and node.value.isidentifier()}
        refused = {BuildSwitchEnv.ENVIRONMENT_GIT, BuildSwitchEnv.ENVIRONMENT_GIT_AUTHORITATIVE}
        self.assertEqual(defined, set(UNMANAGED_LIVE_SWITCHES) | refused)
        self.assertTrue(all(set(effects) == {'livehtml', 'liveall'} for effects in UNMANAGED_LIVE_SWITCHES.values()))
        values = {name: getattr(constants, name, None) or getattr(serving_trace, name) for name in self.READERS}
        self.assertEqual(set(values.values()), set(UNMANAGED_LIVE_SWITCHES))
        # Where the constants are defined, and the classification tables themselves, are not reads.
        tables = {'UNMANAGED_LIVE_SWITCHES', '_PATH_SWITCHES'}
        def names(tree):
            statements = [node for node in tree.body if not (isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id in tables for target in node.targets))]
            return {node.id for statement in statements for node in ast.walk(statement) if isinstance(node, ast.Name)}
        read = {module: names(tree) for module, tree in trees.items() if module != 'common/constants.py'}
        readers = {name: {module for module, found in read.items() if name in found} for name in self.READERS}
        self.assertEqual(readers, self.READERS)

        def mentions(tree, name):
            owner, _, attribute = name.rpartition('.')
            for node in ast.walk(tree):
                if owner:
                    if (isinstance(node, ast.Attribute) and node.attr == attribute
                            and isinstance(node.value, ast.Name) and node.value.id == owner):
                        return True
                elif (isinstance(node, ast.Name) and node.id == name) or (
                        isinstance(node, ast.Attribute) and node.attr == name):
                    return True
            return False
        indirect = {name: {module for module, tree in trees.items() if mentions(tree, name)} for name in self.INDIRECT}
        self.assertEqual(indirect, self.INDIRECT)
    def test_single_language_build_keeps_the_shared_geometry_record(self):
        """A one-language build saves its own geometry but leaves shared records for the other languages."""
        from unittest.mock import patch
        from resources.image_geometry import GEOMETRY
        with tempfile.TemporaryDirectory() as t:
            repo=Path(t).resolve(); root=repo/ROOT; root.mkdir(); (root/MARKER).touch()
            config=NS(build_root=root,builder='html',publish_client_documents=Mock(),language_codes=('en','vi'),sphinx_values=lambda c:{'language':c},
                      for_language=lambda c:NS(is_translated=c!='en',output_dir=root/c,
                                               po_path=repo/'locale'/c/'LC_MESSAGES'/'blender_manual.po'))
            commands=NS(child_environment=lambda cfg,c:{},smart_mo_argv=lambda cfg,c:['mo',c],
                        sphinx_build_argv=lambda cfg,c,**kw:['html',c])
            launcher=NS(PROJECT_ROOT=repo,commands=commands,single_language=lambda a,c:'vi',announce=Mock(),
                        run=lambda argv,env,**kwargs:0,cmd_search_index=Mock())
            received=[]
            def prepare(repo,codes,configuration,**kw):
                received.append(configuration)
                return {'producer':'en','languages':codes,'sphinx_build_calls':0}
            old={'/a.svg':{'geometry':['svg']},'vi/b.png':{'geometry':['raster']}}
            new={'/a.svg':{'geometry':['svg','changed']},'vi/b.png':{'geometry':['raster','changed']}}
            with patch('resources.managed_command.startup_geometry',return_value=({},{},(old,new))), \
                 contextlib.redirect_stdout(io.StringIO()):
                run_managed(NS(command='html',quiet=False),config,launcher,prepare_fn=prepare)
            self.assertEqual(received,[config])   # review-c5b S3
            self.assertEqual(json.loads((root/GEOMETRY).read_text()),
                             {'/a.svg':old['/a.svg'],'vi/b.png':new['vi/b.png']})
