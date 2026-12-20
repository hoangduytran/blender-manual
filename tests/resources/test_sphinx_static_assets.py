import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools'))
from resources.sphinx_static_assets import (prepare_actual, physical_filter,
    generated_inventory, REQUIRED, render_opensearch, finalize_theme_stylesheet)
from resources.prepared_tree import prepare, ROOT

class ActualStaticTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.repo=Path(self.tmp.name).resolve()
        for d in ('manual/images','build_files/theme','packages','build_files/extensions'):
            (self.repo/d).mkdir(parents=True)
        (self.repo/'manual/images/a.svg').write_text('image')
        (self.repo/'manual/conf.py').write_text('actual config')
        (self.repo/'build_files/theme/favicon.png').write_text('icon')
        self.roots=[self.repo/'packages']
        self.values={c:{'language':c,'html_use_opensearch':'https://example.invalid/'+c} for c in ('en','vi')}
        self.config=SimpleNamespace(project_root=self.repo,sphinx_values=lambda code:dict(self.values[code]))
        self.calls=[]
    def runner(self,repo,code,codes,physical,scratch,config,*,owner):
        self.calls.append(code)
        static=scratch/code/'_static';static.mkdir(parents=True)
        names=REQUIRED|{'opensearch.xml','base-stemmer.js'}|({'translations.js'} if code=='vi' else set())
        for n in names:
            (static/n).write_text(f"LANGUAGE: '{code}'," if n=='documentation_options.js' else n)
        return {'physical_paths_skipped':list(physical)}
    def go(self,**kw):
        return prepare_actual(self.repo,['vi','en','vi'],self.config,roots=self.roots,runner=self.runner,**kw)
    def test_cold_warm_and_physical_only_preserves(self):
        original=self.repo/'build-resource-stage5-managed/en';original.mkdir(parents=True)
        html=original/'index.html';html.write_text('keep');before=html.stat().st_mtime_ns
        a=self.go();self.assertEqual(self.calls,['en','vi'])
        self.assertEqual(a['sphinx_invocations'],2);self.assertEqual(a['sphinx_build_calls'],0)
        self.assertEqual(a['manual_rst_read'],0);self.assertEqual(a['manual_html_written'],0)
        self.assertEqual(self.go()['sphinx_invocations'],0)
        self.assertEqual(self.calls,['en','vi'])
        r=prepare(self.repo,['vi'],roots=self.roots)
        self.assertEqual(r['sphinx_invocations'],0)
        self.assertTrue((self.repo/ROOT/'vi/_static/translations.js').is_file())
        self.assertEqual((html.read_text(),html.stat().st_mtime_ns),('keep',before))
    def test_invalidation_and_repair(self):
        self.go(); self.calls.clear()
        (self.repo/'manual/images/a.svg').write_text('changed')
        a=self.go();self.assertEqual(a['shared']['_images']['copied'],1);self.assertEqual(self.calls,[])
        p=self.repo/ROOT/'vi/_static/documentation_options.js';p.unlink()
        self.go();self.assertEqual(self.calls,['vi']);self.calls.clear()
        (self.repo/'manual/conf.py').write_text('new config')
        self.go();self.assertEqual(self.calls,['en','vi'])

    def test_image_override_replaces_only_its_link_from_first_build(self):
        self.go()
        images = self.repo / ROOT / 'vi/_images'
        link = images / 'a.svg'
        self.assertFalse(images.is_symlink())
        self.assertTrue(link.is_symlink())
        before = link.lstat().st_ino
        self.assertEqual(self.go()['per_language']['vi']['links_changed'], 0)
        self.assertEqual(link.lstat().st_ino, before)
        override = self.repo / 'locale/vi/_images/a.svg'
        override.parent.mkdir(parents=True)
        override.write_text('override')
        self.assertEqual(self.go()['per_language']['vi']['links_changed'], 1)
        self.assertEqual(link.resolve(), override)
        before = link.lstat().st_ino
        override.write_text('edited override')
        self.assertEqual(self.go()['per_language']['vi']['links_changed'], 0)
        self.assertEqual(link.lstat().st_ino, before)
        override.unlink()
        self.assertEqual(self.go()['per_language']['vi']['links_changed'], 1)
        self.assertEqual(link.resolve(), self.repo / ROOT / 'shared/_images/a.svg')

    def test_foreign_build_validates_english_preparation_without_publishing(self):
        with self.assertRaisesRegex(ValueError, 'Prepare the shared resources'):
            self.go(shared_readonly=True)
        self.go()
        self.assertFalse((self.repo / ROOT / 'en/index.html').exists())
        result = self.go(shared_readonly=True)
        self.assertEqual(set(result['per_language']), {'vi'})
        self.assertEqual(result['shared']['_images']['copied'], 0)
        canonical = self.repo / ROOT / 'shared/_images/a.svg'
        canonical.unlink()
        with self.assertRaisesRegex(ValueError, 'English shared resource'):
            self.go(shared_readonly=True)
        self.assertFalse(canonical.exists())
    def test_english_failure_stops_foreign(self):
        def bad(*args, **kwargs): raise RuntimeError('English failed')
        with self.assertRaises(RuntimeError):
            prepare_actual(self.repo,['vi'],self.config,roots=self.roots,runner=bad)
        self.assertFalse((self.repo/ROOT/'vi').exists())
        self.assertEqual(list(self.repo.glob('.actual-static-*')),[])
    def test_each_language_is_keyed_by_its_own_sphinx_values(self):
        """Review-c5b S4: a change of one language's Sphinx values regenerates that language only."""
        self.go(); self.calls.clear()
        self.values['vi']['html_use_opensearch']='https://example.invalid/vi-moved'
        self.go(); self.assertEqual(self.calls,['vi']); self.calls.clear()
        self.values['en']['html_use_opensearch']='https://example.invalid/en-moved'
        self.go(); self.assertEqual(self.calls,['en'])
    def test_a_configuration_of_another_checkout_is_refused_before_anything_happens(self):
        """C5b (R42-1): the wrong-repository refusal of the retired configure() is prepare_actual's own."""
        from resources.sphinx_static_assets import WRONG_REPOSITORY
        self.config.project_root=self.repo/'other'
        with self.assertRaisesRegex(ValueError,WRONG_REPOSITORY):
            self.go()
        self.assertEqual(self.calls,[])
        self.assertFalse((self.repo/ROOT).exists())
        self.assertEqual(list(self.repo.glob('.actual-static-*')),[])
        self.config.project_root=self.repo   # control: the same call with this checkout's configuration runs
        self.go()
        self.assertEqual(self.calls,['en','vi'])
    def test_filter_exact_source_and_conflicts(self):
        static=self.repo/'scratch';static.mkdir();source=self.repo/'build_files/theme/favicon.png'
        skipped=set();skip=physical_filter(static,{'favicon.png':source},skipped)
        self.assertTrue(skip(source,static));self.assertEqual(skipped,{'favicon.png'})
        self.assertFalse(skip(source,static/'other.png'))
        with self.assertRaises(RuntimeError): skip(self.repo/'manual/conf.py',static/'favicon.png')
        with self.assertRaises(RuntimeError): skip(source,self.repo/'elsewhere')
    def test_refuse_unknown_and_generated_links(self):
        self.go();out=self.repo/ROOT/'vi/_static';p=out/'translations.js';p.unlink();p.symlink_to(self.repo/'manual/conf.py')
        with self.assertRaises(ValueError):self.go()
        native=self.repo/'native';native.mkdir();(native/'unexpected.js').write_text('x')
        with self.assertRaises(RuntimeError):generated_inventory(native,{},set(),'en')
    def test_audit_blocks_document_io_and_external_writes(self):
        scratch=self.repo/'scratch';scratch.mkdir()
        script='''from pathlib import Path
import sys
from resources.sphinx_static_assets import install_audit
scratch=Path(sys.argv[1]).resolve();install_audit(scratch)
for p in (scratch/'a.rst',scratch/'a.doctree',scratch/'environment.pickle',scratch/'a.html',scratch.parent/'outside.txt'):
    try: p.write_text('bad')
    except RuntimeError: pass
    else: raise AssertionError(str(p))
(scratch/'ok.js').write_text('good')
'''
        env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=str(Path(__file__).resolve().parents[2]/'tools'))
        subprocess.run([sys.executable,'-c',script,str(scratch)],env=env,check=True)
        self.assertEqual([p.name for p in scratch.iterdir()],['ok.js'])

    def test_opensearch_bypasses_page_lifecycle(self):
        from unittest.mock import Mock
        import posixpath
        static=self.repo/'xml';static.mkdir()
        render=Mock(return_value='<OpenSearchDescription/>\n')
        builder=SimpleNamespace(globalcontext={'project':'Blender Manual',
            'docstitle':'Blender Manual','logo_url':'blender-logo.svg',
            'favicon_url':'favicon.png','use_opensearch':'https://example.invalid/en'},
            config=SimpleNamespace(html_output_encoding='utf-8'),
            get_target_uri=lambda n:n+'.html',allow_sharp_as_current_path=True,
            templates=SimpleNamespace(render=render),
            handle_page=Mock(side_effect=AssertionError('page lifecycle forbidden')))
        rel=lambda base,target:posixpath.relpath(target,posixpath.dirname(base) or '.')
        render_opensearch(builder,static,rel,lambda s:'://' in s)
        name,ctx=render.call_args.args
        self.assertEqual(name,'opensearch.xml')
        self.assertEqual(ctx['pathto']('search'),'search.html')
        self.assertEqual(ctx['favicon_url'],'_static/favicon.png')
        self.assertEqual(ctx['logo_url'],'_static/blender-logo.svg')
        self.assertEqual(builder.globalcontext['favicon_url'],'favicon.png')
        self.assertEqual((static/'opensearch.xml').read_text(),'<OpenSearchDescription/>\n')
        builder.handle_page.assert_not_called()
        builder.globalcontext['favicon_url']='https://example.invalid/icon.png'
        render_opensearch(builder,static,rel,lambda s:'://' in s)
        self.assertEqual(render.call_args.args[1]['favicon_url'],'https://example.invalid/icon.png')

    def test_furo_stylesheet_finalized_without_build_events(self):
        from unittest.mock import Mock
        static=self.repo/'css';static.mkdir()
        css=static/'pygments.css';css.write_text('default')
        app=SimpleNamespace(config=SimpleNamespace(html_theme='furo'),
                            build=Mock(side_effect=AssertionError('build forbidden')),
                            events=Mock())
        full='.highlight pre {}\n@media not print {\nbody[data-theme="dark"] .highlight {}\n@media (prefers-color-scheme: dark) {}\n}'
        theme=SimpleNamespace(update_known_styles_state=Mock(),get_pygments_stylesheet=Mock(return_value=full))
        with patch.dict(sys.modules,{'furo':theme}):
            self.assertTrue(finalize_theme_stylesheet(app,static))
            theme.update_known_styles_state.assert_called_once_with(app)
            theme.get_pygments_stylesheet.assert_called_once_with()
            self.assertEqual(css.read_text(),full)
            theme.get_pygments_stylesheet.return_value='incomplete'
            with self.assertRaises(RuntimeError):finalize_theme_stylesheet(app,static)
            self.assertEqual(css.read_text(),full)
            app.config.html_theme='basic'
            self.assertFalse(finalize_theme_stylesheet(app,static))
            self.assertEqual(css.read_text(),full)
        app.build.assert_not_called()
        app.events.emit.assert_not_called()


class ActualStaticWorkerGuardTests(unittest.TestCase):
    """Review of b78a2c8f8 §3.3: a wrong scratch scope is refused before the inputs are resolved or validated."""

    def test_wrong_scratch_is_refused_before_an_invalid_language_code_is_parsed(self):
        from resources.sphinx_static_assets import worker
        with tempfile.TemporaryDirectory() as tmp:
            repo=Path(tmp).resolve(); scratch=repo/'not-a-scratch'; scratch.mkdir()
            with self.assertRaisesRegex(RuntimeError,'Unexpected actual-static scratch scope'):
                worker(repo,scratch,'not a language!',scratch/'physical.json')


class ScratchConfigurationEquivalenceTests(unittest.TestCase):
    """CP8 C5b: the worker's configuration is the caller's, derived; it equals what ``configure()`` resolved.

    At f75f32827 ``configure(repo, root, codes)`` re-parsed
    ``launcher build --langs <codes> --build-root <root> --local``. That resolution is the oracle here; the
    callers now pass the configuration they resolved (``liveall``, ``build``, ``build --online`` …).
    """

    def setUp(self):
        import launcher
        self.launcher = launcher
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        (self.repo/'manual').mkdir()
        for code, text in (('vi', 'msgid ""\nmsgstr ""\n'), ('fr', 'msgid ""\nmsgstr ""\n\n')):
            po = self.repo/'locale'/code/'LC_MESSAGES'/'blender_manual.po'
            po.parent.mkdir(parents=True); po.write_text(text)
        patcher = patch.object(launcher, 'PROJECT_ROOT', self.repo); patcher.start(); self.addCleanup(patcher.stop)

    def resolve(self, *argv):
        return self.launcher.resolve(self.launcher._parse(list(argv)))

    def oracle(self, codes, root):
        """What ``configure(repo, root, codes)`` produced at f75f32827."""
        return self.resolve('build', '--langs', ','.join(codes), '--build-root', str(root), '--local')

    def worker_configuration(self, config, codes):
        """Run ``run_native`` with *config*; return the snapshot the worker reads (raw, and as a record)."""
        from common.build_config import MultiLanguageBuildConfig
        from common.constants import ENV_BUILD_CONFIG
        from resources import sphinx_static_assets as assets
        scratch = Path(tempfile.mkdtemp(prefix=assets.SCRATCH_PREFIX, dir=self.repo)).resolve()
        seen = {}

        def run(argv, *, env, pass_fds, **kwargs):
            self.assertEqual(pass_fds, (owner,))   # the worker holds the scratch's owner lock
            path = Path(env[ENV_BUILD_CONFIG])
            self.assertTrue(path.is_relative_to(scratch), path)
            seen['raw'] = json.loads(path.read_text())
            seen['config'] = MultiLanguageBuildConfig.from_json(path)
            receipt = {k: 0 for k in assets.WorkerReceipt}
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(receipt), stderr='')
        owner = 1023   # never opened: the patched run only checks that it is passed on
        with patch.object(assets.subprocess, 'run', run):
            assets.run_native(self.repo, codes[-1], codes, {}, scratch, config, owner=owner)
        return scratch, seen['raw'], seen['config']

    def assert_equivalent(self, caller, codes):
        scratch, raw, record = self.worker_configuration(caller, codes)
        oracle = self.oracle(codes, scratch)
        for code in codes:
            self.assertEqual(oracle.sphinx_values(code), record.sphinx_values(code), code)
        self.assertEqual(json.loads(json.dumps(oracle.snapshot())), raw)
        self.assertTrue(record.no_intersphinx)
        return scratch, oracle

    def test_worker_configuration_equals_the_launcher_resolution(self):
        for argv, codes in ((('build', '--langs', 'vi,fr'), ['en', 'vi', 'fr']),
                            (('liveall', '--langs', 'vi,fr'), ['en', 'vi', 'fr']),
                            (('livehtml', '--lang', 'vi'), ['en', 'vi']),
                            (('build', '--langs', 'vi,fr', '--online'), ['en', 'vi', 'fr']),
                            (('build', '--langs', 'vi,fr', '--local'), ['en', 'fr'])):
            with self.subTest(argv=argv):
                self.assert_equivalent(self.resolve(*argv), codes)

    def test_local_is_what_makes_them_equal(self):
        """Negative control: the same derivation without ``no_intersphinx`` is not the oracle."""
        caller = self.resolve('build', '--langs', 'vi', '--online')
        scratch, oracle = self.assert_equivalent(caller, ['en', 'vi'])
        online = caller.derive(build_root=scratch, languages=['en', 'vi'], live=False)
        self.assertNotEqual(oracle.sphinx_values('vi'), online.sphinx_values('vi'))
        self.assertNotEqual(oracle.snapshot(), online.snapshot())

    def test_cli_only_server_options_stay_out_of_the_sphinx_values(self):
        """--port/--jobs are the caller's; the worker's Sphinx values do not depend on them."""
        caller = self.resolve('build', '--langs', 'vi', '--port', '8123', '--jobs', '3', '--no-open')
        scratch, raw, record = self.worker_configuration(caller, ['en', 'vi'])
        oracle = self.oracle(['en', 'vi'], scratch)
        for code in ('en', 'vi'):
            self.assertEqual(oracle.sphinx_values(code), record.sphinx_values(code))

    def test_a_caller_configuration_of_another_builder_is_refused(self):
        """R42-2: derive keeps the caller's builder; the worker generates HTML resources only."""
        caller = self.resolve('build', '--langs', 'vi').derive(builder='latex')
        with self.assertRaisesRegex(ValueError, 'Unexpected build configuration'):
            self.worker_configuration(caller, ['en', 'vi'])

    def test_a_language_outside_the_callers_is_refused(self):
        from common.build_config import BuildConfigError
        caller = self.resolve('build', '--langs', 'vi')
        # Review-c5b S1: an empty or missing list would expand to every available language, fr included.
        for languages in (['en', 'vi', 'fr'], None, [], ()):
            with self.subTest(languages=languages), self.assertRaisesRegex(BuildConfigError, 'non-empty subset'):
                caller.derive(languages=languages)
        self.assertEqual(('en',), caller.derive(languages=['en']).language_codes)

    def test_derive_takes_plain_stored_inputs_only(self):
        """Review-c5b S2: option records and the resolution's captures are refused with a clear error."""
        from common.build_config import BuildConfigError, ServerConfig, SharedAssetsConfig, TranslationOptions
        caller = self.resolve('build', '--langs', 'vi')
        for name, value in (('server', ServerConfig()), ('translation', TranslationOptions()),
                            ('shared_assets', SharedAssetsConfig()), ('available_languages', ['en']),
                            ('po_stats', {}), ('_po_stats', {}), ('no_such_input', 1)):
            with self.subTest(name=name), self.assertRaisesRegex(BuildConfigError, 'plain stored inputs only'):
                caller.derive(**{name: value})
        derived = caller.derive(jobs='3', check_repeatable=False, verbose=False)
        self.assertEqual(('3', False, False), (derived.jobs, derived.check_repeatable, derived.verbose))
        self.assertEqual(caller.snapshot(), caller.derive().snapshot())

    def test_stored_inputs_without_test_mode_stay_production_whatever_the_environment(self):
        """Review-c5b N7 (mutant R6): a record stored without ``test_mode`` is a production record; the
        environment's ``BF_TEST_MODE`` does not turn it into a Reduced Manual one when it is rebuilt."""
        from common.constants import ENV_TEST_MODE
        caller = self.resolve('build', '--langs', 'vi')
        self.assertFalse(caller.test_mode)
        with patch.dict(os.environ, {ENV_TEST_MODE: '1'}):
            self.assertFalse(caller.derive(build_root=self.repo / 'other').test_mode)

    def test_main_resolves_as_the_launcher_does_for_the_default_root(self):
        import contextlib
        import io
        from resources import sphinx_static_assets as assets
        seen = {}

        def prepare(repo, codes, config, **kwargs):
            seen.update(repo=repo, codes=codes, config=config, kwargs=kwargs)
            return {}
        with patch.object(sys, 'argv', ['sphinx_static_assets', '--languages', 'fr,vi']), \
             patch.object(assets, 'repository_of_tools', return_value=self.repo), \
             patch.object(assets, 'session', lambda repo: contextlib.nullcontext()), \
             patch.object(assets, 'prepare_actual', prepare), contextlib.redirect_stdout(io.StringIO()):
            assets.main()
        oracle = self.oracle(['en', 'fr', 'vi'], assets.managed_root(self.repo))
        self.assertEqual((self.repo, ['en', 'fr', 'vi']), (seen['repo'], seen['codes']))
        self.assertEqual(oracle.snapshot(), seen['config'].snapshot())
        for code in oracle.language_codes:
            self.assertEqual(oracle.sphinx_values(code), seen['config'].sphinx_values(code))
