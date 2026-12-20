"""Fork-isolated warm Sphinx 9.1 HTML builds for the managed watcher."""
from __future__ import annotations

import base64
import builtins
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
import gc
import io
import json
import logging
import os
from pathlib import Path
import select
import shutil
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
from common.constants import (
    DEFAULT_LANGUAGE, ENV_FLAG_ON, ENV_SERVING_SOCKET, ENV_BUILD_CONFIG, ENV_LIVEHTML_MIHR,
    RenderAppAttr, SphinxEvent,
)
from common.durability import file_stamp, sync_directory, sync_fd
from common.process_logging import configure_process_logging
from common.scratch import own_folders, parse_process_id, process_exists
from translations.catalogue_capture import Capture, IdentityField
from translations.compiler_keys import PIN_PARTIAL
from translations.mihr_keys import (
    ENVIRONMENT_STAGE_PREFIX, MASTER_DOCTREE_CACHE, PERMISSION_BITS, EnglishStage, MihrOutcome, PinKey,
    ProofKey,
)
from translations.mihr_profile import RenderProfile
from translations.mihr_reconciliation import MIHR_DURABLE_RENDER
from translations.render_acknowledgement import (
    PREWARMED_RENDER, PRIORITIZE_TRANSLATED_PAGE, RENDER_PROOF_ENV, TICKET_FILENAME,
)
from translations.sphinx_ui import RENDER_TAGS

# How long the watcher waits for a renderer's answer before rendering natively.
RENDERER_TIMEOUT_SECONDS = 45.0
# A stdlib logger: the renderer runs Sphinx but is not imported by it (check i, LR-1). Its records go to the process
# handler (configure_process_logging), not through Sphinx's warning stream.
_logger = logging.getLogger(__name__)
# The only Sphinx release the warm renderers are qualified for.
QUALIFIED_SPHINX = (9, 1, 0)
_SUPPORTED_PLATFORMS = frozenset({'darwin', 'linux'})
# Build tags and configuration overrides every warm render uses, as the conventional command does.
_SHARED_ASSETS_SETTING = 'shared_assets_enabled'
_SHARED_ASSETS_OFF = '0'
_HTML_BUILDER = 'html'
_SINGLE_JOB = '1'
# One response line, newline included, is at most this long.
_MAX_RESPONSE_BYTES = 8193
# The interpreter line of a console script is read up to this length.
_MAX_SHEBANG_BYTES = 2048
_SHEBANG = b'#!'
# How often a waiting worker checks its coordinator, and how long a stopped renderer has to exit.
_OWNER_POLL_SECONDS = .025
_STOP_GRACE_SECONDS = .5
_STOP_POLL_SECONDS = .01
_FINAL_WAIT_SECONDS = 2
_FAILED = 1
_PUBLICATION_SIGNAL = b'1'
_NEW_PAGE_MODE = 0o644
_ENGLISH_FLAG = '--english'
_LOCK_FILE = '.lock'
# Folders of the configuration inputs that are never inputs themselves.
_IGNORED_FOLDERS = frozenset({'.git', '__pycache__'})
_BYTECODE_SUFFIX = '.pyc'
# Sphinx's UI translators: only the managed ones of the general namespace are dropped.
_GENERAL_NAMESPACE = 'general'
_SPHINX_CATALOG = 'sphinx'
# Set by ``tracked_documents`` when its hooks are installed on the application.
_TRACKED_DOCUMENTS_INSTALLED = '_tracked_documents_installed'
# The proof file of the one-document ticket's page: ``document_removals.record_page_writes`` names a
# written page's proof file by the page's position in the ticket, and this ticket's page is the first.
_TARGET_PAGE_PROOF = str(0)


class _Message(StrEnum):
    """Fields of the JSON lines a coordinator and its worker exchange.

    ``OLD`` and ``NEW`` carry an English edit's two source captures, each
    encoded as ``DATA`` (base64), ``SIGNATURE`` and ``READ_NS``
    (:func:`_encode_capture`).
    """

    READY = 'ready'
    STATUS = 'status'
    DOC = 'doc'
    STAGE = 'stage'
    PROOF = 'proof'
    OLD = 'old'
    NEW = 'new'
    OLD_PUBLISHED = 'old_published'
    DATA = 'data'
    SIGNATURE = 'signature'
    READ_NS = 'read_ns'


def _ready_message() -> dict:
    """The line a worker sends once it is ready for requests."""
    return {_Message.READY: True}


def _encode_capture(capture: Capture) -> dict:
    """*capture* as plain JSON values for a request line (bytes as ASCII base64, no newline)."""
    return {_Message.DATA: base64.b64encode(capture.data).decode('ascii'),
            _Message.SIGNATURE: list(capture.signature), _Message.READ_NS: capture.read_ns}


def _decode_capture(fields: dict) -> Capture:
    """The capture :func:`_encode_capture` encoded.

    Raises:
        KeyError, TypeError: a field is missing or of the wrong kind.
        ValueError: the identity or read time is malformed, or the data is not base64.
    """
    signature = tuple(fields[_Message.SIGNATURE])
    read_ns = fields[_Message.READ_NS]
    values = (*signature, read_ns)
    is_well_formed = len(signature) == len(IdentityField) and all(type(value) is int for value in values)
    if not is_well_formed:
        raise ValueError('Malformed source capture')
    return Capture(base64.b64decode(fields[_Message.DATA], validate=True), signature, read_ns)


def _conf_overrides(code: str) -> dict:
    """The configuration a warm render of *code* overrides, as the conventional command does."""
    return {'language': code, _SHARED_ASSETS_SETTING: _SHARED_ASSETS_OFF}


def _resource_inputs(root, record) -> tuple:
    """The prepared resource manifests a warm render depends on."""
    return (root/'.images.json', root/'.static.json', record.output_dir/'.prepared-overrides.json',
            record.output_dir/'.actual-static.json', record.output_dir/'.direct-common.json')


def _is_qualified_sphinx(version_info) -> bool:
    return tuple(version_info[:len(QUALIFIED_SPHINX)]) == QUALIFIED_SPHINX


def _signature(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if S_ISLNK(info.st_mode):
        raise RuntimeError(f'Linked prewarmed renderer input: {path}')
    return file_stamp(info)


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
            dirs[:] = [name for name in dirs if name not in _IGNORED_FOLDERS]
            for name in dirs + [name for name in files if not name.endswith(_BYTECODE_SUFFIX)]:
                yield Path(directory) / name


def _receive(stream):
    message = stream.readline(_MAX_RESPONSE_BYTES)
    is_complete_line = bool(message) and message.endswith(b'\n')
    if not is_complete_line:
        raise RuntimeError('Prewarmed Sphinx worker returned an incomplete response')
    return json.loads(message)


def _send(connection, value):
    connection.sendall(json.dumps(value, ensure_ascii=True).encode() + b'\n')


def _wait_with_owner(connection, pid):
    while True:
        child, status = os.waitpid(pid, os.WNOHANG)
        if child:
            return os.waitstatus_to_exitcode(status)
        if select.select([connection], [], [], _OWNER_POLL_SECONDS)[0]:
            # Requests are sequential. Readability during a build means either
            # owner exit or a protocol violation. Stop the renderer and any
            # descendants before their build can outlive its coordinator.
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            os.killpg(os.getpgrp(), signal.SIGTERM)
            deadline = time.monotonic() + _STOP_GRACE_SECONDS
            while time.monotonic() < deadline:
                if os.waitpid(pid, os.WNOHANG)[0]:
                    return _FAILED
                time.sleep(_STOP_POLL_SECONDS)
            os.killpg(os.getpgrp(), signal.SIGKILL)


def _is_local_managed_build(config) -> bool:
    """Whether this is a managed build on a supported platform that never touches the sources."""
    is_supported_platform = sys.platform in _SUPPORTED_PLATFORMS
    keeps_sources = config.translation.no_touch_rst and not config.translation.force_rebuild
    return bool(is_supported_platform and config.no_intersphinx and keeps_sources)


def _uses_this_python(executable_path) -> bool:
    """Whether a console script's interpreter line names this process's Python."""
    with open(executable_path, 'rb') as executable:
        first = executable.readline(_MAX_SHEBANG_BYTES).rstrip()
    if not first.startswith(_SHEBANG):
        return False
    return Path(os.fsdecode(first[len(_SHEBANG):])).resolve() == Path(sys.executable).resolve()


class PrewarmedRenderer:
    """Own one language's private worker. The caller keeps the conventional runner."""

    def __init__(self, config, code, env, *, pass_fds=()):
        from resources.managed_sphinx_hook import TARGETED_RESOURCES

        self.argv = [*build_commands.sphinx_build_argv(config, code, tags=RENDER_TAGS, jobs=_SINGLE_JOB),
                     '-D', f'{_SHARED_ASSETS_SETTING}={_SHARED_ASSETS_OFF}']
        if not (_is_local_managed_build(config) and config.for_language(code).is_translated):
            raise RuntimeError('Prewarmed Sphinx requires a local managed translation build')
        # Use the same interpreter as the normal project command. A console
        # script through another environment always uses the conventional runner.
        if not _uses_this_python(self.argv[0]):
            raise RuntimeError('The Sphinx executable uses a different Python')

        base_env = dict(env)
        base_env.pop(RENDER_PROOF_ENV, None)
        base_env.pop(MIHR_DURABLE_RENDER, None)
        base_env.pop(PRIORITIZE_TRANSLATED_PAGE, None)
        base_env.pop(build_commands.ENV_SOURCE_EVENTS, None)
        base_env[TARGETED_RESOURCES] = ENV_FLAG_ON
        self.environment = base_env
        self.doctree_dir = config.for_language(code).doctree_dir
        discard_abandoned_environment_stages(self.doctree_dir)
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
                    PRIORITIZE_TRANSLATED_PAGE: ENV_FLAG_ON, TARGETED_RESOURCES: ENV_FLAG_ON}
        tracked = env.get(build_commands.ENV_TRACKED_DOCUMENTS) == ENV_FLAG_ON
        reconcile = env.get(MIHR_DURABLE_RENDER) == ENV_FLAG_ON
        if reconcile:
            accepted[MIHR_DURABLE_RENDER] = ENV_FLAG_ON
        if tracked:
            accepted[build_commands.ENV_TRACKED_DOCUMENTS] = ENV_FLAG_ON
        is_same_command = self.argv == list(argv) and accepted == env
        if not env.get(RENDER_PROOF_ENV) or not is_same_command:
            raise RuntimeError('Prewarmed Sphinx does not match the requested command/environment')
        if not self.ready:
            if _receive(self.stream) != _ready_message():
                raise RuntimeError('Prewarmed Sphinx failed to start')
            self.ready = True
        print('+ Prewarmed Sphinx', *argv[1:], flush=True)
        profile = RenderProfile(env[RENDER_PROOF_ENV])
        with TemporaryDirectory(prefix=stage_prefix(ENVIRONMENT_STAGE_PREFIX), dir=self.doctree_dir) as stage:
            try:
                with profile.span('coordinator_worker_request'):
                    _send(self.socket, [env[RENDER_PROOF_ENV], stage, tracked, reconcile])
                    status = _receive(self.stream)[_Message.STATUS]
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
                self.process.wait(timeout=_STOP_GRACE_SECONDS)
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
        self.process.wait(timeout=_FINAL_WAIT_SECONDS)


@contextmanager
def _environment_snapshot(app, stage):
    """Freeze the pre-write environment and serialize it after first-page publication."""
    import sphinx.builders as native
    from sphinx.application import ENV_PICKLE_FILENAME

    target = Path(app.doctreedir) / ENV_PICKLE_FILENAME
    is_named_stage = stage.parent == target.parent and stage.name.startswith(ENVIRONMENT_STAGE_PREFIX)
    is_real_directory = not stage.is_symlink() and stage.is_dir()
    if not (is_named_stage and is_real_directory):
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
        is_environment_write = path == target and args == ('wb',) and not kwargs
        if is_environment_write:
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
                os.write(fd, _PUBLICATION_SIGNAL)
            finally:
                os.close(fd)

    class Pickle:
        def __getattr__(self, name):
            return getattr(pickle_module, name)

        def dump(self, value, stream, *args, **kwargs):
            nonlocal serializer, publication, prepared
            if stream is not handle:
                return pickle_module.dump(value, stream, *args, **kwargs)
            is_first_environment_write = not prepared and value is app.env
            if not is_first_environment_write:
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
                status = _FAILED
                try:
                    if os.read(gate, len(_PUBLICATION_SIGNAL)) == _PUBLICATION_SIGNAL:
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


def _atomic_target_page(builder, document, proof, published):
    """Write *document*'s page through a synced temporary renamed over the target.

    Wraps ``builder.handle_page`` for the warm native build of one pending
    document. Sphinx writes the page to a temporary beside the target; the
    rename happens only after the native write hook verified the bytes it
    rendered (:data:`_TARGET_PAGE_PROOF` in *proof*), and ``published`` is then
    called. Other pages are written as Sphinx writes them.

    Raises:
        RuntimeError: the target is not a resolved path in the output
            directory, or Sphinx did not finish writing the page.
    """
    write = builder.handle_page

    def handle_page(pagename, addctx, templatename='page.html', *, outfilename=None, event_arg=None):
        is_target_write = pagename == document and event_arg is not None and outfilename is None
        if not is_target_write:
            return write(pagename, addctx, templatename, outfilename=outfilename, event_arg=event_arg)
        target = builder.get_output_path(pagename)
        is_owned_destination = target.resolve() == target and target.is_relative_to(Path(builder.outdir))
        if not is_owned_destination:
            raise RuntimeError('Unexpected translated HTML destination')
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent, prefix='.'+target.name+'.', delete=False) as stream:
            staged = Path(stream.name)
        try:
            result = write(pagename, addctx, templatename, outfilename=staged, event_arg=event_arg)
            # The native proof hook compared the rendered bytes against this file.
            if not (proof / _TARGET_PAGE_PROOF).is_file():
                raise RuntimeError('Sphinx did not finish writing the translated page')
            staged.chmod(target.stat().st_mode & PERMISSION_BITS if target.exists() else _NEW_PAGE_MODE)
            with staged.open('rb') as stream:
                sync_fd(stream.fileno())
            os.replace(staged, target)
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
    is_real_directory = proof.is_absolute() and not proof.is_symlink() and proof.is_dir()
    if not is_real_directory:
        raise RuntimeError('Invalid prewarmed renderer proof directory')
    channel.close()
    os.environ[RENDER_PROOF_ENV] = str(proof)
    os.environ[PRIORITIZE_TRANSLATED_PAGE] = ENV_FLAG_ON
    os.environ[PREWARMED_RENDER] = ENV_FLAG_ON
    if reconcile:
        os.environ[MIHR_DURABLE_RENDER] = ENV_FLAG_ON
    if tracked:
        os.environ[build_commands.ENV_TRACKED_DOCUMENTS] = ENV_FLAG_ON
    # Keep the startup's UI translator. A worker parent never parses a
    # translation domain, and the child drops any cached managed MO paths.
    for key in tuple(gettext._translations):
        if Path(key[1]).is_relative_to(cfg.shard_root):
            del gettext._translations[key]
    for namespace, catalog in tuple(locale.translators):
        is_managed_translator = namespace == _GENERAL_NAMESPACE and catalog != _SPHINX_CATALOG
        if is_managed_translator:
            del locale.translators[namespace, catalog]
    try:
        with profile.span('builder_inited'):
            app.events.emit(SphinxEvent.BUILDER_INITED)
        multi = getattr(app, RenderAppAttr.MIHR_MULTI.value, None)
        if multi is not None:
            from translations.mihr_multi_render import Reconciliation, reconcile_generation
            from translations.render_acknowledgement import PARTIAL_RENDER_STATUS

            try:
                published = Reconciliation.DECLINED
                if getattr(app, _TRACKED_DOCUMENTS_INSTALLED, False):
                    published = reconcile_generation(app, multi, proof, stage, environment_git=environment_git,
                                                     authoritative=cfg.build.environment_git_authoritative,
                                                     environment_seed=environment_seed, profile=profile)
                if published is Reconciliation.PARTIAL:
                    # The eligible pages are published behind the served view;
                    # a fresh native process renders the refused ones.
                    print(f'{MihrOutcome.PARTIAL} {cfg.language} '
                          f'generation {multi.ticket.generation}', flush=True)
                    return PARTIAL_RENDER_STATUS
                if published is Reconciliation.PUBLISHED:
                    print(f'{MihrOutcome.PUBLISHED} {cfg.language} '
                          f'generation {multi.ticket.generation}', flush=True)
                    return 0
                # Declined before any work (no proven base, an unbound or stale
                # page, or document tracking not installed): native renders it.
                print(f'{MihrOutcome.DECLINED} {cfg.language} '
                      f'generation {multi.ticket.generation}', flush=True)
            except Exception as exc:
                print(f'{MihrOutcome.RECOVERY}: {exc}', flush=True)
            # This fork may contain speculative doctree and index state. A
            # fresh native process repairs the entire pending generation.
            return _FAILED
        if cfg.build.environment_git_authoritative or os.environ.get(ENV_SERVING_SOCKET):
            # Native fallback must protect the previous serving view first.
            return _FAILED
        if len(getattr(app, RenderAppAttr.DOCUMENTS.value)) != 1:
            raise RuntimeError('Prewarmed Sphinx requires one pending translated document')
        if sidebar is not None:
            sidebar.install()
        # A render without a durable proof: a warm native build in this fork.
        with _environment_snapshot(app, Path(stage)) as published:
            _atomic_target_page(app.builder, getattr(app, RenderAppAttr.DOCUMENTS.value)[0], proof, published)
            app.build()
            if app.statuscode:
                raise RuntimeError(f'Prewarmed Sphinx failed with status {app.statuscode}')
        return 0
    finally:
        render_lock = getattr(app, RenderAppAttr.LOCK.value, None)
        if render_lock is not None:
            render_lock.close()


def _work(code, channel):
    import sphinx
    from sphinx.application import ENV_PICKLE_FILENAME, Sphinx
    from sphinx.environment import CONFIG_OK
    from sphinx.util.docutils import docutils_namespace, patch_docutils
    from resources.prepared_tree import managed_root
    from resources.managed_sphinx_hook import warm_resources
    from resources.prepared_tree import lock
    from translations import environment_authority as authority
    from translations.mihr_reconciliation import PROOF_FILE
    from translations.smart_mo_compile import ShardRunConfig

    if not _is_qualified_sphinx(sphinx.version_info):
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
            # A known, accepted duplicate in the common path, where the watcher's environment_authority.bootstrap
            # reports the same store; under a receipt pin it opens the pin's store instead, and this is the only
            # report (C5 logging L3f, Conductor ruling 2).
            _logger.warning('LiveHTML environment Git unavailable for %s: %s', code, exc, exc_info=exc)
    environment_seed = authority.read_pin(cfg) if config.environment_git_authoritative else None
    config_paths = tuple(_configuration_inputs(config, code))
    versions = tuple(map(_signature, config_paths))
    resources = _resource_inputs(root, record)
    resource_versions = tuple(map(_signature, resources))

    class PreinitializedSphinx(Sphinx):
        def _init_env(self, freshenv):
            if environment_seed is None:
                return super()._init_env(freshenv)
            store = authority.store_for_pin(cfg, environment_seed)
            store.verify_authoritative(environment_seed)
            recovered = store.recover(environment_seed[PinKey.REVISION])
            recovered.setup(self)
            self._fresh_env_used = False
            return recovered

        def _init_builder(self):
            self.builder.init()

    with patch_docutils(config.source_dir), docutils_namespace(), channel.makefile('rb') as stream:
        stamp = _signature(environment)
        app = PreinitializedSphinx(config.source_dir, config.source_dir, record.output_dir,
                                  record.doctree_dir, _HTML_BUILDER, parallel=1,
                                  confoverrides=_conf_overrides(code), tags=RENDER_TAGS)
        has_environment = stamp is not None or environment_seed is not None
        is_current_environment = (_signature(environment) == stamp and not app.fresh_env_used
                                  and app.env.config_status == CONFIG_OK)
        if not (has_environment and is_current_environment and threading.active_count() == 1):
            raise RuntimeError('Prewarmed Sphinx requires a current environment and a single thread')
        with lock(root/_LOCK_FILE, shared=True):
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
        # MIHR's marker renders (CP8 C3f: its only locator) pay one-time
        # lexer and settings costs here, once, not in every forked worker.
        if os.environ.get(ENV_LIVEHTML_MIHR) == ENV_FLAG_ON:
            from translations.mihr_marker_render import warm
            warm(app)
        _send(channel, _ready_message())

        for request in stream:
            inputs_unchanged = (_signature(environment) == stamp and tuple(map(_signature, config_paths)) == versions
                                and tuple(map(_signature, resources)) == resource_versions)
            if not inputs_unchanged or threading.active_count() != 1:
                raise RuntimeError('The prewarmed Sphinx inputs changed')
            proof, stage, tracked, reconcile = json.loads(request)
            profile = RenderProfile(proof)
            profile.point('worker_received')
            sys.stdout.flush()
            sys.stderr.flush()
            profile.point('fork_requested')
            pid = os.fork()
            if pid == 0:
                status = _FAILED
                try:
                    profile.point('child_started')
                    with profile.garbage_collection():
                        if reconcile:
                            # Keep objects inherited from the parent out of collections.
                            with profile.span('freeze_inherited_gc'):
                                gc.freeze()
                        stream.close()
                        # Keep the renderer's asset lock if the coordinator exits.
                        with lock(root/_LOCK_FILE, shared=True):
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
                ticket = json.loads((Path(proof) / TICKET_FILENAME).read_bytes())
                documents = ticket[_TICKET_DOCUMENTS]
            if not status and config.environment_git_authoritative and reconcile:
                evidence = json.loads((Path(proof) / PROOF_FILE).read_bytes())
            _send(channel, {_Message.STATUS: status})
            profile.point('worker_replied')
            if status:
                return
            # Refresh the next seed after releasing the previous command's
            # response. Its native durable proof can be acknowledged in parallel.
            with profile.garbage_collection():
                with profile.span('worker_refresh_environment'):
                    stamp = _signature(environment)
                    environment_seed = evidence.get(ProofKey.ENVIRONMENT_PIN)
                    if environment_seed is not None:
                        for doc, fresh in evidence[ProofKey.ENVIRONMENT_FRESHNESS].items():
                            app.env.all_docs[doc] = fresh
                            app.env._pickled_doctree_cache.pop(doc, None)
                            app.env._write_doc_doctree_cache.pop(doc, None)
                        app.env.__dict__.pop(MASTER_DOCTREE_CACHE, None)
                    else:
                        updated = app._load_existing_env(environment)
                        is_refreshed = (not app.fresh_env_used and updated.config_status == CONFIG_OK
                                        and stamp == _signature(environment))
                        if not is_refreshed:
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
_STAGED_NAMES = frozenset(EnglishStage)
# ``write_index``'s temporary Find file in a stage.
_TEMPORARY_FIND_PREFIX = '.find.'
# The pin file of a stage under authoritative environment Git.
_STAGED_PIN = EnglishStage.PIN
_TICKET_DOCUMENTS = 'documents'
_PID_SEPARATOR = '-'


def stage_prefix(kind: str) -> str:
    """The name prefix of a stage this process makes: *kind* then this process's id.

    *kind* is :data:`ENGLISH_STAGE_PREFIX` (the English renderer's edit
    stages) or ``ENVIRONMENT_STAGE_PREFIX`` (the prewarmed renderer's
    environment stages). The id is the watcher's, which asks for the stage.
    """
    return f'{kind}{os.getpid()}{_PID_SEPARATOR}'


def _stage_owner_alive(name: str, kind: str) -> bool:
    """Whether the process named in a stage's name still exists; True when it cannot be told."""
    owner = parse_process_id(name[len(kind):].split(_PID_SEPARATOR, 1)[0])
    return owner is None or process_exists(owner)


def _discard_stages(directory: Path, kind: str, is_leftover, removed_message: str) -> list[Path]:
    """Remove the stages *kind* in *directory* whose watcher no longer runs and that *is_leftover*; them.

    The one sweep of both stage kinds. Ownership: a real folder of this user
    (``common.scratch.own_folders``). Liveness: the watcher whose id the name
    carries no longer exists (a name without an id stays). Every worker
    writing into a stage holds the session lock of the watcher that asked
    for it (``watcher.run_live`` passes it in every mode), and the session
    starting this sweep holds that lock, so no orphaned worker still writes
    into a stage it removes. *removed_message* is printed with ``{count}``.
    """
    removed = []
    for path in own_folders(directory, kind):
        if _stage_owner_alive(path.name, kind) or not is_leftover(path):
            continue
        shutil.rmtree(path)
        removed.append(path)
    if removed:
        print(removed_message.format(count=len(removed)), flush=True)
    return removed


def _is_staged_file(entry: Path) -> bool:
    """Whether a stage entry is a regular file with a name an English edit stages."""
    is_regular_file = not entry.is_symlink() and entry.is_file()
    has_staged_name = entry.name in _STAGED_NAMES or entry.name.startswith(_TEMPORARY_FIND_PREFIX)
    return is_regular_file and has_staged_name


def discard_stale_stages(directory: Path) -> list[Path]:
    """Remove English edit stages a killed watcher left in *directory*; the removed paths.

    Called when an English renderer starts. A stage's name carries the
    process id of the watcher that made it (``.english-edit-<pid>-...``), so
    another LiveHTML on the same build folder keeps its stage in progress:
    a stage is stale only when that process no longer exists. A folder is
    removed only if, besides, it holds nothing but regular files with
    staged names; anything else is left in place (:func:`_discard_stages`).
    """
    return _discard_stages(directory, ENGLISH_STAGE_PREFIX,
                           lambda path: all(_is_staged_file(entry) for entry in path.iterdir()),
                           'MIHR English renderer removed {count} stale edit stage(s)')


def discard_abandoned_environment_stages(directory: Path) -> list[Path]:
    """Remove the environment stages a killed watcher left in *directory*; the removed paths.

    Called when a prewarmed renderer starts, before its worker. A stage's name
    carries the process id of the watcher that made it
    (``.prewarmed-environment-<pid>-...``); it is abandoned when that process
    no longer exists (:func:`_discard_stages`). Its contents are the worker's
    own environment files, so there is no content rule.
    """
    return _discard_stages(directory, ENVIRONMENT_STAGE_PREFIX, lambda path: True,
                           'Prewarmed renderer removed {count} abandoned environment stage(s)')


class EnglishRenderer:
    """A warm Sphinx of *code* that publishes a writer's English paragraph-text edit, or refuses it.

    For English this is the page's own edit (ENGLISH-RST.md §6). For a
    translated language it is the same edit seen through that language's
    catalogue (§6g–6h), through the render ticket a translated build writes
    (``run``). Where the environment is the pickle the edit replaces it
    (T1); under authoritative environment Git the warm environment is the
    receipt pin's, and the edit is committed and recorded as an edit pin
    (T2, ``mihr_english.EnvironmentEdit``).

    The worker never reads an English source. Each request carries the
    page's two captures, both read once by the watcher and shared by every
    language (CP8 C4d): *old*, the source this language's cached doctree was
    read from, with whether this language published it through MIHR
    (``watcher.LanguageRenders.rendered_sources``), and *new*, the saved
    source. ``mihr_english.publish_edit`` checks both against this worker's
    own environment. A refused edit and any native English render discard
    this renderer; the previous version stays with the watcher, so the next
    renderer receives it.
    """

    def __init__(self, config, env, code=DEFAULT_LANGUAGE, *, pass_fds=()):
        is_english_source = not config.for_language(DEFAULT_LANGUAGE).is_translated
        if not (_is_local_managed_build(config) and is_english_source):
            raise RuntimeError('The English renderer requires a local managed build')
        self.code = code
        self.doctree_dir = config.for_language(code).doctree_dir
        discard_stale_stages(self.doctree_dir)
        self.closed = False
        self.ready = False
        caller, worker = socket.socketpair()
        with caller, worker:
            self.process = subprocess.Popen(
                [sys.executable, '-B', str(Path(__file__).resolve()), _ENGLISH_FLAG, str(worker.fileno()), code],
                cwd=config.project_root, env=dict(env), pass_fds=(worker.fileno(), *pass_fds), start_new_session=True,
            )
            self.socket = caller.dup()
        self.socket.settimeout(RENDERER_TIMEOUT_SECONDS)
        self.stream = self.socket.makefile('rb')

    def publish(self, doc: str, old: Capture, new: Capture, *, old_published: bool,
                proof: str | None = None) -> int:
        """0 when *doc*'s edit from *old* to *new* was published, ENGLISH_REFUSED when it must render natively.

        *old_published* is True when this language published *old* through
        MIHR (``mihr_english.publish_edit``). *proof* is the render proof
        directory of a translated render (``render_acknowledgement.run_sphinx``).
        """
        if not self.ready:
            if _receive(self.stream) != _ready_message():
                raise RuntimeError('The English renderer failed to start')
            self.ready = True
        request = {_Message.DOC: doc, _Message.PROOF: proof, _Message.OLD: _encode_capture(old),
                   _Message.NEW: _encode_capture(new), _Message.OLD_PUBLISHED: old_published}
        with TemporaryDirectory(prefix=stage_prefix(ENGLISH_STAGE_PREFIX), dir=self.doctree_dir) as stage:
            try:
                _send(self.socket, {**request, _Message.STAGE: stage})
                return _receive(self.stream)[_Message.STATUS]
            except BaseException:
                self.close()
                raise

    def run(self, doc: str, old: Capture, new: Capture, argv, env, *, old_published: bool, check=False) -> int:
        """A translated render's runner (``run_sphinx``): the edit of *doc* from *old* to *new*, or a nonzero status."""
        status = self.publish(doc, old, new, old_published=old_published, proof=env[RENDER_PROOF_ENV])
        if check and status:
            raise RuntimeError(f'English edit of {self.code} exited {status}')
        return status

    close = PrewarmedRenderer.close


@dataclass
class _EnglishInputs:
    """What a warm English Sphinx depends on besides the edited page."""

    environment: Path
    stamp: object
    paths: tuple
    versions: tuple

    @classmethod
    def of(cls, config, root, record, code=DEFAULT_LANGUAGE):
        from sphinx.application import ENV_PICKLE_FILENAME

        environment = record.doctree_dir / ENV_PICKLE_FILENAME
        paths = (*_configuration_inputs(config, code), *_resource_inputs(root, record))
        return cls(environment, _signature(environment), paths, tuple(map(_signature, paths)))

    def current(self) -> bool:
        is_same_environment = _signature(self.environment) == self.stamp
        are_same_inputs = tuple(map(_signature, self.paths)) == self.versions
        return is_same_environment and are_same_inputs and threading.active_count() == 1


def _start_english(config, root, record, inputs, code=DEFAULT_LANGUAGE, cfg=None, seed=None):
    """The warm English application, checked against *inputs*.

    With *seed* (a receipt pin under authoritative environment Git) the
    environment is recovered from Git, as the prewarmed translated renderer
    does; the native pickle may then be absent.
    """
    from sphinx.application import Sphinx
    from sphinx.environment import CONFIG_OK
    from resources.managed_sphinx_hook import warm_resources
    from resources.prepared_tree import lock
    from translations import environment_authority as authority

    class PreinitializedSphinx(Sphinx):
        def _init_env(self, freshenv):
            if seed is None:
                return super()._init_env(freshenv)
            store = authority.store_for_pin(cfg, seed)
            store.verify_authoritative(seed)
            recovered = store.recover(seed[PinKey.REVISION])
            recovered.setup(self)
            self._fresh_env_used = False
            return recovered

        def _init_builder(self):
            self.builder.init()

    app = PreinitializedSphinx(config.source_dir, config.source_dir, record.output_dir,
                              record.doctree_dir, _HTML_BUILDER, parallel=1,
                              confoverrides=_conf_overrides(code), tags=RENDER_TAGS)
    has_environment = inputs.stamp is not None or seed is not None
    if not has_environment or not inputs.current():
        raise RuntimeError('The English renderer requires a current environment and a single thread')
    if app.fresh_env_used or app.env.config_status != CONFIG_OK:
        raise RuntimeError('The English renderer requires a current environment and a single thread')
    with lock(root/_LOCK_FILE, shared=True):
        warm_resources(app)
    return app


def _publish_english_in_fork(channel, app, root, doc, old, new, stage, environment, proof=None,
                             cfg=None, seed=None, *, old_published: bool) -> int:
    """Publish *doc* in a fork, so a failure leaves this warm process unchanged: its status.

    *old* and *new* are the watcher's captures; *old_published* is the
    provenance of *old* (``mihr_english.publish_edit``).
    """
    from resources.prepared_tree import lock
    from translations.mihr_english import publish_edit
    from translations.mihr_rst_edit import Refused

    sys.stdout.flush()
    sys.stderr.flush()
    pid = os.fork()
    if pid:
        return _wait_with_owner(channel, pid)
    status = _FAILED
    try:
        if proof is not None:
            # A translated render: ``builder-inited`` writes the render ticket
            # into the proof directory under the language's render lock, as
            # in each translated render's fork (``_child``).
            os.environ[RENDER_PROOF_ENV] = proof
            os.environ[PREWARMED_RENDER] = ENV_FLAG_ON
        is_translated = app.config.language != DEFAULT_LANGUAGE
        if proof is None and is_translated:
            raise Refused('A translated edit needs its render ticket')
        with lock(root/_LOCK_FILE, shared=True):
            # As each translated render's fork does (``_child``): the managed
            # hooks install their per-build state here.
            app.events.emit(SphinxEvent.BUILDER_INITED)
            if proof is not None and getattr(app, RenderAppAttr.DOCUMENTS.value):
                # A catalogue generation is pending: native Sphinx renders it.
                raise Refused('A translation generation is pending')
            if cfg is None:
                published = publish_edit(app, doc, old, new, stage, environment, old_published=old_published)
            else:
                published = _publish_pinned(app, cfg, seed, proof, doc, old, new, stage, environment,
                                            old_published=old_published)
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


def _publish_pinned(app, cfg, seed, proof, doc, old, new, stage, environment, *, old_published: bool):
    """An edit of a translation under authoritative environment Git (T2).

    ``builder-inited`` (``i18n_shards._start_render``) took the language's
    render lock and wrote the ticket under it; the fork keeps holding it
    until it exits, so the edit pin is checked, committed and recorded
    under the same lock as the ticket it names.
    """
    from translations.mihr_english import EnvironmentEdit, publish_edit
    from translations.pending_invalidations import RenderTicket

    if getattr(app, RenderAppAttr.LOCK.value, None) is None:
        raise RuntimeError('An edit pin needs the render lock of its ticket')
    fields = json.loads((Path(proof) / TICKET_FILENAME).read_text(encoding='utf-8'))
    fields[_TICKET_DOCUMENTS] = tuple(fields[_TICKET_DOCUMENTS])
    return publish_edit(app, doc, old, new, stage, environment, EnvironmentEdit(cfg, seed, RenderTicket(**fields)),
                        old_published=old_published)


def _work_english(channel, code=DEFAULT_LANGUAGE):
    """Serve English edits of *code* over *channel*, one request at a time, until one is not published.

    The worker reads no English source: each request carries the edit's two
    captures (:meth:`EnglishRenderer.publish`).
    """
    import sphinx
    from sphinx.util.docutils import docutils_namespace, patch_docutils
    from resources.prepared_tree import managed_root
    from translations.mihr_english import record_publication

    if not _is_qualified_sphinx(sphinx.version_info):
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
        if seed is not None and seed.get(PinKey.KIND) == PIN_PARTIAL:
            raise RuntimeError('A partial environment pin leaves pages pending')
        if seed is None and authority.guarded(record.doctree_dir):
            raise RuntimeError('The native environment awaits recovery')
    inputs = _EnglishInputs.of(config, root, record, code)

    with patch_docutils(config.source_dir), docutils_namespace(), channel.makefile('rb') as stream:
        app = _start_english(config, root, record, inputs, code, cfg, seed)
        _send(channel, _ready_message())

        for request in stream:
            if not inputs.current():
                raise RuntimeError('The English renderer inputs changed')
            request = json.loads(request)
            doc = request[_Message.DOC]
            try:
                if doc not in app.env.found_docs:
                    raise ValueError('not a page of this environment')
                old, new = _decode_capture(request[_Message.OLD]), _decode_capture(request[_Message.NEW])
                old_published = request[_Message.OLD_PUBLISHED]
                if type(old_published) is not bool:
                    raise TypeError('Malformed provenance of the previous source')
            except (KeyError, TypeError, ValueError) as exc:
                print(f'MIHR English edit refused for {code} {doc}: {exc}', flush=True)
                _send(channel, {_Message.STATUS: ENGLISH_REFUSED})
                return
            stage = Path(request[_Message.STAGE])
            status = _publish_english_in_fork(channel, app, root, doc, old, new, stage,
                                              inputs.environment, request.get(_Message.PROOF), cfg, seed,
                                              old_published=old_published)
            if not status and cfg is not None:
                # The next edit is committed from the pin this one recorded.
                seed = json.loads((stage / _STAGED_PIN).read_text(encoding='utf-8'))
            _send(channel, {_Message.STATUS: status})
            if status:
                return  # the watcher renders natively and starts a new renderer
            # The fork replaced the doctree, the page, the indexes and the
            # environment; this process records the same publication, so its
            # next one (of any page) starts from what is on disk.
            record_publication(app, doc, new)
            inputs.stamp = _signature(inputs.environment)

if __name__ == '__main__':
    configure_process_logging()  # before any Sphinx object: Sphinx then installs its own handlers on 'sphinx'
    # Arguments: ``<language> <socket fd>`` or ``--english <socket fd> <language>``.
    mode_or_language, socket_fd = sys.argv[1:3]
    with socket.socket(fileno=int(socket_fd)) as connection:
        if mode_or_language == _ENGLISH_FLAG:
            _work_english(connection, sys.argv[3])
        else:
            _work(mode_or_language, connection)
