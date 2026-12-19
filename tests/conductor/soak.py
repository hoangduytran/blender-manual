#!/usr/bin/env python3
"""Sustained LiveHTML soak with authoritative Git persistence (disposable root only).

Runs in a disposable checkout prepared by ``soak.sh``. Phases:

1. start ``launcher.py liveall`` with MIHR, synchronized Find, DOM, profiling and
   authoritative Git persistence; wait until every language is idle;
2. idle window (resource sampler running) to measure idle CPU and disk I/O;
3. *rounds* of saves. Most rounds write the Vietnamese and French catalogues
   at the same moment (concurrent language saves); every fifth round saves one
   language only. Rounds alternate edit/restore of the qualified real
   workloads, one document group per round, and every round ends when each
   saved language's compiler receipt shows a new rendered generation with
   nothing pending and its page serves the expected text;
4. a second idle window;
5. restart LiveHTML (startup retention runs when more than 64 pins exist) and
   verify each language's pin (:func:`restart_pin_verdict`) and that pages are
   not rewritten;
6. stop, then run a one-shot native build with Git disabled and verify the
   native rollback (no out-of-date documents, pin and guard cleared).

Every catalogue edit is restored before the restart. ``cleanup()`` stops the
LiveHTML process it started and writes the original catalogues back if a run
is interrupted; it never touches anything outside the disposable checkout and
the evidence directory.
"""

import argparse
from html import unescape
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import signal
import socket
import statistics
import subprocess
import sys
import threading
import time
from urllib.request import urlopen


FLAGS = ('BF_LIVEHTML_MIHR', 'BF_LIVEHTML_MIHR_SYNC_FIND',
         'BF_LIVEHTML_INCREMENTAL_RECOVERY', 'BF_LIVEHTML_MIHR_DOM', 'BF_LIVEHTML_MIHR_PROFILE',
         'BF_LIVEHTML_FAST')
GIT_FLAGS = ('BF_LIVEHTML_ENVIRONMENT_GIT', 'BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE')
LANGS = ('vi', 'fr')
MARKER = 'soak'
# The authoritative Git environment (it needs managed MIHR, BF_LIVEHTML_MIHR).
GIT_AUTHORITATIVE_FLAG = 'BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE'
# A named hyperlink in a translation: Sphinx gives it a document-wide target
# name, so MIHR refuses the page and native Sphinx must render it.
REFUSED_MARKER = '`soak {token} <https://example.org/{token}>`_'


def token_occurrences(doc: str, refuse_page: set[str]) -> int:
    """How often one edit's token appears in the served page (a refused edit: link text and URL)."""
    return 2 if doc in refuse_page else 1

# The benchmark's primary page in both languages; its messages occur only there.
PAGE = 'modeling/geometry_nodes/performance'
PROFILE = 'MIHR phase profile '


# Compile-receipt keys the restart verdict reads: the receipt pin, the
# completed (native baseline) pin and the pending documents.
RECEIPT_PIN = 'environment_git'
RECEIPT_COMPLETED = 'environment_git_completed'
INVALIDATION_STATE = 'invalidation_state'
# restart_pin_verdict() outcomes. NOT_APPLICABLE: no receipt pin before the restart.
PIN_KEPT, PIN_REANCHORED, PIN_LOST, NOT_APPLICABLE = 'kept', 're-anchored', 'lost', 'n/a'
# The bootstrap's line for a completed pin it recorded (environment_authority.bootstrap):
# "LiveHTML environment Git <prepared|reused> <lang> <revision> (<n> bytes, <ms> ms, completed pin)".
COMPLETED_PIN_LINE = re.compile(
    r'^LiveHTML environment Git \w+ (?P<lang>\S+) (?P<revision>[0-9a-f]+) \([^)]*, completed pin\)', re.M)


def completed_pins(log: str) -> dict[str, str]:
    """The completed pin each language's bootstrap recorded in a LiveHTML session log (the last one wins)."""
    return {match['lang']: match['revision'] for match in COMPLETED_PIN_LINE.finditer(log)}


def restart_pin_verdict(before: str | None, receipt: dict, recorded: str | None) -> str:
    """Classify a language's environment pin across a LiveHTML restart.

    *before* is the receipt pin's revision before the restart (``None``: there
    was none), *receipt* the compile receipt after it, and *recorded* the
    completed pin the restarted session's bootstrap logged for the language
    (:func:`completed_pins`; ``None``: none). A restart recovers a pinned
    native cache natively by design: the receipt pin is dropped and the native
    pickle is recorded as the completed pin. So the pin is either the same
    receipt pin (``kept``), or gone with nothing pending and a completed pin
    that this restart recorded (``re-anchored``). A completed pin the receipt
    merely carried forward from an earlier session does not count: anything
    else is ``lost``. Without a pin before the restart there is nothing to keep
    (``n/a``).
    """
    if before is None:
        return NOT_APPLICABLE
    pin = receipt.get(RECEIPT_PIN)
    if pin is not None:
        return PIN_KEPT if pin.get('revision') == before else PIN_LOST
    completed = (receipt.get(RECEIPT_COMPLETED) or {}).get('revision')
    pending = receipt[INVALIDATION_STATE]['pending']
    is_reanchored = completed is not None and completed == recorded and not pending
    return PIN_REANCHORED if is_reanchored else PIN_LOST


def pins_kept(verdicts: dict[str, str]) -> dict[str, bool | None]:
    """Per language: whether its pin survived the restart; ``None`` (falsy) when there was none to keep.

    ``None`` keeps a run without pins from reading as a pass to an
    ``all(pins_kept.values())`` reader (run10's vacuous pass, CP8 F2).
    """
    return {lang: None if verdict == NOT_APPLICABLE else verdict in (PIN_KEPT, PIN_REANCHORED)
            for lang, verdict in verdicts.items()}


def _without_process_ids(page):
    page = re.sub(rb'data-generation="[^"]*"', b'data-generation=""', page)
    return re.sub(rb'var TOKEN = [0-9.]+;', b'var TOKEN = 0;', page)


class Soak:
    def __init__(self, opts):
        self.opts = opts
        self.checkout = opts.checkout.resolve()
        self.root = self.checkout / opts.build_root
        # One page (an author working on one page), or several pages edited in
        # one save ("a,b"): one PO save with independently eligible messages in
        # different documents (MIHR multi-document route).
        self.pages = [page for page in opts.page.split(',') if page]
        self.page = self.pages[0]
        self.per_page = opts.per_page or (5 if len(self.pages) == 1 else 2)
        self.out = opts.out.resolve()
        self.proc = None
        self.log = None
        self.po = {lang: self.checkout / opts.locale_dir / lang / 'LC_MESSAGES' / 'blender_manual.po' for lang in LANGS}
        self.original = {lang: path.read_bytes() for lang, path in self.po.items()}
        self.modified = set()
        self.saves = {}
        spec = importlib.util.spec_from_file_location('grouped_mode', opts.bench / 'grouped-mode.py')
        self.grouped = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(opts.bench))
        spec.loader.exec_module(self.grouped)
        groups = json.loads((opts.workloads or opts.bench / 'qualified-real-workloads.json').read_text())
        self.workloads = {group[0]['language']: group for group in groups}
        self.env = {**os.environ, 'BF_MANAGED_BUILD': '1', 'BF_NO_TOUCH_RST': '1',
                    'PYTHONDONTWRITEBYTECODE': '1'}
        # The native lane switches MIHR and the private environment history off,
        # so every save is rendered by native Sphinx (the matched comparison).
        enabled = '0' if opts.native else '1'
        self.env.update(dict.fromkeys(FLAGS, enabled))
        self.env.update(dict.fromkeys(GIT_FLAGS, enabled))
        if opts.non_authoritative and not opts.native:
            # The pickled-environment lane (per-document fallback increment 2,
            # and the comparison with the authoritative lane of increment 3).
            self.env[GIT_AUTHORITATIVE_FLAG] = '0'
        self.env['BF_PATH_FOR_PRIVATE_GIT_LIVEHTML'] = str(self.out / 'private')
        self.events = (self.out / 'rounds.jsonl').open('a')

    # ----- process control -------------------------------------------------

    def start(self, label):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            self.port = sock.getsockname()[1]
        self.log = self.out / f'watcher-{label}.log'
        stream = self.log.open('w')
        command = [sys.executable, '-B', str(self.checkout / 'tools' / 'launcher.py'), 'liveall', '--build-root', self.opts.build_root,
                   '--langs', 'en,vi,fr', '--jobs', 'auto', '--local', '--no-open', '--port', str(self.port)]
        self.proc = subprocess.Popen(command, cwd=self.checkout, env=self.env, stdout=stream,
                                     stderr=subprocess.STDOUT, start_new_session=True)
        started = time.monotonic()
        self.wait(self.ready, 3600, 'LiveHTML ready')
        return time.monotonic() - started

    def stop(self):
        if self.proc is None:
            return
        if self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGINT)
            try:
                self.proc.wait(120)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)
                self.proc.wait(30)
        self.proc = None

    def text(self):
        return self.log.read_text(errors='replace')

    def wait(self, check, timeout, what):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                raise RuntimeError(f'LiveHTML exited {self.proc.returncode} while waiting for {what}')
            if check():
                return
            time.sleep(.02)
        raise TimeoutError(what)

    def get(self, path):
        with urlopen(f'http://127.0.0.1:{self.port}{path}', timeout=10) as response:
            return response.status, response.read()

    def served_places(self, lang: str, token: str) -> list[str]:
        """The places (page and section) the serving process's Find returns for *token* (``/api/search``, SSE).

        The endpoint lists one hit per place, so two edited messages in one
        section are one hit: compare places, not messages.
        """
        _, body = self.get(f'/api/search?q={token}&lang={lang}&limit=1000')
        found = set()
        for line in body.decode('utf-8').splitlines():
            if line.startswith('data: '):
                found.update(f"{hit['html_page']}{hit['section_key']}" for hit in json.loads(line[6:]).get('hits', ()))
        return sorted(found)

    def receipt(self, lang):
        return json.loads((self.root / '.translation_cache' / f'{lang}.compile-receipt.json').read_bytes())

    def state(self, lang):
        receipt = self.receipt(lang)
        state = receipt[INVALIDATION_STATE]
        return dict(pending=bool(state['pending']), rendered=state['rendered_generation'],
                    compiled=state['compiled_generation'], pin=(receipt.get(RECEIPT_PIN) or {}).get('revision'))

    def idle(self):
        log = self.text()
        if log.rfind('STAGE6 batch started') > log.rfind('STAGE6 batch complete'):
            return False
        return all(not self.state(lang)['pending'] for lang in LANGS)

    def ready(self):
        try:
            return self.get('/vi/index.html')[0] == 200 and self.idle()
        except OSError:
            return False

    # ----- catalogue edits ----------------------------------------------------

    def write_po(self, lang, data):
        path = self.po[lang]
        staging = path.with_name(f'.{path.name}.soak')
        staging.write_bytes(data)
        os.replace(staging, path)
        self.modified.add(lang)

    def payload(self, lang, round_index):
        """Toggle *lang* between an edit of messages of the selected pages and the original.

        The pages stay the same across rounds: MIHR's baseline covers the
        documents of the last render, so the first save of any other page set
        is native by design. The edited messages rotate through each page's
        qualified messages (*per_page* per page per save). Returns
        (catalogue bytes, {doc: {msgid: expected text}}, restored).
        """
        saves = self.saves.get(lang, 0)
        self.saves[lang] = saves + 1
        data, values = self.original[lang], {}
        pages = self.pages
        if self.opts.rotate:
            # CP-4: each edit and its restoration touch the next slice of the
            # page list, so pages leave and re-enter MIHR's retained pool.
            first = (saves // 2) * self.opts.rotate
            pages = [self.pages[(first + offset) % len(self.pages)] for offset in range(self.opts.rotate)]
        for doc in pages:
            group = next(item for item in self.workloads[lang] if item['doc'] == doc)
            pool = group['entries']
            start = (saves // 2) * self.per_page
            chosen = [pool[(start + offset) % len(pool)] for offset in range(min(self.per_page, len(pool)))]
            entries = {entry['msgid']: entry['before'] for entry in chosen}
            if saves % 2:
                values[doc] = entries
                continue
            # An opaque ASCII token identifies this edit in the served page,
            # whatever typography Sphinx applies to the rest of the text.
            token = f'R{round_index}Z'
            self.tokens = getattr(self, 'tokens', {})
            self.tokens[lang] = token
            marker = (REFUSED_MARKER.format(token=token) if doc in self.opts.refuse_page
                      else f'{MARKER} {token}')
            new = {key: f'{value.removesuffix(".")} {marker}.' for key, value in entries.items()}
            data = self.grouped.Catalogue(data, doc, entries).edit(new)
            values[doc] = new
        return (self.original[lang] if saves % 2 else data), values, bool(saves % 2)

    def restore_all(self, index):
        """Finish with an extra save for each language left edited."""
        rows = []
        for lang in LANGS:
            if self.saves.get(lang, 0) % 2:
                rows.append(self.round(index, (lang,)))
                index += 1
        return rows

    def round(self, index, languages=None, warmup=False):
        languages = languages or (LANGS if index % 5 != 4 else (LANGS[(index // 5) % 2],))
        # Each round starts from an idle watcher after a short think time.
        time.sleep(self.opts.pause)
        self.wait(self.idle, 300, f'round {index} idle')
        log_offset = len(self.text())
        before = {lang: self.state(lang) for lang in languages}
        plans = {lang: self.payload(lang, index) for lang in languages}
        barrier = threading.Barrier(len(languages))
        saved = {}

        def save(lang):
            barrier.wait()
            saved[lang] = time.monotonic()
            self.write_po(lang, plans[lang][0])

        threads = [threading.Thread(target=save, args=(lang,)) for lang in languages]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        acked = {}

        def done():
            for lang in languages:
                if lang in acked:
                    continue
                state = self.state(lang)
                if not state['pending'] and state['rendered'] > before[lang]['rendered']:
                    acked[lang] = time.monotonic()
            return len(acked) == len(languages)

        self.wait(done, 300, f'round {index} acknowledgement')
        # MIHR publishes HTML before the durable acknowledgement; a native
        # save publishes after it, so the page is polled until it is current.
        served = {}
        for lang in languages:
            _, expected, restored = plans[lang]
            missing = None

            def current():
                nonlocal missing
                missing = []
                token = getattr(self, 'tokens', {}).get(lang)
                for doc, values in expected.items():
                    status, body = self.get(f'/{lang}/{doc}.html')
                    if status != 200:
                        missing.append(doc)
                        continue
                    # Text stays opaque: an edit is current when its token is
                    # served once per edited message, a restore when it is gone.
                    count = unescape(body.decode('utf-8')).count(token) if token else 0
                    wanted = len(values) * token_occurrences(doc, self.opts.refuse_page)
                    if (count != 0) if restored else (count != wanted):
                        missing.append(doc)
                return not missing

            try:
                self.wait(current, 60, f'round {index} {lang} pages')
            except TimeoutError:
                raise RuntimeError(f'round {index} {lang}: pages lack {missing[:2]}') from None
            served[lang] = time.monotonic()
            if restored:
                self.modified.discard(lang)
        log = self.text()[log_offset:]
        row = dict(round=index, languages=list(languages), concurrent=len(languages) > 1, warmup=warmup,
                   ack_ms={lang: round((acked[lang] - saved[lang]) * 1000, 2) for lang in languages},
                   page_current_ms={lang: round((served[lang] - saved[lang]) * 1000, 2) for lang in languages},
                   native={lang: self.opts.native or f'native snapshot {lang}:' in log for lang in languages},
                   partition={lang: f'MIHR partition {lang} ' in log for lang in languages},
                   # Compaction of the previous batch still running when this save
                   # arrived (its line precedes this round's batch start), and any
                   # compaction this round's batches ran afterwards.
                   compaction_before_batch=_compactions(log.split('STAGE6 batch started', 1)[0]),
                   compaction_after_batch=_compactions(log.split('STAGE6 batch started', 1)[-1]),
                   pins={lang: self.state(lang)['pin'] for lang in languages},
                   work={lang: _work(log, lang) for lang in languages}, time=time.time())
        self.events.write(json.dumps(row) + '\n')
        self.events.flush()
        return row

    # ----- phases ---------------------------------------------------------------

    def idle_window(self, label):
        offset = len(self.text())
        start = time.time()
        time.sleep(self.opts.idle)
        log = self.text()[offset:]
        return dict(label=label, start=start, end=time.time(),
                    log_bytes=len(log), batches=log.count('STAGE6 batch started'))

    def queue_ms(self):
        callers, received = {}, {}
        for line in self.text().splitlines():
            if line.startswith(PROFILE):
                event = json.loads(line[len(PROFILE):])
                if event['phase'] == 'coordinator_worker_request':
                    callers[event['request']] = event['start_ns']
                elif event['phase'] == 'worker_received':
                    received[event['request']] = event['start_ns']
        return [(received[key] - callers[key]) / 1e6 for key in callers if key in received]

    def run(self):
        summary = dict(rounds=[], idle=[], restart={}, native_rollback={})
        summary['startup_s'] = round(self.start('1'), 2)
        # The disposable root was re-anchored by a one-shot build, whose
        # environment the live configuration (served CSS/JS) does not match,
        # so each language's first save is native. Warm-up rounds absorb that
        # and are excluded from the statistics (kept in rounds.jsonl).
        # Warm-up markers stay plain sentences (digits only): a '-' would make
        # every edit ineligible for MIHR and silently native.
        warmup = [self.round(9000 + index, LANGS, warmup=True) for index in range(self.opts.warmup)]
        summary['warmup'] = [dict(ack_ms=row['ack_ms'], native=row['native']) for row in warmup]
        summary['idle'].append(self.idle_window('after-startup'))
        rows = [self.round(index) for index in range(self.opts.rounds)]
        rows += self.restore_all(self.opts.rounds)
        for lang in LANGS:
            if self.po[lang].read_bytes() != self.original[lang]:
                raise RuntimeError(f'{lang} catalogue was not restored by the last round')
        summary['idle'].append(self.idle_window('after-rounds'))
        summary['queue_ms'] = sorted(self.queue_ms())
        pins = {lang: self.state(lang)['pin'] for lang in LANGS}
        # The restart re-anchors the receipts natively, so the retention-kill
        # step needs the last pins of the rounds explicitly.
        (self.out / 'last-pins.txt').write_text(''.join(f'--pin {lang}={pin}\n' for lang, pin in pins.items() if pin))
        pages = {lang: self.get(f'/{lang}/{self.page}.html')[1] for lang in LANGS}
        self.stop()
        summary['restart']['startup_s'] = round(self.start('2'), 2)
        log = self.text()
        summary['restart']['retention'] = re.findall(r'LiveHTML environment Git retention (\w+): (\{.*\})', log)
        summary['restart']['unavailable'] = 'environment Git unavailable' in log
        recorded = completed_pins(log)
        verdicts = {lang: restart_pin_verdict(pins[lang], self.receipt(lang), recorded.get(lang)) for lang in LANGS}
        summary['restart']['pin_verdicts'] = verdicts
        summary['restart']['pins_kept'] = pins_kept(verdicts)
        # Languages whose pin was actually checked: 0 means pins_kept says nothing.
        summary['restart']['pins_checked'] = sum(verdict != NOT_APPLICABLE for verdict in verdicts.values())
        after = {lang: self.get(f'/{lang}/{self.page}.html')[1] for lang in LANGS}
        for lang in LANGS:
            (self.out / f'page-{lang}-before-restart.html').write_bytes(pages[lang])
            (self.out / f'page-{lang}-after-restart.html').write_bytes(after[lang])
        summary['restart']['pages_identical'] = {lang: after[lang] == pages[lang] for lang in LANGS}
        # The DOM-update script carries the serving process's generation id and
        # reload token; everything else must be byte-identical.
        summary['restart']['pages_identical_except_process_ids'] = {
            lang: _without_process_ids(after[lang]) == _without_process_ids(pages[lang]) for lang in LANGS}
        summary['restart']['queue_ms_max'] = max(self.queue_ms(), default=None)
        self.stop()
        saved = self.out / 'receipts-before-rollback'
        saved.mkdir()
        for lang in LANGS:
            name = f'{lang}.compile-receipt.json'
            (saved / name).write_bytes((self.root / '.translation_cache' / name).read_bytes())
        environment = {key: value for key, value in self.env.items()
                       if key not in (*GIT_FLAGS, 'BF_PATH_FOR_PRIVATE_GIT_LIVEHTML')}
        started = time.monotonic()
        result = subprocess.run([sys.executable, '-B', str(self.checkout / 'tools' / 'launcher.py'), 'build', '--build-root', self.opts.build_root,
                                 '--langs', 'en,vi,fr', '--jobs', 'auto', '--local'], cwd=self.checkout,
                                env=environment, capture_output=True, text=True)
        (self.out / 'native-rollback.log').write_text(result.stdout + result.stderr)
        summary['native_rollback'] = dict(
            status=result.returncode, seconds=round(time.monotonic() - started, 2),
            no_targets_out_of_date=(result.stdout + result.stderr).count('no targets are out of date'),
            pins_cleared={lang: RECEIPT_PIN not in self.receipt(lang) for lang in LANGS},
            guards_cleared={lang: not (self.root / '.doctrees' / lang / '.mihr-environment-git').exists()
                            for lang in LANGS},
            pending={lang: self.state(lang)['pending'] for lang in LANGS},
            managed_build_verified='Managed build verified' in result.stdout + result.stderr)
        # Then LiveHTML itself with Git disabled: it starts, renders an edit and
        # its restoration, and leaves the private store untouched.
        store = self.out / 'private'
        before = sorted((str(path), path.stat().st_size, path.stat().st_mtime_ns)
                        for path in store.rglob('*') if path.is_file())
        self.env = environment
        disabled = dict(startup_s=round(self.start('3'), 2))
        saves = [self.round(9100 + index, ['vi'], warmup=True) for index in range(2)]
        log = self.text()
        disabled.update(
            saves=[dict(ack_ms=row['ack_ms'], page_current_ms=row['page_current_ms'], native=row['native'],
                        pins=row['pins']) for row in saves],
            git_mentioned='environment Git' in log,
            private_store_unchanged=before == sorted((str(path), path.stat().st_size, path.stat().st_mtime_ns)
                                                     for path in store.rglob('*') if path.is_file()))
        self.stop()
        if self.po['vi'].read_bytes() != self.original['vi']:
            raise RuntimeError('vi catalogue was not restored after the Git-disabled saves')
        summary['git_disabled_livehtml'] = disabled
        summary['rounds'] = summarize(rows)
        return summary

    def cleanup(self):
        """Stop our LiveHTML process and put back any catalogue left edited."""
        try:
            self.stop()
        finally:
            for lang in sorted(self.modified):
                self.write_po(lang, self.original[lang])
            self.modified.clear()
            self.events.close()


def _compactions(text):
    return [json.loads(m[2]) | {'language': m[1]} for m in
            re.finditer(r'LiveHTML environment Git compaction (\w+): (\{.*\})', text)]


def _work(text, lang):
    """What one save cost *lang*, from the watcher's own log lines (owner, 17:05 UTC: report each separately).

    MIHR and native documents come from the partition line (the eligible
    pages and the refused ones native Sphinx renders); without a partition
    every ticket document is native or every one MIHR, which the ``native``
    field says. Git bytes are the pack and index files each commit wrote and
    fsynced, as the store measures them: logical bytes, not physical disk I/O.
    """
    partition = re.search(rf'MIHR partition {lang} generation \d+ eligible=(\[.*?\]) refused=(\{{.*?\}})$', text, re.M)
    commits = [(kind, int(size), float(ms)) for kind, size, ms in re.findall(
        rf'LiveHTML environment Git (committed|prepared|reused) {lang} \w+ \((\d+) bytes, ([\d.]+) ms', text)]
    # The store's own split of each commit (owner 17:19 UTC: report each separately).
    split = {}
    for kind, work in re.findall(
            rf'LiveHTML environment Git (committed|prepared) {lang} \w+ \(.*?\) work (\{{.*?\}})$', text, re.M):
        for key, value in json.loads(work).items():
            split[f'{kind}_{key}'] = round(split.get(f'{kind}_{key}', 0) + value, 1)
    serialization = [(float(ms), int(size)) for ms, size in re.findall(
        rf'Environment serialization {lang}: ([\d.]+) ms, (\d+) bytes', text)]
    return dict(
        git_split=split,
        serialization_ms=round(sum(ms for ms, _ in serialization), 1),
        serialization_bytes=sum(size for _, size in serialization),
        render_lock_wait_ms=round(sum(map(float, re.findall(rf'Render lock {lang} waited ([\d.]+) ms', text))), 1),
        mihr_documents=len(json.loads(partition[1])) if partition else None,
        native_documents=len(json.loads(partition[2])) if partition else None,
        git_commits=sum(kind != 'reused' for kind, _, _ in commits),
        git_bytes=sum(size for _, size, _ in commits),
        git_ms=round(sum(ms for _, _, ms in commits), 1),
        pin_recoveries=re.findall(rf'MIHR Git environment (\w+) pin materialized for {lang}', text),
        full_native_rebuilds=len(re.findall(rf'requires a fresh native build for {lang}', text)))


def nearest_rank(values, fraction=.95):
    ordered = sorted(values)
    return ordered[math.ceil(fraction * len(ordered)) - 1] if ordered else None


def summarize(rows):
    def stats(values):
        return dict(n=len(values), median=round(statistics.median(values), 1),
                    p95=round(nearest_rank(values), 1), max=round(max(values), 1)) if values else None

    result = {}
    for mode in ('concurrent', 'single'):
        selected = [row for row in rows if row['concurrent'] == (mode == 'concurrent')]
        for lang in LANGS:
            values = [row['ack_ms'][lang] for row in selected if lang in row['ack_ms']]
            result[f'{mode}/{lang}'] = stats(values)
            pages = [row['page_current_ms'][lang] for row in selected if lang in row['ack_ms']]
            result[f'{mode}/{lang}/page_current'] = stats(pages)
            result[f'{mode}/{lang}/native_saves'] = sum(row['native'][lang] for row in selected if lang in row['ack_ms'])
            result[f'{mode}/{lang}/partition_saves'] = sum(row.get('partition', {}).get(lang, False)
                                                           for row in selected if lang in row['ack_ms'])
            work = [row['work'][lang] for row in selected if lang in row.get('work', {})]
            if work:
                result[f'{mode}/{lang}/work'] = dict(
                    saves=len(work),
                    mihr_documents=sum(w['mihr_documents'] or 0 for w in work),
                    native_documents=sum(w['native_documents'] or 0 for w in work),
                    git_commits=sum(w['git_commits'] for w in work),
                    git_bytes=sum(w['git_bytes'] for w in work),
                    git_ms_median=statistics.median(w['git_ms'] for w in work),
                    pin_recoveries=sum(len(w['pin_recoveries']) for w in work),
                    full_native_rebuilds=sum(w['full_native_rebuilds'] for w in work))
    for lang in LANGS:
        values = [row['ack_ms'][lang] for row in rows if lang in row['ack_ms']]
        quarter = max(1, len(values) // 4)
        result[f'drift/{lang}'] = dict(first_quarter=stats(values[:quarter]), last_quarter=stats(values[-quarter:]))
    return result


def add_lane_options(parser: argparse.ArgumentParser) -> None:
    """Options shared by this soak and the oracle check (one definition for both)."""
    parser.add_argument('--native', action='store_true',
                        help='native lane: MIHR and environment Git off, every save rendered by native Sphinx')
    parser.add_argument('--non-authoritative', action='store_true',
                        help='MIHR with the pickled environment (authoritative Git environment off; Git mirror stays on)')
    parser.add_argument('--refuse-page', default='', type=lambda value: set(filter(None, value.split(','))),
                        help='DOC,...: edits on these pages carry a named hyperlink, which MIHR refuses')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('checkout', type=Path)
    parser.add_argument('bench', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--rounds', type=int, default=200)
    parser.add_argument('--idle', type=float, default=120)
    parser.add_argument('--warmup', type=int, default=4)
    parser.add_argument('--pause', type=float, default=2.0, help='seconds between rounds')
    # Reduced Manual (tools/reduced_manual/fixture.py): build/tests, tests/locale, its own workloads.
    parser.add_argument('--build-root', default='author-preview')
    parser.add_argument('--locale-dir', default='locale')
    parser.add_argument('--page', default=PAGE, help='DOC, or DOC,DOC,... edited together in one save')
    parser.add_argument('--rotate', type=int, default=0,
                        help='edit only this many pages per save, moving through --page (default: all pages every save)')
    parser.add_argument('--per-page', type=int, default=0, help='messages per page per save (default 5 for one page, 2 for several)')
    parser.add_argument('--workloads', type=Path, help='default: BENCH/qualified-real-workloads.json')
    add_lane_options(parser)
    opts = parser.parse_args()
    if not any((opts.checkout / name).is_file() for name in ('.conductor-soak-owned', '.reduced-manual-owned')):
        raise SystemExit('Refusing to run outside a marked disposable soak checkout')
    soak = Soak(opts)
    try:
        summary = soak.run()
    finally:
        soak.cleanup()
    (opts.out / 'summary.json').write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
