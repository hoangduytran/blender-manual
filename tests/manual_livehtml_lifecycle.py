#!/usr/bin/env python3
"""Exercise the native watcher lifecycle in a marked, warm full Manual fixture."""

import argparse
import gettext
from hashlib import sha256
import json
import os
from pathlib import Path
import pickle
import signal
from stat import S_IMODE
import sys
from tempfile import NamedTemporaryFile
import time
from types import SimpleNamespace
from urllib.parse import urlencode

from manual_acceptance_metrics import output_changes, snapshot
from manual_warm_benchmark import (
    Benchmark, Conflict, Source, VELOCITY, file_version, stop_on_signal, watcher_failures,
)


LANGUAGES = ('en', 'vi', 'fr')
TARGETS = ('vi', 'fr')


def atomic_file(path, data, *, expected=None):
    if path.resolve() != path:
        raise Conflict(f'Linked file: {path}')
    mode = S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    with NamedTemporaryFile(dir=path.parent, prefix=f'.{path.name}.', suffix='.tmp',
                            delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())
            stream.close()
            if expected is not None and file_version(path.stat()) != expected:
                raise Conflict(f'Concurrent catalogue change: {path}')
            os.replace(staged, path)
        finally:
            staged.unlink(missing_ok=True)


class AtomicCatalogue(Source):
    def _write(self, data):
        if self.read() != (self.current, self.version):
            raise Conflict(f'Concurrent catalogue change: {self.path}')
        atomic_file(self.path, data, expected=self.version)
        self.current, self.version = data, file_version(self.path.stat())


class Lifecycle:
    def __init__(self, job):
        self.job = job
        self.manual = job.repo / 'manual'
        self.origin = job.key
        self.moved = job.key + '-moved'
        self.parent = job.key + '-parent'
        self.child = self.origin + '/child'
        self.renamed = self.origin + '/renamed'
        self.peer = self.origin + '/nested/peer'
        self.moved_child = self.moved + '/renamed'
        self.moved_peer = self.moved + '/nested/peer'
        self.slugs = (self.parent, self.child, self.renamed, self.peer,
                      self.moved_child, self.moved_peer)
        paths = [*map(self.rst, self.slugs), self.manual/self.origin, self.manual/self.moved]
        if any(path.exists() or path.is_symlink() for path in paths):
            raise Conflict('Generated fixture source names are already in use')
        self.po = {
            code: AtomicCatalogue(job.repo/'locale'/code/'LC_MESSAGES/blender_manual.po',
                                  job.directory/f'{code}-original.po')
            for code in TARGETS
        }
        self.messages = {
            'child': {code: text + f' {job.key}.' for code, text in (
                ('en', 'Lifecycle child'), ('vi', 'Kiểm tra vòng đời'), ('fr', 'Cycle de vie'))},
            'peer': {code: text + f' {job.key}.' for code, text in (
                ('en', 'Lifecycle peer'), ('vi', 'Trang kiểm tra khác'), ('fr', 'Page de contrôle'))},
        }
        self.marker = f'Updated source {job.key}.'
        self.needs_cleanup = False
        self.reference_source = self.rst(VELOCITY)
        self.reference_version = file_version(self.reference_source.stat())
        self.glob_outputs = self.native_glob_outputs()

    def native_glob_outputs(self):
        """Identify native glob-toctree work when the source inventory changes."""
        outputs = set()
        for code in LANGUAGES:
            environment = self.job.root/'.doctrees'/code/'environment.pickle'
            with environment.open('rb') as stream:
                env = pickle.load(stream)
            globs = set(env.glob_toctrees)
            html = globs.union(*(env.files_to_rebuild.get(doc, ()) for doc in globs))
            outputs.update(self.artifact(code, doc, 'html').relative_to(self.job.root).as_posix()
                           for doc in html)
            outputs.update(self.artifact(code, doc, 'doctree').relative_to(self.job.root).as_posix()
                           for doc in globs)
        return outputs

    def rst(self, slug):
        return self.manual / f'{slug}.rst'

    def artifact(self, code, slug, kind):
        if kind == 'html':
            return self.job.root/code/f'{slug}.html'
        if kind == 'doctree':
            return self.job.root/'.doctrees'/code/f'{slug}.doctree'
        return self.job.root/'.i18n_shards/locale'/code/'LC_MESSAGES'/f'{slug}.mo'

    def parent_page(self, *links):
        atomic_file(self.rst(self.parent), (
            ':orphan:\n\nLifecycle parent\n================\n\n'
            + ('.. toctree::\n\n' + ''.join(f'   {link}\n' for link in links) if links else '')
        ).encode())

    def page(self, slug, key, *, updated=False):
        atomic_file(self.rst(slug), (
            f':orphan:\n\nLifecycle {key}\n{"=" * (10 + len(key))}\n\n{self.messages[key]["en"]}\n'
            + ('\n' + self.marker + '\n' if updated else '')
        ).encode())

    def add(self):
        self.needs_cleanup = True
        self.rst(self.peer).parent.mkdir(parents=True)
        self.page(self.child, 'child')
        self.page(self.peer, 'peer')
        self.parent_page(self.child, self.peer)
        for code, po in self.po.items():
            additions = ''.join(
                f'\n\n#: ../../manual/{slug}.rst:6\n'
                f'msgid {json.dumps(self.messages[key]["en"], ensure_ascii=False)}\n'
                f'msgstr {json.dumps(self.messages[key][code], ensure_ascii=False)}'
                for slug, key in ((self.child, 'child'), (self.peer, 'peer'))
            )
            po.write(po.original.rstrip(b'\n') + additions.encode() + b'\n')

    def edit_translation(self):
        po = self.po['vi']
        old = self.messages['child']['vi']
        new = f'Bản dịch đã cập nhật {self.job.key}.'
        if po.current.count(old.encode()) != 1:
            raise Conflict('Could not identify the one fixture translation')
        po.write(po.current.replace(old.encode(), new.encode(), 1))
        self.messages['child']['vi'] = new

    def move_references(self, pairs):
        for po in self.po.values():
            data = po.current
            for old, new in pairs:
                old_ref, new_ref = (f'../../manual/{slug}.rst:6'.encode() for slug in (old, new))
                if data.count(old_ref) != 1:
                    raise Conflict(f'Unexpected catalogue reference: {old}')
                data = data.replace(old_ref, new_ref, 1)
            po.write(data)

    def rename_file(self):
        self.rst(self.child).rename(self.rst(self.renamed))
        self.parent_page(self.renamed, self.peer)
        self.move_references(((self.child, self.renamed),))

    def rename_folder(self):
        (self.manual/self.origin).rename(self.manual/self.moved)
        self.parent_page(self.moved_child, self.moved_peer)
        self.move_references(((self.renamed, self.moved_child), (self.peer, self.moved_peer)))

    def cleanup(self):
        for slug in self.slugs:
            self.rst(slug).unlink(missing_ok=True)
        for folder in (self.origin+'/nested', self.origin, self.moved+'/nested', self.moved):
            path = self.manual/folder
            if path.is_dir() and not path.is_symlink():
                path.rmdir()
        for po in self.po.values():
            if po.edited:
                po.write(po.original)
        expected = {code: sha256(po.original).hexdigest() for code, po in self.po.items()}
        observed = {code: sha256(po.read()[0]).hexdigest() for code, po in self.po.items()}
        if observed != expected:
            raise Conflict('Original catalogue bytes were not restored')
        (self.job.directory/'restored-catalogues.json').write_text(
            json.dumps(observed, indent=2), encoding='utf-8')
        self.needs_cleanup = False

    def http_correct(self, code, active, links, updated):
        for slug in self.slugs:
            result = self.job.read_http(f'/{code}/{slug}.html')
            if slug == self.parent and links is not None:
                status, html = result
                if status != 200 or any(
                        (f'{target}.html'.encode() in html) != (target in links)
                        for target in self.slugs[1:]):
                    return False
            elif slug in active:
                status, html = result
                if (status != 200 or self.messages[active[slug]][code].encode() not in html
                        or (self.marker.encode() in html) != (updated and active[slug] == 'child')):
                    return False
            elif result[0] != 404:
                return False
        return True

    def find_correct(self, code, active):
        for key in self.messages:
            expected = {f'/{code}/{slug}.html' for slug, kind in active.items() if kind == key}
            status, body = self.job.read_http('/api/search?' + urlencode(
                {'lang': code, 'q': self.messages[key][code], 'regex': 0, 'limit': 100}
            ))
            if status != 200:
                return False
            hits = {hit['html_page'] for line in body.splitlines() if line.startswith(b'data: ')
                    for hit in json.loads(line[6:]).get('hits', [])}
            if hits != expected:
                return False
        return True

    def verify_disk(self, active, links, updated, orphan_keys):
        for code in LANGUAGES:
            body = (self.job.root/code/'searchindex.js').read_text(encoding='utf-8').strip()
            names = set(json.loads(body.removeprefix('Search.setIndex(').removesuffix(')'))['docnames'])
            for slug in self.slugs:
                key = active.get(slug)
                present = key is not None or (slug == self.parent and links is not None)
                html, doctree = (self.artifact(code, slug, kind) for kind in ('html', 'doctree'))
                if any(item.is_symlink() or item.is_file() != present for item in (html, doctree)):
                    raise Conflict(f'Unexpected native output ownership: {code}/{slug}')
                if (slug in names) != present:
                    raise Conflict(f'Unexpected native Find scope: {code}/{slug}')
                if key is not None:
                    with doctree.open('rb') as stream:
                        native_text = pickle.load(stream).astext()
                    if (self.messages[key][code] not in native_text
                            or (self.marker in native_text) != (updated and key == 'child')):
                        raise Conflict(f'Unexpected doctree text: {code}/{slug}')
                if code in TARGETS and slug != self.parent:
                    shard = self.artifact(code, slug, 'mo')
                    if shard.is_symlink() or shard.is_file() != present:
                        raise Conflict(f'Unexpected MO shard ownership: {code}/{slug}')
                    if present:
                        with shard.open('rb') as stream:
                            translated = gettext.GNUTranslations(stream).gettext(self.messages[key]['en'])
                        if translated != self.messages[key][code]:
                            raise Conflict(f'Unexpected native MO translation: {code}/{slug}')
            if code in TARGETS:
                orphan_path = self.artifact(code, '__orphan__', 'mo')
                if orphan_path.is_symlink():
                    raise Conflict(f'Linked orphan shard in {code}')
                if orphan_path.is_file():
                    with orphan_path.open('rb') as stream:
                        orphan = gettext.GNUTranslations(stream)
                else:
                    orphan = gettext.NullTranslations()
                for key, message in self.messages.items():
                    expected = message[code] if key in orphan_keys else message['en']
                    if orphan.gettext(message['en']) != expected:
                        raise Conflict(f'Incorrect orphan shard ownership: {code}/{key}')
                receipt = json.loads((self.job.root/'.translation_cache'/f'{code}.compile-receipt.json').read_bytes())
                if (receipt['invalidation_state']['pending'] or receipt.get('cache_deferred')
                        or receipt.get('reconciliation_required')):
                    raise Conflict(f'Unfinished pending state in {code}')

    def transition(self, label, operation, active, links, *, updated=True, po_only=False,
                   inventory=False, preserve_document_state=(), orphan_keys=(), allow_orphan=False):
        job = self.job
        job.wait_idle()
        before = snapshot(job.root)
        offset = job.logfile.stat().st_size
        operation()
        start = time.monotonic()
        http, find = {}, {}
        finished = None
        completed = 0

        def ready():
            nonlocal finished, completed
            log = job.read_log(offset)
            if failures := watcher_failures(log):
                raise Conflict(failures[0])
            count = log.count('STAGE6 batch complete')
            if count > completed:
                finished = time.monotonic()
                completed = count
            for code in LANGUAGES:
                if code not in http and self.http_correct(code, active, links, updated):
                    http[code] = time.monotonic() - start
            for code in TARGETS:
                if code not in find and self.find_correct(code, active):
                    find[code] = time.monotonic() - start
            if finished is not None and time.monotonic() > finished + 6:
                raise Conflict(f'Incomplete HTTP {sorted(http)} or Find {sorted(find)} after batch')
            return finished is not None and len(http) == len(LANGUAGES) and len(find) == len(TARGETS)

        failure = None
        try:
            job.wait(ready)
            job.wait_idle()
            if not all(self.http_correct(code, active, links, updated) for code in LANGUAGES):
                raise Conflict('HTTP content changed after completing the batch')
            if not all(self.find_correct(code, active) for code in TARGETS):
                raise Conflict('Find results changed after completing the batch')
            self.verify_disk(active, links, updated, orphan_keys)
        except (Conflict, OSError, TimeoutError, RuntimeError, ValueError) as exc:
            failure = str(exc)
        after = snapshot(job.root)
        log = job.read_log(offset)
        changed = output_changes(job.root, before, after, log)
        protected = {self.artifact(code, VELOCITY, kind).relative_to(job.root).as_posix()
                     for code in LANGUAGES for kind in ('html', 'doctree', 'mo')}
        protected.update(self.artifact(code, slug, kind).relative_to(job.root).as_posix()
                         for code in LANGUAGES for slug in preserve_document_state for kind in ('doctree', 'mo'))
        if po_only:
            protected.update(self.artifact(code, slug, kind).relative_to(job.root).as_posix()
                             for code in ('en', 'fr') for slug in (*active, self.parent)
                             for kind in ('html', 'doctree', 'mo'))
        changed_protected = sorted(path for path in protected if before.get(path) != after.get(path))
        outside = {path for name in ('document_html', 'doctrees', 'mo_files')
                   for path in changed[name] if job.key not in path}
        native_glob = outside & self.glob_outputs if inventory else set()
        orphan_shards = {self.artifact(code, '__orphan__', 'mo').relative_to(job.root).as_posix()
                         for code in TARGETS}
        orphan_changes = outside & orphan_shards if allow_orphan else set()
        outside_fixture = sorted(outside - native_glob - orphan_changes)
        if self.reference_version != file_version(self.reference_source.stat()):
            outside_fixture.append(str(self.reference_source))
        if changed_protected or outside_fixture or changed['shared_files'] or changed['link_changes']:
            failure = ' '.join(filter(None, (failure, f'Unrelated output changes: {changed_protected}, '
                                            f'{outside_fixture}, {changed["shared_files"]}, '
                                            f'{list(changed["link_changes"])}')))
        job.add({'case': label, 'trial': 1, 'http_s': http, 'find_s': find,
                 'batch_s': finished - start if finished is not None else None,
                 'changed_protected': changed_protected, 'outside_fixture': outside_fixture,
                 'native_glob_outputs': sorted(native_glob), 'orphan_shards': sorted(orphan_changes), **changed,
                 'status': 'FAIL' if failure else 'PASS', 'diagnostic': failure})
        if failure:
            raise Conflict(f'{label}: {failure}')

    def run(self):
        first = {self.child: 'child', self.peer: 'peer'}
        renamed = {self.renamed: 'child', self.peer: 'peer'}
        moved = {self.moved_child: 'child', self.moved_peer: 'peer'}
        remaining = {self.moved_peer: 'peer'}
        self.transition('Create nested RST pages plus vi/fr PO records', self.add, first, first,
                        updated=False, inventory=True)
        self.transition('Atomic RST save', lambda: self.page(self.child, 'child', updated=True), first, first)
        self.transition('Atomic vi PO save', self.edit_translation, first, first, po_only=True)
        self.transition('File rename plus exact PO references', self.rename_file, renamed, renamed, inventory=True)
        self.transition('Directory rename plus exact PO references', self.rename_folder, moved, moved, inventory=True)
        self.transition('Reference removal retains child', lambda: self.parent_page(*remaining),
                        moved, remaining, preserve_document_state=tuple(moved))
        self.transition('Physical deletion with retained PO record', self.rst(self.moved_child).unlink,
                        remaining, remaining, inventory=True, orphan_keys=('child',), allow_orphan=True)

        def restore_child():
            self.page(self.moved_child, 'child', updated=True)
            self.parent_page(*moved)

        self.transition('Restore deleted source and link', restore_child, moved, moved, inventory=True,
                        allow_orphan=True)
        self.transition('Restore exact original PO files and retire fixture pages', self.cleanup, {}, None,
                        inventory=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checkout', type=Path)
    parser.add_argument('diagnostics', type=Path)
    parser.add_argument('--build-root', default='author-preview')
    parser.add_argument('--timeout', type=int, default=150)
    args = parser.parse_args()
    repo = args.checkout.resolve()
    root = repo / args.build_root
    marker = repo / '.manual-browser-fixture'
    if root.parent != repo or root.is_symlink() or not marker.is_file() or marker.is_symlink():
        parser.error('Use a disposable checkout marked .manual-browser-fixture and an owned build root')
    directory = args.diagnostics.resolve()
    if directory.is_relative_to(repo):
        parser.error('Keep diagnostics outside the fixture checkout')
    directory.mkdir()
    sys.path[:0] = [str(repo/'tools'), str(repo/'build_files/extensions')]
    signal.signal(signal.SIGTERM, stop_on_signal)
    job = Benchmark(repo, root, directory, SimpleNamespace(
        languages=LANGUAGES, fixture=False, timeout=args.timeout, audit=False,
        poll_ms=50))
    job.env.update(BF_LIVEHTML_MIHR='1')  # the warm lane (CP8 C5c: BF_LIVEHTML_FAST is part of MIHR)
    with job.exclusive():
        try:
            job.preflight()
            job.warm_start()
            lifecycle = Lifecycle(job)
            try:
                lifecycle.run()
            finally:
                if lifecycle.needs_cleanup:
                    try:
                        if job.proc is not None and job.proc.poll() is None:
                            lifecycle.transition('Emergency fixture source restoration', lifecycle.cleanup, {}, None,
                                                 inventory=True, allow_orphan=True)
                    finally:
                        if lifecycle.needs_cleanup:
                            lifecycle.cleanup()
        finally:
            job.stop()
            (directory/'results.json').write_text(json.dumps(job.records, indent=2, ensure_ascii=False),
                                                  encoding='utf-8')
    return int(not all(item['status'] == 'PASS' for item in job.records))


if __name__ == '__main__':
    raise SystemExit(main())
