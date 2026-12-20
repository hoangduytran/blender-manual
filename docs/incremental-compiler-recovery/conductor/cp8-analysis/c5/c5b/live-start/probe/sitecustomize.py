"""C5b R44-1 probe (evidence only; lives outside the copy, on PYTHONPATH of the disposable run).

Chains the interpreter's own sitecustomize, then, when C5B_PROBE_LOG is set, records as JSON lines:
- every MultiLanguageBuildConfig.from_environment / launcher.resolve / derive call (pid, process role);
- every prepare_actual call: the configuration it received (invocation fingerprint, snapshot path,
  identity of the session's resolution) and the resolutions made while it ran;
- in the native worker (-m resources.sphinx_static_assets --worker): the BF_BUILD_CONFIG file it reads,
  copied byte for byte into C5B_PROBE_DIR.
Changes no behaviour: wrappers call the original and return its result.
"""
import os, sys
_orig = '/opt/homebrew/Cellar/python@3.14/3.14.10/Frameworks/Python.framework/Versions/3.14/lib/python3.14/sitecustomize.py'
if os.path.isfile(_orig):
    exec(compile(open(_orig).read(), _orig, 'exec'), {'__name__': 'sitecustomize_brew', '__file__': _orig})

LOG = os.environ.get('C5B_PROBE_LOG')
if LOG:
    import functools, importlib.abc, importlib.util, json, shutil, threading, time
    _lock = threading.Lock()
    _state = {'in_prepare': 0}
    ROLE = ' '.join(a.rsplit('/', 1)[-1] for a in sys.argv[:2]) if sys.argv else '?'
    def rec(event, **data):
        with _lock, open(LOG, 'a') as f:
            f.write(json.dumps(dict(t=round(time.time(), 3), pid=os.getpid(), role=ROLE, event=event, **data),
                               default=str) + '\n')

    def fp(config):
        try:
            return dict(invocation_fingerprint=config.invocation_fingerprint(),
                        snapshot=str(config.invocation_snapshot_path), build_root=str(config.build_root),
                        languages=list(config.language_codes), live=config.live,
                        no_intersphinx=config.no_intersphinx, object_id=id(config))
        except Exception as error:   # a test double, never in this run
            return dict(error=repr(error))

    def patch_build_config(module):
        cls = module.MultiLanguageBuildConfig
        original = cls.from_environment.__func__
        @functools.wraps(original)
        def from_environment(c, *a, **kw):
            result = original(c, *a, **kw)
            rec('from_environment', during_prepare=_state['in_prepare'] > 0,
                overrides=sorted(kw), result=fp(result))
            return result
        cls.from_environment = classmethod(from_environment)
        derive = cls.derive
        @functools.wraps(derive)
        def derive_logged(self, **kw):
            result = derive(self, **kw)
            rec('derive', source=fp(self), overrides={k: str(v) for k, v in kw.items()}, result=fp(result))
            return result
        cls.derive = derive_logged

    def patch_assets(module):
        original = module.prepare_actual
        @functools.wraps(original)
        def prepare_actual(repo, languages, config, **kw):
            _state['in_prepare'] += 1
            rec('prepare_actual:start', repo=str(repo), languages=list(languages), config=fp(config))
            try:
                result = original(repo, languages, config, **kw)
                rec('prepare_actual:end', worker_calls=result.get('sphinx_invocations'),
                    sphinx_build_calls=result.get('sphinx_build_calls'))
                return result
            finally:
                _state['in_prepare'] -= 1
        module.prepare_actual = prepare_actual

    def patch_launcher(module):
        original = module.resolve
        @functools.wraps(original)
        def resolve(*a, **kw):
            result = original(*a, **kw)
            rec('launcher.resolve', during_prepare=_state['in_prepare'] > 0, result=fp(result))
            return result
        module.resolve = resolve

    HOOKS = {'common.build_config': patch_build_config, 'resources.sphinx_static_assets': patch_assets,
             'launcher': patch_launcher}

    class Finder(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path, target=None):
            if name not in HOOKS:
                return None
            sys.meta_path.remove(self)
            try:
                spec = importlib.util.find_spec(name)
            finally:
                sys.meta_path.insert(0, self)
            if spec is None or spec.loader is None:
                return None
            exec_module = spec.loader.exec_module
            def run(module, _exec=exec_module, _hook=HOOKS[name]):
                _exec(module); _hook(module)
            spec.loader.exec_module = run
            return spec
    sys.meta_path.insert(0, Finder())

    if '--worker' in sys.argv and os.environ.get('BF_BUILD_CONFIG'):
        path = os.environ['BF_BUILD_CONFIG']
        out = os.environ['C5B_PROBE_DIR']
        copy = os.path.join(out, f'worker-{os.environ.get("BF_LANG", "x")}-{os.getpid()}-{os.path.basename(path)}')
        shutil.copyfile(path, copy)
        rec('worker:reads', bf_build_config=path, language=os.environ.get('BF_LANG'), copy=copy)
