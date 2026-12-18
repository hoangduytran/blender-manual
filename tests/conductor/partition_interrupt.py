#!/usr/bin/env python3
"""Kill LiveHTML at each phase of a mixed (per-document fallback) generation, restart, check what is served.

On the Reduced Manual (or another marked disposable checkout), with the soak
harness's flags and ``BF_LIVEHTML_MIHR_PARTITION=1`` set by the caller:

1. start LiveHTML; an edit and a restore of the selected pages seed MIHR's
   baseline (the first save after a start is native by design);
2. for each kill point: an edit round makes MIHR prepare the eligible pages
   while native Sphinx renders the refused one (``--refuse-page``); when the
   watcher's output shows the point for vi, LiveHTML is killed with SIGKILL.
   ``--kill watcher`` kills the watcher's process group only: the renderers
   (their own sessions) finish their writes. ``--kill all`` (default) also
   kills every descendant session at the same moment, so a renderer can die
   in the middle of writing pages, doctrees or the environment. Sphinx's own
   progress lines name no language, so at the native points only vi is
   edited and only vi renders;
3. LiveHTML is started again on the same build root, with nothing repaired by
   hand (``--restart-unsynchronized``: without synchronized serving, the mode
   a session with other flags would use). As soon as HTTP answers, every edited page and Find are read, and
   again once the watcher is idle. Each language must show the saved
   catalogue on every edited page (no page old while another is new, no torn
   page), and Find must return exactly the edited pages for the new edit's
   token and nothing for the previous one;
4. a restore round proves the recovered process renders and publishes again.

The kill points are where the watcher's output says the work has reached
(the kill follows the line by the poll interval plus signal delivery), so a
point is "at or just after" the phase it names. A point whose line never
appears (the round went another way) is recorded as not reached.

Writes OUT/partition-interrupt.json. ``cleanup()`` (the soak harness's) stops
only the process group this tool started and puts the catalogues back.

Usage: partition_interrupt.py CHECKOUT BENCH OUT --page A,B,C --refuse-page C --workloads W.json
       [--kill all|watcher] [--restart-unsynchronized] [soak options]
"""

import argparse
import fcntl
import json
import os
from html import unescape
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import soak as harness  # noqa: E402

VI_ONLY = ('vi',)
# (name, the line that shows the phase has been reached, languages edited), in
# the order a mixed generation runs. Sphinx's progress lines name no language.
KILL_POINTS = (
    ('mihr_preparation', re.compile(r'^MIHR phase profile .*"phase": "prepare_document"', re.M), harness.LANGS),
    ('partition_decided', re.compile(r'^MIHR partition vi generation', re.M), harness.LANGS),
    ('served_view_held', re.compile(r'^MIHR synchronized native snapshot vi', re.M), harness.LANGS),
    ('eligible_published', re.compile(r'^MIHR multi-document eligible pages published vi', re.M), harness.LANGS),
    ('eligible_acknowledged', re.compile(r'^MIHR durable eligible pages acknowledged vi', re.M), harness.LANGS),
    ('native_reading', re.compile(r'^reading sources\.\.\. \[100%\]', re.M), VI_ONLY),
    ('native_writing', re.compile(r'^writing output\.\.\.', re.M), VI_ONLY),
    ('native_acknowledged', re.compile(r'^MIHR durable document state acknowledged vi|^STAGE6 render acknowledged vi',
                                       re.M), harness.LANGS),
    ('published', re.compile(r'^MIHR synchronized native publication vi', re.M), harness.LANGS),
)
# Without synchronized serving (and what requires it).
UNSYNCHRONIZED = {'BF_LIVEHTML_MIHR_SYNC_FIND': '0', 'BF_LIVEHTML_MIHR_DOM': '0',
                  'BF_LIVEHTML_INCREMENTAL_RECOVERY': '0'}
POLL_SECONDS = .005
REACH_TIMEOUT_SECONDS = 120
# LiveHTML's session lock (tools/livehtml/watcher.py). Its renderers and HTTP
# server run in their own sessions and inherit it, so it stays held until the
# last of them has stopped after the watcher was killed.
SESSION_LOCK = '.stage6-session.lock'
ORPHAN_TIMEOUT_SECONDS = 300
PS_TIMEOUT_SECONDS = 30


class Interrupt(harness.Soak):
    def descendants(self) -> list[int]:
        """Process ids of every descendant of the watcher, in whatever session they run."""
        listing = subprocess.run(['ps', '-axo', 'pid=,ppid='], capture_output=True, text=True, check=True,
                                 timeout=PS_TIMEOUT_SECONDS).stdout
        children: dict[int, list[int]] = {}
        for line in listing.splitlines():
            pid, ppid = map(int, line.split())
            children.setdefault(ppid, []).append(pid)
        found, queue = [], [self.proc.pid]
        while queue:
            for child in children.get(queue.pop(), ()):
                found.append(child)
                queue.append(child)
        return found

    def kill(self) -> int:
        """SIGKILL the watcher's process group and, with ``--kill all``, every descendant.

        Returns how many descendant processes were targeted (renderers and the
        HTTP server; some may already have exited). A process forked between
        the listing and the kill escapes it; the window is a few milliseconds.
        """
        victims = self.descendants() if self.opts.kill == 'all' else []
        os.killpg(self.proc.pid, signal.SIGKILL)
        for pid in victims:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.proc.wait(30)
        self.proc = None
        return len(victims)

    def wait_for_children(self) -> float:
        """Seconds until no process of the killed session holds its lock (restart is refused before)."""
        started = time.monotonic()
        path = self.root / SESSION_LOCK
        while time.monotonic() - started < ORPHAN_TIMEOUT_SECONDS:
            with path.open('a', encoding='utf-8') as stream:
                try:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    time.sleep(.05)
                    continue
                fcntl.flock(stream, fcntl.LOCK_UN)
                return round(time.monotonic() - started, 2)
        raise TimeoutError('the killed session\'s processes still hold its lock')

    def interrupted_edit(self, index: int, pattern: re.Pattern, languages: tuple[str, ...]) -> tuple[dict, dict]:
        """Save an edit in *languages* and kill LiveHTML when *pattern* appears; returns (plans, facts)."""
        time.sleep(self.opts.pause)
        self.wait(self.idle, 300, f'round {index} idle')
        offset = len(self.text())
        plans = {lang: self.payload(lang, index) for lang in languages}
        saved = time.monotonic()
        for lang in languages:
            self.write_po(lang, plans[lang][0])
        reached = None
        while time.monotonic() - saved < REACH_TIMEOUT_SECONDS:
            match = pattern.search(self.text(), offset)
            if match:
                reached = round((time.monotonic() - saved) * 1000, 1)
                break
            if self.proc.poll() is not None:
                break
            time.sleep(POLL_SECONDS)
        tail = self.text()[offset:]
        killed = self.kill()
        lines = [line for line in tail.splitlines() if not line.startswith(harness.PROFILE)]
        return plans, dict(reached_ms=reached, partitioned='MIHR partition vi ' in tail, languages=list(languages),
                           descendants_killed=killed, last_lines=lines[-4:])

    def start_first_answer(self, label: str, fault: bool = False) -> float:
        """Start LiveHTML and return as soon as HTTP answers (not when it is idle).

        With *fault*, the restart runs with ``--restart-fault`` on its
        ``PYTHONPATH`` (a ``sitecustomize`` that makes rendering fail).
        """
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            self.port = sock.getsockname()[1]
        self.log = self.out / f'watcher-{label}.log'
        command = [sys.executable, '-B', str(self.checkout / 'tools' / 'launcher.py'), 'liveall', '--build-root',
                   self.opts.build_root, '--langs', 'en,vi,fr', '--jobs', 'auto', '--local', '--no-open',
                   '--port', str(self.port)]
        env = {**self.env, **UNSYNCHRONIZED} if self.opts.restart_unsynchronized else dict(self.env)
        if fault:
            env['PYTHONPATH'] = os.pathsep.join(filter(None, (str(self.opts.restart_fault), env.get('PYTHONPATH'))))
            env.update(item.split('=', 1) for item in self.opts.restart_env)
        self.proc = subprocess.Popen(command, cwd=self.checkout, env=env, stdout=self.log.open('w', encoding='utf-8'),
                                     stderr=subprocess.STDOUT, start_new_session=True)
        started = time.monotonic()

        def answers():
            try:
                return self.get('/vi/index.html')[0] == 200
            except OSError:
                return False

        self.wait(answers, 3600, 'LiveHTML answering')
        return time.monotonic() - started

    def served(self, plans: dict, previous: dict) -> dict:
        """What each language serves for the saved edit: page states and Find places."""
        result = {}
        for lang, (_, expected, _) in plans.items():
            token = self.tokens[lang]
            states = {}
            for doc, values in expected.items():
                status, body = self.get(f'/{lang}/{doc}.html')
                count = unescape(body.decode('utf-8')).count(token) if status == 200 else -1
                wanted = len(values) * harness.token_occurrences(doc, self.opts.refuse_page)
                states[doc] = 'new' if count == wanted else 'old' if count == 0 else f'torn({count}/{wanted})'
            pages = sorted({place.split('#')[0] for place in self.served_places(lang, token)})
            stale = self.served_places(lang, previous[lang]) if previous.get(lang) else []
            wanted_pages = sorted(f'/{lang}/{doc}.html' for doc in expected)
            result[lang] = dict(pages=states, find_pages=pages, find_previous_token=stale,
                                consistent=set(states.values()) == {'new'} and pages == wanted_pages and not stale)
        return result

    def check(self) -> dict:
        report = dict(points={})
        self.start('seed')
        index = 0
        for _ in range(2):
            self.round(index, harness.LANGS, warmup=True)
            index += 1
        previous: dict = {}
        for name, pattern, languages in KILL_POINTS:
            if self.opts.points and name not in self.opts.points:
                continue
            seeded = self.round(index, harness.LANGS, warmup=True)
            restored = self.round(index + 1, harness.LANGS, warmup=True)
            index += 2
            previous = dict(getattr(self, 'tokens', {}))
            plans, facts = self.interrupted_edit(index, pattern, languages)
            index += 1
            facts['seed_round_partitioned'] = seeded['partition']
            facts['seed_restore_native'] = restored['native']
            facts['children_stopped_s'] = self.wait_for_children()
            if self.opts.restart_fault:
                # Rendering cannot complete at startup: the gate must refuse
                # to serve; without it, the pages on disk would be served.
                try:
                    facts['restart_answer_s'] = round(self.start_first_answer(name, fault=True), 2)
                    facts['first_answer'] = self.served(plans, previous)
                    facts['served_despite_fault'] = True
                    facts['ok'] = all(facts['first_answer'][lang]['consistent'] for lang in languages)
                except RuntimeError as exc:
                    facts['served_despite_fault'] = False
                    facts['refusal'] = str(exc)
                    facts['ok'] = True
                facts['log_tail'] = [line for line in self.log.read_text(encoding='utf-8').splitlines()
                                     if 'Cannot settle' in line or 'fault injection' in line
                                     or 'managed live' in line][-4:]
                self.stop()
                facts['children_stopped_after_fault_s'] = self.wait_for_children()
                self.start(f'{name}-resumed')
                row = self.round(index, languages, warmup=True)  # restores the catalogues
                index += 1
                facts['restore_after_recovery'] = dict(ack_ms=row['ack_ms'], native=row['native'])
                report['points'][name] = facts
                (self.out / f'{name}.json').write_text(json.dumps(facts, indent=2), encoding='utf-8')
                print(name, json.dumps(facts)[:400], flush=True)
                continue
            facts['restart_answer_s'] = round(self.start_first_answer(name), 2)
            facts['first_answer'] = self.served(plans, previous)
            self.wait(self.idle, 600, f'{name} idle after restart')
            facts['when_idle'] = self.served(plans, previous)
            facts['ok'] = all(view[lang]['consistent'] for view in (facts['first_answer'], facts['when_idle'])
                              for lang in languages)
            row = self.round(index, languages, warmup=True)
            index += 1
            facts['restore_after_recovery'] = dict(ack_ms=row['ack_ms'], native=row['native'])
            if self.opts.restart_unsynchronized:
                # Back to the configured (synchronized) session for the next partition.
                self.stop()
                self.start(f'{name}-resumed')
            report['points'][name] = facts
            print(name, json.dumps(facts)[:400], flush=True)
        for lang in harness.LANGS:
            if self.po[lang].read_bytes() != self.original[lang]:
                raise RuntimeError(f'{lang} catalogue was not restored')
        self.stop()
        report['ok'] = all(facts['ok'] for facts in report['points'].values())
        report['reached'] = {name: facts['reached_ms'] is not None for name, facts in report['points'].items()}
        return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('checkout', type=Path)
    parser.add_argument('bench', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--build-root', default='build/tests')
    parser.add_argument('--locale-dir', default='tests/locale')
    parser.add_argument('--page', required=True)
    parser.add_argument('--per-page', type=int, default=2)
    parser.add_argument('--workloads', type=Path, required=True)
    parser.add_argument('--pause', type=float, default=1.0)
    parser.add_argument('--rotate', type=int, default=0)
    parser.add_argument('--kill', choices=('all', 'watcher'), default='all',
                        help='all: the watcher and every renderer session; watcher: its process group only')
    parser.add_argument('--restart-unsynchronized', action='store_true',
                        help='restart without synchronized serving (the gate a session with other flags uses)')
    parser.add_argument('--restart-fault', type=Path,
                        help='directory with a sitecustomize that makes rendering fail, used for the restart only')
    parser.add_argument('--restart-env', action='append', default=[], metavar='NAME=VALUE',
                        help='extra environment for the faulted restart only (e.g. BF_LIVEHTML_MIHR=0)')
    parser.add_argument('--points', type=lambda text: text.split(','), default=None,
                        help='only these kill points (comma-separated)')
    harness.add_lane_options(parser)
    opts = parser.parse_args()
    if not any((opts.checkout / name).is_file() for name in ('.conductor-soak-owned', '.reduced-manual-owned')):
        raise SystemExit('Refusing to run outside a marked disposable soak checkout')
    if os.environ.get('BF_LIVEHTML_MIHR_PARTITION') != '1':
        raise SystemExit('Set BF_LIVEHTML_MIHR_PARTITION=1: this checks the per-document fallback')
    opts.out.mkdir(parents=True, exist_ok=True)
    (opts.out / 'private').mkdir(exist_ok=True)
    tool = Interrupt(opts)
    try:
        report = tool.check()
    finally:
        tool.cleanup()
    (opts.out / 'partition-interrupt.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(dict(ok=report['ok'], reached=report['reached'])))


if __name__ == '__main__':
    main()
