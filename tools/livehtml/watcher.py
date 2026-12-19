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
import fcntl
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
from common.build_commands import ENV_RECONCILE_SHARD_SOURCES, ENV_TRACKED_DOCUMENTS
from common.build_config import ManagedBuildOptions, project_layout
from common.constants import (
    ENV_ENVIRONMENT_GIT_COMPACT,
    ENV_INCREMENTAL_RECOVERY, ENV_LIVEHTML_MIHR, ENV_MIHR_DOM, ENV_MIHR_SYNC_FIND, ENV_PARALLEL_LANGUAGES, ENV_SERVING_SOCKET,
    mihr_document_limit,
)
from livehtml import english_edits
from livehtml.serving import render_settled, serving_call, verified_search_seed
from translations.mihr_reconciliation import MIHR_DURABLE_RENDER, ReconciliationError, multidoc_enabled
from livehtml.source_snapshots import LiveSnapshots
from resources.prepared_tree import ROOT, MARKER, managed_root, override_inventory, refresh_shared_images, refresh_shared_static
from resources.images import inventory, signature
from resources.generated_assets import language_codes
from resources.static_assets import package_roots
from resources.legacy_preparation import load_manifest, save_manifest
from resources.sphinx_static_assets import prepare_actual
from livehtml.sphinx_documents import REFS
from livehtml.reload_response import RELOAD
from livehtml.source_inventory import SourceInventory

LIVE = {'livehtml','liveall','stop'}
CONTROL = '.stage6-control'
STABLE = '.stable-image-links-v1'
GEOMETRY = '.stage6-image-geometry.json'
IMAGES = {'.png','.jpg','.jpeg','.gif','.svg','.svgz','.webp','.avif','.bmp','.tif','.tiff','.ico'}
# Idle gap after which warm renderers discarded by a batch are primed again.
PRIME_GAP_SECONDS = 0.25


def below(path, parent):
    try: return path.relative_to(parent)
    except ValueError: return None


def marked_root(repo, build_root=None):
    root = managed_root(repo, build_root)
    if not root.exists():
        root.mkdir(parents=True); (root/MARKER).touch()  # nested only in test mode (managed_root)
    return root


@contextlib.contextmanager
def lock(path, *, shared=False, nonblocking=False):
    fd = os.open(path, os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd,'a') as file:
        try: fcntl.flock(file, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | (fcntl.LOCK_NB if nonblocking else 0))
        except BlockingIOError as exc: raise RuntimeError('Another integrated build/live session is active') from exc
        yield file.fileno()


@contextlib.contextmanager
def _locked_session(repo, build_root):
    root = marked_root(repo, build_root)
    with lock(root/'.stage6-session.lock', nonblocking=True) as descriptor:
        yield root, descriptor


@contextlib.contextmanager
def session(repo, build_root=None):
    with _locked_session(repo, build_root) as (root, _):
        yield root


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
        self.static_roots = [repo/'build_files/theme', *roots]
        self.config_roots = [p.parent for p in roots]
        spec = importlib.util.find_spec('sphinx')
        if spec and spec.origin: self.config_roots.append(Path(spec.origin).resolve().parent/'locale')
        for c in codes:
            self.image_roots.update({self.locale/c/'images':c, self.locale/c/'_images':c})
            self.static_roots.append(self.locale/c/'_static')
        self.build_root = repo / ROOT if build_root is None else build_root
        self.control = self.build_root / CONTROL
        candidates = {p for p in (self.source,self.locale,repo/'build_files',repo/'tools',self.control,*self.config_roots,*roots) if p.is_dir()}
        self.watch_roots = sorted(p for p in candidates if not any(q!=p and below(p,q) is not None for q in candidates))

    def route(self, paths, *, modifications=()):
        b = Batch()
        for p in paths:
            p = Path(p)
            if p == self.control/'stop':
                if p.exists(): b.stop = True
                continue
            if any(x.startswith('.') or x=='__pycache__' for x in p.parts):
                # Absolute paths may include a hidden ancestor; source relative
                # names are checked separately by the OS filter.
                rel=below(p,self.repo)
                if rel is not None and any(x.startswith('.') or x=='__pycache__' for x in rel.parts): continue
            if any(below(p,r) is not None or (not p.suffix and below(r,p) is not None) for r in self.image_roots):
                b.resources.add(p); continue
            if any(below(p,r) is not None or (not p.suffix and below(r,p) is not None) for r in self.static_roots):
                b.resources.add(p)
                if p.suffix in {'.py','.html','.xml','.jinja'} or p.name.endswith('_t'):
                    b.configuration=True
                    if p.suffix in {'.py','.html'}: b.documents.update(self.codes)
                continue
            if any(below(p,r) is not None for r in self.config_roots):
                if p.suffix in {'.py','.html','.xml','.jinja','.js','.mo'} or p.name.endswith('_t'):
                    b.configuration=True; b.resources.add(p)
                    if p.suffix in {'.py','.html'}: b.documents.update(self.codes)
                continue
            rel = below(p,self.repo)
            if rel is None: continue
            parts=rel.parts
            # Source and catalogue names are relative to the layout's roots
            # (manual/ and locale/, or the Reduced Manual's test roots).
            source = below(p, self.source)
            locale = below(p, self.locale)
            if locale is not None and len(locale.parts)>=2 and locale.parts[0] in self.codes and p.suffix=='.po':
                if locale.parts[1:] == ('LC_MESSAGES', 'sphinx.po'):
                    b.resources.add(p)
                    b.documents.add(locale.parts[0])
                else:
                    b.po.add(locale.parts[0])
                continue
            if source is not None and source.parts and p.suffix in {'.rst','.txt','.inc','.frag'}:
                b.sources.add(source.as_posix()); continue
            if p in {self.source, self.locale} or parts in {('build_files',), ('tools',)}:
                b.configuration = True
                b.resources.add(p)
                b.documents.update(self.codes)
                continue
            if source is not None and source.parts and p not in modifications and (
                p.is_dir() or (not p.suffix and not p.exists())
            ):
                b.sources.add(source.as_posix() + '/')
                continue
            if ((source is not None and source.parts) or (parts and parts[0] in {'tools','build_files'})) \
                    and p.suffix in {'.py','.jinja','.html','.xml','.rst','.txt','.inc'}:
                b.configuration=True; b.resources.add(p); b.documents.update(self.codes)
                continue
            if source is not None and source.parts:
                # Includes and literalincludes can reference arbitrary suffixes.
                b.sources.add(source.as_posix())
        return b


def image_size(path):
    """Dimension-affecting metadata; unknown formats conservatively invalidate."""
    if not path.is_file(): return ('missing',)
    try:
        if path.suffix.lower() in {'.svg','.svgz'}:
            import gzip
            with (gzip.open(path,'rb') if path.suffix.lower()=='.svgz' else path.open('rb')) as f:
                root = next(ET.iterparse(f,events=('start',)))[1]
            return ('svg', *(root.attrib.get(k) for k in ('width','height','viewBox','preserveAspectRatio')))
        from PIL import Image
        with Image.open(path) as im:
            dpi = im.info.get('dpi')
            if dpi is not None:
                dpi = tuple(map(float, dpi))
                if not all(map(isfinite, dpi)):
                    return None
            return ('raster', im.size, dpi, im.getexif().get(274))
    except (OSError, ValueError, TypeError, ZeroDivisionError, SyntaxError, StopIteration, ImportError, ET.ParseError):
        return None


def freeze(value):
    return tuple(freeze(x) for x in value) if isinstance(value,list) else value


def geometry_paths(repo, root, codes):
    result={(None,n):root/'shared/_images'/n for n in load_manifest(root/'.images.json')}
    for code in codes:
        result.update({(code,n):p for n,p in override_inventory(repo,code,'_images').items()})
    return result


def geometry_key(owner,name):
    return (owner or '')+'/'+name


def decode_geometry(record):
    return {(owner or None,n):freeze(v['geometry']) for k,v in record.items() for owner,n in [k.split('/',1)]}


def _render_size(path, geometry):
    if geometry and geometry[0] == 'raster':
        return geometry[1]
    from sphinx.util.images import get_image_size
    return get_image_size(path)


def _read_geometry(root):
    try:
        records = load_manifest(root / GEOMETRY)
    except (json.JSONDecodeError, UnicodeError):
        return {}
    if not isinstance(records, dict) or any(
        '/' not in key or not isinstance(value, dict) or 'geometry' not in value
        or (value['geometry'] is not None and not isinstance(value['geometry'], list))
        for key, value in records.items()
    ):
        return {}
    return records


def geometry_snapshot(repo, root, codes):
    old = _read_geometry(root)
    new = {key: value for key, value in old.items()
           if (owner := key.split('/', 1)[0]) and owner not in codes}
    for (owner,name),path in geometry_paths(repo,root,codes).items():
        key=geometry_key(owner,name); sig=signature(path)
        previous = old.get(key, {})
        if previous.get('signature') == sig:
            geometry = previous['geometry']
            if 'render_size' in previous:
                new[key] = previous
                continue
        else:
            geometry = image_size(path)
        new[key] = {'signature': sig, 'geometry': geometry,
                    'render_size': _render_size(path, geometry)}
    return old, new


def image_state(repo, root, codes, *, persist=False):
    """Reuse saved headers by stat identity; no byte reads on warm startup."""
    old, new = geometry_snapshot(repo, root, codes)
    if persist: save_manifest(root/GEOMETRY,old,json.loads(json.dumps(new)))
    return decode_geometry(new)


def startup_geometry(repo, root, codes):
    old, new = geometry_snapshot(repo, root, codes)
    previous, current = decode_geometry(old), decode_geometry(new)
    changes = {key: current.get(key, ('missing',)) for key in previous.keys() | current.keys()
               if previous.get(key, ('missing',)) != current.get(key, ('missing',))}
    removed = {key for key, value in changes.items() if value == ('missing',)}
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
            if p.is_dir() or p.suffix.lower() not in IMAGES:
                wanted.update((c,n) for c,n in images if c==code)
            else: wanted.add((code,p.name))
    if not wanted: return
    for owner,name in wanted:
        key=geometry_key(owner,name)
        if owner is None: path=root/'shared/_images'/name
        else: path=next((router.locale/owner/k/name for k in ('_images','images') if (router.locale/owner/k/name).is_file()),None)
        if path is None or not path.is_file(): new.pop(key,None)
        else:
            geom=images.get((owner,name))
            # Unknown metadata is not treated as equivalent.
            new[key]={'signature':signature(path),'geometry':geom,
                      'render_size': _render_size(path, geom)}
    save_manifest(root/GEOMETRY,old,json.loads(json.dumps(new)))


def image_delta(router, paths, previous, *, published_images=None):
    """Read changed image headers only; expand directory events conservatively."""
    changes={}; removed=set()
    for src,code in router.image_roots.items():
        relevant=[p for p in paths if below(p,src) is not None or (not p.suffix and below(src,p) is not None)]
        if not relevant: continue
        if any(p.is_dir() or p.suffix.lower() not in IMAGES for p in relevant):
            current=inventory(src,flatten=code is None)
            names=set(current)|{n for c,n in previous if c==code}
        else:
            current={p.name:p for p in relevant if p.is_file()}; names={p.name for p in relevant}
        for n in names:
            if code is not None:
                # Respect both accepted alias directories on removal/rename.
                candidates=[router.locale/code/k/n for k in ('_images','images')]
                p=next((p for p in candidates if p.is_file()),None)
            elif published_images is not None:
                p = published_images / n
            else: p=current.get(n)
            before=previous.get((code,n),('missing',)); after=image_size(p) if p is not None else ('missing',)
            if before!=after or after is None:
                changes[(code,n)]=after
            if after==('missing',): removed.add((code,n))
    return changes,removed


def affected_documents(root, codes, changes, removed, previous=None):
    previous = previous or {}
    current = {**previous, **changes}
    missing = ('missing',)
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
            if old!=new or new is None:
                result[code].update(refs.get(name,()))
    return result


class EventStream:
    """Coalesce native watcher events while a build owns the coordinator."""
    MAX_PENDING_PATHS = 32_768

    def __init__(self, router, *, debounce=300, step=50):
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
                return p == self.router.control/'stop' or (
                    filt(change, path) and not any(x.startswith('.actual-static-') for x in p.parts)
                )

            for events in watch(*self.router.watch_roots, watch_filter=accept,
                                debounce=self.debounce, step=self.step, stop_event=self.stop,
                                rust_timeout=1000, yield_on_timeout=True, force_polling=False,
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
        if not self.ready.wait(10):
            self.stop.set()
            self.thread.join(3)
            raise RuntimeError('Native watcher startup timed out')
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join(5)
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
        self.counters=dict(batches=0,resource_calls=0,document_calls=0,failed_batches=0)

    def poll_maintenance(self, *, retry=False):
        if self.maintenance is None:
            return
        for error in self.maintenance.step(retry=retry):
            self.counters['failed_batches'] += 1
            print(f'STAGE6 failed batch; retained for next source event: {error}', flush=True)
        if (self.batch_open and not self.pending_search and not self.pending
                and not self.pending_full and not self.pending_po and not self.pending_geometry
                and not any(self.pending_documents.values()) and not any(self.pending_sources.values())):
            self.batch_open = False
            print('STAGE6 batch complete', flush=True)

    def close(self):
        if self.maintenance is None:
            return
        try:
            while self.maintenance.active is not None:
                for error in self.maintenance.barrier():
                    self.counters['failed_batches'] += 1
                    print(f'STAGE6 failed batch; retained for next source event: {error}', flush=True)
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
            self.track_documents = False
            raise

    def commit_sources(self):
        if self.source_inventory is not None:
            self.source_inventory.commit(self.source_updates)
        self.source_updates.clear()

    def process(self, paths, *, modifications=()):
        retrying = bool(self.pending or self.pending_full or self.pending_po
                        or any(self.pending_sources.values()) or any(self.pending_documents.values()))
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
        if typed and self.source_inventory is not None and b.sources:
            try:
                structural = {name for name in b.sources if self.router.source / name not in modifications}
                b.sources, updates = self.source_inventory.classify(b.sources, self.source_updates, structural)
            except (OSError, ValueError) as exc:
                print(f'STAGE6 using native Sphinx discovery: source inventory uncertain ({exc})', flush=True)
                self.source_inventory = None
                self.source_updates.clear()
                self.track_documents = False
            else:
                self.source_updates.update(updates)
                exact_sources = True
        if self.track_documents and any(
            name.endswith('/') or (self.router.source/name).is_symlink() for name in b.sources
        ):
            # A moved tree or linked source may have unwatched dependencies.
            # Restart verification establishes a new trusted inventory.
            self.track_documents = False
        if not (b.resources or b.documents or b.sources or b.po or b.configuration or self.pending_full
                or any(self.pending_documents.values()) or any(self.pending_sources.values())
                or self.pending_po or self.pending_geometry or self.pending_search or self.pending_resource_reload):
            self.pending.clear()
            self.pending_events.clear()
            self.commit_sources()
            return True
        self.counters['batches']+=1
        if not self.batch_open:
            self.batch_open = True
            print('STAGE6 batch started', flush=True)
        snapshot_handles = {}
        try:
            if b.resources or b.documents or b.sources or b.configuration:
                if self.maintenance is not None:
                    for error in self.maintenance.barrier():
                        self.counters['failed_batches'] += 1
                        print(f'STAGE6 failed batch; retained for next source event: {error}', flush=True)
                if self.invalidate_warm is not None:
                    # One edited page keeps the warm English renderer: it
                    # checks its own captured source, dependencies and inputs.
                    self.invalidate_warm(one_source=not (b.resources or b.documents or b.configuration)
                                         and len(b.sources) == 1)
            if b.resources:
                self.counters['resource_calls']+=1
                scoped_resources = not retrying and not b.configuration and b.resources.issubset(modifications)
                new_resource_versions = {}
                if self.browser_endpoint is not None and self.reload is None:
                    # Keep conservative reset intent if the resource copy succeeds
                    # and a later verification or document publication fails.
                    prior_resource_versions = self.pending_resource_reload.copy()
                    new_resource_versions = serving_call(
                        self.browser_endpoint, 'resource_versions', languages=sorted(self.router.codes))
                    locale = self.router.locale
                    relatives = [below(path, locale) for path in b.resources]
                    possible = new_resource_versions.keys()
                    if scoped_resources and all(
                        path is not None and path.parts and path.parts[0] in possible for path in relatives
                    ):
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
                                                 published_images=self.root/'shared'/'_images')
                if report['producer']!='en' or report['sphinx_build_calls']!=0 or report['languages']!=list(self.router.codes):
                    raise RuntimeError('Invalid resource preparation receipt')
                print('STAGE6 resources '+json.dumps(report,sort_keys=True),flush=True)
                if self.refresh_checksums is not None and any(p.suffix.lower() not in IMAGES for p in b.resources):
                    self.refresh_checksums()
                if delta:
                    documents = affected_documents(self.root, self.router.codes, delta, removed, self.images)
                    for code, changed in documents.items():
                        self.pending_documents[code].update(changed)
                    self.images.update(delta)
                if report.get('publication') != 'existing-static':
                    self.pending_geometry.update(b.resources)
                # Override removal restores the shared resource; retain missing state.
                if self.reload is not None:
                    self.reload()
                else:
                    codes = {code for code, info in report['per_language'].items() if info['links_changed']}
                    if 'reload_languages' in report:
                        codes.update(report['reload_languages'])
                    elif any(info['copied'] or info['removed'] for info in report['shared'].values()):
                        codes.update(self.router.codes)
                    generated = report.get('generated_static')
                    if isinstance(generated, dict):
                        codes.update(code for code, info in generated.items() if info['generated_writes'])
                    for path in b.resources:
                        relative = below(path, self.router.locale)
                        if relative is not None and relative.parts and relative.parts[0] in self.router.codes:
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
            scoped_source = (not retrying and not (b.resources or b.configuration or b.documents)
                             and (exact_sources and bool(b.sources) or (
                                 not b.po and len(b.sources) == 1
                                 and all(name.endswith('.rst') and self.router.source/name in modifications
                                         for name in b.sources)
                             )))

            scope_po = not (retrying or b.resources or b.configuration or b.documents or b.sources)
            plans = []
            for c in self.router.codes:
                sources = sorted(self.pending_sources[c])
                if c not in self.pending_full and c not in self.pending_po and not self.pending_documents[c] and not sources: continue
                self.counters['document_calls']+=1
                doc_changes = sorted(self.pending_documents[c])
                files = None if sources or c in self.pending_full or (c in self.pending_po and doc_changes) else doc_changes
                if files is None:
                    sources = sorted(set(sources) | {f"{doc}.rst" for doc in doc_changes})
                plans.append((c, files, sources, doc_changes))
            if self.snapshots is not None:
                # Record what each language renders from while it renders.
                snapshot_handles = self.snapshots.begin([c for c, *_ in plans])
            rendered = []

            def run(c, files, sources, doc_changes):
                self.verify_sources(sources)
                build = self.build
                if self.source_inventory is not None and any(name in self.source_updates for name in sources):
                    build = partial(build, before_ack=partial(self.verify_sources, sources))
                if self.track_documents:
                    tracked = ((scoped_source and not doc_changes and set(sources) == b.sources)
                               or (scope_po and c in b.po and files == []))
                    update = build(c, files, c in self.pending_po, sources, tracked=tracked)
                else:
                    update = build(c, files, c in self.pending_po, sources)
                self.verify_sources(sources)
                return update

            def finish(c, sources, update):
                if self.publish_search is not None and update is not None:
                    previous = self.pending_search.get(c)
                    versions = {name: self.source_updates[name] for name in sources if name in self.source_updates}
                    paths = update.source_events
                    if previous is not None:
                        old_paths = previous.source_events
                        paths = (tuple(sorted(set(old_paths) | set(paths)))
                                 if old_paths is not None and paths is not None else None)
                        versions = {**(previous.source_versions or {}), **versions}
                    self.pending_search[c] = SearchUpdate(paths, update.cache, update.resident, versions or None)
                self.pending_full.discard(c); self.pending_po.discard(c); self.pending_documents[c].clear()
                self.pending_sources[c].clear()
                rendered.append(c)

            parallel = (os.environ.get(ENV_PARALLEL_LANGUAGES) == '1' and scope_po and len(plans) > 1
                        and all(files == [] and not sources for _, files, sources, _ in plans))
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
                    if self.publish_search(code, self.pending_search[code]) is False:
                        self.pending_po.add(code)
                        raise RuntimeError(f'Newer input superseded search publication for {code}')
                except Exception as exc:
                    search_failures.append(str(exc))
                else:
                    del self.pending_search[code]
            if search_failures:
                raise RuntimeError(' | '.join(search_failures))
            if self.pending_resource_reload:
                serving_call(self.browser_endpoint, 'resource_commit', languages=sorted(self.pending_resource_reload),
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
            self.counters['failed_batches']+=1
            if self.snapshots is not None and snapshot_handles:
                self.snapshots.abandon(snapshot_handles)
            print(f'STAGE6 failed batch; retained for next source event: {exc}',flush=True)
            if os.environ.get(ENV_MIHR_SYNC_FIND) == '1':
                import traceback

                traceback.print_exc()
            return True


def request_stop(repo, build_root=None):
    root=managed_root(repo, build_root)
    if not root.exists(): return 0
    if root.is_symlink() or not (root/MARKER).is_file(): raise ValueError('Unmarked live root')
    try:
        with session(repo, root):
            print('No Stage 6 live session running'); return 0
    except RuntimeError:
        control=root/CONTROL
        if not control.is_dir() or control.is_symlink(): raise RuntimeError('Active session is not a Stage 6 watcher')
        # No kill-by-port or PID reuse; the active owner observes this event.
        if (control/'stop').is_symlink(): raise ValueError('Linked stop request')
        (control/'stop').touch()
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
    ``bootstrap_environment_git`` is the session's environment Git upkeep
    for a language (set by ``run_live``).
    """

    def __init__(self, *, config, launcher, codes, root, endpoint, run_child, descriptors=(), fast, mihr,
                 multidoc, english, quiet, read_includes, bootstrap_environment_git=None):
        self.config, self.launcher, self.codes, self.root = config, launcher, codes, root
        self.endpoint, self.run_child, self.descriptors = endpoint, run_child, descriptors
        self.fast, self.mihr, self.multidoc, self.english, self.quiet = fast, mihr, multidoc, english, quiet
        self.read_includes = read_includes
        self.bootstrap_environment_git = bootstrap_environment_git
        self.startup_search = True
        self.compiled_includes = {}
        self.compilers = {}
        self.renderers = {}
        self.edit_renderers = {}  # English edits of a translated language (ENGLISH-RST §6h)
        # Environment Git baselines left behind by English edits, refreshed
        # at idle (never during a save) or at shutdown: a code's due time.
        self.baseline_due = {}
        self.needs_prime = set()
        self.completed_po_inputs = {}
        self.asset_checksums = {}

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
        captured source, dependencies, catalogue and inputs. Any other batch
        closes them all.
        """
        kept = {'en'} if one_source and english else set()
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
            self.needs_prime.update(code for code in self.codes if self.config.for_language(code).is_translated
                               or self.english and code == 'en' and code not in self.renderers)

    def prime(self, code):
        from resources.managed_sphinx_hook import TARGETED_RESOURCES
        from translations.incremental_compiler import IncrementalCompiler
        from translations.prewarmed_sphinx import PrewarmedRenderer
        from translations.render_acknowledgement import PRIORITIZE_TRANSLATED_PAGE
        from translations.smart_mo_compile import ShardRunConfig

        self.needs_prime.discard(code)
        if self.english and code not in self.edit_renderers and self.config.for_language(code).is_translated and (
                renderer := english_edits.start(self.config, self.launcher, code)):
            self.edit_renderers[code] = renderer
        if not self.config.for_language(code).is_translated:
            if self.english and code not in self.renderers and (renderer := english_edits.start(self.config, self.launcher, code)):
                self.renderers[code] = renderer
            return
        if code not in self.compilers:
            try:
                compiler = IncrementalCompiler(ShardRunConfig.from_build_config(self.config, code))
                if compiler.prime() is not False:
                    self.compilers[code] = compiler
            except Exception as exc:
                print(f'STAGE6 warm compiler unavailable for {code}: {exc}', flush=True)
        if code in self.compilers and code not in self.renderers:
            try:
                env = self.launcher.commands.child_environment(self.config, code)
                env.update({TARGETED_RESOURCES: '1', PRIORITIZE_TRANSLATED_PAGE: '1'})
                env.pop(ENV_SERVING_SOCKET, None)
                if self.endpoint:
                    env[ENV_SERVING_SOCKET] = self.endpoint
                self.renderers[code] = PrewarmedRenderer(self.config, code, env, pass_fds=self.descriptors)
            except Exception as exc:
                print(f'STAGE6 prewarmed renderer unavailable for {code}: {exc}', flush=True)

    def build(self, code,docs=None,po=False,sources=(),*,tracked=False,before_ack=None):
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
            env[ENV_RECONCILE_SHARD_SOURCES] = '1'
        env.pop(ENV_TRACKED_DOCUMENTS, None)
        env.pop(TRACKED_ASSET_CHECKSUMS, None)
        env.pop(MIHR_DURABLE_RENDER, None)
        tracked_sources = tracked and bool(sources) and self.launcher.commands.ENV_SOURCE_EVENTS in env
        if tracked_sources:
            env[ENV_TRACKED_DOCUMENTS] = '1'
        filenames=[]
        for name in docs or []:
            p=Path(name)
            if p.is_absolute() or '..' in p.parts: raise ValueError('Unsafe document name')
            target=self.config.source_dir/(name+'.rst')
            if target.is_file(): filenames.append(str(target))
        if docs is not None and not filenames and not po_only: return
        # Same lock as Stage 5C manager, held across the Sphinx child.
        # External editors can still change direct override sources; the
        # Stage 5D fingerprint guard detects that race and the next batch
        # retries. No resource publication happens during rendering.
        with lock(self.root/'.lock',shared=True):
            if self.fast and po_only:
                try:
                    signature = tuple(input_signature(record.po_path))
                except FileNotFoundError:
                    signature = None
                if signature is not None and signature == self.completed_po_inputs.get(code):
                    print(f'STAGE6 ignored duplicate PO notification {code}', flush=True)
                    return None
            source_only = not record.is_translated
            if record.is_translated:
                shard_config = ShardRunConfig.from_build_config(self.config, code)
                if self.endpoint and po_only and not self.startup_search:
                    previous, _ = read_previous(receipt_path(shard_config), code)
                    previous_search = (previous or {}).get(SEARCH_FINGERPRINT)
                includes = self.read_includes(self.config.for_language('en').doctree_dir)
                source_only = bool(sources) and not po and all(
                    (self.config.source_dir / name).is_file() for name in sources
                ) and all(
                    (record.doctree_dir / (name[:-4] + '.doctree')).is_file()
                    and (shard_config.shard_lc_dir / (name[:-4] + '.mo')).is_file()
                    for name in sources if name.endswith('.rst')
                ) and self.compiled_includes.get(code) == includes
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
                        if self.run_child(self.launcher.commands.smart_mo_argv(self.config,code),env,check=False):
                            raise RuntimeError(f'MO compilation failed: {code}')
                self.compiled_includes[code] = includes
            inspect_ticket = po_only or (self.mihr and record.is_translated and record.po_path.is_file())
            pending = ticket(shard_config).documents if inspect_ticket else ()
            if not po_only or pending:
                if tracked and deferred is not None and pending:
                    env[ENV_TRACKED_DOCUMENTS] = '1'
                if tracked_sources and code in self.asset_checksums:
                    env[TRACKED_ASSET_CHECKSUMS] = self.asset_checksums[code]
                if po_only or (sources and self.launcher.commands.ENV_SOURCE_EVENTS in env):
                    from resources.managed_sphinx_hook import TARGETED_RESOURCES
                    env[TARGETED_RESOURCES] = '1'
                jobs = None
                if ENV_TRACKED_DOCUMENTS in env:
                    jobs = '1'
                supported_count = len(pending) == 1 or (self.multidoc and 1 < len(pending) <= mihr_document_limit())
                if supported_count:
                    from translations.render_acknowledgement import PRIORITIZE_TRANSLATED_PAGE
                    env[PRIORITIZE_TRANSLATED_PAGE] = '1'
                    # A parallel one-document read serializes the whole Sphinx
                    # environment between the worker and its parent.
                    jobs = '1'
                argv=self.launcher.commands.sphinx_build_argv(self.config,code,quiet=self.quiet,
                    filenames=filenames,tags=('shared_stage5d','shared_stage6'),jobs=jobs)
                argv = [*argv, '-D', 'shared_assets_enabled=0']
                status = None
                edit_published = False
                # A cold retry may rediscover sources, but it must prove
                # every requested page before clearing this ticket.
                verify_document_state = self.mihr and not sources and supported_count and all(
                    (self.config.source_dir / (doc + '.rst')).is_file()
                    and (shard_config.shard_lc_dir / (doc + '.mo')).is_file() for doc in pending
                )
                prewarmed = deferred is not None and code in self.renderers and (
                    len(pending) == 1 or verify_document_state
                )
                if verify_document_state:
                    env[MIHR_DURABLE_RENDER] = '1'
                require_complete = deferred is not None or verify_document_state or bool(sources and pending)
                if self.endpoint and not self.startup_search and prewarmed:
                    try:
                        if not verify_document_state or not deferred.changes:
                            raise ValueError('No verified incremental serving delta')
                        serving_call(self.endpoint, 'prepare', language=code,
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
                    if status == 0:
                        if self.endpoint and not self.startup_search:
                            serving_call(self.endpoint, 'settle', language=code, key=deferred.token[:3])
                            paired = True
                        print(f'STAGE6 prewarmed render accepted {code}', flush=True)
                if status is None and self.english and not record.is_translated:
                    if code in self.renderers:
                        hold = (partial(serving_call, self.endpoint, 'native_begin', language=code)
                                if self.endpoint and not self.startup_search else None)
                        status = english_edits.publish(self.renderers[code], sources, hold=hold, before_ack=before_ack)
                        edit_published = status == 0
                    else:
                        print('MIHR English edit not attempted: no warm English renderer', flush=True)
                elif status is None and self.english and record.is_translated and not (
                        source_only and not pending and code in self.edit_renderers):
                    print(f'MIHR English edit not attempted for {code}: '
                          f'{"no warm renderer" if source_only and not pending else "not a source-only batch"}',
                          flush=True)
                elif status is None and self.english and source_only and not pending and code in self.edit_renderers:
                    hold = (partial(serving_call, self.endpoint, 'native_begin', language=code)
                            if self.endpoint and not self.startup_search else None)
                    status = english_edits.publish_translation(
                        self.edit_renderers[code], sources,
                        partial(render, self.config, code, argv, env, require_complete=True, prewarmed=True),
                        shard_config, hold=hold)
                    edit_published = status == 0
                if status != 0:
                    if self.endpoint and not self.startup_search:
                        serving_call(self.endpoint, 'native_begin', language=code)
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
                if self.config.environment_git and not self.startup_search and not paired:
                    if edit_published:
                        self.baseline_due[code] = time.monotonic() + english_edits.BASELINE_DELAY_SECONDS
                    elif code not in self.renderers:
                        self.baseline_due.pop(code, None)
                        self.bootstrap_environment_git(code)
                print(f'STAGE6 render acknowledged {code}', flush=True)
                if self.endpoint and not self.startup_search and not record.is_translated:
                    serving_call(self.endpoint, 'native_commit', language=code)
            elif self.endpoint and not self.startup_search:
                # A formatting-only PO rewrite has no visible generation.
                # If Find semantics changed without an MO mutation, pair
                # the native Find refresh with the unchanged page set.
                after, _ = read_previous(receipt_path(shard_config), code)
                if previous_search and previous_search == (after or {}).get(SEARCH_FINGERPRINT):
                    return None
                serving_call(self.endpoint, 'native_begin', language=code)
            if deferred is not None:
                # Only suppress identical notifications after rendering
                # succeeded and the generation is ready for maintenance.
                self.completed_po_inputs[code] = deferred.input_signature
            index = record.output_dir / 'searchindex.pkl.gz'
            if record.is_translated and record.po_path.is_file() and (
                    po or sources or startup or not index.is_file() or self.endpoint and not self.startup_search):
                return SearchUpdate(None if startup else tuple(sources), deferred, paired)
        return None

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
        if sources is None or (sources and self.launcher.commands.ENV_SOURCE_EVENTS not in env):
            argv.append("--reconcile-headings")
        if self.fast and not self.startup_search and self.endpoint is None:
            env['BF_LIVEHTML_BACKGROUND_SEARCH'] = '1'
        if self.run_child(argv, env, check=False):
            if self.fast and input_signature(po_path) != signature:
                return False
            raise RuntimeError(f'Search index failed: {code}')
        if self.endpoint and not self.startup_search:
            if not verified_search_seed(self.config, code):
                raise RuntimeError('Native Find output does not match its compiler receipt')
            if update.source_versions:
                SourceInventory(self.config.source_dir, {}).verify(update.source_versions)
            serving_call(self.endpoint, 'native_commit', language=code)
        return True

def run_live(args,config,launcher):
    repo=launcher.PROJECT_ROOT.resolve()
    if args.command=='stop': return request_stop(repo, config.build_root)
    codes=language_codes([launcher.single_language(args,config)] if args.command=='livehtml' else config.language_codes)
    if config.builder!='html': raise ValueError('Managed resources require the HTML builder')
    if not config.translation.no_touch_rst:
        raise ValueError('Stage 6 requires no_touch_rst (i18n shard invalidation), to avoid translation feedback events')
    # Do not accept extra server flags that could kill unrelated listeners.
    if any(x in {'--kill','--restart','--resume','--reload'} for x in config.server.extra_serve_opts):
        raise ValueError('Destructive server options not allowed in live coordinator')
    options = ManagedBuildOptions.from_environment(os.environ)
    if config.environment_git and not options.managed:
        raise ValueError('Private environment Git requires managed LiveHTML')
    mihr = options.managed and os.environ.get(ENV_LIVEHTML_MIHR) == '1'
    fast = options.managed and (mihr or options.fast)
    multidoc = mihr and multidoc_enabled()
    english = english_edits.enabled(os.environ, mihr=mihr, fast=fast)
    if config.environment_git_authoritative and not multidoc:
        raise ValueError('Authoritative environment Git requires managed multi-document MIHR')
    synchronized = os.environ.get(ENV_MIHR_SYNC_FIND) == '1'
    dom = os.environ.get(ENV_MIHR_DOM) == '1'
    if dom and not synchronized:
        raise ValueError('Live DOM updates require synchronized Find')
    if synchronized and not multidoc:
        raise ValueError('Synchronized Find requires managed multi-document authoritative MIHR')
    if os.environ.get(ENV_INCREMENTAL_RECOVERY) == '1' and not synchronized:
        raise ValueError('Incremental compiler recovery requires synchronized Find')
    with _locked_session(repo, config.build_root) as (root, descriptor), contextlib.ExitStack() as serving_stack:
        # Let active writers and HTTP readers drain before another session or
        # one-shot build can open this root after an abrupt watcher exit.
        descriptors = (descriptor,) if synchronized else ()
        run_child = partial(launcher.run, pass_fds=descriptors) if synchronized else launcher.run
        endpoint = None
        if synchronized:
            socket_dir = serving_stack.enter_context(TemporaryDirectory(prefix='manual-view-', dir='/tmp'))
            endpoint = str(Path(socket_dir) / 'control')
        control=root/CONTROL
        if control.is_symlink(): raise ValueError('Linked control directory')
        control.mkdir(exist_ok=True)
        stop=control/'stop'; stop.unlink(missing_ok=True)
        stable=root/STABLE
        if stable.is_symlink(): raise ValueError('Linked stable layout marker')
        if not stable.exists(): stable.touch()
        roots=package_roots()
        routing=Routing(repo,codes,roots,build_root=root)
        def prepare():
            return prepare_actual(repo,codes,roots=roots,values={c:config.sphinx_values(c) for c in codes},
                                  build_root=root)
        from translations.fragment_owners import read as read_includes

        def retain_environment_git(store, code, protected):
            report = store.retain(protected)
            if report is not None:
                print(f'LiveHTML environment Git retention {code}: {json.dumps(report, sort_keys=True)}', flush=True)
            if store.maintain():
                print(f'LiveHTML environment Git pack lookup updated for {code}', flush=True)

        compaction = {'thread': None}

        def compact_environment_git_in_background():
            """Start compaction off the coordinator thread; at most one run at a time.

            Measured (CP-2 back-to-back lanes): run synchronously after a batch,
            compaction of both stores (~240 ms) delayed the next save by up to
            ~430 ms. In this thread the next save's compile and render proceed;
            only its Git commit waits for the store lock if a repack still runs.
            """
            running = compaction['thread']
            if running is not None and running.is_alive():
                return
            def run():
                try:
                    compact_environment_git()
                except Exception as exc:  # noqa: BLE001 - upkeep never fails serving
                    print(f'LiveHTML environment Git compaction failed: {exc}', flush=True)
            compaction['thread'] = threading.Thread(target=run, name='environment-git-compaction', daemon=True)
            compaction['thread'].start()

        def compact_environment_git():
            """Bound each store's pack count between renders (one pack per save)."""
            from translations.environment_authority import read_pin, store_for_pin
            from translations.environment_git import for_language
            from translations.smart_mo_compile import ShardRunConfig

            for code in codes:
                if not config.for_language(code).is_translated:
                    continue
                shard = ShardRunConfig.from_build_config(config, code)
                pin = read_pin(shard)
                store = store_for_pin(shard, pin) if pin is not None else for_language(config, code)
                if not store.repo.is_dir():
                    continue
                report = store.compact()
                if report is not None:
                    print(f'LiveHTML environment Git compaction {code}: {json.dumps(report, sort_keys=True)}',
                          flush=True)

        def bootstrap_environment_git(code):
            from sphinx.application import ENV_PICKLE_FILENAME
            from translations.environment_authority import (
                guarded, protected_revisions, read_pin, record_completed, store_for_pin)
            from translations.environment_git import for_language
            from translations.smart_mo_compile import ShardRunConfig

            started = time.monotonic()
            try:
                record = config.for_language(code)
                # English has no receipt, so no pins: only its baseline is kept.
                shard = ShardRunConfig.from_build_config(config, code) if record.is_translated else None
                if shard is not None and guarded(record.doctree_dir):
                    pin = read_pin(shard)
                    if pin is not None:
                        store = store_for_pin(shard, pin)
                        store.verify_authoritative(pin)
                        if renders.startup_search:
                            retain_environment_git(store, code, {pin['revision']} | protected_revisions(shard))
                    return
                store = for_language(config, code)
                native = record.doctree_dir / ENV_PICKLE_FILENAME
                try:
                    revision, size = store.bootstrap(native)
                except (OSError, ValueError, RuntimeError):
                    if not config.environment_git_authoritative:
                        raise
                    revision, size = store.bootstrap(native, repair=True)
                work = dict(store.work)  # before record_completed starts another store operation
                completed = (record_completed(shard, store, revision)
                             if shard is not None and config.environment_git_authoritative else None)
                action = 'prepared' if size else 'reused'
                elapsed = (time.monotonic() - started) * 1000
                print(f'LiveHTML environment Git {action} {code} {revision} ({size} bytes, {elapsed:.1f} ms'
                      f'{", completed pin" if completed else ""}) work {json.dumps(work, sort_keys=True)}',
                      flush=True)
                if renders.startup_search:
                    retain_environment_git(store, code, protected_revisions(shard) if shard is not None else ())
            except Exception as exc:
                from translations.environment_authority import report_bootstrap_failure

                report_bootstrap_failure(config, code, exc, startup=renders.startup_search)

        def refresh_checksums():
            from resources.managed_sphinx_hook import published_stylesheet_checksums

            with lock(root/'.lock', shared=True):
                for code in codes:
                    try:
                        values = published_stylesheet_checksums(config.for_language(code).output_dir)
                        payload = json.dumps(values, separators=(',', ':'))
                    except (OSError, ValueError, TypeError):
                        payload = ''
                    if payload and len(payload) < 32_768:
                        asset_checksums[code] = payload
                    else:
                        asset_checksums.pop(code, None)

        renders = LanguageRenders(config=config, launcher=launcher, codes=codes, root=root, endpoint=endpoint,
                                  run_child=run_child, descriptors=descriptors, fast=fast, mihr=mihr,
                                  multidoc=multidoc, english=english, quiet=args.quiet,
                                  read_includes=read_includes, bootstrap_environment_git=bootstrap_environment_git)
        invalidate_warm, prime = renders.invalidate_warm, renders.prime
        build, publish_search = renders.build, renders.publish_search
        compiled_includes, asset_checksums = renders.compiled_includes, renders.asset_checksums
        needs_prime, baseline_due = renders.needs_prime, renders.baseline_due
        server=None
        coordinator = None
        snapshots = None
        startup_snapshots = {}
        # A due baseline is refreshed at shutdown only after a clean exit, never
        # from an environment a failed or interrupted batch may have left.
        clean_exit = False
        in_batch = False
        try:
            # Watch before initial work to avoid missing edits during startup.
            # Opted-in builds poll the native batch more frequently. The
            # normal debounce limit still applies to a burst of notifications.
            with EventStream(routing, step=25 if fast else 50) as events:
                import incremental_build.warm_start as warm
                if config.environment_git:
                    # One private MIHR repository per installation: capture
                    # the exact startup inputs before anything renders.
                    snapshots = LiveSnapshots(config)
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
                    includes = read_includes(config.for_language('en').doctree_dir)
                    compiled_includes.update(dict.fromkeys(codes, includes))
                    print('STAGE6 startup verified; build stages skipped', flush=True)
                else:
                    report=prepare()
                    if report['producer']!='en' or report['languages']!=codes or report['sphinx_build_calls']!=0: raise RuntimeError('Invalid startup resource receipt')
                    print('STAGE6 startup resources '+json.dumps(report,sort_keys=True),flush=True)
                    current, docs, geometry = startup_geometry(repo, root, codes)
                    search_updates = {}
                    for code in codes:
                        update = build(code, sorted(docs[code]) or None, po=False)
                        if (update is None and endpoint and config.for_language(code).is_translated
                                and not verified_search_seed(config, code)):
                            # Targeted startup rendering can leave a stale disk Find index.
                            update = SearchUpdate(None)
                        if update is not None:
                            search_updates[code] = update
                    for code, update in search_updates.items():
                        publish_search(code, update)
                    save_manifest(root / GEOMETRY, *geometry)
                    final_links = set()
                    if source is not None and warm.inputs(config, codes, roots, source_links=final_links) == source:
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
                    for _ in range(2):
                        if settled(code):
                            break
                        verified = False
                        update = build(code, None, po=False)
                        if update is not None:
                            publish_search(code, update)
                    if not settled(code):
                        raise RuntimeError(f'Cannot settle the startup generation for {code}')
                if config.environment_git:
                    for code in codes:
                        bootstrap_environment_git(code)
                    # The startup generation is visible: record it durably.
                    snapshots.published(startup_snapshots, codes)
                renders.startup_search = False
                if fast:
                    if verified and not source_links:
                        refresh_checksums()
                    for code in codes:
                        if config.for_language(code).is_translated:
                            prime(code)
                    print('STAGE6 opted-in fast translation path ready', flush=True)
                inventory = SourceInventory(config.source_dir, source_signatures) if verified and not source_links else None
                coordinator = Coordinator(routing, prepare, build, initial_images=current,
                                          source_inventory=inventory,
                                          browser_endpoint=endpoint if dom else None,
                                          publish_search=publish_search, background_search=fast and not synchronized,
                                          invalidate_warm=invalidate_warm if fast else None,
                                          track_documents=options.managed and verified and not source_links,
                                          refresh_checksums=refresh_checksums if fast and verified and not source_links else None,
                                          after_batch=compact_environment_git_in_background if config.environment_git
                                          and os.environ.get(ENV_ENVIRONMENT_GIT_COMPACT, '1') != '0' else None,
                                          snapshots=snapshots)
                # Existing HTTP implementation, without its competing PO watcher.
                argv=launcher.commands.serve_argv(config,no_search_html_rebuild=True)
                argv = [*argv, '--stage6-external-watch']
                if endpoint:
                    if not all(verified_search_seed(config, code) for code in codes):
                        raise RuntimeError('Managed outputs changed while preparing the serving baseline')
                    argv.extend(('--serving-socket', endpoint, '--serving-owner', str(os.getpid())))
                server = (launcher.spawn(argv, dict(os.environ), pass_fds=descriptors) if endpoint
                          else launcher.spawn(argv, dict(os.environ)))
                if endpoint:
                    deadline = time.monotonic() + 45
                    while True:
                        if server.poll() is not None or time.monotonic() > deadline:
                            raise RuntimeError('HTTP resident Find did not initialize')
                        try:
                            if serving_call(endpoint, 'ready'):
                                break
                        except (FileNotFoundError, ConnectionRefusedError):
                            time.sleep(0.01)
                while True:
                    if server.poll() is not None: raise RuntimeError(f'HTTP server exited {server.returncode}')
                    active = coordinator.maintenance is not None and coordinator.maintenance.active is not None
                    # A renderer to prime waits for a quarter-second gap, not a
                    # whole idle second: saves a second apart must find it warm
                    # (english-run31). It starts in the background and captures
                    # its sources before the next save (ENGLISH-RST §6h-2d).
                    try: batch=events.get(timeout=0.05 if active else PRIME_GAP_SECONDS if needs_prime else 1)
                    except queue.Empty:
                        coordinator.poll_maintenance()
                        if (needs_prime and not coordinator.pending_search and not coordinator.pending_po
                                and not any(coordinator.pending_sources.values())):
                            for code in sorted(needs_prime):
                                prime(code)
                        for code in english_edits.due_baselines(
                                baseline_due, time.monotonic(),
                                idle=not (active or coordinator.pending_search or coordinator.pending_po
                                          or any(coordinator.pending_sources.values()))):
                            bootstrap_environment_git(code)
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
                    bootstrap_environment_git(code)  # reports its own failure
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
