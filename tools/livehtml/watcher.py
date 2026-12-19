"""Event-driven coordinator for managed resources, document updates and serving.

One native OS event stream, two separately dispatched work queues, one HTTP
server. A single coordinator serializes publication and incremental Sphinx
commands. No idle scans, checksums or resource-manager invocations.
"""
from __future__ import annotations
import contextlib
from concurrent.futures import ThreadPoolExecutor
import copy
import importlib.util
import json
import os
import queue
import threading
import time
import xml.etree.ElementTree as ET
from functools import partial
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from dataclasses import dataclass, field
from enum import StrEnum
from common.build_commands import ENV_RECONCILE_SHARD_SOURCES, ENV_TRACKED_DOCUMENTS
from common.build_config import BuildSwitchEnv, ManagedBuildOptions, project_layout
from common.launcher_command import LauncherCommand
from common.constants import (
    DOCTREE_SUFFIX,
    COMPACT_JSON_SEPARATORS, DEFAULT_LANGUAGE, ENV_FLAG_ON, HTML_BUILDER_NAME, LC_MESSAGES, MO_SUFFIX, PO_SUFFIX,
    MS_PER_SECOND, RST_SUFFIX,
    SEARCH_INDEX_FILENAME,
    ENV_INCREMENTAL_RECOVERY, ENV_LIVEHTML_MIHR, ENV_MIHR_DOM, ENV_MIHR_SYNC_FIND, ENV_PARALLEL_LANGUAGES, ENV_SERVING_SOCKET,
    mihr_document_limit,
)
from incremental_build import warm_start
from livehtml import english_edits
from livehtml.serving import ServingOperation, render_settled, serving_call, verified_search_seed
from translations.mihr_reconciliation import MIHR_DURABLE_RENDER, ReconciliationError
from translations import catalogue_capture, environment_authority
from livehtml.source_snapshots import LiveSnapshots
from translations.mihr_repository import MihrRepository
from resources.prepared_tree import (
    ROOT, MARKER, GeneratedStaticReport, PreparationReport, load_manifest, lock, managed_root,
    marked_root, override_inventory, refresh_shared_images, refresh_shared_static, save_manifest, session,
)
from resources.resource_names import LOCK_FILENAME, SESSION_LOCK
from resources.images import inventory, signature
from resources.generated_assets import language_codes
from resources.static_assets import package_roots
from resources.sphinx_static_assets import prepare_actual
from livehtml.sphinx_documents import (
    GEOMETRY, IMAGE_SUFFIXES, OWNER_SEPARATOR, REFS, GeometryField, GeometryKind,
)
from translations.compiler_receipt import SOURCE_SUFFIXES
from translations.sphinx_ui import RENDER_TAGS
from livehtml.reload_response import RELOAD
from livehtml.source_inventory import RECORD_VERSION, SourceInventory

# Launcher commands served by this coordinator.
LIVE = {LauncherCommand.LIVEHTML, LauncherCommand.LIVEALL, LauncherCommand.STOP}
CONTROL = '.stage6-control'
STABLE = '.stable-image-links-v1'
IMAGES = IMAGE_SUFFIXES
# Idle gap after which warm renderers discarded by a batch are primed again.
PRIME_GAP_SECONDS = 0.25
# Name of the stop request inside the control directory.
STOP_REQUEST = 'stop'
HIDDEN_PREFIX = '.'
PYCACHE_DIRECTORY = '__pycache__'
PARENT_DIRECTORY = '..'
DIRECTORY_SUFFIX = '/'
# Sphinx's own message catalogue below a language's LC_MESSAGES directory.
SPHINX_CATALOGUE = 'sphinx.po'
SHARED_IMAGES = 'shared/_images'
# Image directories of one language (both accepted alias names).
LOCALE_IMAGE_DIRECTORIES = ('_images', 'images')
# Template sources end with '_t' (Sphinx's static template convention).
TEMPLATE_NAME_SUFFIX = '_t'
# Repository directories holding the build's own configuration and code.
BUILD_FILES_DIRECTORY = 'build_files'
TOOLS_DIRECTORY = 'tools'
CONFIGURATION_DIRECTORIES = frozenset({TOOLS_DIRECTORY, BUILD_FILES_DIRECTORY})
# Static-root suffixes that change the theme configuration; Python and
# HTML templates also change every document.
STATIC_CONFIGURATION_SUFFIXES = frozenset({'.py', '.html', '.xml', '.jinja'})
CONFIG_ROOT_SUFFIXES = frozenset({'.py', '.html', '.xml', '.jinja', '.js', '.mo'})
DOCUMENT_CONFIGURATION_SUFFIXES = frozenset({'.py', '.html'})
SOURCE_CONFIGURATION_SUFFIXES = frozenset({'.py', '.jinja', '.html', '.xml', '.rst', '.txt', '.inc'})
# Sphinx's private static staging directories (never watched).
ACTUAL_STATIC_PREFIX = '.actual-static-'
# A geometry for a removed image (no file behind the name).
MISSING_IMAGE = ('missing',)
# SVG root attributes that affect rendered dimensions.
SVG_GEOMETRY_ATTRIBUTES = ('width', 'height', 'viewBox', 'preserveAspectRatio')
SVGZ_SUFFIX = '.svgz'
SVG_SUFFIXES = frozenset({'.svg', SVGZ_SUFFIX})
EXIF_ORIENTATION_TAG = 274
# Positions in a cached raster geometry (kind, size, ...).
GEOMETRY_KIND = 0
GEOMETRY_SIZE = 1
# Native watcher timing (milliseconds for watchfiles, seconds otherwise).
WATCH_DEBOUNCE_MS = 300
WATCH_STEP_MS = 50
FAST_WATCH_STEP_MS = 25
WATCH_RUST_TIMEOUT_MS = 1000
WATCHER_START_TIMEOUT_SECONDS = 10
WATCHER_JOIN_TIMEOUT_SECONDS = 3
WATCHER_STOP_TIMEOUT_SECONDS = 5
# Coordinator idle-loop waits (seconds).
MAINTENANCE_POLL_SECONDS = 0.05
IDLE_POLL_SECONDS = 1
SERVING_READY_TIMEOUT_SECONDS = 45
SERVING_READY_RETRY_SECONDS = 0.01
# Startup renders attempted before a language must be settled.
STARTUP_SETTLE_ATTEMPTS = 2
# Stylesheet checksums are passed to renders through the environment.
MAX_CHECKSUM_PAYLOAD = 32_768
SUCCESS_STATUS = 0
SERVING_SOCKET_PREFIX = 'manual-view-'
SERVING_SOCKET_PARENT = '/tmp'
SERVING_SOCKET_NAME = 'control'
# Resource preparation is produced by the English build, never by Sphinx.
RESOURCE_PRODUCER = DEFAULT_LANGUAGE
EXISTING_STATIC_PUBLICATION = 'existing-static'
# Server options that could stop unrelated listeners.
DESTRUCTIVE_SERVER_OPTIONS = frozenset({'--kill', '--restart', '--resume', '--reload'})
SHARED_ASSETS_OFF = ('-D', 'shared_assets_enabled=0')
SINGLE_JOB = '1'
FAILED_BATCH_MESSAGE = 'STAGE6 failed batch; retained for next source event: '
# ``run_live``'s refusal of a linked shard directory or shard file under MIHR, followed by ``: <path>``.
LINKED_SHARD_REFUSAL = 'Managed MIHR refuses a linked compiler shard'


class BatchCounter(StrEnum):
    """Keys of ``Coordinator.counters`` (printed as JSON at shutdown)."""

    BATCHES = 'batches'
    RESOURCE_CALLS = 'resource_calls'
    DOCUMENT_CALLS = 'document_calls'
    FAILED_BATCHES = 'failed_batches'


class ServeOption(StrEnum):
    """Command-line options of the serve_docs child."""

    EXTERNAL_WATCH = '--stage6-external-watch'
    SERVING_SOCKET = '--serving-socket'
    SERVING_OWNER = '--serving-owner'


def _is_hidden_part(part):
    return part.startswith(HIDDEN_PREFIX) or part == PYCACHE_DIRECTORY


def _is_template(path):
    return path.name.endswith(TEMPLATE_NAME_SUFFIX)


def _is_valid_resource_report(report, languages):
    """Return whether the English producer prepared exactly *languages* without running Sphinx.

    :param report: the resource-preparation report (``PreparationReport`` keys).
    :param languages: the language codes the coordinator asked for, in order.
    :returns: True when the producer, the Sphinx build count and the language list match.
    :raises KeyError: when a required report key is missing.
    """
    return (report[PreparationReport.PRODUCER] == RESOURCE_PRODUCER
            and report[PreparationReport.SPHINX_BUILD_CALLS] == 0
            and report[PreparationReport.LANGUAGES] == languages)


def below(path, parent):
    try: return path.relative_to(parent)
    except ValueError: return None


@dataclass
class Batch:
    resources: set[Path] = field(default_factory=set)
    documents: set[str] = field(default_factory=set)
    sources: set[str] = field(default_factory=set)
    po: set[str] = field(default_factory=set)
    configuration: bool = False
    stop: bool = False


class Routing:
    def __init__(self, repo, codes, roots, *, build_root=None):
        self.repo, self.codes, self.roots = repo, codes, tuple(roots)
        layout = project_layout(repo)
        self.source, self.locale = layout.source_dir, layout.locale_root
        self.image_roots = {self.source/'images':None}
        self.static_roots = [repo/BUILD_FILES_DIRECTORY/'theme', *roots]
        self.config_roots = [p.parent for p in roots]
        spec = importlib.util.find_spec('sphinx')
        if spec and spec.origin: self.config_roots.append(Path(spec.origin).resolve().parent/'locale')
        for c in codes:
            self.image_roots.update({self.locale/c/directory: c for directory in LOCALE_IMAGE_DIRECTORIES})
            self.static_roots.append(self.locale/c/'_static')
        self.build_root = repo / ROOT if build_root is None else build_root
        self.control = self.build_root / CONTROL
        candidates = {p for p in (self.source,self.locale,repo/BUILD_FILES_DIRECTORY,repo/TOOLS_DIRECTORY,self.control,*self.config_roots,*roots) if p.is_dir()}
        self.watch_roots = sorted(p for p in candidates if not any(q!=p and below(p,q) is not None for q in candidates))

    def route(self, paths, *, modifications=()):
        b = Batch()
        for p in paths:
            p = Path(p)
            if p == self.control/STOP_REQUEST:
                if p.exists(): b.stop = True
                continue
            if any(_is_hidden_part(x) for x in p.parts):
                # Absolute paths may include a hidden ancestor; source relative
                # names are checked separately by the OS filter.
                rel=below(p,self.repo)
                is_hidden_in_repository = rel is not None and any(_is_hidden_part(x) for x in rel.parts)
                if is_hidden_in_repository: continue
            if self._touches_any(p, self.image_roots):
                b.resources.add(p); continue
            if self._touches_any(p, self.static_roots):
                b.resources.add(p)
                if p.suffix in STATIC_CONFIGURATION_SUFFIXES or _is_template(p):
                    b.configuration=True
                    if p.suffix in DOCUMENT_CONFIGURATION_SUFFIXES: b.documents.update(self.codes)
                continue
            if any(below(p,r) is not None for r in self.config_roots):
                if p.suffix in CONFIG_ROOT_SUFFIXES or _is_template(p):
                    b.configuration=True; b.resources.add(p)
                    if p.suffix in DOCUMENT_CONFIGURATION_SUFFIXES: b.documents.update(self.codes)
                continue
            rel = below(p,self.repo)
            if rel is None: continue
            parts=rel.parts
            # Source and catalogue names are relative to the layout's roots
            # (manual/ and locale/, or the Reduced Manual's test roots).
            source = below(p, self.source)
            locale = below(p, self.locale)
            is_language_catalogue = (locale is not None and len(locale.parts) >= 2
                                     and locale.parts[0] in self.codes and p.suffix == PO_SUFFIX)
            if is_language_catalogue:
                if locale.parts[1:] == (LC_MESSAGES, SPHINX_CATALOGUE):
                    b.resources.add(p)
                    b.documents.add(locale.parts[0])
                else:
                    b.po.add(locale.parts[0])
                continue
            is_in_source = source is not None and bool(source.parts)
            if is_in_source and p.suffix in SOURCE_SUFFIXES:
                b.sources.add(source.as_posix()); continue
            is_top_directory = p in {self.source, self.locale} or parts in {(BUILD_FILES_DIRECTORY,), (TOOLS_DIRECTORY,)}
            if is_top_directory:
                b.configuration = True
                b.resources.add(p)
                b.documents.update(self.codes)
                continue
            looks_like_directory = p.is_dir() or (not p.suffix and not p.exists())
            if is_in_source and p not in modifications and looks_like_directory:
                b.sources.add(source.as_posix() + DIRECTORY_SUFFIX)
                continue
            is_in_configuration_tree = bool(parts) and parts[0] in CONFIGURATION_DIRECTORIES
            is_configuration_file = ((is_in_source or is_in_configuration_tree)
                                     and p.suffix in SOURCE_CONFIGURATION_SUFFIXES)
            if is_configuration_file:
                b.configuration=True; b.resources.add(p); b.documents.update(self.codes)
                continue
            if is_in_source:
                # Includes and literalincludes can reference arbitrary suffixes.
                b.sources.add(source.as_posix())
        return b

    @staticmethod
    def _touches_any(path, roots):
        """*path* lies below one of *roots*, or is a suffix-less ancestor of one."""
        return any(below(path, root) is not None or (not path.suffix and below(root, path) is not None)
                   for root in roots)


def image_size(path):
    """Dimension-affecting metadata; unknown formats conservatively invalidate."""
    if not path.is_file(): return ('missing',)
    try:
        if path.suffix.lower() in SVG_SUFFIXES:
            import gzip
            with (gzip.open(path,'rb') if path.suffix.lower()==SVGZ_SUFFIX else path.open('rb')) as f:
                root = next(ET.iterparse(f,events=('start',)))[1]
            return (GeometryKind.SVG.value, *(root.attrib.get(k) for k in SVG_GEOMETRY_ATTRIBUTES))
        from PIL import Image
        with Image.open(path) as im:
            dpi = im.info.get('dpi')
            if dpi is not None:
                dpi = tuple(map(float, dpi))
                if not all(map(isfinite, dpi)):
                    return None
            return (GeometryKind.RASTER.value, im.size, dpi, im.getexif().get(EXIF_ORIENTATION_TAG))
    except (OSError, ValueError, TypeError, ZeroDivisionError, SyntaxError, StopIteration, ImportError, ET.ParseError):
        return None


def freeze(value):
    return tuple(freeze(x) for x in value) if isinstance(value,list) else value


def geometry_paths(repo, root, codes):
    result={(None,n):root/SHARED_IMAGES/n for n in load_manifest(root/'.images.json')}
    for code in codes:
        result.update({(code,n):p for n,p in override_inventory(repo,code,'_images').items()})
    return result


def geometry_key(owner,name):
    return (owner or '')+OWNER_SEPARATOR+name


def decode_geometry(record):
    return {(owner or None,n):freeze(v[GeometryField.GEOMETRY])
            for k,v in record.items() for owner,n in [k.split(OWNER_SEPARATOR,1)]}


def _render_size(path, geometry):
    is_raster = bool(geometry) and geometry[GEOMETRY_KIND] == GeometryKind.RASTER
    if is_raster:
        return geometry[GEOMETRY_SIZE]
    from sphinx.util.images import get_image_size
    return get_image_size(path)


def _read_geometry(root):
    try:
        records = load_manifest(root / GEOMETRY)
    except (json.JSONDecodeError, UnicodeError):
        return {}
    is_valid_manifest = isinstance(records, dict) and all(
        _is_geometry_record(key, value) for key, value in records.items())
    if not is_valid_manifest:
        return {}
    return records


def _is_geometry_record(key, value):
    """An owner-qualified key with a record whose geometry is None or a list."""
    if OWNER_SEPARATOR not in key or not isinstance(value, dict) or GeometryField.GEOMETRY not in value:
        return False
    geometry = value[GeometryField.GEOMETRY]
    return geometry is None or isinstance(geometry, list)


def geometry_snapshot(repo, root, codes):
    old = _read_geometry(root)
    new = {key: value for key, value in old.items()
           if _is_other_owner(key, codes)}
    for (owner,name),path in geometry_paths(repo,root,codes).items():
        key=geometry_key(owner,name); sig=signature(path)
        previous = old.get(key, {})
        if previous.get(GeometryField.SIGNATURE) == sig:
            geometry = previous[GeometryField.GEOMETRY]
            if GeometryField.RENDER_SIZE in previous:
                new[key] = previous
                continue
        else:
            geometry = image_size(path)
        new[key] = {GeometryField.SIGNATURE: sig, GeometryField.GEOMETRY: geometry,
                    GeometryField.RENDER_SIZE: _render_size(path, geometry)}
    return old, new


def _is_other_owner(key, codes):
    """A language override record of a language outside *codes*."""
    owner = key.split(OWNER_SEPARATOR, 1)[0]
    return bool(owner) and owner not in codes


def image_state(repo, root, codes, *, persist=False):
    """Reuse saved headers by stat identity; no byte reads on warm startup."""
    old, new = geometry_snapshot(repo, root, codes)
    if persist: save_manifest(root/GEOMETRY,old,json.loads(json.dumps(new)))
    return decode_geometry(new)


def bootstrap_startup_environments(config, codes, shards, source, package_roots, *, startup):
    """Record each language's environment Git baseline once the startup generation has settled.

    Called by ``run_live`` under environment Git, after every language settled
    and before serving starts. *shards* maps a language to its
    ``ShardRunConfig`` (absent for English); *source* and *package_roots* are
    the startup's warm-start inputs (``warm_start.inputs``); *startup* is
    ``LanguageRenders.startup_search``. Recording a completed pin writes the
    language's compile receipt, which the warm-start receipt covers, so the
    bootstraps run inside ``warm_start.preserved``: a receipt that matched
    stays valid for the next one-shot build (CP8 C3 qualification F2).

    Threads and locks: the watcher's coordinator thread, the only writer of the
    build outputs at that point; see ``environment_authority.bootstrap``.
    """
    with warm_start.preserved(config, codes, source, package_roots):
        for code in codes:
            environment_authority.bootstrap(config, code, shards.get(code), startup=startup)


def startup_geometry(repo, root, codes):
    old, new = geometry_snapshot(repo, root, codes)
    previous, current = decode_geometry(old), decode_geometry(new)
    changes = {key: current.get(key, MISSING_IMAGE) for key in previous.keys() | current.keys()
               if previous.get(key, MISSING_IMAGE) != current.get(key, MISSING_IMAGE)}
    removed = {key for key, value in changes.items() if value == MISSING_IMAGE}
    docs = affected_documents(root, codes, changes, removed, previous)
    return current, docs, (old, json.loads(json.dumps(new)))


def save_geometry_changes(root,router,paths,images):
    # Image-event-only, not CSS/PO/RST or idle. Stat the affected names;
    # for directory events the existing manager has already reconciled layout.
    old = _read_geometry(root)
    new = dict(old)
    wanted=set()
    for p in paths:
        for src,code in router.image_roots.items():
            if below(p,src) is None and (p.suffix or below(src,p) is None): continue
            is_image_file = not p.is_dir() and p.suffix.lower() in IMAGES
            if not is_image_file:
                wanted.update((c,n) for c,n in images if c==code)
            else: wanted.add((code,p.name))
    if not wanted: return
    for owner,name in wanted:
        key=geometry_key(owner,name)
        if owner is None: path=root/SHARED_IMAGES/name
        else: path=next((router.locale/owner/k/name for k in LOCALE_IMAGE_DIRECTORIES if (router.locale/owner/k/name).is_file()),None)
        if path is None or not path.is_file(): new.pop(key,None)
        else:
            geom=images.get((owner,name))
            # Unknown metadata is not treated as equivalent.
            new[key]={GeometryField.SIGNATURE:signature(path),GeometryField.GEOMETRY:geom,
                      GeometryField.RENDER_SIZE: _render_size(path, geom)}
    save_manifest(root/GEOMETRY,old,json.loads(json.dumps(new)))


def image_delta(router, paths, previous, *, published_images=None):
    """Read changed image headers only; expand directory events conservatively."""
    changes={}; removed=set()
    for src,code in router.image_roots.items():
        relevant=[p for p in paths if Routing._touches_any(p, (src,))]
        if not relevant: continue
        needs_inventory = any(p.is_dir() or p.suffix.lower() not in IMAGES for p in relevant)
        if needs_inventory:
            current=inventory(src,flatten=code is None)
            names=set(current)|{n for c,n in previous if c==code}
        else:
            current={p.name:p for p in relevant if p.is_file()}; names={p.name for p in relevant}
        for n in names:
            if code is not None:
                # Respect both accepted alias directories on removal/rename.
                candidates=[router.locale/code/k/n for k in LOCALE_IMAGE_DIRECTORIES]
                p=next((p for p in candidates if p.is_file()),None)
            elif published_images is not None:
                p = published_images / n
            else: p=current.get(n)
            before=previous.get((code,n),MISSING_IMAGE); after=image_size(p) if p is not None else MISSING_IMAGE
            is_changed = before != after or after is None
            if is_changed:
                changes[(code,n)]=after
            if after==MISSING_IMAGE: removed.add((code,n))
    return changes,removed


def affected_documents(root, codes, changes, removed, previous=None):
    previous = previous or {}
    current = {**previous, **changes}
    missing = MISSING_IMAGE
    def effective(state, code, name):
        own = state.get((code,name), missing)
        return state.get((None,name),missing) if own == missing else own
    result={c:set() for c in codes}
    for code in codes:
        refs=load_manifest(root/code/REFS)
        for name in {n for _,n in changes}:
            old,new = effective(previous,code,name),effective(current,code,name)
            if new==missing:
                if refs.get(name): print(f'STAGE6 unresolved image {code}/{name}: {refs[name]}',flush=True)
                continue
            is_changed = old != new or new is None
            if is_changed:
                result[code].update(refs.get(name,()))
    return result


class EventStream:
    """Coalesce native watcher events while a build owns the coordinator."""
    MAX_PENDING_PATHS = 32_768

    def __init__(self, router, *, debounce=WATCH_DEBOUNCE_MS, step=WATCH_STEP_MS):
        self.router = router
        self.debounce = debounce
        self.step = step
        self.available = queue.Queue(maxsize=1)
        self.lock = threading.Lock()
        self.pending = {}
        self.failure = None
        self.closed = False
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, name='stage6-os-events', daemon=True)

    def _notify(self):
        try:
            self.available.put_nowait(None)
        except queue.Full:
            pass

    def _record(self, events):
        with self.lock:
            for change, path in events:
                self.pending.setdefault(path, set()).add(change)
                if len(self.pending) > self.MAX_PENDING_PATHS:
                    self.pending.clear()
                    raise RuntimeError('Too many source changes arrived during a build; restart to reconcile')
            self._notify()

    def _run(self):
        try:
            from watchfiles import watch, DefaultFilter
            filt = DefaultFilter()

            def accept(change, path):
                p = Path(path)
                is_stop_request = p == self.router.control/STOP_REQUEST
                if is_stop_request:
                    return True
                is_static_staging = any(x.startswith(ACTUAL_STATIC_PREFIX) for x in p.parts)
                return filt(change, path) and not is_static_staging

            for events in watch(*self.router.watch_roots, watch_filter=accept,
                                debounce=self.debounce, step=self.step, stop_event=self.stop,
                                rust_timeout=WATCH_RUST_TIMEOUT_MS, yield_on_timeout=True, force_polling=False,
                                raise_interrupt=False):
                self.ready.set()
                if events:
                    self._record((change, Path(path)) for change, path in events)
        except Exception as exc:
            with self.lock:
                self.failure = exc
            self.ready.set()
        finally:
            with self.lock:
                self.closed = True
                self._notify()

    def __enter__(self):
        self.thread.start()
        if not self.ready.wait(WATCHER_START_TIMEOUT_SECONDS):
            self.stop.set()
            self.thread.join(WATCHER_JOIN_TIMEOUT_SECONDS)
            raise RuntimeError('Native watcher startup timed out')
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join(WATCHER_STOP_TIMEOUT_SECONDS)
        if self.thread.is_alive():
            raise RuntimeError('Watcher failed to stop')

    def get(self, timeout=None):
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            remaining = None if deadline is None else max(0, deadline - time.monotonic())
            self.available.get(timeout=remaining)
            with self.lock:
                if self.failure is not None:
                    raise RuntimeError(f'Native watcher failed: {self.failure}') from self.failure
                if self.pending:
                    events, self.pending = self.pending, {}
                    if self.closed:
                        self._notify()
                    return events
                if self.closed:
                    raise RuntimeError('Native watcher exited')


@dataclass(frozen=True)
class SearchUpdate:
    # None means the heading inventory needs source discovery.
    source_events: tuple[str, ...] | None
    cache: object | None = None
    resident: bool = False
    source_versions: dict | None = None


class Coordinator:
    """Route the watcher's batches of changed paths and render, publish and acknowledge them.

    Runs on the watcher's main thread. ``source_updates`` holds the batch's
    new source records (``SourceInventory.classify``) and
    ``source_captures`` the one stable read of each changed source
    (``catalogue_capture.Capture``, immutable) that every language's
    English edit shares (CP8 C4d). Both are touched on this thread only
    (a parallel batch is catalogue-only and reads neither), are kept for a
    retry after a failed batch, and are cleared together when the batch
    commits or the inventory becomes uncertain; they need no lock.
    """

    def __init__(self,router,prepare,build, *, initial_images=None, reload=None, publish_search=None,
                 background_search=False, invalidate_warm=None, track_documents=False, refresh_checksums=None,
                 source_inventory=None, browser_endpoint=None, after_batch=None, snapshots=None):
        self.router=router; self.root=router.build_root; self.prepare=prepare; self.build=build
        self.after_batch = after_batch
        self.snapshots = snapshots
        self.images=initial_images if initial_images is not None else image_state(router.repo,self.root,router.codes)
        self.reload=reload
        self.publish_search = publish_search
        self.invalidate_warm = invalidate_warm
        self.track_documents = track_documents
        self.source_inventory = source_inventory
        self.source_updates = {}
        self.source_captures = {}
        self.pending_events = {}
        self.refresh_checksums = refresh_checksums
        self.browser_endpoint = browser_endpoint
        self.pending_resource_reload = {}
        self.pending_search: dict[str, SearchUpdate] = {}
        self.maintenance = None
        self.batch_open = False
        if background_search:
            from livehtml.maintenance import SearchMaintenance
            self.maintenance = SearchMaintenance(self.pending_search, router.codes, publish_search)
        self.pending=set(); self.pending_documents={c:set() for c in router.codes}; self.pending_full=set(); self.pending_po=set()
        self.pending_sources = {c: set() for c in router.codes}
        self.pending_geometry = set()
        self.counters=dict.fromkeys(BatchCounter, 0)

    def poll_maintenance(self, *, retry=False):
        if self.maintenance is None:
            return
        for error in self.maintenance.step(retry=retry):
            self._report_failed_batch(error)
        has_pending_work = bool(self.pending_search or self.pending or self.pending_geometry
                                or self._has_pending_renders())
        if self.batch_open and not has_pending_work:
            self.batch_open = False
            print('STAGE6 batch complete', flush=True)

    def _report_failed_batch(self, error):
        self.counters[BatchCounter.FAILED_BATCHES] += 1
        print(f'{FAILED_BATCH_MESSAGE}{error}', flush=True)

    def _has_pending_renders(self):
        """A language still owes a full, catalogue, document or source render."""
        return bool(self.pending_full or self.pending_po
                    or any(self.pending_documents.values()) or any(self.pending_sources.values()))

    def close(self):
        if self.maintenance is None:
            return
        try:
            while self.maintenance.active is not None:
                for error in self.maintenance.barrier():
                    self._report_failed_batch(error)
                self.poll_maintenance()
        finally:
            self.maintenance.close()

    def verify_sources(self, names):
        if self.source_inventory is None:
            return
        try:
            self.source_inventory.verify({name: self.source_updates[name] for name in names
                                          if name in self.source_updates})
        except (OSError, ValueError):
            self.source_inventory = None
            self.source_updates.clear()
            self.source_captures.clear()
            self.track_documents = False
            raise

    def commit_sources(self):
        if self.source_inventory is not None:
            self.source_inventory.commit(self.source_updates)
        self.source_updates.clear()
        self.source_captures.clear()

    def process(self, paths, *, modifications=()):
        """Route one batch of changed paths and publish its resources, documents and search.

        Paths left pending by an earlier failed batch are retried with these.
        A batch failure is reported, counted (``BatchCounter.FAILED_BATCHES``)
        and kept pending; it is not raised.

        :param paths: changed paths, or a mapping of path to watchfiles changes.
        :param modifications: paths known to be content-only modifications;
            recomputed from *paths* when it is a mapping.
        :returns: False when the router asks the coordinator to stop, otherwise True.
        """
        retrying = bool(self.pending) or self._has_pending_renders()
        typed = isinstance(paths, dict)
        if typed:
            from watchfiles import Change

            for path, changes in paths.items():
                self.pending_events.setdefault(path, set()).update(changes)
            modifications = {path for path, changes in self.pending_events.items() if changes == {Change.modified}}
        self.pending.update(paths)
        b=self.router.route(self.pending, modifications=modifications)
        if b.stop: return False
        exact_sources = False
        can_classify_sources = typed and self.source_inventory is not None and bool(b.sources)
        if can_classify_sources:
            try:
                structural = {name for name in b.sources if self.router.source / name not in modifications}
                b.sources, updates, captures = self.source_inventory.classify(b.sources, self.source_updates,
                                                                              structural)
            except (OSError, ValueError) as exc:
                print(f'STAGE6 using native Sphinx discovery: source inventory uncertain ({exc})', flush=True)
                self.source_inventory = None
                self.source_updates.clear()
                self.source_captures.clear()
                self.track_documents = False
            else:
                self.source_updates.update(updates)
                for name in updates.keys() - captures.keys():
                    self.source_captures.pop(name, None)  # removed
                self.source_captures.update(captures)
                exact_sources = True
        has_untracked_dependencies = any(
            name.endswith(DIRECTORY_SUFFIX) or (self.router.source/name).is_symlink() for name in b.sources)
        if self.track_documents and has_untracked_dependencies:
            # A moved tree or linked source may have unwatched dependencies.
            # Restart verification establishes a new trusted inventory.
            self.track_documents = False
        has_batch_work = bool(b.resources or b.documents or b.sources or b.po or b.configuration)
        has_retained_work = bool(self._has_pending_renders() or self.pending_geometry
                                 or self.pending_search or self.pending_resource_reload)
        if not (has_batch_work or has_retained_work):
            self.pending.clear()
            self.pending_events.clear()
            self.commit_sources()
            return True
        self.counters[BatchCounter.BATCHES]+=1
        if not self.batch_open:
            self.batch_open = True
            print('STAGE6 batch started', flush=True)
        snapshot_handles = {}
        try:
            changes_render_inputs = bool(b.resources or b.documents or b.configuration)
            if changes_render_inputs or b.sources:
                if self.maintenance is not None:
                    for error in self.maintenance.barrier():
                        self._report_failed_batch(error)
                if self.invalidate_warm is not None:
                    # One edited page keeps the warm English renderer: it
                    # checks the shared captures against its own environment,
                    # dependencies and inputs.
                    is_one_source_edit = not changes_render_inputs and len(b.sources) == 1
                    self.invalidate_warm(one_source=is_one_source_edit)
            if b.resources:
                self.counters[BatchCounter.RESOURCE_CALLS]+=1
                scoped_resources = not retrying and not b.configuration and b.resources.issubset(modifications)
                new_resource_versions = {}
                if self.browser_endpoint is not None and self.reload is None:
                    # Keep conservative reset intent if the resource copy succeeds
                    # and a later verification or document publication fails.
                    prior_resource_versions = self.pending_resource_reload.copy()
                    new_resource_versions = serving_call(
                        self.browser_endpoint, ServingOperation.RESOURCE_VERSIONS, languages=sorted(self.router.codes))
                    locale = self.router.locale
                    relatives = [below(path, locale) for path in b.resources]
                    possible = new_resource_versions.keys()
                    are_language_resources = all(
                        path is not None and path.parts and path.parts[0] in possible for path in relatives)
                    if scoped_resources and are_language_resources:
                        possible = {path.parts[0] for path in relatives}
                    self.pending_resource_reload.update(
                        (code, new_resource_versions[code]) for code in possible)
                report = None
                if scoped_resources:
                    if all(p.suffix.lower() in IMAGES for p in b.resources):
                        report = refresh_shared_images(self.router.repo, self.root, self.router.codes, b.resources)
                    else:
                        report = refresh_shared_static(self.router.repo, self.root, self.router.codes, b.resources)
                if report is None:
                    delta, removed = image_delta(self.router, b.resources, self.images)
                    report = self.prepare()
                else:
                    # Compare the bytes actually published. A later source edit
                    # belongs to the next native event.
                    delta, removed = image_delta(self.router, b.resources, self.images,
                                                 published_images=self.root/SHARED_IMAGES)
                if not _is_valid_resource_report(report, list(self.router.codes)):
                    raise RuntimeError('Invalid resource preparation receipt')
                print('STAGE6 resources '+json.dumps(report,sort_keys=True),flush=True)
                has_non_image_resource = any(p.suffix.lower() not in IMAGES for p in b.resources)
                if self.refresh_checksums is not None and has_non_image_resource:
                    self.refresh_checksums()
                if delta:
                    documents = affected_documents(self.root, self.router.codes, delta, removed, self.images)
                    for code, changed in documents.items():
                        self.pending_documents[code].update(changed)
                    self.images.update(delta)
                if report.get(PreparationReport.PUBLICATION) != EXISTING_STATIC_PUBLICATION:
                    self.pending_geometry.update(b.resources)
                # Override removal restores the shared resource; retain missing state.
                if self.reload is not None:
                    self.reload()
                else:
                    codes = {code for code, info in report[PreparationReport.PER_LANGUAGE].items()
                             if info[PreparationReport.LINKS_CHANGED]}
                    has_shared_writes = any(info[PreparationReport.COPIED] or info[PreparationReport.REMOVED]
                                            for info in report[PreparationReport.SHARED].values())
                    if PreparationReport.RELOAD_LANGUAGES in report:
                        codes.update(report[PreparationReport.RELOAD_LANGUAGES])
                    elif has_shared_writes:
                        codes.update(self.router.codes)
                    generated = report.get(PreparationReport.GENERATED_STATIC)
                    if isinstance(generated, dict):
                        codes.update(code for code, info in generated.items() if info[GeneratedStaticReport.GENERATED_WRITES])
                    for path in b.resources:
                        relative = below(path, self.router.locale)
                        is_language_path = (relative is not None and bool(relative.parts)
                                            and relative.parts[0] in self.router.codes)
                        if is_language_path:
                            codes.add(relative.parts[0])
                    for code in sorted(codes):
                        marker = self.root/code/RELOAD
                        if marker.is_symlink():
                            raise ValueError('Linked resource reload marker')
                        marker.touch()
                    if new_resource_versions:
                        # A retry may discover no new writes. Keep the earlier
                        # obligation unless this attempt actually changed resources.
                        self.pending_resource_reload = prior_resource_versions
                        self.pending_resource_reload.update(
                            (code, new_resource_versions[code]) for code in codes)
            self.pending_full.update(b.documents)
            self.pending_po.update(b.po)
            for c in self.router.codes:
                self.pending_sources[c].update(b.sources)
            self.pending.clear()
            self.pending_events.clear()
            is_one_modified_page = (not b.po and len(b.sources) == 1
                                    and all(name.endswith(RST_SUFFIX) and self.router.source/name in modifications
                                            for name in b.sources))
            if is_one_modified_page and not exact_sources:
                # Without a trusted inventory: the one read of this save that
                # every language's English edit shares (CP8 C4d).
                name = next(iter(b.sources))
                try:
                    self.source_captures[name] = catalogue_capture.read(self.router.source / name)
                except (OSError, RuntimeError, ValueError) as exc:
                    self.source_captures.pop(name, None)
                    print(f'STAGE6 no capture of {name}: {exc}', flush=True)
            has_known_sources = (exact_sources and bool(b.sources)) or is_one_modified_page
            scoped_source = not retrying and not changes_render_inputs and has_known_sources

            scope_po = not (retrying or changes_render_inputs or b.sources)
            plans = []
            for c in self.router.codes:
                sources = sorted(self.pending_sources[c])
                has_language_work = (c in self.pending_full or c in self.pending_po
                                     or bool(self.pending_documents[c]) or bool(sources))
                if not has_language_work: continue
                self.counters[BatchCounter.DOCUMENT_CALLS]+=1
                doc_changes = sorted(self.pending_documents[c])
                needs_discovery = (bool(sources) or c in self.pending_full
                                   or (c in self.pending_po and bool(doc_changes)))
                files = None if needs_discovery else doc_changes
                if files is None:
                    sources = sorted(set(sources) | {f"{doc}{RST_SUFFIX}" for doc in doc_changes})
                plans.append((c, files, sources, doc_changes))
            if self.snapshots is not None:
                # Record what each language renders from while it renders.
                snapshot_handles = self.snapshots.begin([c for c, *_ in plans])
            rendered = []

            def run(c, files, sources, doc_changes):
                self.verify_sources(sources)
                build = self.build
                has_classified_sources = any(name in self.source_updates for name in sources)
                if self.source_inventory is not None and has_classified_sources:
                    build = partial(build, before_ack=partial(self.verify_sources, sources))
                captures = {name: self.source_captures[name] for name in sources if name in self.source_captures}
                if captures:
                    build = partial(build, captures=captures)
                if self.track_documents:
                    tracked = ((scoped_source and not doc_changes and set(sources) == b.sources)
                               or (scope_po and c in b.po and files == []))
                    update = build(c, files, c in self.pending_po, sources, tracked=tracked)
                else:
                    update = build(c, files, c in self.pending_po, sources)
                self.verify_sources(sources)
                return update

            def finish(c, sources, update):
                has_search_update = self.publish_search is not None and update is not None
                if has_search_update:
                    previous = self.pending_search.get(c)
                    versions = {name: self.source_updates[name] for name in sources if name in self.source_updates}
                    paths = update.source_events
                    if previous is not None:
                        old_paths = previous.source_events
                        are_both_known = old_paths is not None and paths is not None
                        paths = tuple(sorted(set(old_paths) | set(paths))) if are_both_known else None
                        versions = {**(previous.source_versions or {}), **versions}
                    self.pending_search[c] = SearchUpdate(paths, update.cache, update.resident, versions or None)
                self.pending_full.discard(c); self.pending_po.discard(c); self.pending_documents[c].clear()
                self.pending_sources[c].clear()
                rendered.append(c)

            is_parallel_enabled = os.environ.get(ENV_PARALLEL_LANGUAGES) == ENV_FLAG_ON
            are_catalogue_only = all(files == [] and not sources for _, files, sources, _ in plans)
            parallel = is_parallel_enabled and scope_po and len(plans) > 1 and are_catalogue_only
            if parallel:
                # CP-4 (opt-in): a catalogue-only batch renders its languages at
                # the same time (each in its own renderer process). Results are
                # applied in language order; a failure is raised after the
                # languages that succeeded have been recorded.
                with ThreadPoolExecutor(len(plans), thread_name_prefix='language-build') as pool:
                    futures = [(c, sources, pool.submit(run, c, files, sources, doc_changes))
                               for c, files, sources, doc_changes in plans]
                failure = None
                for c, sources, future in futures:
                    try:
                        update = future.result()
                    except Exception as exc:  # noqa: BLE001 - re-raised below, in language order
                        failure = failure or exc
                        continue
                    finish(c, sources, update)
                if failure is not None:
                    raise failure
            else:
                for c, files, sources, doc_changes in plans:
                    finish(c, sources, run(c, files, sources, doc_changes))
            self.commit_sources()
            if self.pending_geometry:
                save_geometry_changes(self.root, self.router, self.pending_geometry, self.images)
                self.pending_geometry.clear()
            if self.maintenance is not None:
                if self.snapshots is not None:
                    self.snapshots.published(snapshot_handles, rendered)
                self.poll_maintenance(retry=True)
                return True
            search_failures = []
            for code in self.router.codes:
                if code not in self.pending_search:
                    continue
                try:
                    is_superseded = self.publish_search(code, self.pending_search[code]) is False
                    if is_superseded:
                        self.pending_po.add(code)
                        raise RuntimeError(f'Newer input superseded search publication for {code}')
                except Exception as exc:
                    search_failures.append(str(exc))
                else:
                    del self.pending_search[code]
            if search_failures:
                raise RuntimeError(' | '.join(search_failures))
            if self.pending_resource_reload:
                serving_call(self.browser_endpoint, ServingOperation.RESOURCE_COMMIT, languages=sorted(self.pending_resource_reload),
                             baseline=self.pending_resource_reload)
                self.pending_resource_reload.clear()
            self.batch_open = False
            if self.snapshots is not None:
                self.snapshots.published(snapshot_handles, rendered)
            print('STAGE6 batch complete', flush=True)
            if self.after_batch is not None:
                # Idle-point upkeep (no render in flight); never fails the batch.
                try:
                    self.after_batch()
                except Exception as exc:  # noqa: BLE001
                    print(f'STAGE6 after-batch upkeep failed: {exc}', flush=True)
            return True
        except Exception as exc:
            self.counters[BatchCounter.FAILED_BATCHES]+=1
            if self.snapshots is not None and snapshot_handles:
                self.snapshots.abandon(snapshot_handles)
            print(f'{FAILED_BATCH_MESSAGE}{exc}',flush=True)
            if os.environ.get(ENV_MIHR_SYNC_FIND) == ENV_FLAG_ON:
                import traceback

                traceback.print_exc()
            return True


def request_stop(repo, build_root=None):
    root=managed_root(repo, build_root)
    if not root.exists(): return 0
    is_marked_root = not root.is_symlink() and (root/MARKER).is_file()
    if not is_marked_root: raise ValueError('Unmarked live root')
    try:
        with session(repo, root):
            print('No Stage 6 live session running'); return 0
    except RuntimeError:
        control=root/CONTROL
        is_control_directory = control.is_dir() and not control.is_symlink()
        if not is_control_directory: raise RuntimeError('Active session is not a Stage 6 watcher')
        # No kill-by-port or PID reuse; the active owner observes this event.
        if (control/STOP_REQUEST).is_symlink(): raise ValueError('Linked stop request')
        (control/STOP_REQUEST).touch()
        print('Stage 6 stop requested; active build will finish before shutdown',flush=True)
        return 0


def select_live(args,repo):
    from resources.managed_command import select
    probe=copy.copy(args);probe.command='resources'
    select(probe,repo,True);args.build_root=probe.build_root
    return True


class LanguageRenders:
    """One LiveHTML session's per-language renders: what a batch asks of each language.

    The warm compilers and renderers, the render of one language for one
    batch (``build``) and its Find update (``publish_search``). It was the
    body of ``run_live``; as a component, its whole sequence (the served
    view's hold, the render, its acknowledgement, the Find update and the
    commit) is unit-tested with a fake launcher and serving process
    (``tests/livehtml/test_language_renders.py``).

    ``startup_search`` is True until the startup generation is visible.
    ``environment_shards`` maps each translated language to the
    ``ShardRunConfig`` its environment Git upkeep
    (``environment_authority.bootstrap``) is given (set by ``run_live``).

    ``rendered_sources[code][name]`` is ``(capture, published)``: the English
    source *name* that language *code*'s environment was last read from
    (``catalogue_capture.Capture``), and whether that language published it
    through MIHR (True) or it was observed (False: native Sphinx read it;
    ``mihr_english.publish_edit`` then applies the clock floor). It is the
    previous version an English edit needs (CP8 C4d), so it lives here and
    not in a renderer: ``discard_renderer`` never touches it. One capture
    object is shared by every language that rendered it. Thread and lock
    strategy: the per-language dictionaries are created here for every
    code, so the outer mapping never changes size; each language's
    dictionary is read and written only by that language's ``build`` (which,
    after every render, drops each entry whose file changed:
    :meth:`_forgetting_changed_sources`) and,
    before the coordinator starts, by :meth:`observe_english_sources` on
    the main thread. Parallel builds (``Coordinator``) are catalogue-only
    and touch no entry. Captures are immutable. No lock is needed.

    With environment Git, *snapshots* is the session's ``LiveSnapshots``
    and ``startup_sources[code][name]`` is the startup version of English
    page *name* while language *code*'s exact startup snapshot still holds
    the version its environment read (CP8 C4e,
    :meth:`bind_startup_snapshots`): the previous version of the page's
    first edit, read from Git then. ``startup_sources`` follows the same
    thread rule as ``rendered_sources``, and a name is in at most one of
    the two.
    """

    def __init__(self, *, config, launcher, codes, root, endpoint, run_child, descriptors=(), fast, mihr,
                 english, quiet, read_includes, environment_shards=None, snapshots=None):
        self.config, self.launcher, self.codes, self.root = config, launcher, codes, root
        self.endpoint, self.run_child, self.descriptors = endpoint, run_child, descriptors
        self.fast, self.mihr, self.english, self.quiet = fast, mihr, english, quiet
        self.read_includes = read_includes
        self.environment_shards = environment_shards or {}
        self.snapshots = snapshots
        self.startup_search = True
        self.compiled_includes = {}
        self.compilers = {}
        self.renderers = {}
        self.edit_renderers = {}  # English edits of a translated language (ENGLISH-RST §6h)
        self.rendered_sources = {code: {} for code in codes}
        self.startup_sources = {code: {} for code in codes}
        # Environment Git baselines left behind by English edits, refreshed
        # at idle (never during a save) or at shutdown: a code's due time.
        self.baseline_due = {}
        self.needs_prime = set()
        self.completed_po_inputs = {}
        self.asset_checksums = {}

    def observe_english_sources(self, inventory) -> int:
        """Read every English page once, as each language's observed previous source; the pages kept.

        CP8 C4d, owner decision Q1: after startup settles, with a trusted
        *inventory* (``SourceInventory``, whose versions every language's
        environment was verified to have read) and the English adapter on,
        one read replaces the one each renderer made of the whole tree. A
        page is kept only if it still has its inventory version; a save
        meanwhile is a batch of its own. The entries are observed
        (``published`` False), so the renderer applies the clock floor.
        Without environment Git only: with it, :meth:`bind_startup_snapshots`
        reads nothing at startup (CP8 C4e). Main thread, before the
        coordinator starts.
        """
        captures = {}
        for name, record in sorted(inventory.files.items()):
            if not name.endswith(RST_SUFFIX):
                continue
            try:
                capture = catalogue_capture.read(inventory.root / name)
            except (OSError, RuntimeError, ValueError):
                continue  # renders natively at its first edit
            if capture.signature == record[RECORD_VERSION]:
                captures[name] = capture
        for code in self.codes:
            self.rendered_sources[code].update((name, (capture, False)) for name, capture in captures.items())
        return len(captures)

    def bind_startup_snapshots(self, inventory) -> list[str]:
        """Bind every English page to each language's exact startup snapshot; the languages bound.

        CP8 C4e, with environment Git, in place of
        :meth:`observe_english_sources`: no page is read at startup.
        ``LiveSnapshots.exact_startup`` waits, at most
        :data:`SERVING_READY_TIMEOUT_SECONDS`, for the startup decisions (owner
        decision Q2) and names the languages whose startup snapshot was
        exact; a language not decided in time is not bound. Each page is
        bound with its version in the trusted *inventory* (``SourceInventory``
        at startup, whose versions every language's environment was verified
        to have read).

        What the binding proves, and what guards the rest: exactness proves
        that the working files held the staged bytes once the startup
        generation was visible, and a trusted inventory that no version
        changed after ``warm.inputs`` took them. It does not prove that the
        inventory version names the staged bytes: a save during the staging
        (after Git read the page, before ``warm.inputs``), undone before the
        record, gives an exact snapshot of the old bytes under the new
        version. Such a version's modification time is not visibly older
        than the staging, which ``Staged.read_ns`` (taken before the staging)
        bounds from below; so the capture is racy and ``publish_edit`` refuses
        it as an observed capture (review of 3a760471a, B1). A page's first
        edit reads its previous version from Git, once (``build``); a language
        without an exact startup snapshot renders its first edits natively.

        Provenance: the previous version is *observed* (``published``
        False), never *published*. Published means that this language's MIHR
        publication set the page's read time to the capture's own
        modification time, which is what lets ``publish_edit`` compare with
        no clock floor. A startup commit proves which bytes the language
        rendered, not who set the read time (native Sphinx at any clock
        tick, or MIHR in an earlier session), so nothing at startup proves a
        publication, and the clock floor applies. A page MIHR published
        just before the restart is then refused once and renders natively.

        Main thread, before the coordinator starts.
        """
        codes = self.snapshots.exact_startup(SERVING_READY_TIMEOUT_SECONDS)
        pages = {name: tuple(record[RECORD_VERSION]) for name, record in inventory.files.items()
                 if name.endswith(RST_SUFFIX)}
        for code in codes:
            self.startup_sources[code] = dict(pages)
        return codes

    def discard_renderer(self, code, *, edits=True):
        for owned in (self.renderers, self.edit_renderers) if edits else (self.renderers,):
            worker = owned.pop(code, None)
            if worker is not None:
                worker.close()

    @staticmethod
    def batch_discards(renderers, edit_renderers, *, one_source: bool, english: bool) -> tuple[list, list]:
        """Which warm renderers a batch closes: (renderers, English-edit renderers of translations).

        Any batch closes the translations' prewarmed PO renderers. A batch of
        one edited page keeps the English renderer (``'en'`` in *renderers*)
        and every translation's English-edit renderer: each checks its own
        dependencies, catalogue and inputs, and the shared source captures
        it is sent. Any other batch closes them all.
        """
        kept = {DEFAULT_LANGUAGE} if one_source and english else set()
        return ([code for code in renderers if code not in kept],
                [] if one_source else list(edit_renderers))

    def invalidate_warm(self, one_source=False):
        self.completed_po_inputs.clear()
        closed, closed_edits = self.batch_discards(self.renderers, self.edit_renderers, one_source=one_source,
                                                   english=self.english)
        for code in closed:
            self.discard_renderer(code, edits=False)
        for code in closed_edits:
            self.discard_renderer(code)
        for compiler in self.compilers.values():
            compiler.invalidate()
        self.compilers.clear()
        if self.fast:
            self.needs_prime.update(code for code in self.codes if self._needs_prime(code))

    def _needs_prime(self, code):
        """A translation always has warm workers; English only with the English adapter."""
        is_cold_english = self.english and code == DEFAULT_LANGUAGE and code not in self.renderers
        return self.config.for_language(code).is_translated or is_cold_english

    def prime(self, code):
        from resources.managed_sphinx_hook import TARGETED_RESOURCES
        from translations.incremental_compiler import IncrementalCompiler
        from translations.prewarmed_sphinx import PrewarmedRenderer
        from translations.render_acknowledgement import PRIORITIZE_TRANSLATED_PAGE
        from translations.smart_mo_compile import ShardRunConfig

        self.needs_prime.discard(code)
        is_translated = self.config.for_language(code).is_translated
        needs_edit_renderer = self.english and code not in self.edit_renderers and is_translated
        if needs_edit_renderer:
            renderer = english_edits.start(self.config, self.launcher, code)
            if renderer:
                self.edit_renderers[code] = renderer
        if not is_translated:
            needs_english_renderer = self.english and code not in self.renderers
            if needs_english_renderer:
                renderer = english_edits.start(self.config, self.launcher, code)
                if renderer:
                    self.renderers[code] = renderer
            return
        if code not in self.compilers:
            try:
                compiler = IncrementalCompiler(ShardRunConfig.from_build_config(self.config, code))
                is_primed = compiler.prime() is not False
                if is_primed:
                    self.compilers[code] = compiler
            except Exception as exc:
                print(f'STAGE6 warm compiler unavailable for {code}: {exc}', flush=True)
        if code in self.compilers and code not in self.renderers:
            try:
                env = self.launcher.commands.child_environment(self.config, code)
                env.update({TARGETED_RESOURCES: ENV_FLAG_ON, PRIORITIZE_TRANSLATED_PAGE: ENV_FLAG_ON})
                env.pop(ENV_SERVING_SOCKET, None)
                if self.endpoint:
                    env[ENV_SERVING_SOCKET] = self.endpoint
                self.renderers[code] = PrewarmedRenderer(self.config, code, env, pass_fds=self.descriptors)
            except Exception as exc:
                print(f'STAGE6 prewarmed renderer unavailable for {code}: {exc}', flush=True)

    def build(self, code,docs=None,po=False,sources=(),*,tracked=False,before_ack=None,captures=None):
        """Compile and render one language for a batch of changed documents, PO edits or sources.

        Chooses the cheapest proven route and falls back to a native render:
        the incremental compiler, then a prewarmed or cold Sphinx render. With
        MIHR, a ticket of one to ``mihr_document_limit()`` pending documents is
        a durable render on the one MIHR lane (``MultiDocumentProof``); a
        refused proof (``ReconciliationError``) gets one native retry.

        *captures* maps a source name to the watcher's one read of it for
        this batch (``Coordinator.source_captures``). An English edit is sent
        the language's previous source (``rendered_sources``) and this
        capture. Each rendered source's entry is removed before the render
        and replaced only after it succeeded, by a capture that passes
        :meth:`_is_rendered_capture`.

        :raises ValueError: a requested document name is absolute or leaves the source tree.
        :raises RuntimeError: compilation, the final native render, the search index or the
            Find check failed.
        :raises ReconciliationError: the native retry of a refused durable render could not
            prove its document state either; the ticket stays pending.
        """
        from translations.compiler_receipt import SEARCH_FINGERPRINT, input_signature, read_previous, receipt_path
        from translations.pending_invalidations import ticket
        from translations.smart_mo_compile import ShardRunConfig
        from resources.managed_sphinx_hook import TRACKED_ASSET_CHECKSUMS

        render = self.launcher.run_sphinx if before_ack is None else partial(self.launcher.run_sphinx, before_ack=before_ack)
        env=self.launcher.commands.child_environment(self.config,code,source_events=sources)
        record=self.config.for_language(code)
        po_only = record.is_translated and record.po_path.is_file() and po and docs == []
        startup = docs is None and not sources and not po
        deferred = None
        paired = False
        previous_search = None
        env.pop(ENV_SERVING_SOCKET, None)
        if self.endpoint and not self.startup_search:
            env[ENV_SERVING_SOCKET] = self.endpoint
        if startup or (sources and self.launcher.commands.ENV_SOURCE_EVENTS not in env):
            env[ENV_RECONCILE_SHARD_SOURCES] = ENV_FLAG_ON
        env.pop(ENV_TRACKED_DOCUMENTS, None)
        env.pop(TRACKED_ASSET_CHECKSUMS, None)
        env.pop(MIHR_DURABLE_RENDER, None)
        tracked_sources = tracked and bool(sources) and self.launcher.commands.ENV_SOURCE_EVENTS in env
        if tracked_sources:
            env[ENV_TRACKED_DOCUMENTS] = ENV_FLAG_ON
        filenames=[]
        for name in docs or []:
            p=Path(name)
            is_unsafe_name = p.is_absolute() or PARENT_DIRECTORY in p.parts
            if is_unsafe_name: raise ValueError('Unsafe document name')
            target=self.config.source_dir/(name+RST_SUFFIX)
            if target.is_file(): filenames.append(str(target))
        if docs is not None and not filenames and not po_only: return
        # Same lock as Stage 5C manager, held across the Sphinx child.
        # External editors can still change direct override sources; the
        # Stage 5D fingerprint guard detects that race and the next batch
        # retries. No resource publication happens during rendering.
        with lock(self.root/LOCK_FILENAME,shared=True), self._forgetting_changed_sources(code):
            if self.fast and po_only:
                try:
                    signature = tuple(input_signature(record.po_path))
                except FileNotFoundError:
                    signature = None
                is_duplicate_notification = signature is not None and signature == self.completed_po_inputs.get(code)
                if is_duplicate_notification:
                    print(f'STAGE6 ignored duplicate PO notification {code}', flush=True)
                    return None
            source_only = not record.is_translated
            if record.is_translated:
                shard_config = ShardRunConfig.from_build_config(self.config, code)
                if self.endpoint and po_only and not self.startup_search:
                    previous, _ = read_previous(receipt_path(shard_config), code)
                    previous_search = (previous or {}).get(SEARCH_FINGERPRINT)
                includes = self.read_includes(self.config.for_language(DEFAULT_LANGUAGE).doctree_dir)
                source_only = (bool(sources) and not po
                               and all((self.config.source_dir / name).is_file() for name in sources)
                               and self._are_pages_compiled(record, shard_config, sources)
                               and self.compiled_includes.get(code) == includes)
                if source_only:
                    try:
                        ticket(shard_config, require_persisted_cache=self.fast)
                    except RuntimeError:
                        source_only = False  # Missing or damaged receipt needs reconciliation.
                if not source_only:
                    if po_only and code in self.compilers:
                        try:
                            deferred = self.compilers[code].compile()
                            if deferred is not None:
                                print(f'STAGE6 incremental compiler {code} {deferred.generation}', flush=True)
                        except Exception as exc:
                            print(f'STAGE6 incremental compiler fallback for {code}: {exc}', flush=True)
                    if deferred is None:
                        self.discard_renderer(code)
                        compiler = self.compilers.pop(code, None)
                        if compiler is not None:
                            compiler.invalidate()
                        if self.fast:
                            self.needs_prime.add(code)
                        mo_status = self.run_child(self.launcher.commands.smart_mo_argv(self.config,code),env,check=False)
                        if mo_status:
                            raise RuntimeError(f'MO compilation failed: {code}')
                self.compiled_includes[code] = includes
            has_catalogue = record.is_translated and record.po_path.is_file()
            inspect_ticket = po_only or (self.mihr and has_catalogue)
            pending = ticket(shard_config).documents if inspect_ticket else ()
            if not po_only or pending:
                if tracked and deferred is not None and pending:
                    env[ENV_TRACKED_DOCUMENTS] = ENV_FLAG_ON
                if tracked_sources and code in self.asset_checksums:
                    env[TRACKED_ASSET_CHECKSUMS] = self.asset_checksums[code]
                has_event_sources = bool(sources) and self.launcher.commands.ENV_SOURCE_EVENTS in env
                if po_only or has_event_sources:
                    from resources.managed_sphinx_hook import TARGETED_RESOURCES
                    env[TARGETED_RESOURCES] = ENV_FLAG_ON
                jobs = None
                if ENV_TRACKED_DOCUMENTS in env:
                    jobs = SINGLE_JOB
                # One MIHR lane for one to mihr_document_limit() documents.
                fits_mihr_lane = self.mihr and 1 <= len(pending) <= mihr_document_limit()
                supported_count = len(pending) == 1 or fits_mihr_lane
                if supported_count:
                    from translations.render_acknowledgement import PRIORITIZE_TRANSLATED_PAGE
                    env[PRIORITIZE_TRANSLATED_PAGE] = ENV_FLAG_ON
                    # A parallel one-document read serializes the whole Sphinx
                    # environment between the worker and its parent.
                    jobs = SINGLE_JOB
                argv=self.launcher.commands.sphinx_build_argv(self.config,code,quiet=self.quiet,
                    filenames=filenames,tags=RENDER_TAGS,jobs=jobs)
                argv = [*argv, *SHARED_ASSETS_OFF]
                status = None
                edit_published = False
                # The previous version of each source this render reads goes:
                # a failed render may have read it, and a success replaces it.
                rendered = self.rendered_sources[code]
                prior_sources = {name: rendered.pop(name) for name in sources if name in rendered}
                bound = self.startup_sources[code]
                startup_versions = {name: bound.pop(name) for name in sources if name in bound}
                captures = captures or {}
                edited = sources[0] if len(sources) == 1 else None
                old, old_published = prior_sources.get(edited, (None, False))
                if edited in startup_versions:
                    # The first edit since startup: the version this language's
                    # exact startup snapshot holds, read from Git once, observed
                    # (bind_startup_snapshots).
                    try:
                        old = self.snapshots.startup_source(code, edited, startup_versions[edited])
                    except Exception as exc:  # noqa: BLE001 - the page renders natively
                        print(f'MIHR English previous version unavailable for {code} {edited}: {exc}', flush=True)
                new = captures.get(edited)
                render_started_ns = time.time_ns()
                # A cold retry may rediscover sources, but it must prove
                # every requested page before clearing this ticket.
                are_pending_pages_compiled = all(
                    (self.config.source_dir / (doc + RST_SUFFIX)).is_file()
                    and (shard_config.shard_lc_dir / (doc + MO_SUFFIX)).is_file() for doc in pending
                )
                verify_document_state = (self.mihr and not sources and supported_count
                                         and are_pending_pages_compiled)
                prewarmed = deferred is not None and code in self.renderers and (
                    len(pending) == 1 or verify_document_state
                )
                if verify_document_state:
                    env[MIHR_DURABLE_RENDER] = ENV_FLAG_ON
                require_complete = deferred is not None or verify_document_state or bool(sources and pending)
                serves_generations = bool(self.endpoint) and not self.startup_search
                if serves_generations and prewarmed:
                    try:
                        has_verified_delta = verify_document_state and bool(deferred.changes)
                        if not has_verified_delta:
                            raise ValueError('No verified incremental serving delta')
                        serving_call(self.endpoint, ServingOperation.PREPARE, language=code,
                                     key=deferred.token[:3], changes=deferred.changes)
                    except (OSError, RuntimeError, ValueError) as exc:
                        print(f'STAGE6 resident Find requires native recovery: {exc}', flush=True)
                        prewarmed = False
                if prewarmed:
                    try:
                        status = render(self.config, code, argv, env, self.renderers[code].run,
                                        require_complete=True, prewarmed=True)
                    except Exception as exc:
                        print(f'STAGE6 prewarmed renderer fallback for {code}: {exc}', flush=True)
                    if status == SUCCESS_STATUS:
                        if serves_generations:
                            serving_call(self.endpoint, ServingOperation.SETTLE, language=code, key=deferred.token[:3])
                            paired = True
                        print(f'STAGE6 prewarmed render accepted {code}', flush=True)
                awaits_english_edit = status is None and self.english
                is_source_only_edit = source_only and not pending
                can_edit_translation = is_source_only_edit and code in self.edit_renderers
                if awaits_english_edit and not record.is_translated:
                    if code in self.renderers:
                        hold = (partial(serving_call, self.endpoint, ServingOperation.NATIVE_BEGIN, language=code)
                                if serves_generations else None)
                        status = english_edits.publish(self.renderers[code], sources, old, new,
                                                       old_published=old_published, hold=hold, before_ack=before_ack)
                        edit_published = status == SUCCESS_STATUS
                    else:
                        print('MIHR English edit not attempted: no warm English renderer', flush=True)
                elif awaits_english_edit and record.is_translated and not can_edit_translation:
                    print(f'MIHR English edit not attempted for {code}: '
                          f'{"no warm renderer" if is_source_only_edit else "not a source-only batch"}',
                          flush=True)
                elif awaits_english_edit and can_edit_translation:
                    hold = (partial(serving_call, self.endpoint, ServingOperation.NATIVE_BEGIN, language=code)
                            if serves_generations else None)
                    status = english_edits.publish_translation(
                        self.edit_renderers[code], sources, old, new,
                        partial(render, self.config, code, argv, env, require_complete=True, prewarmed=True),
                        shard_config, old_published=old_published, hold=hold)
                    edit_published = status == SUCCESS_STATUS
                if status != SUCCESS_STATUS:
                    if serves_generations:
                        serving_call(self.endpoint, ServingOperation.NATIVE_BEGIN, language=code)
                    self.discard_renderer(code)
                    if self.fast and (record.is_translated or self.english):
                        self.needs_prime.add(code)
                    if prewarmed:
                        env.pop(ENV_TRACKED_DOCUMENTS, None)
                    try:
                        status = render(self.config, code, argv, env, self.run_child,
                                        require_complete=require_complete, filenames=filenames)
                    except ReconciliationError as exc:
                        # A cold environment can learn include ownership on
                        # its first pass. Prove it with one native retry.
                        env.pop(ENV_TRACKED_DOCUMENTS, None)
                        env.pop(TRACKED_ASSET_CHECKSUMS, None)
                        print(f'MIHR retrying native document reconciliation for {code}: {exc}', flush=True)
                        status = render(self.config, code, argv, env, self.run_child,
                                        require_complete=True, filenames=filenames)
                    if status and env.pop(ENV_TRACKED_DOCUMENTS, None) is not None:
                        env.pop(TRACKED_ASSET_CHECKSUMS, None)
                        print(f'STAGE6 reconciling after scoped render failure {code}', flush=True)
                        status = render(self.config, code, argv, env, self.run_child,
                                        require_complete=require_complete, filenames=filenames)
                if status: raise RuntimeError(f'Sphinx {code} exited {status}')
                if self.english:
                    for name in sources:
                        capture = captures.get(name)
                        if self._is_rendered_capture(capture, name, render_started_ns):
                            rendered[name] = (capture, edit_published)
                needs_environment_baseline = self.config.environment_git and not self.startup_search and not paired
                if needs_environment_baseline:
                    if edit_published:
                        self.baseline_due[code] = time.monotonic() + english_edits.BASELINE_DELAY_SECONDS
                    elif code not in self.renderers:
                        self.baseline_due.pop(code, None)
                        environment_authority.bootstrap(self.config, code, self.environment_shards.get(code),
                                                        startup=self.startup_search)
                print(f'STAGE6 render acknowledged {code}', flush=True)
                if serves_generations and not record.is_translated:
                    serving_call(self.endpoint, ServingOperation.NATIVE_COMMIT, language=code)
            elif self.endpoint and not self.startup_search:
                # A formatting-only PO rewrite has no visible generation.
                # If Find semantics changed without an MO mutation, pair
                # the native Find refresh with the unchanged page set.
                after, _ = read_previous(receipt_path(shard_config), code)
                is_find_unchanged = bool(previous_search) and previous_search == (after or {}).get(SEARCH_FINGERPRINT)
                if is_find_unchanged:
                    return None
                serving_call(self.endpoint, ServingOperation.NATIVE_BEGIN, language=code)
            if deferred is not None:
                # Only suppress identical notifications after rendering
                # succeeded and the generation is ready for maintenance.
                self.completed_po_inputs[code] = deferred.input_signature
            index = record.output_dir / SEARCH_INDEX_FILENAME
            needs_find_update = (po or bool(sources) or startup or not index.is_file()
                                 or (bool(self.endpoint) and not self.startup_search))
            # Checked again after the render, as before: a PO created or removed
            # during the render decides the Find update.
            has_catalogue_now = record.is_translated and record.po_path.is_file()
            if has_catalogue_now and needs_find_update:
                return SearchUpdate(None if startup else tuple(sources), deferred, paired)
        return None

    @contextlib.contextmanager
    def _forgetting_changed_sources(self, code):
        """On leaving a render of *code*, success or failure: drop each previous version whose file changed.

        Review of 97957bdf2, B1: a native render reads every out-of-date page,
        not only the batch's sources, so a page saved while another batch
        renders can be read at its new bytes while its own event still waits.
        Its entry would then name bytes older than the cached doctree, and
        ``publish_edit`` cannot tell (the read time is later than both).
        Sphinx reads a page again only after its file changed, and any
        write changes the file's identity (its change time cannot be set
        back), so an entry whose file still has the capture's identity was
        not read as other bytes. One ``lstat`` per entry.

        Only *code*'s entries: a language's environment is read and written
        only by its own ``build``, which keeps the per-language thread rule
        of ``rendered_sources``. The startup bindings (``startup_sources``,
        CP8 C4e) are dropped by the same rule: a page whose file no longer has
        its startup version may have been read as other bytes.
        """
        try:
            yield
        finally:
            rendered, bound = self.rendered_sources[code], self.startup_sources[code]
            versions = {name: capture.signature for name, (capture, _) in rendered.items()} | bound
            for name, version in versions.items():
                try:
                    is_unchanged = catalogue_capture.signature(self.config.source_dir / name) == version
                except (OSError, ValueError):
                    is_unchanged = False
                if not is_unchanged:
                    rendered.pop(name, None)
                    bound.pop(name, None)

    def _is_rendered_capture(self, capture, name, render_started_ns) -> bool:
        """Whether a successful render read *capture* of source *name*: its new previous version.

        The capture was taken before the render started, is not racy (a
        later save in the same tick would keep its identity), and the file
        still has its identity after the render (verify-after, ENGLISH-RST
        §6a).
        """
        if capture is None or capture.read_ns > render_started_ns or capture.racy():
            return False
        try:
            return catalogue_capture.signature(self.config.source_dir / name) == capture.signature
        except (OSError, ValueError):
            return False

    @staticmethod
    def _are_pages_compiled(record, shard_config, sources):
        """Every RST source has its doctree and its compiled catalogue shard."""
        return all(
            (record.doctree_dir / (name.removesuffix(RST_SUFFIX) + DOCTREE_SUFFIX)).is_file()
            and (shard_config.shard_lc_dir / (name.removesuffix(RST_SUFFIX) + MO_SUFFIX)).is_file()
            for name in sources if name.endswith(RST_SUFFIX)
        )

    def publish_search(self, code, update):
        from translations.compiler_receipt import input_signature

        po_path = self.config.for_language(code).po_path
        signature = input_signature(po_path) if self.fast else None
        if update.cache is not None:
            if not update.cache.persist():
                return False
            print(f'STAGE6 deferred cache installed {code} {update.cache.generation}', flush=True)
        if update.resident:
            return True
        sources = update.source_events
        env = self.launcher.commands.child_environment(self.config, code, source_events=sources or ())
        argv = [*self.launcher.commands.index_builder_argv(self.config, code), "--compiled"]
        lacks_source_events = bool(sources) and self.launcher.commands.ENV_SOURCE_EVENTS not in env
        if sources is None or lacks_source_events:
            argv.append("--reconcile-headings")
        if self.fast and not self.startup_search and self.endpoint is None:
            env[BuildSwitchEnv.LIVEHTML_BACKGROUND_SEARCH.value] = ENV_FLAG_ON
        index_status = self.run_child(argv, env, check=False)
        if index_status:
            is_superseded = self.fast and input_signature(po_path) != signature
            if is_superseded:
                return False
            raise RuntimeError(f'Search index failed: {code}')
        if self.endpoint and not self.startup_search:
            if not verified_search_seed(self.config, code):
                raise RuntimeError('Native Find output does not match its compiler receipt')
            if update.source_versions:
                SourceInventory(self.config.source_dir, {}).verify(update.source_versions)
            serving_call(self.endpoint, ServingOperation.NATIVE_COMMIT, language=code)
        return True

def run_live(args,config,launcher):
    """Run the live coordinator for a ``livehtml``/``liveall`` command, or stop it.

    :param args: the launcher's parsed arguments (``args.command`` is a ``LauncherCommand``).
    :param config: the multi-language build configuration.
    :param launcher: the launcher module (project root, language selection, child runner).
    :returns: the process exit status (``request_stop``'s result for ``stop``).
    :raises ValueError: when the configuration cannot run a managed live session
        (not the HTML builder, ``no_touch_rst`` off, destructive server options,
        or private environment Git without managed LiveHTML), or when a feature
        lacks the one it needs: authoritative environment Git and synchronized
        Find need managed MIHR (``BF_LIVEHTML_MIHR``); live DOM updates and
        incremental compiler recovery need synchronized Find; managed MIHR
        refuses a linked compiler shard directory or shard file
        (:data:`LINKED_SHARD_REFUSAL`).
    """
    repo=launcher.PROJECT_ROOT.resolve()
    if args.command==LauncherCommand.STOP: return request_stop(repo, config.build_root)
    codes=language_codes([launcher.single_language(args,config)] if args.command==LauncherCommand.LIVEHTML else config.language_codes)
    if config.builder!=HTML_BUILDER_NAME: raise ValueError('Managed resources require the HTML builder')
    if not config.translation.no_touch_rst:
        raise ValueError('Stage 6 requires no_touch_rst (i18n shard invalidation), to avoid translation feedback events')
    # Do not accept extra server flags that could kill unrelated listeners.
    if any(x in DESTRUCTIVE_SERVER_OPTIONS for x in config.server.extra_serve_opts):
        raise ValueError('Destructive server options not allowed in live coordinator')
    options = ManagedBuildOptions.from_environment(os.environ)
    if config.environment_git and not options.managed:
        raise ValueError('Private environment Git requires managed LiveHTML')
    mihr = options.managed and os.environ.get(ENV_LIVEHTML_MIHR) == ENV_FLAG_ON
    fast = options.managed and (mihr or options.fast)
    english = english_edits.enabled(os.environ, mihr=mihr, fast=fast)
    if config.environment_git_authoritative and not mihr:
        raise ValueError('Authoritative environment Git requires managed MIHR')
    synchronized = os.environ.get(ENV_MIHR_SYNC_FIND) == ENV_FLAG_ON
    dom = os.environ.get(ENV_MIHR_DOM) == ENV_FLAG_ON
    if dom and not synchronized:
        raise ValueError('Live DOM updates require synchronized Find')
    if synchronized and not mihr:
        raise ValueError('Synchronized Find requires managed MIHR')
    has_incremental_recovery = os.environ.get(ENV_INCREMENTAL_RECOVERY) == ENV_FLAG_ON
    if has_incremental_recovery and not synchronized:
        raise ValueError('Incremental compiler recovery requires synchronized Find')
    if mihr:
        # A durable MIHR render proves each MO shard by its unlinked path
        # (compiler_receipt.pending_mo, mihr_multi_proof). A linked shard is
        # never proven, so every save of its documents would render natively:
        # refuse the layout once here, a linked directory or a link inside it
        # (a planted link the compiler never rewrites while the shard's bytes
        # stay the same).
        for code in codes:
            record = config.for_language(code)
            if not record.is_translated:
                continue
            shards = record.shard_lc_dir
            is_linked_directory = shards.resolve() != shards
            linked = shards if is_linked_directory else next(
                (path for path in shards.rglob('*') if path.is_symlink()), None)
            has_linked_shards = linked is not None
            if has_linked_shards:
                raise ValueError(f'{LINKED_SHARD_REFUSAL}: {linked}')
    root = marked_root(repo, config.build_root)
    with lock(root/SESSION_LOCK, nonblocking=True) as descriptor, contextlib.ExitStack() as serving_stack:
        # Let active writers and HTTP readers drain before another session or
        # one-shot build can open this root after an abrupt watcher exit.
        descriptors = (descriptor,) if synchronized else ()
        run_child = partial(launcher.run, pass_fds=descriptors) if synchronized else launcher.run
        endpoint = None
        if synchronized:
            socket_dir = serving_stack.enter_context(
                TemporaryDirectory(prefix=SERVING_SOCKET_PREFIX, dir=SERVING_SOCKET_PARENT))
            endpoint = str(Path(socket_dir) / SERVING_SOCKET_NAME)
        control=root/CONTROL
        if control.is_symlink(): raise ValueError('Linked control directory')
        control.mkdir(exist_ok=True)
        stop=control/STOP_REQUEST; stop.unlink(missing_ok=True)
        stable=root/STABLE
        if stable.is_symlink(): raise ValueError('Linked stable layout marker')
        if not stable.exists(): stable.touch()
        roots=package_roots()
        routing=Routing(repo,codes,roots,build_root=root)
        def prepare():
            return prepare_actual(repo,codes,roots=roots,values={c:config.sphinx_values(c) for c in codes},
                                  build_root=root)
        from translations.fragment_owners import read as read_includes
        from translations.smart_mo_compile import ShardRunConfig

        # Each translated language's run configuration, built once for its
        # environment Git upkeep (environment_authority.bootstrap/compact);
        # English has no receipt, so no pins.
        environment_shards = {code: ShardRunConfig.from_build_config(config, code) for code in codes
                              if config.for_language(code).is_translated}
        compaction = {'thread': None}

        def compact_environment_git_in_background():
            """Start compaction off the coordinator thread; at most one run at a time.

            Measured (CP-2 back-to-back lanes): run synchronously after a batch,
            compaction of both stores (~240 ms) delayed the next save by up to
            ~430 ms. In this thread the next save's compile, render and Git
            commit proceed: the pack merge runs beside writers
            (``environment_authority.compact``).
            """
            running = compaction['thread']
            if running is not None and running.is_alive():
                return
            def run():
                try:
                    environment_authority.compact(config, environment_shards)
                except Exception as exc:  # noqa: BLE001 - upkeep never fails serving
                    print(f'LiveHTML environment Git compaction failed: {exc}', flush=True)
            compaction['thread'] = threading.Thread(target=run, name='environment-git-compaction', daemon=True)
            compaction['thread'].start()

        def refresh_checksums():
            from resources.managed_sphinx_hook import published_stylesheet_checksums

            with lock(root/LOCK_FILENAME, shared=True):
                for code in codes:
                    try:
                        values = published_stylesheet_checksums(config.for_language(code).output_dir)
                        payload = json.dumps(values, separators=COMPACT_JSON_SEPARATORS)
                    except (OSError, ValueError, TypeError):
                        payload = ''
                    fits_environment = bool(payload) and len(payload) < MAX_CHECKSUM_PAYLOAD
                    if fits_environment:
                        asset_checksums[code] = payload
                    else:
                        asset_checksums.pop(code, None)

        # One private MIHR repository per installation, one handle per
        # session: the snapshots record each language's inputs and give the
        # previous version of a page's first English edit (CP8 C4e).
        snapshots = (LiveSnapshots(config, MihrRepository(config.path_for_private_git_livehtml, config.project_root))
                     if config.environment_git else None)
        renders = LanguageRenders(config=config, launcher=launcher, codes=codes, root=root, endpoint=endpoint,
                                  run_child=run_child, descriptors=descriptors, fast=fast, mihr=mihr,
                                  english=english, quiet=args.quiet,
                                  read_includes=read_includes, environment_shards=environment_shards,
                                  snapshots=snapshots)
        invalidate_warm, prime = renders.invalidate_warm, renders.prime
        build, publish_search = renders.build, renders.publish_search
        compiled_includes, asset_checksums = renders.compiled_includes, renders.asset_checksums
        needs_prime, baseline_due = renders.needs_prime, renders.baseline_due
        server=None
        coordinator = None
        startup_snapshots = {}
        # A due baseline is refreshed at shutdown only after a clean exit, never
        # from an environment a failed or interrupted batch may have left.
        clean_exit = False
        in_batch = False
        try:
            # Watch before initial work to avoid missing edits during startup.
            # Opted-in builds poll the native batch more frequently. The
            # normal debounce limit still applies to a burst of notifications.
            with EventStream(routing, step=FAST_WATCH_STEP_MS if fast else WATCH_STEP_MS) as events:
                import incremental_build.warm_start as warm
                if snapshots is not None:
                    # Capture the exact startup inputs before anything renders
                    # (and before warm.inputs takes the source versions).
                    startup_snapshots = snapshots.begin(codes)
                source_links = set()
                source_signatures = {}
                source = warm.inputs(config, codes, roots, source_links=source_links,
                                     source_signatures=source_signatures)
                verified = (root / GEOMETRY).is_file() and warm.matches(config, codes, source)
                if verified and endpoint:
                    verified = all(verified_search_seed(config, code) for code in codes)
                launcher.announce(config,write=True)
                if verified:
                    current = decode_geometry(_read_geometry(root))
                    includes = read_includes(config.for_language(DEFAULT_LANGUAGE).doctree_dir)
                    compiled_includes.update(dict.fromkeys(codes, includes))
                    print('STAGE6 startup verified; build stages skipped', flush=True)
                else:
                    report=prepare()
                    if not _is_valid_resource_report(report, codes): raise RuntimeError('Invalid startup resource receipt')
                    print('STAGE6 startup resources '+json.dumps(report,sort_keys=True),flush=True)
                    current, docs, geometry = startup_geometry(repo, root, codes)
                    search_updates = {}
                    for code in codes:
                        update = build(code, sorted(docs[code]) or None, po=False)
                        has_stale_find = (update is None and endpoint and config.for_language(code).is_translated
                                          and not verified_search_seed(config, code))
                        if has_stale_find:
                            # Targeted startup rendering can leave a stale disk Find index.
                            update = SearchUpdate(None)
                        if update is not None:
                            search_updates[code] = update
                    for code, update in search_updates.items():
                        publish_search(code, update)
                    save_manifest(root / GEOMETRY, *geometry)
                    final_links = set()
                    is_source_stable = (source is not None
                                        and warm.inputs(config, codes, roots, source_links=final_links) == source)
                    if is_source_stable:
                        warm.store(config, codes, source)
                        verified = warm.matches(config, codes, source)
                        source_links = final_links
                # A PO save can supersede index construction during startup, and
                # a killed session leaves documents pending. Finish recovery
                # before binding HTTP: synchronized serving also needs a verified
                # Find baseline; without it, no document may still await rendering.
                settled = (lambda code: verified_search_seed(config, code)) if endpoint else (
                    lambda code: render_settled(config, code))
                for code in codes:
                    for _ in range(STARTUP_SETTLE_ATTEMPTS):
                        if settled(code):
                            break
                        verified = False
                        update = build(code, None, po=False)
                        if update is not None:
                            publish_search(code, update)
                    if not settled(code):
                        raise RuntimeError(f'Cannot settle the startup generation for {code}')
                if config.environment_git:
                    bootstrap_startup_environments(config, codes, environment_shards, source, roots,
                                                   startup=renders.startup_search)
                    # The startup generation is visible: record it durably.
                    snapshots.published(startup_snapshots, codes, startup=True)
                renders.startup_search = False
                if fast:
                    if verified and not source_links:
                        refresh_checksums()
                    for code in codes:
                        if config.for_language(code).is_translated:
                            prime(code)
                    print('STAGE6 opted-in fast translation path ready', flush=True)
                is_trusted_inventory = verified and not source_links
                inventory = SourceInventory(config.source_dir, source_signatures) if is_trusted_inventory else None
                if english and inventory is not None:
                    population_started = time.perf_counter()
                    if snapshots is not None:
                        bound = renders.bind_startup_snapshots(inventory)
                        print(f'STAGE6 MIHR startup records decided: exact {",".join(bound) or "none"} of '
                              f'{len(codes)} languages, '
                              f'{(time.perf_counter() - population_started) * MS_PER_SECOND:.0f} ms', flush=True)
                    else:
                        observed = renders.observe_english_sources(inventory)
                        print(f'STAGE6 English sources observed: {observed} pages, '
                              f'{(time.perf_counter() - population_started) * MS_PER_SECOND:.0f} ms', flush=True)
                compacts_environment_git = config.environment_git
                coordinator = Coordinator(routing, prepare, build, initial_images=current,
                                          source_inventory=inventory,
                                          browser_endpoint=endpoint if dom else None,
                                          publish_search=publish_search, background_search=fast and not synchronized,
                                          invalidate_warm=invalidate_warm if fast else None,
                                          track_documents=options.managed and is_trusted_inventory,
                                          refresh_checksums=refresh_checksums if fast and is_trusted_inventory else None,
                                          after_batch=compact_environment_git_in_background if compacts_environment_git
                                          else None,
                                          snapshots=snapshots)
                # Existing HTTP implementation, without its competing PO watcher.
                argv=launcher.commands.serve_argv(config,no_search_html_rebuild=True)
                argv = [*argv, ServeOption.EXTERNAL_WATCH.value]
                if endpoint:
                    if not all(verified_search_seed(config, code) for code in codes):
                        raise RuntimeError('Managed outputs changed while preparing the serving baseline')
                    argv.extend((ServeOption.SERVING_SOCKET.value, endpoint,
                                 ServeOption.SERVING_OWNER.value, str(os.getpid())))
                server = (launcher.spawn(argv, dict(os.environ), pass_fds=descriptors) if endpoint
                          else launcher.spawn(argv, dict(os.environ)))
                if endpoint:
                    deadline = time.monotonic() + SERVING_READY_TIMEOUT_SECONDS
                    while True:
                        has_given_up = server.poll() is not None or time.monotonic() > deadline
                        if has_given_up:
                            raise RuntimeError('HTTP resident Find did not initialize')
                        try:
                            if serving_call(endpoint, ServingOperation.READY):
                                break
                        except (FileNotFoundError, ConnectionRefusedError):
                            time.sleep(SERVING_READY_RETRY_SECONDS)
                while True:
                    if server.poll() is not None: raise RuntimeError(f'HTTP server exited {server.returncode}')
                    active = coordinator.maintenance is not None and coordinator.maintenance.active is not None
                    # A renderer to prime waits for a quarter-second gap, not a
                    # whole idle second: saves a second apart must find it warm
                    # (english-run31). It starts in the background (ENGLISH-RST
                    # §6h-2d); since CP8 C4d it no longer reads the sources, the
                    # previous versions stay in ``rendered_sources``. The gap is
                    # kept until it is measured (C5, owner decision Q5).
                    wait = (MAINTENANCE_POLL_SECONDS if active
                            else PRIME_GAP_SECONDS if needs_prime else IDLE_POLL_SECONDS)
                    try: batch=events.get(timeout=wait)
                    except queue.Empty:
                        coordinator.poll_maintenance()
                        has_waiting_work = bool(coordinator.pending_search or coordinator.pending_po
                                                or any(coordinator.pending_sources.values()))
                        if needs_prime and not has_waiting_work:
                            for code in sorted(needs_prime):
                                prime(code)
                        for code in english_edits.due_baselines(
                                baseline_due, time.monotonic(),
                                idle=not (active or has_waiting_work)):
                            environment_authority.bootstrap(config, code, environment_shards.get(code),
                                                            startup=renders.startup_search)
                        continue  # process-health check, no filesystem I/O
                    except RuntimeError:
                        # A failed watcher cannot certify the workspace. The
                        # next session must reconcile before using tracked input.
                        (root / warm.RECEIPT).unlink(missing_ok=True)
                        raise
                    in_batch = True
                    if not coordinator.process(batch): break
                    in_batch = False
                print('STAGE6 counters '+json.dumps(coordinator.counters),flush=True)
                clean_exit = True
        except KeyboardInterrupt:
            clean_exit = not in_batch
        finally:
            try:
                if coordinator is not None:
                    coordinator.close()
                for code in english_edits.shutdown_baselines(baseline_due, clean=clean_exit):
                    # Reports its own failure.
                    environment_authority.bootstrap(config, code, environment_shards.get(code),
                                                    startup=renders.startup_search)
                if snapshots is not None:
                    snapshots.abandon(startup_snapshots)  # startup never became visible
                    snapshots.close()
            finally:
                try:
                    invalidate_warm()
                finally:
                    if server is not None:
                        launcher.terminate_all([server])
                    stop.unlink(missing_ok=True)
                    try:
                        control.rmdir()
                    except OSError:
                        pass
        return 0
