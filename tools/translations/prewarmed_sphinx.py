"""Fork-isolated warm Sphinx 9.1 HTML builds for the managed watcher."""
from __future__ import annotations

import builtins
from contextlib import contextmanager
from dataclasses import dataclass
import gc
import io
import json
import os
from pathlib import Path
import select
import signal
import socket
from stat import S_ISLNK
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
import threading
import time

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import build_commands
from common.build_config import MultiLanguageBuildConfig
from common.constants import ENV_SERVING_SOCKET, ENV_BUILD_CONFIG, ENV_MIHR_AUTHORITATIVE, ENV_MIHR_MARKERS
from common.durability import sync_directory, sync_fd
from translations.mihr_profile import RenderProfile
from translations.render_acknowledgement import (
    MIHR_DURABLE_RENDER, PREWARMED_RENDER, PRIORITIZE_TRANSLATED_PAGE, RENDER_PROOF_ENV,
)

# How long the watcher waits for a renderer's answer before rendering natively.
RENDERER_TIMEOUT_SECONDS = 45.0


def _signature(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if S_ISLNK(info.st_mode):
        raise RuntimeError(f'Linked prewarmed renderer input: {path}')
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _configuration_inputs(config, code):
    repo = config.project_root
    record = config.for_language(code)
    yield config.source_dir / 'conf.py'
    yield config.invocation_snapshot_path
    if record.po_path is not None:  # English has no catalogue
        yield record.po_path.with_name('sphinx.po')
    for root in (repo/'build_files/extensions', repo/'build_files/templates',
                 repo/'build_files/theme', config.source_dir/'_templates', repo/'tools'):
        yield root
        for directory, dirs, files in os.walk(root):
            dirs[:] = [name for name in dirs if name not in {'.git', '__pycache__'}]
            for name in dirs + [name for name in files if not name.endswith('.pyc')]:
                yield Path(directory) / name


def _receive(stream):
    message = stream.readline(8193)
    if not message or not message.endswith(b'\n'):
        raise RuntimeError('Prewarmed Sphinx worker returned an incomplete response')
    return json.loads(message)


def _send(connection, value):
    connection.sendall(json.dumps(value, ensure_ascii=True).encode() + b'\n')


def _wait_with_owner(connection, pid):
    while True:
        child, status = os.waitpid(pid, os.WNOHANG)
        if child:
            return os.waitstatus_to_exitcode(status)
        if select.select([connection], [], [], .025)[0]:
            # Requests are sequential. Readability during a build means either
            # owner exit or a protocol violation. Stop the renderer and any
            # descendants before their build can outlive its coordinator.
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            os.killpg(os.getpgrp(), signal.SIGTERM)
            deadline = time.monotonic() + .5
            while time.monotonic() < deadline:
                if os.waitpid(pid, os.WNOHANG)[0]:
                    return 1
                time.sleep(.01)
            os.killpg(os.getpgrp(), signal.SIGKILL)


class PrewarmedRenderer:
    """Own one language's private worker. The caller keeps the conventional runner."""

    def __init__(self, config, code, env, *, pass_fds=()):
        from resources.managed_sphinx_hook import TARGETED_RESOURCES

        self.argv = [*build_commands.sphinx_build_argv(
            config, code, tags=('shared_stage5d', 'shared_stage6'), jobs='1'),
            '-D', 'shared_assets_enabled=0']
        if (sys.platform not in {'darwin', 'linux'} or not config.no_intersphinx
                or not config.translation.no_touch_rst or config.translation.force_rebuild
                or not config.for_language(code).is_translated):
            raise RuntimeError('Prewarmed Sphinx requires a local managed translation build')
        # Use the same interpreter as the normal project command. A console
        # script through another environment always uses the conventional runner.
        with open(self.argv[0], 'rb') as executable:
            first = executable.readline(2048).rstrip()
        if not first.startswith(b'#!') or Path(os.fsdecode(first[2:])).resolve() != Path(sys.executable).resolve():
            raise RuntimeError('The Sphinx executable uses a different Python')

        base_env = dict(env)
        base_env.pop(RENDER_PROOF_ENV, None)
        base_env.pop(MIHR_DURABLE_RENDER, None)
        base_env.pop(PRIORITIZE_TRANSLATED_PAGE, None)
        base_env.pop(build_commands.ENV_SOURCE_EVENTS, None)
        base_env[TARGETED_RESOURCES] = '1'
        self.environment = base_env
        self.doctree_dir = config.for_language(code).doctree_dir
        self.closed = False
        self.ready = False
        caller, worker = socket.socketpair()
        with caller, worker:
            # Keep a private channel apart from native Sphinx output and avoid
            # forking the watcher's multithreaded process.
            self.process = subprocess.Popen(
                [sys.executable, '-B', str(Path(__file__).resolve()), code, str(worker.fileno())],
                cwd=config.project_root, env=base_env, pass_fds=(worker.fileno(), *pass_fds),
                start_new_session=True,
            )
            self.socket = caller.dup()
        self.socket.settimeout(RENDERER_TIMEOUT_SECONDS)
        self.stream = self.socket.makefile('rb')

    def run(self, argv, env, *, check=False):
        from resources.managed_sphinx_hook import TARGETED_RESOURCES

        accepted = {**self.environment, RENDER_PROOF_ENV: env.get(RENDER_PROOF_ENV),
                    PRIORITIZE_TRANSLATED_PAGE: '1', TARGETED_RESOURCES: '1'}
        tracked = env.get(build_commands.ENV_TRACKED_DOCUMENTS) == '1'
        reconcile = env.get(MIHR_DURABLE_RENDER) == '1'
        if reconcile:
            accepted[MIHR_DURABLE_RENDER] = '1'
        if tracked:
            accepted[build_commands.ENV_TRACKED_DOCUMENTS] = '1'
        if not env.get(RENDER_PROOF_ENV) or self.argv != list(argv) or accepted != env:
            raise RuntimeError('Prewarmed Sphinx does not match the requested command/environment')
        if not self.ready:
            if _receive(self.stream) != {'ready': True}:
                raise RuntimeError('Prewarmed Sphinx failed to start')
            self.ready = True
        print('+ Prewarmed Sphinx', *argv[1:], flush=True)
        profile = RenderProfile(env[RENDER_PROOF_ENV])
        with TemporaryDirectory(prefix='.prewarmed-environment-', dir=self.doctree_dir) as stage:
            try:
                with profile.span('coordinator_worker_request'):
                    _send(self.socket, [env[RENDER_PROOF_ENV], stage, tracked, reconcile])
                    status = _receive(self.stream)['status']
            except BaseException:
                self.close()
                raise
        if check and status:
            raise RuntimeError(f'Prewarmed Sphinx exited {status}')
        return status

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.stream.close()
        self.socket.close()
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(self.process.pid, sig)
            except ProcessLookupError:
                break
            except PermissionError:
                # Darwin can report EPERM for a disappearing process group.
                # A completed worker no longer needs to be signalled.
                if self.process.poll() is None:
                    raise
                break
            try:
                self.process.wait(timeout=.5)
            except subprocess.TimeoutExpired:
                continue
            # The worker can exit before a child in its group.
            try:
                os.killpg(self.process.pid, 0)
            except ProcessLookupError:
                break
            except PermissionError:
                # Darwin can report EPERM for a disappearing process group.
                # A completed worker no longer needs to be signalled.
                if self.process.poll() is None:
                    raise
                break
        self.process.wait(timeout=2)


@contextmanager
def _environment_snapshot(app, stage):
    """Freeze the pre-write environment and serialize it after first-page publication."""
    import sphinx.builders as native
    from sphinx.application import ENV_PICKLE_FILENAME

    target = Path(app.doctreedir) / ENV_PICKLE_FILENAME
    if (stage.parent != target.parent or not stage.name.startswith('.prewarmed-environment-')
            or stage.is_symlink() or not stage.is_dir()):
        raise RuntimeError('Invalid prewarmed environment staging directory')
    original = _signature(target)
    staged = stage / ENV_PICKLE_FILENAME
    handle = io.BytesIO()
    pickle_module = native.pickle
    open_file = getattr(native, 'open', builtins.open)
    serializer = None
    publication = None
    prepared = False

    def open_native(path, *args, **kwargs):
        if path == target and args == ('wb',) and not kwargs:
            return handle
        return open_file(path, *args, **kwargs)

    def serialize(value, *args, **kwargs):
        with staged.open('xb') as stream:
            pickle_module.dump(value, stream, *args, **kwargs)
            stream.flush()
            sync_fd(stream.fileno())

    def release_serializer():
        nonlocal publication
        if publication is not None:
            fd, publication = publication, None
            try:
                os.write(fd, b'1')
            finally:
                os.close(fd)

    class Pickle:
        def __getattr__(self, name):
            return getattr(pickle_module, name)

        def dump(self, value, stream, *args, **kwargs):
            nonlocal serializer, publication, prepared
            if stream is not handle:
                return pickle_module.dump(value, stream, *args, **kwargs)
            if prepared or value is not app.env:
                raise RuntimeError('Unexpected Sphinx environment write')
            prepared = True
            if threading.active_count() != 1:
                serialize(value, *args, **kwargs)
                return
            gate, release = os.pipe()
            try:
                serializer = os.fork()
            except BaseException:
                os.close(gate)
                os.close(release)
                raise
            if serializer == 0:
                os.close(release)
                status = 1
                try:
                    if os.read(gate, 1) == b'1':
                        serialize(value, *args, **kwargs)
                        status = 0
                except BaseException:
                    import traceback
                    traceback.print_exc()
                finally:
                    os.close(gate)
                    sys.stderr.flush()
                    os._exit(status)
            os.close(gate)
            publication = release

    native.open = open_native
    native.pickle = Pickle()
    try:
        yield release_serializer
        release_serializer()
        if serializer:
            _, status = os.waitpid(serializer, 0)
            serializer = None
            if status:
                raise RuntimeError('Sphinx environment serialization failed')
        if prepared:
            if _signature(target) != original:
                raise RuntimeError('Sphinx environment changed before publication')
            os.replace(staged, target)
            sync_directory(target.parent)
    finally:
        if publication is not None:
            os.close(publication)
        if serializer:
            try:
                os.kill(serializer, signal.SIGTERM)
            except ProcessLookupError:
                pass
            os.waitpid(serializer, 0)
        native.pickle = pickle_module
        if open_file is builtins.open:
            del native.open
        else:
            native.open = open_file


def _atomic_target_page(builder, document, proof, published, fragment=None):
    write = builder.handle_page

    def handle_page(pagename, addctx, templatename='page.html', *, outfilename=None, event_arg=None):
        if pagename != document or event_arg is None or outfilename is not None:
            return write(pagename, addctx, templatename, outfilename=outfilename, event_arg=event_arg)
        target = builder.get_output_path(pagename)
        if target.resolve() != target or not target.is_relative_to(Path(builder.outdir)):
            raise RuntimeError('Unexpected translated HTML destination')
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent, prefix='.'+target.name+'.', delete=False) as stream:
            staged = Path(stream.name)
        try:
            result = write(pagename, addctx, templatename, outfilename=staged, event_arg=event_arg)
            # The native proof hook compared the rendered bytes against this file.
            if not (proof/'0').is_file():
                raise RuntimeError('Sphinx did not finish writing the translated page')
            if fragment is not None and fragment.reuse_page(target):
                print('MIHR native page matches published fragment', flush=True)
            else:
                staged.chmod(target.stat().st_mode & 0o777 if target.exists() else 0o644)
                with staged.open('rb') as stream:
                    sync_fd(stream.fileno())
                os.replace(staged, target)
                if fragment is not None and fragment.published is not None:
                    print('MIHR replaced early HTML with the native page', flush=True)
            published()
            return result
        finally:
            staged.unlink(missing_ok=True)

    builder.handle_page = handle_page


def _child(app, cfg, channel, proof_name, stage, sidebar, tracked, reconcile, environment_git, environment_seed,
           profile):
    """Run the same Sphinx hooks and proof as a conventional translated build."""
    import gettext
    from sphinx import locale

    proof = Path(proof_name)
    if not proof.is_absolute() or proof.is_symlink() or not proof.is_dir():
        raise RuntimeError('Invalid prewarmed renderer proof directory')
    channel.close()
    os.environ[RENDER_PROOF_ENV] = str(proof)
    os.environ[PRIORITIZE_TRANSLATED_PAGE] = '1'
    os.environ[PREWARMED_RENDER] = '1'
    if reconcile:
        os.environ[MIHR_DURABLE_RENDER] = '1'
    if tracked:
        os.environ[build_commands.ENV_TRACKED_DOCUMENTS] = '1'
    # Keep the startup's UI translator. A worker parent never parses a
    # translation domain, and the child drops any cached managed MO paths.
    for key in tuple(gettext._translations):
        if Path(key[1]).is_relative_to(cfg.shard_root):
            del gettext._translations[key]
    for namespace, catalog in tuple(locale.translators):
        if namespace == 'general' and catalog != 'sphinx':
            del locale.translators[namespace, catalog]
    try:
        with profile.span('builder_inited'):
            app.events.emit('builder-inited')
        multi = getattr(app, '_mihr_multi', None)
        if multi is not None:
            from translations.mihr_multi_render import Reconciliation, reconcile_generation
            from translations.render_acknowledgement import PARTIAL_RENDER_STATUS

            try:
                published = Reconciliation.DECLINED
                if getattr(app, '_tracked_documents_installed', False):
                    published = reconcile_generation(app, multi, proof, stage, environment_git=environment_git,
                                                     authoritative=cfg.build.environment_git_authoritative,
                                                     environment_seed=environment_seed, profile=profile)
                if published is Reconciliation.PARTIAL:
                    # The eligible pages are published behind the served view;
                    # a fresh native process renders the refused ones.
                    print(f'MIHR multi-document eligible pages published {cfg.language} '
                          f'generation {multi.ticket.generation}', flush=True)
                    return PARTIAL_RENDER_STATUS
                if published is Reconciliation.PUBLISHED:
                    print(f'MIHR multi-document state published {cfg.language} '
                          f'generation {multi.ticket.generation}', flush=True)
                    return 0
            except Exception as exc:
                print(f'MIHR multi-document reconciliation requires native recovery: {exc}', flush=True)
            # This fork may contain speculative doctree and index state. A
            # fresh native process repairs the entire pending generation.
            return 1
        if cfg.build.environment_git_authoritative or os.environ.get(ENV_SERVING_SOCKET):
            # Native fallback must protect the previous serving view first.
            return 1
        if len(app._translation_render_documents) != 1:
            raise RuntimeError('Prewarmed Sphinx requires one pending translated document')
        if sidebar is not None:
            sidebar.install()
        fragment = getattr(app, '_mihr_fragment', None)
        if fragment is not None and getattr(app, '_tracked_documents_installed', False):
            if os.environ.get(ENV_MIHR_AUTHORITATIVE) == '1':
                from translations.mihr_authoritative import reconcile_fragment

                try:
                    if reconcile_fragment(app, fragment, proof):
                        print(f'MIHR authoritative document state published {cfg.language} '
                              f'generation {fragment.proof.ticket.generation}', flush=True)
                        return 0
                except Exception as exc:
                    print(f'MIHR authoritative reconciliation requires native recovery: {exc}', flush=True)
                    return 1
            try:
                if fragment.publish():
                    print(f'MIHR fragment published {cfg.language} generation {fragment.proof.ticket.generation}',
                          flush=True)
            except Exception as exc:
                print(f'MIHR using native page: {exc}', flush=True)
        with _environment_snapshot(app, Path(stage)) as published:
            _atomic_target_page(app.builder, app._translation_render_documents[0], proof, published, fragment)
            app.build()
            if app.statuscode:
                raise RuntimeError(f'Prewarmed Sphinx failed with status {app.statuscode}')
        if reconcile:
            app._mihr_reconciliation.finish(app)
        return 0
    finally:
        if (lock := getattr(app, '_translation_render_lock', None)) is not None:
            lock.close()


def _work(code, channel):
    import sphinx
    from sphinx.application import ENV_PICKLE_FILENAME, Sphinx
    from sphinx.environment import CONFIG_OK
    from sphinx.util.docutils import docutils_namespace, patch_docutils
    from resources.prepared_tree import managed_root
    from resources.managed_sphinx_hook import warm_resources
    from livehtml.watcher import lock
    from translations import environment_authority as authority
    from translations.mihr_reconciliation import _PROOF_FILE
    from translations.smart_mo_compile import ShardRunConfig

    if sphinx.version_info[:3] != (9, 1, 0):
        raise RuntimeError('Prewarmed Sphinx is qualified only for Sphinx 9.1.0')
    config = MultiLanguageBuildConfig.from_json(os.environ[ENV_BUILD_CONFIG])
    root = managed_root(config.project_root, config.build_root)
    record = config.for_language(code)
    cfg = ShardRunConfig.from_build_config(config, code)
    environment = record.doctree_dir / ENV_PICKLE_FILENAME
    environment_git = None
    if config.environment_git:
        from translations.environment_git import for_language

        try:
            environment_git = for_language(config, code)
        except (OSError, ValueError) as exc:
            print(f'LiveHTML environment Git unavailable for {code}: {exc}', flush=True)
    environment_seed = authority.read_pin(cfg) if config.environment_git_authoritative else None
    config_paths = tuple(_configuration_inputs(config, code))
    versions = tuple(map(_signature, config_paths))
    resources = (root/'.images.json', root/'.static.json', record.output_dir/'.prepared-overrides.json',
                 record.output_dir/'.actual-static.json', record.output_dir/'.direct-common.json')
    resource_versions = tuple(map(_signature, resources))

    class PreinitializedSphinx(Sphinx):
        def _init_env(self, freshenv):
            if environment_seed is None:
                return super()._init_env(freshenv)
            store = authority.store_for_pin(cfg, environment_seed)
            store.verify_authoritative(environment_seed)
            recovered = store.recover(environment_seed['revision'])
            recovered.setup(self)
            self._fresh_env_used = False
            return recovered

        def _init_builder(self):
            self.builder.init()

    with patch_docutils(config.source_dir), docutils_namespace(), channel.makefile('rb') as stream:
        stamp = _signature(environment)
        app = PreinitializedSphinx(config.source_dir, config.source_dir, record.output_dir,
                                  record.doctree_dir, 'html', parallel=1,
                                  confoverrides={'language': code, 'shared_assets_enabled': '0'},
                                  tags=('shared_stage5d', 'shared_stage6'))
        if ((stamp is None and environment_seed is None) or _signature(environment) != stamp or app.fresh_env_used
                or app.env.config_status != CONFIG_OK or threading.active_count() != 1):
            raise RuntimeError('Prewarmed Sphinx requires a current environment and a single thread')
        if 'repeatable_builder' in app.extensions:
            from reading_hint_metadata import install_navigation
            install_navigation(app)
        with lock(root/'.lock', shared=True):
            warm_resources(app)
        sidebar = None
        # Synchronized MIHR either publishes its verified fragments or hands
        # the generation to a separate native process. Its fork never uses
        # the per-page navigation cache of the legacy warm writer.
        if not (config.environment_git_authoritative or os.environ.get(ENV_SERVING_SOCKET)):
            try:
                from translations.sidebar_cache import SidebarCache
            except ModuleNotFoundError as exc:
                if exc.name != 'translations.sidebar_cache':
                    raise
            else:
                sidebar = SidebarCache(app)
        if os.environ.get(ENV_MIHR_MARKERS) == '1':
            from translations.mihr_marker_render import warm
            warm(app)
        _send(channel, {'ready': True})

        for request in stream:
            if (_signature(environment) != stamp or tuple(map(_signature, config_paths)) != versions
                    or tuple(map(_signature, resources)) != resource_versions
                    or threading.active_count() != 1):
                raise RuntimeError('The prewarmed Sphinx inputs changed')
            proof, stage, tracked, reconcile = json.loads(request)
            profile = RenderProfile(proof)
            profile.point('worker_received')
            sys.stdout.flush()
            sys.stderr.flush()
            profile.point('fork_requested')
            pid = os.fork()
            if pid == 0:
                status = 1
                try:
                    profile.point('child_started')
                    with profile.garbage_collection():
                        if reconcile:
                            # Keep objects inherited from the parent out of collections.
                            with profile.span('freeze_inherited_gc'):
                                gc.freeze()
                        stream.close()
                        # Keep the renderer's asset lock if the coordinator exits.
                        with lock(root/'.lock', shared=True):
                            status = _child(app, cfg, channel, proof, stage, sidebar, tracked, reconcile,
                                            environment_git, environment_seed, profile)
                except BaseException:
                    import traceback
                    traceback.print_exc()
                finally:
                    sys.stdout.flush()
                    sys.stderr.flush()
                    os._exit(status)
            with profile.span('worker_wait_child', child=pid):
                status = _wait_with_owner(channel, pid)
            documents = ()
            evidence = {}
            if not status and sidebar is not None:
                ticket = json.loads((Path(proof) / 'ticket.json').read_bytes())
                documents = ticket['documents']
            if not status and config.environment_git_authoritative and reconcile:
                evidence = json.loads((Path(proof) / _PROOF_FILE).read_bytes())
            _send(channel, {'status': status})
            profile.point('worker_replied')
            if status:
                return
            # Refresh the next seed after releasing the previous command's
            # response. Its native durable proof can be acknowledged in parallel.
            with profile.garbage_collection():
                with profile.span('worker_refresh_environment'):
                    stamp = _signature(environment)
                    environment_seed = evidence.get('environment_pin')
                    if environment_seed is not None:
                        for doc, fresh in evidence['environment_freshness'].items():
                            app.env.all_docs[doc] = fresh
                            app.env._pickled_doctree_cache.pop(doc, None)
                            app.env._write_doc_doctree_cache.pop(doc, None)
                        app.env.__dict__.pop('master_doctree', None)
                    else:
                        updated = app._load_existing_env(environment)
                        if app.fresh_env_used or updated.config_status != CONFIG_OK or stamp != _signature(environment):
                            raise RuntimeError('Could not refresh the prewarmed Sphinx environment')
                        app.env = app.builder.env = updated
                        app._post_init_env()
                if sidebar is not None:
                    with profile.span('worker_warm_sidebar', documents=len(documents)) as observed:
                        if profile.enabled:
                            observed['cached_before'] = sum(doc in sidebar.entries for doc in documents)
                        sidebar.warm(documents)



# English RST input adapter (ENGLISH-RST.md §6): exit status of a fork that
# refused the edit, so the watcher renders the page natively.
ENGLISH_REFUSED = 3


ENGLISH_STAGE_PREFIX = '.english-edit-'
# What ``mihr_english.publish_edit`` stages, and ``write_index``'s temporary
# file: a leftover stage holds nothing else.
_STAGED_NAMES = frozenset({'tree', 'page', 'index', 'find', 'environment', 'pin'})


def english_stage_prefix() -> str:
    """The stage prefix of this process (the watcher that asks the English renderer)."""
    return f'{ENGLISH_STAGE_PREFIX}{os.getpid()}-'


def _stage_owner_alive(name: str) -> bool:
    """Whether the process named in a stage's name still exists; True when it cannot be told."""
    owner = name[len(ENGLISH_STAGE_PREFIX):].split('-', 1)[0]
    if not owner.isdigit():
        return True
    try:
        os.kill(int(owner), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def discard_stale_stages(directory: Path) -> list[Path]:
    """Remove English edit stages a killed watcher left in *directory*; the removed paths.

    Called when an English renderer starts. A stage's name carries the
    process id of the watcher that made it (``.english-edit-<pid>-...``), so
    another LiveHTML on the same build folder keeps its stage in progress:
    a stage is stale only when that process no longer exists. A directory
    is removed only if, besides, it is a real directory that holds nothing
    but regular files with staged names; anything else is left in place.
    """
    import shutil

    removed = []
    for path in sorted(Path(directory).glob(ENGLISH_STAGE_PREFIX + '*')):
        if path.is_symlink() or not path.is_dir() or _stage_owner_alive(path.name):
            continue
        entries = list(path.iterdir())
        if all(not entry.is_symlink() and entry.is_file()
               and (entry.name in _STAGED_NAMES or entry.name.startswith('.find.')) for entry in entries):
            shutil.rmtree(path)
            removed.append(path)
    if removed:
        print(f'MIHR English renderer removed {len(removed)} stale edit stage(s)', flush=True)
    return removed


class EnglishRenderer:
    """A warm Sphinx of *code* that publishes a writer's English paragraph-text edit, or refuses it.

    For English this is the page's own edit (ENGLISH-RST.md §6). For a
    translated language it is the same edit seen through that language's
    catalogue (§6g–6h), through the render ticket a translated build writes
    (``run``). Where the environment is the pickle the edit replaces it
    (T1); under authoritative environment Git the warm environment is the
    receipt pin's, and the edit is committed and recorded as an edit pin
    (T2, ``mihr_english.EnvironmentEdit``).

    The worker keeps, for each English page, the source bytes its cached
    doctree was read from (captured at start with a stable read, only for a
    page whose environment read time is not older than the capture's
    modification time and whose capture is not racy). A refused edit and any
    native English render discard this renderer; the next one captures again.
    """

    def __init__(self, config, env, code='en'):
        if (sys.platform not in {'darwin', 'linux'} or not config.no_intersphinx
                or not config.translation.no_touch_rst or config.translation.force_rebuild
                or config.for_language('en').is_translated):
            raise RuntimeError('The English renderer requires a local managed build')
        self.code = code
        self.doctree_dir = config.for_language(code).doctree_dir
        discard_stale_stages(self.doctree_dir)
        self.closed = False
        self.ready = False
        caller, worker = socket.socketpair()
        with caller, worker:
            self.process = subprocess.Popen(
                [sys.executable, '-B', str(Path(__file__).resolve()), '--english', str(worker.fileno()), code],
                cwd=config.project_root, env=dict(env), pass_fds=(worker.fileno(),), start_new_session=True,
            )
            self.socket = caller.dup()
        self.socket.settimeout(RENDERER_TIMEOUT_SECONDS)
        self.stream = self.socket.makefile('rb')

    def publish(self, doc: str, proof: str | None = None) -> int:
        """0 when *doc*'s edit was published, ENGLISH_REFUSED when it must render natively.

        *proof* is the render proof directory of a translated render
        (``render_acknowledgement.run_sphinx``).
        """
        if not self.ready:
            reply = _receive(self.stream)
            if not reply.get('ready'):
                raise RuntimeError('The English renderer failed to start')
            self.ready = True
            print(f"MIHR English renderer {self.code} captured {reply['captured']} pages", flush=True)
        with TemporaryDirectory(prefix=english_stage_prefix(), dir=self.doctree_dir) as stage:
            try:
                _send(self.socket, {'doc': doc, 'stage': stage, 'proof': proof})
                return _receive(self.stream)['status']
            except BaseException:
                self.close()
                raise

    def run(self, doc: str, argv, env, *, check=False) -> int:
        """A translated render's runner (``run_sphinx``): the edit of *doc*, or a nonzero status."""
        status = self.publish(doc, env[RENDER_PROOF_ENV])
        if check and status:
            raise RuntimeError(f'English edit of {self.code} exited {status}')
        return status

    close = PrewarmedRenderer.close


def _english_captures(app):
    """The source each cached English doctree was read from, by page."""
    from sphinx.util.osutil import _last_modified_time
    from translations import catalogue_capture

    captures = {}
    source_dir = Path(app.srcdir)
    for doc in sorted(app.env.found_docs):
        path = Path(app.env.doc2path(doc))
        if not path.is_relative_to(source_dir) or doc not in app.env.all_docs:
            continue
        try:
            capture = catalogue_capture.read(path)
        except (OSError, RuntimeError):
            continue
        # Sphinx's own rule: the page is current when its source's time, in
        # microseconds rounded up, is not later than the read time. Sphinx
        # read the page in another process, so a save within one clock tick
        # of that read could keep a time that is not later: such a page is
        # left to native Sphinx (the clock floor, review of 2b59f799b).
        # ``publish_edit`` later compares without the floor, as Sphinx does.
        read_us = app.env.all_docs[doc]
        if not capture.racy() and _last_modified_time(path) <= read_us and (
                not capture.ambiguous_at(read_us * 1_000, change_time=False)) and (
                catalogue_capture.signature(path) == capture.signature):
            captures[doc] = capture
    return captures


@dataclass
class _EnglishInputs:
    """What a warm English Sphinx depends on besides the edited page."""

    environment: Path
    stamp: object
    paths: tuple
    versions: tuple

    @classmethod
    def of(cls, config, root, record, code='en'):
        from sphinx.application import ENV_PICKLE_FILENAME

        environment = record.doctree_dir / ENV_PICKLE_FILENAME
        paths = (*_configuration_inputs(config, code),
                 root/'.images.json', root/'.static.json', record.output_dir/'.prepared-overrides.json',
                 record.output_dir/'.actual-static.json', record.output_dir/'.direct-common.json')
        return cls(environment, _signature(environment), paths, tuple(map(_signature, paths)))

    def current(self) -> bool:
        return (_signature(self.environment) == self.stamp
                and tuple(map(_signature, self.paths)) == self.versions and threading.active_count() == 1)


def _start_english(config, root, record, inputs, code='en', cfg=None, seed=None):
    """The warm English application, checked against *inputs*.

    With *seed* (a receipt pin under authoritative environment Git) the
    environment is recovered from Git, as the prewarmed translated renderer
    does; the native pickle may then be absent.
    """
    from sphinx.application import Sphinx
    from sphinx.environment import CONFIG_OK
    from resources.managed_sphinx_hook import warm_resources
    from livehtml.watcher import lock
    from translations import environment_authority as authority

    class PreinitializedSphinx(Sphinx):
        def _init_env(self, freshenv):
            if seed is None:
                return super()._init_env(freshenv)
            store = authority.store_for_pin(cfg, seed)
            store.verify_authoritative(seed)
            recovered = store.recover(seed['revision'])
            recovered.setup(self)
            self._fresh_env_used = False
            return recovered

        def _init_builder(self):
            self.builder.init()

    app = PreinitializedSphinx(config.source_dir, config.source_dir, record.output_dir,
                              record.doctree_dir, 'html', parallel=1,
                              confoverrides={'language': code, 'shared_assets_enabled': '0'},
                              tags=('shared_stage5d', 'shared_stage6'))
    if ((inputs.stamp is None and seed is None) or not inputs.current() or app.fresh_env_used
            or app.env.config_status != CONFIG_OK):
        raise RuntimeError('The English renderer requires a current environment and a single thread')
    if 'repeatable_builder' in app.extensions:
        from reading_hint_metadata import install_navigation
        install_navigation(app)
    with lock(root/'.lock', shared=True):
        warm_resources(app)
    return app


def _publish_english_in_fork(channel, app, root, doc, old, new, stage, environment, proof=None,
                             cfg=None, seed=None) -> int:
    """Publish *doc* in a fork, so a failure leaves this warm process unchanged: its status."""
    from livehtml.watcher import lock
    from translations.mihr_english import publish_edit
    from translations.mihr_rst_edit import Refused

    sys.stdout.flush()
    sys.stderr.flush()
    pid = os.fork()
    if pid:
        return _wait_with_owner(channel, pid)
    status = 1
    try:
        if proof is not None:
            # A translated render: ``builder-inited`` writes the render ticket
            # into the proof directory under the language's render lock, as
            # in each translated render's fork (``_child``).
            os.environ[RENDER_PROOF_ENV] = proof
            os.environ[PREWARMED_RENDER] = '1'
        if proof is None and app.config.language != 'en':
            raise Refused('A translated edit needs its render ticket')
        with lock(root/'.lock', shared=True):
            # As each translated render's fork does (``_child``): the managed
            # hooks install their per-build state here.
            app.events.emit('builder-inited')
            if proof is not None and app._translation_render_documents:
                # A catalogue generation is pending: native Sphinx renders it.
                raise Refused('A translation generation is pending')
            if cfg is None:
                published = publish_edit(app, doc, old, new, stage, environment)
            else:
                published = _publish_pinned(app, cfg, seed, proof, doc, old, new, stage, environment)
        print(f'MIHR English edit published {app.config.language} {doc}: {published.paragraphs} '
              f'paragraph(s), {published.milliseconds:.1f} ms', flush=True)
        status = 0
    except Refused as exc:
        print(f'MIHR English edit refused for {app.config.language} {doc}: {exc}', flush=True)
        status = ENGLISH_REFUSED
    except BaseException:
        import traceback
        traceback.print_exc()
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(status)


def _publish_pinned(app, cfg, seed, proof, doc, old, new, stage, environment):
    """An edit of a translation under authoritative environment Git (T2).

    ``builder-inited`` (``i18n_shards._start_render``) took the language's
    render lock and wrote the ticket under it; the fork keeps holding it
    until it exits, so the edit pin is checked, committed and recorded
    under the same lock as the ticket it names.
    """
    from translations.mihr_english import EnvironmentEdit, publish_edit
    from translations.pending_invalidations import RenderTicket

    if getattr(app, '_translation_render_lock', None) is None:
        raise RuntimeError('An edit pin needs the render lock of its ticket')
    fields = json.loads((Path(proof) / 'ticket.json').read_text(encoding='utf-8'))
    fields['documents'] = tuple(fields['documents'])
    return publish_edit(app, doc, old, new, stage, environment, EnvironmentEdit(cfg, seed, RenderTicket(**fields)))


def _work_english(channel, code='en'):
    import sphinx
    from sphinx.util.docutils import docutils_namespace, patch_docutils
    from resources.prepared_tree import managed_root
    from translations import catalogue_capture
    from translations.mihr_english import record_publication

    if sphinx.version_info[:3] != (9, 1, 0):
        raise RuntimeError('The English renderer is qualified only for Sphinx 9.1.0')
    config = MultiLanguageBuildConfig.from_json(os.environ[ENV_BUILD_CONFIG])
    root = managed_root(config.project_root, config.build_root)
    record = config.for_language(code)
    cfg = seed = None
    if record.is_translated and config.environment_git_authoritative:
        from translations import environment_authority as authority
        from translations.smart_mo_compile import ShardRunConfig

        cfg = ShardRunConfig.from_build_config(config, code)
        seed = authority.read_pin(cfg)
        if seed is not None and seed.get('kind') == authority.PIN_PARTIAL:
            raise RuntimeError('A partial environment pin leaves pages pending')
        if seed is None and authority.guarded(record.doctree_dir):
            raise RuntimeError('The native environment awaits recovery')
    inputs = _EnglishInputs.of(config, root, record, code)

    with patch_docutils(config.source_dir), docutils_namespace(), channel.makefile('rb') as stream:
        app = _start_english(config, root, record, inputs, code, cfg, seed)
        captures = _english_captures(app)
        if not inputs.current():
            raise RuntimeError('The English environment changed while its sources were captured')
        _send(channel, {'ready': True, 'captured': len(captures)})

        for request in stream:
            if not inputs.current():
                raise RuntimeError('The English renderer inputs changed')
            request = json.loads(request)
            doc = request['doc']
            old = captures.get(doc)
            try:
                if old is None or doc not in app.env.found_docs:
                    raise OSError('no captured source')
                new = catalogue_capture.read(Path(app.env.doc2path(doc)))
            except (OSError, RuntimeError) as exc:
                print(f'MIHR English edit refused for {code} {doc}: {exc}', flush=True)
                _send(channel, {'status': ENGLISH_REFUSED})
                return
            status = _publish_english_in_fork(channel, app, root, doc, old, new, Path(request['stage']),
                                              inputs.environment, request.get('proof'), cfg, seed)
            if not status and cfg is not None:
                # The next edit is committed from the pin this one recorded.
                seed = json.loads((Path(request['stage']) / 'pin').read_text(encoding='utf-8'))
            _send(channel, {'status': status})
            if status:
                return  # the watcher renders natively and starts a new renderer
            # The fork replaced the doctree, the page, the indexes and the
            # environment; this process records the same publication, so its
            # next one (of any page) starts from what is on disk.
            record_publication(app, doc, new)
            captures[doc] = new
            inputs.stamp = _signature(inputs.environment)

if __name__ == '__main__':
    with socket.socket(fileno=int(sys.argv[2])) as connection:
        if sys.argv[1] == '--english':
            _work_english(connection, sys.argv[3])
        else:
            _work(sys.argv[1], connection)
