#!/usr/bin/env python3
"""Benchmark multilingual warm HTTP publication using the managed launcher."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
import fcntl
import gzip
from hashlib import sha256
from html.parser import HTMLParser
from importlib.metadata import PackageNotFoundError, version
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import statistics
import subprocess
import sys
from tempfile import mkdtemp
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

from manual_acceptance_metrics import output_changes, snapshot

# The MIHR outcome lines are counted by the values their producer prints (run as a script, too).
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from translations.mihr_keys import MihrOutcome  # noqa: E402
from resources.generated_assets import is_marked_dir  # noqa: E402
from resources.prepared_tree import lock, marked_root  # noqa: E402
from resources.resource_names import LOCK_FILENAME, SESSION_LOCK  # noqa: E402

VELOCITY = 'physics/particles/emitter/velocity'
MIHR_PAGE = 'scene_layout/object/editing/transform/align_objects'
MIHR_PARAGRAPH = 'The Align tool is used to align multiple selected objects so they line up on a specified axis.'
ORIGINAL = 'Căn Chỉnh Đối Tượng [Object Align]'
SUFFIX = ' Editing Some Text'
REFERENCE = b'#: ../../manual/physics/particles/emitter/velocity.rst:21'
IMAGE = 'addons_node_node-wrangler_menu.png'
WATCHER_FAILURE = 'STAGE6 failed batch'
HTML_END = re.compile(rb'</html>\s*\Z', re.IGNORECASE)
SUPPLEMENTAL_TRANSLATIONS = (
    ('Transparent Glass', b'#: ../../manual/render/cycles/render_settings/film.rst:48',
     ('render/cycles/render_settings/film',)),
    ('Emission Strength', b'#: ../../manual/modeling/meshes/import_images_as_planes.rst:63',
     ('modeling/meshes/import_images_as_planes', 'render/shader_nodes/shader/volume_principled')),
)


# Marks a build root this benchmark created and owns (CP8 C5 L2). The managed marker
# (.resource-only-v1) is written by every launcher build, so it cannot tell a disposable
# benchmark root from a real one such as build-managed (FS-1, FS-3).
BENCHMARK_ROOT_MARKER = '.manual-warm-benchmark-root'
BENCHMARK_ROOT_PREFIX = 'warm-benchmark-'
# Interval of the check that an interrupted build's process group has exited.
GROUP_POLL_SECONDS = 0.05


class Conflict(RuntimeError):
    pass


def benchmark_root(repo: Path, name: str) -> tuple[Path, bool]:
    """The disposable build root *name* directly beneath *repo*, owned by this benchmark.

    A root that does not exist is created through the launcher's own managed-root
    creator (``prepared_tree.marked_root``: path validation and the managed
    marker), then marked :data:`BENCHMARK_ROOT_MARKER` with an exclusive create.
    An existing root is used only when it carries that marker (one kept by an
    earlier run with ``--keep-root``); any other root, such as the real
    ``build-managed``, is refused before anything is written into it.

    Returns:
        The root and whether this call created it.

    Raises:
        ValueError: *name* is not a plain child of *repo*, is a link, or names a
            root this benchmark does not own.
    """
    root = repo / name
    if root.parent != repo or root.is_symlink():
        raise ValueError(f'Use a real build root directly beneath the Manual checkout: {root}')
    if os.path.lexists(root):
        if not is_marked_dir(root, BENCHMARK_ROOT_MARKER):
            raise ValueError(f'{root} was not created by this benchmark (no {BENCHMARK_ROOT_MARKER}); '
                             'the benchmark never runs in a real build root')
        return root, False
    marked_root(repo, name)
    with (root / BENCHMARK_ROOT_MARKER).open('x', encoding='utf-8') as marker:
        json.dump({'checkout': str(repo), 'created': datetime.now().astimezone().isoformat(),
                   'pid': os.getpid()}, marker)
    return root, True


def remove_benchmark_root(root: Path, watcher=None) -> str | None:
    """Delete a benchmark-owned build root when nothing uses it; the reason it was kept, else ``None``.

    Conservative: ownership plus liveness, never a name or an age. The root
    must be a real directory (not a link) holding a regular
    :data:`BENCHMARK_ROOT_MARKER`; the *watcher* process the benchmark started
    (``Benchmark.proc``) must have exited; and the root's session lock and
    build lock must both be free (taken without waiting, so a live build or
    LiveHTML session on the root keeps it). The tree is deleted while both
    locks are held.
    """
    if root.is_symlink() or not is_marked_dir(root, BENCHMARK_ROOT_MARKER):
        return f'{root} is not a benchmark-owned root'
    if watcher is not None and watcher.poll() is None:
        return f'the watcher {watcher.pid} it started is still running'
    try:
        with lock(root / SESSION_LOCK, nonblocking=True), lock(root / LOCK_FILENAME, nonblocking=True):
            shutil.rmtree(root)
    except RuntimeError:
        return 'a managed build or LiveHTML session holds the root'
    except OSError as exc:  # reported in the benchmark's results, never raised from its cleanup
        return f'removal failed: {exc}'
    return None


@dataclass(frozen=True)
class VerifiedPage:
    received_at: float


def translation_sample(data, original=None, *, msgid='Object Align', reference=REFERENCE, replacement=None):
    """Edit a literal translation matching an exact source reference."""
    source = f'msgid "{msgid}"'.encode()
    entries = re.split(rb'(\r?\n[ \t]*\r?\n)', data)
    matches = [index for index in range(0, len(entries), 2)
               if {reference, source} <= set(entries[index].splitlines())]
    if len(matches) != 1:
        raise Conflict(f'Expected one exact {msgid} source reference, found {len(matches)}')
    index = matches[0]
    block = entries[index]
    translations = [line for line in block.splitlines() if line.startswith(b'msgstr ')]
    if len(translations) != 1 or any(
        line.startswith((b'msgctxt ', b'msgid_plural '))
        or (line.startswith(b'#,') and b'fuzzy' in line) for line in block.splitlines()
    ):
        raise Conflict(f'{msgid} entry does not match the required singular translation')
    try:
        current = json.loads(translations[0].removeprefix(b'msgstr ').decode())
    except (ValueError, UnicodeError) as exc:
        raise Conflict(f'{msgid} needs a single non-empty UTF-8 translation line') from exc
    if (not current or (original is not None and current != original)
            or b'\n"' in block.replace(b'\r\n', b'\n')):
        raise Conflict(f'{msgid} entry does not match the required singular translation')
    # Preserve the exact existing quoting and escape sequences.
    old = translations[0]
    new = (old[:-1] + SUFFIX.encode() + b'"' if replacement is None else
           b'msgstr ' + json.dumps(replacement(current), ensure_ascii=False).encode())
    if new in data:
        raise Conflict('The benchmark translation is already present')
    entries[index] = re.sub(rb'(?m)^' + re.escape(old) + rb'(?=\r?$)', lambda _: new, block)
    return current, b''.join(entries)


def translation_edit(data):
    return translation_sample(data, ORIGINAL)[1]


class VisibleText(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.parts = []
        self.hidden = False
        self.feed(source.decode('utf-8', errors='replace'))

    def handle_starttag(self, tag, attrs):
        if tag in {'script', 'style'}:
            self.hidden = True

    def handle_endtag(self, tag):
        if tag in {'script', 'style'}:
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)

    @property
    def text(self):
        return ' '.join(' '.join(self.parts).split())


def file_version(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def implementation_versions(repo):
    """Record the Python build code outside the timed workload."""
    paths = [repo/'manual/conf.py']
    for directory in (repo/'tools', repo/'build_files/extensions'):
        paths.extend(directory.rglob('*.py'))
    return {str(path.relative_to(repo)): file_version(path.stat())
            for path in paths if path.is_file()}


# The benchmark's counter of each MIHR outcome line (``prewarmed_sphinx``): direct, partial, declined, failed.
MIHR_OUTCOME_COUNTERS = {
    'mihr_publications': MihrOutcome.PUBLISHED,
    'mihr_partial_publications': MihrOutcome.PARTIAL,
    'mihr_declines': MihrOutcome.DECLINED,
    'mihr_reconciliation_errors': MihrOutcome.RECOVERY,
}


def mihr_outcomes(log):
    """The count of each MIHR outcome line in *log*, by its counter name (no prefix contains another)."""
    return {name: log.count(outcome) for name, outcome in MIHR_OUTCOME_COUNTERS.items()}


def watcher_failures(log):
    if WATCHER_FAILURE not in log:
        return []
    return [line for line in log.splitlines() if WATCHER_FAILURE in line]


class Source:
    """Retain exact bytes, refuse stale writes, and preserve in-place edit identity."""

    def __init__(self, path, backup, *, create=False, create_parent=False):
        self.path = path
        if path.resolve() != path:
            raise Conflict(f'Linked source: {path}')
        original_stat = path.lstat() if path.exists() else None
        self.original, self.version = self.read()
        if (self.original is None) != create:
            raise Conflict(f'Unexpected source file state: {path}')
        self.current = self.original
        self.create_parent = create_parent
        self.created_parent = None
        if self.original is not None:
            if original_stat is None or file_version(original_stat) != self.version:
                raise Conflict(f'Source changed before backup: {path}')
            backup.write_bytes(self.original)
            backup.with_suffix('.stat.json').write_text(json.dumps({
                'path': str(path), 'version': self.version, 'mode': original_stat.st_mode,
                'atime_ns': original_stat.st_atime_ns, 'uid': original_stat.st_uid,
                'gid': original_stat.st_gid,
            }))

    def read(self):
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return None, None
        with os.fdopen(fd, 'rb') as stream:
            before = file_version(os.fstat(stream.fileno()))
            data = stream.read()
            if before != file_version(os.fstat(stream.fileno())):
                raise Conflict(f'Source changed during read: {self.path}')
            return data, before

    def write(self, data):
        mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT, signal.SIGTERM})
        try:
            self._write(data)
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, mask)

    def _write(self, data):
        if self.path.resolve() != self.path:
            raise Conflict(f'Linked source: {self.path}')
        if self.read() != (self.current, self.version):
            raise Conflict(f'Concurrent edit detected. Backup retained for {self.path}')
        if data is None:
            self.path.unlink()
            self.current, self.version = None, None
            return
        flags = os.O_RDWR | os.O_NOFOLLOW
        if self.current is None:
            if self.create_parent and not self.path.parent.exists():
                self.path.parent.mkdir()
                parent = self.path.parent.stat()
                self.created_parent = parent.st_dev, parent.st_ino
            flags |= os.O_CREAT | os.O_EXCL
        fd = os.open(self.path, flags, 0o644)
        with os.fdopen(fd, 'r+b') as stream:
            if self.version is not None:
                opened = file_version(os.fstat(fd))
                # Some filesystems update ctime on the first writable open.
                if opened[:4] != self.version[:4] or stream.read() != self.current:
                    raise Conflict(f'Concurrent edit detected: {self.path}')
                stream.seek(0)
            stream.write(data)
            stream.flush()
            stream.truncate()
            self.current, self.version = data, file_version(os.fstat(fd))

    @property
    def edited(self):
        return self.current != self.original


def image_variant(data, text, color):
    from PIL import Image, ImageDraw, ImageFont

    with Image.open(io.BytesIO(data)) as original:
        image = original.convert('RGB')
        options = {key: original.info[key] for key in ('dpi', 'icc_profile', 'exif')
                   if key in original.info}
    fonts = [os.environ.get('BF_BENCHMARK_FONT'), '/System/Library/Fonts/Supplemental/Arial.ttf',
             'DejaVuSans.ttf']
    size = max(12, min(32, image.width // 20))
    for candidate in filter(None, fonts):
        try:
            font = ImageFont.truetype(candidate, size)
            break
        except OSError:
            continue
    else:
        raise RuntimeError('Set BF_BENCHMARK_FONT to a font supporting Vietnamese')
    draw = ImageDraw.Draw(image)
    bounds = draw.textbbox((8, 6), text, font=font)
    draw.rectangle((0, 0, bounds[2] + 8, bounds[3] + 8), fill=color)
    draw.text((8, 6), text, font=font, fill='white')
    result = io.BytesIO()
    image.save(result, format='PNG', **options)
    return result.getvalue()


def newer_image_dependents(root, source, languages):
    """Allow an ordinary Sphinx pass to catch up with a prior image-only edit."""
    changed = source.stat().st_mtime_ns
    expected = set()
    for code in languages:
        receipt = root/code/'.stage6-image-references.json'
        try:
            references = json.loads(receipt.read_text()).get(source.name, [])
        except (OSError, ValueError, AttributeError):
            continue
        if not isinstance(references, list) or not all(isinstance(ref, str) for ref in references):
            continue
        for ref in references:
            relative = Path(ref)
            if relative.is_absolute() or '..' in relative.parts or not relative.name:
                continue
            path = Path('.doctrees')/code/Path(str(relative)+'.doctree')
            if (root/path).is_file() and (root/path).stat().st_mtime_ns < changed:
                expected.add(path.as_posix())
    return expected


def stop_on_signal(signum, frame):
    raise KeyboardInterrupt(f'Signal {signum}')


def stop_process_group(process, timeout):
    """Stop every process of the group *process* leads, and reap the leader.

    SIGTERM first; SIGKILL if any member is still alive after *timeout*
    seconds. The group is gone when signalling it fails (macOS reports
    ``EPERM`` when only zombies remain).
    """
    for stop in (signal.SIGTERM, signal.SIGKILL):
        deadline = time.monotonic() + timeout
        try:
            os.killpg(process.pid, stop)
        except (ProcessLookupError, PermissionError):
            break
        while time.monotonic() < deadline:
            process.poll()  # reap the leader so it does not keep the group alive as a zombie
            try:
                os.killpg(process.pid, 0)
            except (ProcessLookupError, PermissionError):
                process.wait()
                return
            time.sleep(GROUP_POLL_SECONDS)
    process.wait()


class Benchmark:
    def __init__(self, repo, root, directory, args):
        self.repo, self.root, self.directory, self.args = repo, root, directory, args
        self.key = 'warm-benchmark-' + uuid4().hex[:12]
        self.records = []
        self.proc = None
        self.logfile = directory / 'watcher.log'
        self.sources = []
        self.pending_cleanup = {}
        self.warm_preflight = False
        self.command = [sys.executable, 'tools/launcher.py']
        self.languages = getattr(args, 'languages', ('en', 'vi'))
        self.poll_interval = getattr(args, 'poll_ms', 100) / 1000
        self.options = ['--build-root', str(root), '--langs', ','.join(self.languages),
                        '--jobs', 'auto', '--local']
        self.env = {**os.environ, 'BF_MANAGED_BUILD': '1', 'BF_NO_TOUCH_RST': '1',
                    'PATH': str(Path(sys.executable).absolute().parent) + os.pathsep + os.environ['PATH']}
        if getattr(args, 'fast_livehtml', False):
            self.env['BF_LIVEHTML_FAST'] = '1'
        elif hasattr(args, 'fast_livehtml'):
            self.env.pop('BF_LIVEHTML_FAST', None)
        for flag in ('BF_READ_AUDIT_LOG', 'BF_READ_AUDIT_BATCHES', 'BF_READ_AUDIT_FULL_GUARD',
                     'BF_LIVEHTML_PHASE_PROFILE'):
            self.env.pop(flag, None)
        if args.audit:
            self.env.update(BF_READ_AUDIT_LOG=str(directory/'io.jsonl'), BF_READ_AUDIT_BATCHES='1',
                            BF_BENCHMARK_PHASES='1',
                            PYTHONPATH=str(Path(__file__).with_name('manual_read_audit')) +
                            os.pathsep + self.env.get('PYTHONPATH', ''))
        if getattr(args, 'phase_profile', False):
            self.env.update(BF_LIVEHTML_PHASE_PROFILE=str(directory/'spans.jsonl'),
                            PYTHONPATH=str(Path(__file__).with_name('manual_phase_profile')) +
                            os.pathsep + self.env.get('PYTHONPATH', ''))

    def source(self, path, *, create=False, create_parent=False):
        item = Source(path, self.directory / f'original-{len(self.sources):02d}.bytes',
                      create=create, create_parent=create_parent)
        self.sources.append(item)
        return item

    def read_http(self, path):
        req = Request(self.base+path, headers={'Cache-Control': 'no-cache'})
        try:
            with urlopen(req, timeout=1) as response:
                return response.status, response.read()
        except HTTPError as exc:
            with exc:
                return exc.code, b''

    def contains(self, path, token, expected):
        status, data = self.read_http(path)
        return status == 200 and (token in VisibleText(data).text) == expected

    def translation_page(self, path, expected, *, absent=None):
        status, data = self.read_http(path)
        received = time.monotonic()
        if status != 200 or HTML_END.search(data) is None:
            return None
        visible = VisibleText(data).text
        if expected in visible and (absent is None or absent not in visible):
            return VerifiedPage(received)
        return None

    def publication_scope(self, lang):
        # Read the warm Sphinx dependency map once, outside the measured saves.
        if self.args.fixture:
            return None
        environment = self.root/'.doctrees'/lang/'environment.pickle'
        probe = ('import json,pickle,sys; '
                 'env=pickle.load(open(sys.argv[1],"rb")); '
                 'print(json.dumps({doc:sorted(parents & env.found_docs) '
                 'for doc,parents in env.files_to_rebuild.items()}))')
        worker_env = dict(self.env)
        worker_env['PYTHONPATH'] = os.pathsep.join(str(path) for path in
                                                   (self.repo/'tools', self.repo/'build_files/extensions'))
        result = subprocess.run([sys.executable, '-B', '-c', probe, str(environment)],
                                cwd=self.repo, env=worker_env, check=True,
                                capture_output=True, text=True, timeout=self.args.timeout)
        return json.loads(result.stdout)

    def reload_token(self, path):
        status, body = self.read_http('/__livereload?' + urlencode({'path': path}))
        if status != 200:
            raise Conflict(f'Live reload endpoint failed for {path}')
        return float(body)

    def search_pages(self, lang, term):
        status, body = self.read_http('/api/search?' + urlencode(
            {'lang': lang, 'q': term, 'regex': 0, 'limit': 100}))
        pages = set()
        if status != 200:
            return pages
        for line in body.splitlines():
            if line.startswith(b'data: '):
                payload = json.loads(line[6:])
                pages.update(hit['html_page'] for hit in payload.get('hits', []))
        return pages

    def search_contains(self, lang, slug, term):
        return f'/{lang}/{slug}.html' in self.search_pages(lang, term)

    def content(self, path, expected):
        status, data = self.read_http(path)
        return status == 200 and sha256(data).digest() == expected

    def wait(self, check):
        deadline = time.monotonic() + self.args.timeout
        while time.monotonic() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                raise RuntimeError(f'Watcher exited with status {self.proc.returncode}')
            try:
                if check():
                    return
            except OSError:
                pass
            time.sleep(self.poll_interval)
        raise TimeoutError('Timed out waiting for HTTP or watcher completion')

    def add(self, row):
        self.records.append(row)
        with (self.directory/'cases.jsonl').open('a') as stream:
            print(json.dumps(row, ensure_ascii=False), file=stream)
        print(f"{row['status']} {row['case']}", flush=True)

    def read_log(self, offset):
        with self.logfile.open('rb') as stream:
            stream.seek(offset)
            return stream.read().decode(errors='replace')

    def wait_idle(self):
        time.sleep(.7)
        def idle():
            log = self.read_log(0)
            started = log.rfind('STAGE6 batch started\n')
            completed = log.rfind('STAGE6 batch complete\n')
            return started < 0 or completed > started
        self.wait(idle)

    def preflight(self):
        marker = self.root/'.resource-only-v1'
        if not marker.is_file() or marker.is_symlink() or self.root.is_symlink():
            raise RuntimeError(f'Expected a marked managed root: {self.root}')
        for code in self.languages:
            required = (self.root/code/'index.html',
                        self.root/code/(VELOCITY+'.html'),
                        self.root/'.doctrees'/code/'environment.pickle')
            if not all(path.is_file() for path in required):
                raise RuntimeError(f'Missing warm {code} Manual artifacts')
            if not self.args.fixture and sum(1 for _ in (self.root/'.doctrees'/code).rglob('*.doctree')) < 1000:
                raise RuntimeError(f'The {code} build does not contain the complete warm Manual')
        # Resolve exactly the same startup receipt as the launcher. Refuse cold/reconciliation runs.
        probe = (
            "import launcher, incremental_build.warm_start as warm;"
            "from resources.static_assets import package_roots;"
            "from resources.generated_assets import language_codes;"
            "import sys;"
            "args=launcher._parse(['build',*sys.argv[1:]]);"
            "config=launcher.resolve(args);codes=language_codes(config.language_codes);"
            "sys.exit(0 if warm.matches(config,codes,warm.inputs(config,codes,package_roots())) else 2)"
        )
        validation = subprocess.run([sys.executable, '-c', probe, *self.options], env={
            **self.env, 'PYTHONPATH': str(self.repo/'tools')
        }, cwd=self.repo, capture_output=True, text=True)
        if validation.returncode:
            (self.directory/'preflight.log').write_text(validation.stdout+validation.stderr)
            raise RuntimeError('The warm receipt does not match the requested build. No build or source edit was started.')
        self.warm_preflight = True

    @contextmanager
    def exclusive(self):
        if not (self.root/'.resource-only-v1').is_file():
            raise RuntimeError(f'Missing managed root: {self.root}')
        with os.fdopen(os.open(self.root/'.manual-warm-benchmark.lock',
                               os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # Another coordinator owns its output and log. Leave it running.
            with os.fdopen(os.open(self.root/'.stage6-session.lock',
                                   os.O_RDWR | os.O_NOFOLLOW), 'a') as session:
                try:
                    fcntl.flock(session, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError as exc:
                    raise RuntimeError('A managed build or LiveHTML session already owns this root. '
                                       'Stop it explicitly before benchmarking.') from exc
            yield

    def cold_build(self):
        """Warm a root the benchmark has just created with one ordinary managed build (not a timed case).

        The same launcher command and options as the warm one-shot of
        :meth:`warm_start`, without its timeout: a first build of the root is
        cold. On a full Manual checkout it is a full Manual build.

        The build runs in its own process group. If the benchmark is
        interrupted (SIGINT, or SIGTERM through :func:`stop_on_signal`), the
        whole group is stopped and waited for, so no orphaned Sphinx process
        keeps the root's session lock and :func:`remove_benchmark_root` can
        remove the root.
        """
        with (self.directory/'cold-build.log').open('w') as log:
            build = subprocess.Popen([*self.command, 'build', *self.options], env=self.env, stdout=log,
                                     stderr=subprocess.STDOUT, cwd=self.repo, start_new_session=True)
            try:
                status = build.wait()
            except BaseException:
                stop_process_group(build, self.args.timeout)
                raise
        if status:
            raise subprocess.CalledProcessError(status, build.args)

    def warm_start(self):
        if not self.warm_preflight:
            raise RuntimeError('Warm preflight required')
        before = snapshot(self.root)
        start = time.monotonic()
        with (self.directory/'one-shot.log').open('w') as log:
            subprocess.run([*self.command, 'build', *self.options], env=self.env,
                           stdout=log, stderr=subprocess.STDOUT, cwd=self.repo, check=True,
                           timeout=self.args.timeout)
        elapsed = time.monotonic() - start
        log = (self.directory/'one-shot.log').read_text(errors='replace')
        counters = output_changes(self.root, before, snapshot(self.root), log)
        good = ('Managed build verified; build stages skipped' in log and
                not any(counters[name] for name in ('html', 'doctrees', 'mo_files', 'shared_files',
                                                     'link_changes', 'search_indexes', 'sphinx')))
        self.add({'case': 'unchanged warm one-shot', 'trial': 1, 'batch_s': elapsed,
                  **counters, 'status': 'PASS' if good else 'FAIL'})
        if not good:
            raise RuntimeError('The one-shot build did not take the verified warm path')

        before = snapshot(self.root)
        start = self.start_watcher()
        readiness = {}
        def ready():
            for code in self.languages:
                if code not in readiness and self.read_http(f'/{code}/{VELOCITY}.html')[0] == 200:
                    readiness[code] = time.monotonic() - start
            return len(readiness) == len(self.languages)
        self.wait(ready)
        log = self.read_log(0)
        counters = output_changes(self.root, before, snapshot(self.root), log)
        good = ('STAGE6 startup verified; build stages skipped' in log and
                not any(counters[name] for name in ('html', 'doctrees', 'mo_files', 'shared_files',
                                                     'link_changes', 'search_indexes', 'sphinx')))
        self.add({'case': 'unchanged warm LiveHTML startup', 'trial': 1, 'http_s': readiness,
                  'batch_s': None, **counters, 'status': 'PASS' if good else 'FAIL'})
        if not good:
            raise RuntimeError('LiveHTML did not take the verified warm path')
        script = '_static/js/version_switch.js'
        if not self.args.fixture or (self.root/'shared'/script).is_file():
            urls = ('/shared/' + script, *(f'/{lang}/{script}?v=ba369e63'
                                           for lang in self.languages if lang != 'en'))
            expected = (self.root/'shared'/script, *(self.root/lang/script
                                                    for lang in self.languages if lang != 'en'))
            delivered = all(self.read_http(url) == (200, path.read_bytes())
                            for url, path in zip(urls, expected))
            local_switch = all(status == 200 and b'local-dev-switcher' in page
                               and b'_static/js/version_switch.js' not in page
                               for status, page in (self.read_http(f'/{lang}/index.html')
                                                    for lang in self.languages))
            self.add({'case': 'Local version and language selector', 'trial': 1,
                      'status': 'PASS' if delivered and local_switch else 'FAIL'})

    def start_watcher(self):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        self.base = f'http://127.0.0.1:{port}'
        start = time.monotonic()
        with self.logfile.open('w') as log:
            self.proc = subprocess.Popen([*self.command, 'liveall', *self.options,
                                          '--no-open', '--port', str(port)], env=self.env,
                                         stdout=log, stderr=subprocess.STDOUT, cwd=self.repo)
        return start

    def measure(self, case, trial, source, data, checks, *, before_checks=None,
                validate=None, after_check=None, grace=None, edits=(), settled=False,
                search_checks=None, reload_paths=None, http_files=None, workload=None, resident_find=False):
        self.wait_idle()
        before = snapshot(self.root)
        offset = self.logfile.stat().st_size
        search_checks = search_checks or {}
        reload_paths = reload_paths or {}
        search_paths = {code: self.root/code/'searchindex.pkl.gz' for code in search_checks}
        search_before = {code: file_version(path.stat()) for code, path in search_paths.items()}
        reload_before = {code: self.reload_token(path) for code, path in reload_paths.items()}
        http_files = http_files or {}
        html_before = {key: file_version(path.stat()) for key, path in http_files.items()}
        for item, payload in ((source, data), *edits):
            if not item.edited:
                self.pending_cleanup[item] = before_checks or {}
            item.write(payload)
        start = time.monotonic()
        saved = datetime.now().astimezone().isoformat()
        http, search, refresh = {}, {}, {}
        render_ack, cache_persisted = {}, {}
        batch = None
        reload_probe = start

        def done():
            nonlocal batch, reload_probe
            log = self.read_log(offset)
            failures = watcher_failures(log)
            if failures:
                raise RuntimeError(failures[0])
            if batch is None and 'STAGE6 batch complete' in log:
                batch = time.monotonic() - start
            for code in self.languages:
                if f'STAGE6 render acknowledged {code}\n' in log:
                    render_ack.setdefault(code, time.monotonic() - start)
                if f'STAGE6 deferred cache installed {code} ' in log:
                    cache_persisted.setdefault(code, time.monotonic() - start)
            for key, check in checks.items():
                if key in http or (settled and batch is None):
                    continue
                # A changed file is a trigger to probe; only the HTTP body proves publication.
                observed = None
                if key in http_files and not resident_find:
                    observed = file_version(http_files[key].stat())
                    if observed == html_before[key]:
                        continue
                result = check()
                if result:
                    received = result.received_at if isinstance(result, VerifiedPage) else time.monotonic()
                    if observed is None or file_version(http_files[key].stat()) == observed:
                        http[key] = received - start
            if time.monotonic() >= reload_probe:
                for key, path in reload_paths.items():
                    if key not in refresh and self.reload_token(path) > reload_before[key]:
                        refresh[key] = time.monotonic() - start
                reload_probe = time.monotonic() + .050
            for key, check in search_checks.items():
                if (key not in search and (resident_find or file_version(search_paths[key].stat()) != search_before[key])
                        and check()):
                    search[key] = time.monotonic() - start
            complete = (len(http) == len(checks) and len(search) == len(search_checks)
                        and len(refresh) == len(reload_paths))
            if (grace is not None and batch is not None and not complete
                    and time.monotonic() - start - batch > grace):
                missing = sorted((checks.keys() - http.keys()) | (search_checks.keys() - search.keys())
                                 | (reload_paths.keys() - refresh.keys()))
                raise Conflict(f'HTTP verification failed after batch completion for {missing}')
            return batch is not None and complete

        failure = None
        try:
            self.wait(done)
        except (RuntimeError, TimeoutError, OSError) as exc:
            failure = str(exc)
        if after_check and (batch is not None or failure is None):
            try:
                after_check()
            except (RuntimeError, OSError) as exc:
                failure = ' '.join(filter(None, (failure, str(exc))))
        end = time.monotonic()
        log = self.read_log(offset)
        counters = output_changes(self.root, before, snapshot(self.root), log)
        counters['warnings'] = [line for line in log.splitlines() if 'WARNING:' in line or 'ERROR:' in line]
        if validate:
            try:
                validate(counters)
            except Conflict as exc:
                failure = ' '.join(filter(None, (failure, str(exc))))
        if workload == 'mihr-paragraph':
            counters.update(mihr_outcomes(log),
                            final_html_sha256={key: sha256(path.read_bytes()).hexdigest()
                                                for key, path in http_files.items()})
        self.add({'case': case, 'trial': trial, 'workload': workload, 'saved_at': saved, 'started_monotonic': start,
                  'ended_monotonic': end, 'http_s': http, 'search_http_s': search,
                  'refresh_http_s': refresh, 'batch_s': batch,
                  'render_ack_s': render_ack, 'cache_persisted_s': cache_persisted,
                  **counters, 'status': 'FAIL' if failure else 'PASS', 'diagnostic': failure})
        if failure and (self.proc is None or self.proc.poll() is not None):
            raise Conflict(f'{case}: {failure}')

    def cycle(self, case, trial, source, data, changed, restored, **kwargs):
        self.measure(case, trial, source, data, changed, before_checks=restored, **kwargs)
        self.measure(case+' restoration', trial, source, source.original, restored, **kwargs)

    def rapid_restoration(self, trial, lang, source, original, data, validate):
        """Save the restoration as soon as the edited page is fully available."""
        self.wait_idle()
        before = snapshot(self.root)
        offset = self.logfile.stat().st_size
        url = f'/{lang}/{VELOCITY}.html'
        path = self.root/lang/(VELOCITY+'.html')
        updated = original+SUFFIX
        self.pending_cleanup[source] = {lang: lambda: self.translation_page(url, original, absent=updated)}
        timings = []

        def save(payload, expected, absent=None):
            stamp = file_version(path.stat())
            source.write(payload)
            saved = time.monotonic()

            def received():
                observed = file_version(path.stat())
                if observed == stamp:
                    return False
                proof = self.translation_page(url, expected, absent=absent)
                if proof and file_version(path.stat()) == observed:
                    timings.append(proof.received_at-saved)
                    return True
                return False

            self.wait(received)
            return saved

        save(data, updated)
        restoration_log = self.logfile.stat().st_size
        restored_at = save(source.original, original, absent=updated)
        batch = None

        def published():
            nonlocal batch
            log = self.read_log(restoration_log)
            failures = watcher_failures(log)
            if failures:
                raise Conflict(failures[0])
            if 'STAGE6 batch complete' not in log:
                return False
            if batch is None:
                batch = time.monotonic()-restored_at
            return self.search_contains(lang, VELOCITY, original) and not self.search_contains(lang, VELOCITY, updated)

        self.wait(published)
        scope = output_changes(self.root, before, snapshot(self.root), self.read_log(offset))
        validate(scope)
        receipt = self.root/'.translation_cache'/f'{lang}.compile-receipt.json'
        final = json.loads(receipt.read_bytes())
        if final['input_fingerprint'] != sha256(source.original).hexdigest() or final.get('cache_deferred'):
            raise Conflict(f'{lang} restoration is missing a completed compiler cache')
        self.add({'case': f'{lang} edit followed by rapid restoration', 'trial': trial,
                  'http_s': {'edit': timings[0], 'restore': timings[1]}, 'batch_s': batch,
                  **scope, 'status': 'PASS'})

    def cleanup(self):
        """Restore only sources still at the benchmark's last written identity."""
        for source in reversed(self.sources):
            if not source.edited:
                continue
            try:
                before = self.pending_cleanup.get(source, {})
                if self.proc and self.proc.poll() is None:
                    self.measure('emergency restoration '+source.path.name, 0, source,
                                 source.original, before)
                else:
                    source.write(source.original)
                    self.add({'case': 'emergency restoration '+source.path.name, 'trial': 0,
                              'status': 'FAIL', 'diagnostic': 'Source restored. HTTP restoration could not be verified.'})
            except (Conflict, RuntimeError, OSError) as exc:
                self.add({'case': 'cleanup '+source.path.name, 'trial': 0,
                          'status': 'FAIL', 'diagnostic': str(exc)})

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            # Signal the child we spawned, not an arbitrary watcher at this build root.
            self.proc.send_signal(signal.SIGINT)
            status = self.proc.wait(timeout=self.args.timeout)
            if status not in (0, -signal.SIGINT, 130):
                raise RuntimeError(f'Watcher shutdown returned status {status}')

    def measure_paragraph(self, trial, source):
        token = f'{self.key}-{trial}'

        def checks(present):
            return {lang: lambda lang=lang: self.contains(f'/{lang}/copyright.html', token, present)
                    for lang in self.languages}

        dependents = newer_image_dependents(self.root, source.path, self.languages)

        def scope(row):
            expected = {f'.doctrees/{lang}/copyright.doctree' for lang in self.languages}
            updated = set(row['doctrees'])
            if not (expected <= updated <= expected | dependents and not row['shared_files']
                    and not row['link_changes']):
                raise Conflict('Unexpected RST or resource scope')
            row['deferred_image_dependents'] = sorted(updated - expected)

        self.cycle('English RST paragraph', trial, source,
                   source.original+b'\n\n'+token.encode()+b'\n',
                   checks(True), checks(False), validate=scope)

    def cases(self):
        def expect(condition, message):
            if not condition:
                raise Conflict(message)

        def no_doc_work(row):
            expect(not (row['sphinx'] or row['html'] or row['doctrees'] or row['mo_files']),
                   'Unexpected document or MO work')

        def po_scope(row, lang, pages, parents):
            allowed = {f'.doctrees/{lang}/{page}.doctree' for page in pages}
            shards = {f'.i18n_shards/locale/{lang}/LC_MESSAGES/{page}.mo' for page in pages}
            published = set(row['document_html'])
            required = {f'{lang}/{page}.html' for page in pages}
            if parents is not None:
                allowed_parents = {f'{lang}/{parent}.html' for page in pages for parent in parents.get(page, ())}
                expect(required <= published <= required | allowed_parents,
                       f'Unexpected {lang} HTML document publication: {sorted(published)}')
            expect(set(row['doctrees']) == allowed and not row['shared_files']
                   and not row['link_changes'] and all(p.startswith(f'{lang}/') for p in row['html'])
                   and set(row['mo_files']) == shards
                   and row['search_heading_scans'] == 0 and row['search_full_discovery'] == 0,
                   f'The translation rendered outside the expected {lang} document scope')

        if self.args.source_only:
            copyright = self.source(self.repo/'manual/copyright.rst')
            for trial in range(1, self.args.repeats + 1):
                self.measure_paragraph(trial, copyright)
            return

        po = self.source(self.repo/'locale/vi/LC_MESSAGES/blender_manual.po')
        from manual_removal_matrix import run_removal_matrix

        if self.args.removals_only:
            run_removal_matrix(self, po, IMAGE, Conflict)
            return
        if getattr(self.args, 'mihr_paragraph', False):
            def revised(text):
                return text.removesuffix('.') + ' trong bản xem thử.'

            reference = f'#: ../../manual/{MIHR_PAGE}.rst:12'.encode()
            original, changed = translation_sample(po.original, msgid=MIHR_PARAGRAPH, reference=reference,
                                                   replacement=revised)
            page = f'/vi/{MIHR_PAGE}.html'
            path = self.root / page.lstrip('/')
            parent = self.publication_scope('vi')
            for trial in range(1, self.args.repeats + 1):
                for label, data, present, absent in (
                        ('MIHR paragraph edit', changed, revised(original), None),
                        ('MIHR paragraph restoration', po.original, original, revised(original))):
                    self.measure(label, trial, po, data, {'vi': lambda: self.translation_page(page, present, absent=absent)},
                                 validate=lambda row: po_scope(row, 'vi', (MIHR_PAGE,), parent),
                                 reload_paths={'vi': page}, http_files={'vi': path}, grace=8,
                                 search_checks={'vi': lambda: page in self.search_pages('vi', present)},
                                 workload='mihr-paragraph')
            return
        samples = {}
        for lang in self.languages:
            if lang == 'en' or (self.args.po_language and lang != self.args.po_language):
                continue
            source = po if lang == 'vi' else self.source(self.repo/'locale'/lang/'LC_MESSAGES/blender_manual.po')
            original, changed = translation_sample(source.original, ORIGINAL if lang == 'vi' else None)
            samples[lang] = source, original, changed

        parents = {lang: self.publication_scope(lang) for lang in samples}

        if self.args.po_burst:
            for trial in range(1, self.args.repeats+1):
                for lang, (source, original, data) in samples.items():
                    self.rapid_restoration(trial, lang, source, original, data,
                        lambda row: po_scope(row, lang, (VELOCITY,), parents[lang]))
            return

        def run_po(trial, sample_data=samples, *, name=None, pages=(VELOCITY,)):
            for lang, (source, original, data) in sample_data.items():
                case = 'Vietnamese PO' if lang == 'vi' else f'{lang} PO'
                if name:
                    case += f' · {name}'
                new_phrase = original + SUFFIX
                labels = [lang] if len(pages) == 1 else [f'{lang}/{page}' for page in pages]
                urls = {key: f'/{lang}/{page}.html' for key, page in zip(labels, pages)}
                edited = {key: lambda url=url: self.translation_page(url, new_phrase)
                          for key, url in urls.items()}
                restored = {key: lambda url=url: self.translation_page(url, original, absent=new_phrase)
                            for key, url in urls.items()}
                if not all(check() for check in restored.values()):
                    raise Conflict(f'The starting {lang} HTML differs from its exact PO entry')
                extras = dict(validate=lambda row: po_scope(row, lang, pages, parents[lang]), reload_paths=urls,
                              http_files={key: self.root/url.lstrip('/') for key, url in urls.items()}, grace=8,
                              workload='supplemental-po' if name else 'single-document-po')
                paths = set(urls.values())
                self.measure(case, trial, source, data, edited, before_checks=restored,
                             search_checks={lang: lambda: paths <= self.search_pages(lang, new_phrase)}, **extras)
                self.measure(case+' restoration', trial, source, source.original, restored,
                             search_checks={lang: lambda: paths <= self.search_pages(lang, original)
                                            and paths.isdisjoint(self.search_pages(lang, new_phrase))},
                             **extras)

        if self.args.po_only:
            for trial in range(1, self.args.repeats+1):
                run_po(trial)
            return
        if self.args.po_supplemental:
            for name, reference, pages in SUPPLEMENTAL_TRANSLATIONS:
                cases = {lang: (source, *translation_sample(source.original, msgid=name, reference=reference))
                         for lang, (source, _, _) in samples.items()}
                for trial in range(1, self.args.repeats + 1):
                    run_po(trial, cases, name=name, pages=pages)
            return
        self.multilingual_cases(samples, expect)
        copyright = self.source(self.repo/'manual/copyright.rst')
        css_path = 'css/theme_overrides.css'
        css = self.source(self.repo/'build_files/theme'/css_path)
        js_path = 'js/version_switch.js'
        script = self.source(self.repo/'build_files/theme'/js_path)
        shared_image = self.source(self.repo/'manual/images'/IMAGE)
        canonical = self.root/'shared/_images'/IMAGE
        css_output = self.root/'shared/_static'/css_path
        vi_image = f'/vi/_images/{IMAGE}'
        en_image = f'/shared/_images/{IMAGE}'
        orig_image = sha256(shared_image.original).digest()
        orig_css = sha256(css.original).digest()
        if (sha256(canonical.read_bytes()).digest() != orig_image
                or sha256(css_output.read_bytes()).digest() != orig_css):
            raise Conflict('Served image or stylesheet is stale before the benchmark')
        alias = self.repo/'locale/vi/images'/IMAGE
        override_path = self.repo/'locale/vi/_images'/IMAGE
        if alias.exists() or alias.is_symlink() or override_path.exists() or override_path.is_symlink():
            raise Conflict('The selected image already has a Vietnamese override')
        if any((self.repo/'locale/en'/folder/IMAGE).exists() for folder in ('images', '_images')):
            raise Conflict('The selected image already has an English override')
        if not self.content(en_image, orig_image) or not self.content(vi_image, orig_image):
            raise Conflict('English and Vietnamese must initially serve the original shared image')
        override_dir = override_path.parent
        if override_dir.resolve() != override_dir:
            raise Conflict(f'Unsafe override directory: {override_dir}')
        override = self.source(override_path, create=True, create_parent=True)
        try:
            for trial in range(1, self.args.repeats+1):
                token = f'{self.key}-{trial}'
                run_po(trial)

                self.measure_paragraph(trial, copyright)

                slug = f'{self.key}-document-{trial}'
                entry = self.source(self.repo/'manual'/f'{slug}.rst', create=True)
                output_paths = [self.root/lang/f'{slug}.html' for lang in self.languages]
                output_paths += [self.root/'.doctrees'/lang/f'{slug}.doctree' for lang in self.languages]
                if any(path.exists() or path.is_symlink() for path in output_paths):
                    raise Conflict('Temporary benchmark document already has an output')
                title = f'Warm benchmark document {token}'
                payload = f':orphan:\n\n{title}\n{"=" * len(title)}\n\nVisible benchmark paragraph.\n'.encode()
                created = {lang: lambda lang=lang: self.contains(f'/{lang}/{slug}.html', title, True)
                           for lang in self.languages}
                removed = {lang: lambda lang=lang: self.read_http(f'/{lang}/{slug}.html')[0] in {404, 410}
                           for lang in self.languages}

                def capture_new():
                    for path in output_paths:
                        if path.is_symlink() or not path.is_file() or title.encode() not in path.read_bytes():
                            raise Conflict(f'Expected benchmark document artifact: {path}')

                self.measure('New RST document', trial, entry, payload, created,
                             before_checks=removed, after_check=capture_new)

                def removal():
                    # Check both published indexes without loading the project's pickled data.
                    for index in (self.root/'en/searchindex.js', self.root/'vi/searchindex.pkl.gz'):
                        if index.is_file():
                            opener = gzip.open if index.suffix == '.gz' else open
                            with opener(index, 'rb') as stream:
                                data = stream.read()
                            expect(slug.encode() not in data, f'Stale benchmark document in {index.name}')
                    for lang in self.languages:
                        status, body = self.read_http(f'/{lang}/index.html')
                        expect(status == 200 and slug.encode() not in body,
                               f'Unexpected benchmark navigation in {lang}')
                    expect(not any(path.exists() for path in output_paths), 'Stale benchmark document artifacts')

                self.measure('New RST document removal', trial, entry, None, removed,
                             after_check=removal, grace=5)

                one = image_variant(shared_image.original, 'Ảnh Kiểm Thử Tiếng Việt', '#25304a')
                two = image_variant(shared_image.original, 'Ảnh Kiểm Thử Tiếng Việt 2', '#4f2333')

                def image_checks(content):
                    return {'vi': lambda: self.content(vi_image, sha256(content).digest())}

                def check_canonical():
                    expect(sha256(canonical.read_bytes()).digest() == orig_image,
                           'The Vietnamese override changed the canonical English image')
                    expect(self.content(en_image, orig_image), 'The Vietnamese override changed English HTTP output')

                def override_links(row, links):
                    no_doc_work(row)
                    expect(set(row['link_changes']) == links and not row['shared_files'],
                           'Unexpected image override publication scope')

                vi_link = {f'vi/_images/{IMAGE}'}
                self.measure('Vietnamese override creation', trial, override, one, image_checks(one),
                             before_checks=image_checks(shared_image.original), after_check=check_canonical,
                             validate=lambda row: override_links(row, vi_link))
                self.measure('Vietnamese override modification', trial, override, two, image_checks(two),
                             after_check=check_canonical, validate=lambda row: override_links(row, set()))
                self.measure('Vietnamese override removal', trial, override, None,
                             image_checks(shared_image.original), after_check=check_canonical,
                             validate=lambda row: override_links(row, vi_link))

                variant = image_variant(shared_image.original, token, '#25443a')

                def shared_scope(row):
                    no_doc_work(row)
                    expect(not row['link_changes'] and row['shared_files'] == [f'shared/_images/{IMAGE}'],
                           'Unexpected shared image publication scope')
                    records = row['reported_resource_operations']
                    expect(sum(r.get('_images', {}).get('copied', 0) for r in records) == 1,
                           'Expected one shared image replacement')

                def image_delivery(data):
                    digest = sha256(data).digest()
                    return {lang: lambda lang=lang: self.content(
                        en_image if lang == 'en' else f'/{lang}/_images/{IMAGE}', digest)
                        for lang in self.languages}

                self.cycle('Shared image', trial, shared_image, variant,
                           image_delivery(variant), image_delivery(shared_image.original),
                           validate=shared_scope)

                node_wrangler = 'addons/node_wrangler'
                from PIL import Image

                with Image.open(io.BytesIO(shared_image.original)) as original:
                    enlarged = original.resize((original.width + 1, original.height))
                    info = {key: original.info[key] for key in ('dpi', 'icc_profile', 'exif')
                            if key in original.info}
                    rendered = io.BytesIO()
                    enlarged.save(rendered, format='PNG', **info)

                def geometry_scope(row):
                    expect(set(row['doctrees']) == {f'.doctrees/{lang}/{node_wrangler}.doctree'
                                                   for lang in self.languages}
                           and row['shared_files'] == [f'shared/_images/{IMAGE}']
                           and not row['link_changes'] and not row['mo_files'],
                           'Image geometry edit did not rebuild exactly the image owner in each language')

                wider = rendered.getvalue()
                self.cycle('Shared image geometry', trial, shared_image, wider,
                           image_delivery(wider), image_delivery(shared_image.original),
                           validate=geometry_scope)

                css_plus = css.original+b'\n/* '+token.encode()+b' */\n'

                def css_scope(row):
                    no_doc_work(row)
                    expect(not row['link_changes'] and row['shared_files'] == [f'shared/_static/{css_path}'],
                           'Unexpected shared stylesheet publication scope')

                self.cycle('Shared CSS', trial, css, css_plus,
                           {'shared': lambda: self.content('/shared/_static/'+css_path, sha256(css_plus).digest())},
                           {'shared': lambda: self.content('/shared/_static/'+css_path, orig_css)},
                           validate=css_scope)
                js_data = script.original + b'\n/* ' + token.encode() + b' */\n'

                def js_checks(data):
                    digest = sha256(data).digest()
                    urls = (('en', '/shared/_static/'), *((lang, f'/{lang}/_static/')
                            for lang in self.languages if lang != 'en'))
                    return {lang: lambda prefix=prefix: self.content(prefix+js_path, digest)
                            for lang, prefix in urls}

                def js_scope(row):
                    no_doc_work(row)
                    expect(not row['link_changes'] and row['shared_files'] == [f'shared/_static/{js_path}'],
                           'Unexpected shared JavaScript publication scope')

                self.cycle('Shared JavaScript', trial, script, js_data, js_checks(js_data),
                           js_checks(script.original), validate=js_scope)

                newline = b'\r\n' if po.original.endswith(b'\r\n') else b'\n'
                self.cycle('PO formatting only', trial, po, po.original+newline, {}, {}, validate=no_doc_work)
        finally:
            self.cleanup()
            if override.created_parent is not None:
                try:
                    parent = override_dir.lstat()
                    if (parent.st_dev, parent.st_ino) == override.created_parent:
                        offset = self.logfile.stat().st_size
                        override_dir.rmdir()
                        if self.proc and self.proc.poll() is None:
                            started = time.monotonic()
                            try:
                                self.wait(lambda: 'STAGE6 batch complete' in self.read_log(offset))
                            except (RuntimeError, TimeoutError) as exc:
                                self.add({'case': 'temporary override directory cleanup', 'trial': 0,
                                          'status': 'FAIL', 'diagnostic': str(exc)})
                            else:
                                self.add({'case': 'temporary override directory cleanup', 'trial': 0,
                                          'batch_s': time.monotonic()-started, 'status': 'PASS'})
                except OSError:
                    pass

        run_removal_matrix(self, po, IMAGE, Conflict)
        self.wait_idle()
        offset = self.logfile.stat().st_size
        before = snapshot(self.root)
        start = time.monotonic()
        time.sleep(self.args.idle)
        elapsed = time.monotonic()-start
        row = output_changes(self.root, before, snapshot(self.root), self.read_log(offset))
        good = not any(row[key] for key in ('sphinx', 'compiler_invocations', 'html', 'doctrees',
                                            'mo_files', 'shared_files', 'link_changes', 'search_indexes',
                                            'completed_batches'))
        self.add({'case': 'sustained idle', 'trial': 1, 'idle_s': elapsed, **row,
                  'status': 'PASS' if good else 'FAIL'})

    def multilingual_cases(self, samples, expect):
        def scope(expected):
            def check(row):
                shards = {f'.i18n_shards/locale/{lang}/LC_MESSAGES/{page}.mo'
                          for lang, page in expected}
                doctrees = {f'.doctrees/{lang}/{page}.doctree' for lang, page in expected}
                expect(set(row['doctrees']) == doctrees and set(row['mo_files']) == shards
                       and not row['shared_files'] and not row['link_changes']
                       and row['search_heading_scans'] == 0 and not row['search_full_discovery'],
                       'Unexpected translation, document or search scope')
            return check

        vi, vi_original, vi_edited = samples['vi']
        second = 'Cường Độ Phát Xạ [Emission Strength]'
        pages = ('modeling/meshes/import_images_as_planes', 'render/shader_nodes/shader/volume_principled')
        _, combined = translation_sample(vi_edited, second, msgid='Emission Strength',
                                        reference=b'#: ../../manual/modeling/meshes/import_images_as_planes.rst:63')

        def union(present):
            return {'vi': lambda: all(self.contains(f'/vi/{page}.html', phrase+SUFFIX, present)
                                     and self.contains(f'/vi/{page}.html', phrase, True)
                                     for page, phrase in ((VELOCITY, vi_original), *((p, second) for p in pages)))}

        self.cycle('Distant Vietnamese PO edits', 1, vi, combined, union(True), union(False),
                   validate=scope({('vi', page) for page in (VELOCITY, *pages)}), grace=8)
        latest = ' Latest benchmark save'
        rapid = vi_edited.replace((vi_original+SUFFIX).encode(), (vi_original+latest).encode(), 1)
        url = f'/vi/{VELOCITY}.html'
        verify_latest = {'vi': lambda: self.contains(url, vi_original+latest, True)
                         and not self.contains(url, vi_original+SUFFIX, True)}
        verify_original = {'vi': lambda: self.contains(url, vi_original, True)
                           and not self.contains(url, vi_original+latest, True)}
        latest_scope = scope({('vi', VELOCITY)})
        self.measure('Rapid consecutive Vietnamese saves', 1, vi, vi_edited, verify_latest,
                     before_checks=verify_original, edits=((vi, rapid),), validate=latest_scope, grace=8,
                     search_checks={'vi': lambda: self.search_contains('vi', VELOCITY, vi_original+latest)})
        self.measure('Rapid consecutive Vietnamese saves restoration', 1, vi, vi.original,
                     verify_original, validate=latest_scope, grace=8)

        secondary = next((lang for lang in samples if lang != 'vi'), None)
        if secondary:
            another, original, edited = samples[secondary]

            def both(present):
                return {lang: lambda lang=lang, phrase=phrase: self.contains(
                    f'/{lang}/{VELOCITY}.html', phrase+SUFFIX, present)
                    for lang, phrase in (('vi', vi_original), (secondary, original))}

            check = scope({('vi', VELOCITY), (secondary, VELOCITY)})
            self.measure('Concurrent translated catalog edits', 1, vi, vi_edited, both(True),
                         edits=((another, edited),), before_checks=both(False), validate=check, grace=8)
            self.measure('Concurrent translated catalog restoration', 1, vi, vi.original,
                         both(False), edits=((another, another.original),), validate=check, grace=8)

        parent_slug = self.key + '-fragment-owner'
        fragment_name = self.key + '-fragment.rst.frag'
        parent = self.source(self.repo/'manual'/f'{parent_slug}.rst', create=True)
        fragment = self.source(self.repo/'manual'/fragment_name, create=True)
        parent_text = f':orphan:\n\nFragment benchmark\n==================\n\n.. include:: {fragment_name}\n'.encode()
        initial = 'Original fragment passage'
        added = 'Updated fragment passage'

        def visible(text):
            return {lang: lambda lang=lang: self.contains(f'/{lang}/{parent_slug}.html', text, True)
                    for lang in self.languages}

        def absent():
            return {lang: lambda lang=lang: self.read_http(f'/{lang}/{parent_slug}.html')[0] == 404
                    for lang in self.languages}

        def owner_scope(row):
            expect(set(row['doctrees']) == {f'.doctrees/{lang}/{parent_slug}.doctree'
                                           for lang in self.languages}
                   and not row['mo_files'] and not row['link_changes'] and not row['shared_files'],
                   'Included-fragment edit affected a non-owner or mutated resources or translations')

        self.measure('Included fragment setup', 1, fragment, (initial+'\n').encode(),
                     visible(initial), edits=((parent, parent_text),), before_checks=absent())
        self.measure('Included fragment edit', 1, fragment, (added+'\n').encode(),
                     visible(added), validate=owner_scope, grace=8)
        self.measure('Included fragment cleanup', 1, parent, None, absent(), edits=((fragment, None),))


def attach_audit(records, directory):
    path = directory/'io.jsonl'
    if not path.is_file():
        return
    events = []
    for line in path.read_text().splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            (directory/'audit-notes.txt').write_text('An incomplete audit record was omitted. See io.jsonl.')
    for row in records:
        if 'started_monotonic' not in row:
            continue
        start, end = row['started_monotonic'], row['ended_monotonic']
        counts, phases, callers = Counter(), Counter(), Counter()
        images = 0
        dispatch = []
        for event in events:
            if not start <= event['started'] <= end:
                continue
            if event['scope'] == 'phase':
                phase = event['phase']
                phases[phase] += event['ended'] - event['started']
                if phase == 'watcher_dispatch':
                    dispatch.append(event)
                continue
            if event['command'].endswith('manual_warm_benchmark.py'):
                continue
            counts.update(event['counts'])
            callers.update(event.get('callers', {}))
            images += sum(n for name, n in event['asset_reads'].items()
                          if Path(name).suffix.lower() in {'.png', '.jpg', '.jpeg', '.gif', '.svg', '.webp',
                                                          '.bmp', '.ico', '.tif', '.tiff', '.avif', '.svgz'})
        row['io'] = dict(counts)
        row['io_callers'] = dict(callers)
        row['image_content_opens'] = images
        row['phase_seconds'] = dict(phases)
        if dispatch:
            first, last = dispatch[0], dispatch[-1]
            row['watcher_dispatch_s'] = first['started'] - start
            row['cpu_seconds_in_watcher_batches'] = sum(event['cpu_seconds'] for event in dispatch)
            wall = sum(event['ended'] - event['started'] for event in dispatch)
            if wall:
                row['mean_watcher_and_children_cpu_percent'] = 100 * row['cpu_seconds_in_watcher_batches'] / wall
            row['cumulative_peak_rss'] = {key: last[key]
                                          for key in ('watcher_peak_rss', 'children_peak_rss', 'rss_unit')}
    with (directory/'audited-cases.jsonl').open('w') as stream:
        for row in records:
            print(json.dumps(row, ensure_ascii=False), file=stream)


def attach_phase_profile(records, directory):
    source = directory/'spans.jsonl'
    if not source.is_file():
        raise RuntimeError('The native phase profiler produced no data')
    spans = [json.loads(line) for line in source.read_text().splitlines()]
    for row in records:
        if 'started_monotonic' not in row:
            continue
        begin, end = row['started_monotonic'], row['ended_monotonic']
        durations = Counter()
        observed = []
        for span in spans:
            event = span['start_ns']/1e9
            if begin <= event <= end:
                observed.append(span)
                phase = span['phase']
                durations[phase] += (span['end_ns'] - span['start_ns']) / 1e9
                if phase in ('watchfiles_delivery', 'watcher_dispatch'):
                    row.setdefault('save_to_'+phase+'_s', event-begin)
        for label, commands in (('compiler', {'smart_mo_compile.py'}),
                                ('sphinx', {'sphinx-build', 'sphinx-build.exe'}),
                                ('search', {'index_builder.py'})):
            entries = [span['start_ns'] for span in observed if span['phase'] == 'python_profile_entry'
                       and Path(span.get('command', '')).name in commands]
            for span in observed:
                if span['phase'] == label+'_command':
                    start, stop = span['start_ns'], span['end_ns']
                    samples = [entry for entry in entries if start <= entry <= stop]
                    if samples:
                        durations[label+'_launch_to_python_profile'] += (min(samples)-start) / 1e9
        durations.pop('python_profile_entry', None)
        row['phase_seconds'] = dict(durations)
    with (directory/'profiled-cases.jsonl').open('w') as stream:
        for row in records:
            print(json.dumps(row, ensure_ascii=False), file=stream)


def report(records, destination, directory, args):
    def fmt(value):
        return f'{value:.3f}' if isinstance(value, (int, float)) else '—'

    lines = [
        '# Blender Manual warm incremental benchmark', '',
        ('Instrumented I/O run.' if args.audit else 'Timing run with selected Python call boundaries.'
         if args.phase_profile else 'Timing run with instrumentation disabled.'),
        'HTTP timings start after the source write and reflect the first verified response '
        'observed by the localhost probe. Single-translation timing uses the receipt time of the '
        'complete HTTP response and excludes the observer’s verification time. Batch timings use '
        'the watcher completion message. '
        f'Page observation polls every {args.poll_ms:g} ms plus HTTP and log access time. '
        'The reload endpoint is probed at intervals of at least 50 ms.',
        '', '| Case | Trial | First HTML (s) | Refresh signal (s) | Search HTTP (s) | Batch complete (s) | RST reads | HTML writes/removals | MO changes | Image copies | Link changes | Result |',
        '| --- | ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |',
    ]
    samples = defaultdict(list)
    def latency(row, key):
        return ', '.join(f'{code} {fmt(value)}' for code, value in row.get(key, {}).items()) or '—'
    for row in records:
        http = row.get('http_s') or {}
        counts = row.get('source_counts_from_sphinx', [])
        rst = sum(added+changed for added, changed, removed in counts) if counts else (0 if row.get('sphinx') == 0 else '—')
        if 'io' in row and 'sphinx_rst_parses' in row['io']:
            rst = row['io']['sphinx_rst_parses']
        images = sum(report.get('_images', {}).get('copied', 0) for report in row.get('reported_resource_operations', []))
        labels = ', '.join(f'{lang} {fmt(s)}' for lang,s in http.items()) or '—'
        duration = fmt(row.get('batch_s'))
        if 'idle_s' in row:
            duration = f"{fmt(row['idle_s'])} observed"
        lines.append(f"| {row['case']} | {row.get('trial', '—')} | {labels} | "
                     f"{latency(row, 'refresh_http_s')} | {latency(row, 'search_http_s')} | {duration} | "
                     f"{rst} | {len(row.get('html', []))} | {len(row.get('mo_files', []))} | "
                     f"{images} | {len(row.get('link_changes', {}))} | {row['status']} |")
        timings = {**http, 'batch': row.get('batch_s')}
        for label, field in (('refresh', 'refresh_http_s'), ('search', 'search_http_s'),
                             ('render ack', 'render_ack_s'), ('cache', 'cache_persisted_s')):
            timings.update({f'{label} {lang}': value for lang, value in row.get(field, {}).items()})
        for metric, value in timings.items():
            if value is not None:
                samples[row['case'], metric].append(value)
    lines.extend(['', '## Minimum, median, 95th percentile and maximum', '',
                  'Samples include observed timings from failed cases. A completed batch alone does not '
                  'indicate that HTTP verification passed.',
                  '',
                  '| Case | Measurement | Samples | Min (s) | Median (s) | P95 (s) | Max (s) |',
                  '| --- | --- | ---: | ---: | ---: | ---: | ---: |'])
    for (case, metric), values in samples.items():
        lines.append(f'| {case} | {metric} | {len(values)} | {min(values):.3f} | '
                     f'{statistics.median(values):.3f} | {percentile_95(values):.3f} | {max(values):.3f} |')
    if args.po_only:
        lines.extend(single_po_report(records, args))
    if args.audit:
        lines += ['', '## Audited work and phase timings', '',
                  '| Case | Trial | Dispatch (s) | Compiler (s) | Resources (s) | Sphinx (s) | Search (s) | PO parses | RST opens | Search RST scans | Resource scans | Stat/lstat | Asset opens | Image opens | Readlink |',
                  '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
        for row in records:
            if 'io' not in row:
                continue
            io_counts = Counter(row['io'])
            phases = row['phase_seconds']
            lines.append(f"| {row['case']} | {row['trial']} | {fmt(row.get('watcher_dispatch_s'))} | "
                         f"{fmt(phases.get('compiler'))} | {fmt(phases.get('resource_preparation'))} | "
                         f"{fmt(phases.get('sphinx'))} | {fmt(phases.get('search_index'))} | "
                         f"{io_counts['catalog_parses']} | {io_counts['rst_read_opens']} | "
                         f"{io_counts['search_rst_scans']} | {io_counts['resource_directory_scans']} | "
                         f"{io_counts['resource_stat'] + io_counts['resource_lstat']} | "
                         f"{io_counts['resource_read_opens']} | {row['image_content_opens']} | "
                         f"{io_counts['resource_readlink']} |")
        details = [(row, phase, value) for row in records for phase, value in
                   row.get('phase_seconds', {}).items() if phase not in {
                       'watcher_dispatch', 'compiler', 'resource_preparation', 'sphinx', 'search_index'}]
        if details:
            lines += ['', '### Nested phase observations', '',
                      'These phases can overlap or run in parallel across children. Their times do not sum to wall time.', '',
                      '| Case | Trial | Phase | Inclusive seconds |', '| --- | ---: | --- | ---: |']
            lines.extend(f"| {row['case']} | {row['trial']} | {phase} | {value:.3f} |"
                         for row, phase, value in details)
        lines += ['', 'Audited phase durations include Python profiling overhead. CPU seconds and cumulative '
                  'peak RSS are available in audited-cases.jsonl. Artifact byte sizes describe observed '
                  'outputs and are independent of physical bytes written by the filesystem.']
    if args.phase_profile:
        lines += ['', '## Instrumented phase durations', '',
                  'Nested spans can overlap. Save-to-watchfiles delivery includes native event detection '
                  'and debounce. The probe does not observe those two operations independently.', '',
                  '| Case | Trial | Phase | Seconds |', '| --- | ---: | --- | ---: |']
        for row in records:
            for field in ('save_to_watchfiles_delivery_s', 'save_to_watcher_dispatch_s'):
                if field in row:
                    lines.append(f'| {row["case"]} | {row["trial"]} | {field[:-2]} | {fmt(row[field])} |')
            for phase, duration in row.get('phase_seconds', {}).items():
                lines.append(f'| {row["case"]} | {row["trial"]} | {phase} | {fmt(duration)} |')
    lines += ['', '## Context and diagnostics', '',
              'The previous managed release measured 10.66 s for Copyright and 12.50 s for Node '
              'Wrangler through batch completion. Those were different PO edits. The previous '
              'same-dimension image edit had zero resource directory scans and 23 stat/lstat '
              'calls. Use the detailed receipts to compare equivalent work.',
              '', 'RST counts use Sphinx’s added/changed totals unless Python profiling supplies exact parser calls. '
              'Measurements lacking an observation are omitted. Formatting-only changes have no changed HTTP content to time.',
              '', f'Detailed diagnostics and source backups are in **{directory}**.']
    if records:
        notes = [f"- {row['case']}. {row['diagnostic']}" for row in records if row.get('diagnostic')]
        if notes:
            lines.extend(['', *notes])
    destination.write_text('\n'.join(lines)+'\n', encoding='utf-8')


def percentile_95(values):
    return sorted(values)[math.ceil(.95 * len(values)) - 1]


def single_po_report(records, args):
    languages = [code for code in args.languages if code != 'en'
                 and (args.po_language is None or code == args.po_language)]
    expected = args.repeats * 2
    complete = (expected * len(languages) >= 100 and len(languages) > 1
                and not args.fixture and not args.audit and not getattr(args, 'phase_profile', False)
                and not any(row['status'] != 'PASS' for row in records))
    fast = True
    lines = ['', '## Single-document translation target', '',
             'The target requires the median and nearest-rank P95 below one second in each tested '
             'language, at least 100 scheduled saves across multiple languages, correct HTML for '
             'every save and verified output scope. Missing and failed operations cannot pass.', '',
             '| Language | Scheduled | Recorded | Verified | Verified under 1 s | Median (s) | P95 (s) |',
             '| --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for code in languages:
        case = 'Vietnamese PO' if code == 'vi' else f'{code} PO'
        rows = [row for row in records if row.get('workload') == 'single-document-po'
                and row['case'] in {case, case+' restoration'}]
        timings = [row['http_s'][code] for row in rows if code in row.get('http_s', {})]
        verified = [row['http_s'][code] for row in rows
                    if row['status'] == 'PASS' and code in row.get('http_s', {})]
        med = statistics.median(timings) if timings else math.inf
        p95 = percentile_95(timings) if timings else math.inf
        complete &= len(rows) == len(verified) == expected
        fast &= med < 1 and p95 < 1
        med_text, p95_text = (f'{med:.3f}', f'{p95:.3f}') if timings else ('—', '—')
        lines.append(f'| {code} | {expected} | {len(rows)} | {len(verified)} | '
                     f'{sum(value < 1 for value in verified)} | {med_text} | {p95_text} |')
    state = 'pending' if not complete else 'pass' if fast else 'missed'
    lines.extend(['', f'**Subsecond acceptance: {state}.**'])
    return lines


def arguments() -> argparse.ArgumentParser:
    """The command line. ``--build-root`` has no real-root default (CP8 C5 L2)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-root', default=None,
                        help='A root this benchmark owns: a new name is created, marked and warmed by one '
                             f'managed build; an existing root must carry {BENCHMARK_ROOT_MARKER}. '
                             f'Default: a new {BENCHMARK_ROOT_PREFIX}<time> root')
    parser.add_argument('--keep-root', action='store_true',
                        help='Keep the benchmark-owned root for a later warm run instead of removing it')
    parser.add_argument('--langs', default='en,vi',
                        help='Configured languages to verify, including en and vi')
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--idle', type=float, default=30)
    parser.add_argument('--timeout', type=float, default=120)
    parser.add_argument('--poll-ms', type=float, default=100,
                        help='HTTP observation interval in milliseconds')
    parser.add_argument('--fast-livehtml', action='store_true',
                        help='Opt into the prewarmed managed translation path')
    instrumentation = parser.add_mutually_exclusive_group()
    instrumentation.add_argument('--audit', action='store_true')
    instrumentation.add_argument('--phase-profile', action='store_true',
                                 help='Time selected Python call boundaries in a separate instrumented run')
    parser.add_argument('--po-language', help='Restrict a --po-only run to one configured translation')
    focused = parser.add_mutually_exclusive_group()
    focused.add_argument('--removals-only', action='store_true', help='Run only the removal matrix')
    focused.add_argument('--po-only', action='store_true', help='Run only the Object Align edit and restoration')
    focused.add_argument('--po-supplemental', action='store_true',
                         help='Time an independent page and one translation referenced by two pages')
    focused.add_argument('--mihr-paragraph', action='store_true',
                         help='Time an existing Vietnamese plain-text Manual paragraph against native rendering')
    focused.add_argument('--po-burst', action='store_true',
                         help='Restore each edited translation as soon as its HTTP page is available')
    focused.add_argument('--source-only', action='store_true', help='Run only the shared RST edit and restoration')
    parser.add_argument('--fixture', action='store_true', help='Permit an explicitly marked small test build')
    return parser


def main():
    parser = arguments()
    args = parser.parse_args()
    args.languages = tuple(dict.fromkeys(args.langs.split(',')))
    if not {'en', 'vi'} <= set(args.languages) or not all(
        re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', code) for code in args.languages
    ):
        parser.error('--langs must include en and vi, using configured language codes')
    if args.po_language and (not (args.po_only or args.po_supplemental or args.po_burst) or args.po_language == 'en'
                             or args.po_language not in args.languages):
        parser.error('--po-language requires a focused PO workload and a configured translated language')
    if args.repeats < 1 or args.timeout <= 0 or args.idle < 1:
        parser.error('Use positive repeats, timeout and idle durations')
    if not 1 <= args.poll_ms <= 1000:
        parser.error('--poll-ms must be between 1 and 1000')
    if args.phase_profile and not hasattr(sys, 'monitoring'):
        parser.error('--phase-profile requires CPython monitoring support')
    try:
        repo = Path(os.environ['BLENDER_DOC_EN']).resolve(strict=True)
        downloads = Path(os.environ['CHROME_DOWNLOADS']).resolve(strict=True)
    except (KeyError, OSError) as exc:
        parser.error(f'Set BLENDER_DOC_EN and CHROME_DOWNLOADS to existing directories: {exc}')
    if args.fixture and not (repo/'.manual-acceptance-fixture').is_file():
        parser.error('--fixture requires a marked disposable checkout')
    timestamp = datetime.now().astimezone().strftime('%Y%m%d-%H%M%S')
    try:
        root, created = benchmark_root(repo, args.build_root or BENCHMARK_ROOT_PREFIX + timestamp)
    except ValueError as exc:
        parser.error(str(exc))
    directory = Path(mkdtemp(prefix=f'BLENDER-WARM-BENCHMARK-{timestamp}-', dir=downloads))
    print(f'Benchmark logs and progress are in {directory}', flush=True)
    destination = directory.with_suffix('.md')
    job = Benchmark(repo, root, directory, args)
    packages = {}
    for name in ('Sphinx', 'Furo', 'watchfiles', 'Pillow', 'sphinx-intl'):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    (directory/'environment.json').write_text(json.dumps({
        'checkout': str(repo), 'build_root': str(root), 'python': sys.executable,
        'python_version': sys.version, 'packages': packages, 'launcher_options': job.options,
        'repeats': args.repeats, 'audit': args.audit, 'phase_profile': args.phase_profile,
        'poll_ms': args.poll_ms, 'fast_livehtml': args.fast_livehtml,
        'root_created': created, 'keep_root': args.keep_root,
    }, indent=2))
    signal.signal(signal.SIGTERM, stop_on_signal)
    try:
        if created:
            job.cold_build()
        with job.exclusive():
            versions = implementation_versions(repo)
            try:
                job.preflight()
                job.warm_start()
                job.cases()
            finally:
                signal.signal(signal.SIGINT, signal.SIG_IGN)
                signal.signal(signal.SIGTERM, signal.SIG_IGN)
                try:
                    job.cleanup()
                finally:
                    job.stop()
            failures = watcher_failures(job.read_log(0))
            if failures:
                job.add({'case': 'watcher batch failures', 'status': 'FAIL',
                         'diagnostic': ' | '.join(failures)})
            current = implementation_versions(repo)
            changed = sorted(path for path in versions.keys() | current.keys()
                             if versions.get(path) != current.get(path))
            if changed:
                job.add({'case': 'stable build code', 'status': 'FAIL',
                         'diagnostic': 'Build code changed during the benchmark: ' + ', '.join(changed)})
    except (Exception, KeyboardInterrupt) as exc:
        job.add({'case': 'benchmark exit', 'status': 'FAIL', 'diagnostic': str(exc)})
    finally:
        if not args.keep_root:
            kept = remove_benchmark_root(root, job.proc)
            job.add({'case': 'benchmark root cleanup', 'status': 'PASS' if kept is None else 'FAIL',
                     'diagnostic': f'kept {root}: {kept}' if kept else f'removed {root}'})
        if args.audit:
            attach_audit(job.records, directory)
        if args.phase_profile:
            try:
                attach_phase_profile(job.records, directory)
            except (OSError, ValueError, RuntimeError) as exc:
                job.add({'case': 'phase profile', 'status': 'FAIL', 'diagnostic': str(exc)})
        report(job.records, destination, directory, args)
        print(destination)
    return int(any(row['status'] == 'FAIL' for row in job.records))


if __name__ == '__main__':
    raise SystemExit(main())
