"""English RST edits under LiveHTML: the baseline before RST becomes a MIHR input (owner 16:33 UTC).

A writer changes one paragraph of an English page and saves it. This
measures, per save, how long each language takes to serve the change, and
what rendered it (the watcher's own log lines). Text stays opaque: the edit
appends a unique token to the paragraph's last line, so a changed msgid
makes the translations fall back to the English text, which then carries
the token in every language. Each edit is undone in the next save.

Usage (disposable Reduced Manual checkout only):
    python english_edit.py CHECKOUT BENCH OUT --page interface/selecting --rounds 10

The RST file is replaced atomically, as an editor saves it, and restored to
its original bytes by ``cleanup()`` (also after a failure). ``cleanup()``
cannot run after SIGKILL; the fixture sync restores the sources then.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import soak as harness  # noqa: E402

LANGUAGES = ('en', 'vi', 'fr')


def paragraph_line(source: Path, doc: str, tree_root: Path) -> int:
    """0-based index of the last RST line of the page's first top-level body paragraph (exact line match)."""
    import pickle

    from docutils import nodes

    lines = source.read_text(encoding='utf-8').splitlines()
    extensions = str(tree_root.parents[3] / 'build_files' / 'extensions')  # pickled nodes of Manual extensions
    if extensions not in sys.path:
        sys.path.insert(0, extensions)
    tree = pickle.loads((tree_root / (doc + '.doctree')).read_bytes())
    for paragraph in tree.findall(nodes.paragraph):
        if type(paragraph.parent).__name__ != 'section' or paragraph.line is None:
            continue
        raw = [line.strip() for line in paragraph.rawsource.splitlines()]
        start = paragraph.line - 1
        if raw and [line.strip() for line in lines[start:start + len(raw)]] == raw and lines[start + len(raw) - 1].strip():
            return start + len(raw) - 1
    raise SystemExit(f'No plain section paragraph found in {doc}')


class EditedPage:
    """One English page the writer edits: its source, original bytes and edited line."""

    def __init__(self, soak, opts, doc: str):
        self.soak, self.doc = soak, doc
        self.source = soak.checkout / opts.source_dir / (doc + '.rst')
        self.original = self.source.read_bytes()
        self.line = paragraph_line(self.source, doc, soak.root / '.doctrees' / 'en')

    def write(self, data: bytes) -> None:
        fd, name = tempfile.mkstemp(prefix='.english-edit-', dir=self.source.parent)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
        os.replace(name, self.source)

    def edit(self, token: str) -> None:
        lines = self.original.decode('utf-8').split('\n')
        lines[self.line] = lines[self.line].rstrip() + f' {token}'
        self.write('\n'.join(lines).encode('utf-8'))

    def served(self, lang: str, token: str) -> bool:
        try:
            status, body = self.soak.get(f'/{lang}/{self.doc}.html')
        except OSError:
            return False
        return status == 200 and token.encode() in body

    def restore(self) -> None:
        if self.source.read_bytes() != self.original:
            self.write(self.original)


# A translation's edit, in the order the served view needs it: the hold, the
# publication, the acknowledgement, then the commit of page and Find together.
SEQUENCE = ('MIHR synchronized native snapshot {}', 'MIHR English edit published {}',
            'STAGE6 render acknowledged {}', 'MIHR synchronized native publication {}')


def sequence(log: str) -> dict:
    """For each translation the edit was published to: whether its first save followed SEQUENCE."""
    result = {}
    for lang in LANGUAGES[1:]:
        published = log.find(SEQUENCE[1].format(lang))
        if published < 0:
            continue
        hold = log.rfind(SEQUENCE[0].format(lang), 0, published)
        acknowledged = log.find(SEQUENCE[2].format(lang), published)
        committed = log.find(SEQUENCE[3].format(lang), max(acknowledged, published))
        result[lang] = 0 <= hold < published < acknowledged < committed
    return result


class EnglishEdit:
    def __init__(self, opts):
        self.opts = opts
        self.soak = harness.Soak(opts)
        self.first = EditedPage(self.soak, opts, opts.page)
        # With a second page, each round edits the first page, then the second
        # while the first stays edited: Find must still answer the first.
        self.second = EditedPage(self.soak, opts, opts.second) if opts.second else None

    def served(self, lang: str, token: str) -> bool:
        return self.first.served(lang, token)

    def kill_and_restart(self, index: int, offset: int, trigger: str = 'MIHR synchronized native snapshot en',
                         delay: float = .08) -> dict:
        """SIGKILL the whole LiveHTML process group *delay* after *trigger* is logged, then start LiveHTML again.

        By default during the English publication (150-200 ms after the
        hold). With ``--kill-before-find``, just after a translation's edit is
        published (its environment replaced) and before its Find update.
        Nothing of the killed run cleans up; the new LiveHTML's startup
        build must serve the saved text, and Find must answer it.
        """
        import signal

        started = time.monotonic()
        while trigger not in self.soak.text()[offset:]:
            if time.monotonic() - started > 30:
                raise TimeoutError(f'no {trigger!r} to interrupt')
            time.sleep(.002)
        time.sleep(delay)
        log = self.soak.text()[offset:]
        published = 'MIHR English edit published' in log
        language = trigger.split()[-1] if trigger.startswith('MIHR English edit published') else None
        find_committed = bool(language) and f'MIHR synchronized native publication {language}' in log
        os.killpg(self.soak.proc.pid, signal.SIGKILL)
        self.soak.proc.wait(30)
        self.soak.proc = None
        restart = self.soak.start(f'english-restart-{index}')
        return dict(killed_after=trigger, killed_group_after_ms=round(delay * 1000), published_before_kill=published,
                    find_committed_before_kill=find_committed, restart_s=round(restart, 1))

    def interrupt(self, index: int, offset: int) -> dict:
        """SIGKILL the English renderer and its publishing fork at a varying moment of the publication.

        The moment is measured from the watcher's hold of the served view
        (``MIHR synchronized native snapshot en``), which comes just before
        the renderer is asked; the publication itself takes 150-200 ms.

        Only processes this run started: the renderer's command line names
        this checkout's ``prewarmed_sphinx.py --english``. ``cleanup()``
        cannot run in a killed process; the watcher renders natively.
        """
        import signal
        import subprocess

        started = time.monotonic()
        while 'MIHR synchronized native snapshot en' not in self.soak.text()[offset:]:
            if time.monotonic() - started > 30:
                return dict(after_ms=None, processes=0)
            time.sleep(.002)
        delay = (index * 23) % 230 / 1000
        time.sleep(delay)
        script = str(self.soak.checkout / 'tools' / 'translations' / 'prewarmed_sphinx.py')
        found = subprocess.run(['pgrep', '-f', f'{script} --english'], capture_output=True, text=True).stdout.split()
        for pid in found:
            try:
                os.kill(int(pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
        return dict(after_ms=round(delay * 1000), processes=len(found))

    def second_page(self, index: int, token: str) -> dict:
        second = f'enedit{index:04d}y'
        saved = time.monotonic()
        self.second.edit(second)
        while not self.second.served('en', second) and time.monotonic() - saved < 120:
            time.sleep(.01)
        visible = round((time.monotonic() - saved) * 1000, 1)
        self.soak.wait(self.soak.idle, 300, f'round {index} second idle')
        return dict(second_en_ms=visible,
                    second_found=bool(self.soak.served_places('en', second)),
                    first_still_found=bool(self.soak.served_places('en', token)),
                    first_still_served=self.served('en', token))

    def catalogue_round(self, index: int) -> dict:
        """One vi and fr catalogue save (or its restore) of another page's messages.

        Not the edited page: its changed paragraph's message no longer exists
        in the source, so a translation of it would not be shown.
        """
        pages = self.soak.pages
        self.soak.pages = [self.opts.po_page]
        try:
            return self.soak.round(index, ('vi', 'fr'))
        finally:
            self.soak.pages = pages

    def round(self, index: int) -> dict:
        token = f'enedit{index:04d}x'
        offset = len(self.soak.text())
        saved = time.monotonic()
        self.first.edit(token)
        killed = self.interrupt(index, offset) if self.opts.interrupt else None
        if self.opts.restart_kill and index == self.opts.rounds - 1:
            killed = self.kill_and_restart(index, offset)
        elif self.opts.kill_before_find and index == self.opts.rounds - 1:
            killed = self.kill_and_restart(index, offset, f'MIHR English edit published {self.opts.kill_before_find}',
                                           delay=0)
        visible, found = {}, {}
        # Wait for English Find only: a translation's Find (built from the PO)
        # does not answer the English words of an untranslated message, in
        # native runs either (run22); it is recorded when it does.
        while (len(visible) < len(LANGUAGES) or 'en' not in found and time.monotonic() - saved < 30) \
                and time.monotonic() - saved < 120:
            for lang in LANGUAGES:
                if lang not in visible and self.served(lang, token):
                    visible[lang] = round((time.monotonic() - saved) * 1000, 1)
            for lang in LANGUAGES[1:]:
                try:
                    places = lang not in found and self.soak.served_places(lang, token)
                except (OSError, ValueError):
                    places = []
                if places:
                    found[lang] = round((time.monotonic() - saved) * 1000, 1)
                    found[f'{lang}_page_first'] = lang in visible
            if 'en' not in found:
                asked = time.monotonic()
                try:
                    places = self.soak.served_places('en', token)
                except (OSError, ValueError):
                    places = []
                if places:
                    found['en'] = round((time.monotonic() - saved) * 1000, 1)
                    # When the answering request was sent: Find was ready by then at the latest.
                    found['asked'] = round((asked - saved) * 1000, 1)
                    # The same search again at once: a second slow answer means load,
                    # a fast one means the first search on a newly committed index.
                    again = time.monotonic()
                    self.soak.served_places('en', token)
                    found['again_ms'] = round((time.monotonic() - again) * 1000, 1)
                    # A query never asked before (no answer cache can hold it).
                    other = time.monotonic()
                    self.soak.served_places('en', f'{token}q')
                    found['other_ms'] = round((time.monotonic() - other) * 1000, 1)
                    # Find before the page would be a torn view.
                    found['page_first'] = 'en' in visible
            time.sleep(.01)
        self.soak.wait(self.soak.idle, 300, f'round {index} idle')
        # One Find request while the server is idle, for the request's own duration.
        asked = time.monotonic()
        self.soak.served_places('en', token)
        found['idle_request_ms'] = round((time.monotonic() - asked) * 1000, 1)
        two = self.second_page(index, token) if self.second is not None else {}
        catalogue = None
        if self.opts.po_after:
            # A translator's save while the English edit is current (review of
            # 671b9d2c): under authoritative Git it renders from the edit pin,
            # never from a fresh environment.
            catalogue = dict(edit=self.catalogue_round(index))
        baselines = None
        if self.opts.baseline_wait and index == self.opts.rounds - 1:
            # The edit stays saved while LiveHTML is idle: each language's
            # environment Git baseline is refreshed after the delay (§6h-3).
            time.sleep(self.opts.baseline_wait)
            baselines = sorted(set(re.findall(r'LiveHTML environment Git (?:prepared|reused) (\w+)',
                                              self.soak.text()[offset:])))
        log = self.soak.text()[offset:]
        # Undo the edits and wait until every language serves the original again.
        for page in (self.first, self.second):
            if page is None:
                continue
            page.write(page.original)
            restored = time.monotonic()
            while any(page.served(lang, token) or page.served(lang, f'enedit{index:04d}y') for lang in LANGUAGES) \
                    and time.monotonic() - restored < 120:
                time.sleep(.01)
            self.soak.wait(self.soak.idle, 300, f'round {index} restore idle')
        if catalogue is not None:
            catalogue['restore'] = self.catalogue_round(index)
            text = self.soak.text()[offset:]
            catalogue.update(fresh_builds=text.count('requires a fresh native build'),
                             edit_pins=re.findall(r'MIHR Git environment (edit pin(?: base)?) materialized for (\w+)', text))
        return dict(round=index, visible_ms=visible, find_ms=found, **two, killed=killed, catalogue=catalogue,
                    published=re.findall(r'MIHR English edit published (\w+)', log),
                    order=sequence(log), baselines=baselines,
                    renders=re.findall(r'STAGE6 render acknowledged (\w+)', log),
                    mihr=len(re.findall(r'MIHR (?:durable|multi-document) .*?acknowledged', log)),
                    native_snapshots=re.findall(r'MIHR synchronized native snapshot (\w+)', log),
                    sphinx_runs=log.count('Running Sphinx v'),
                    reading=sorted(set(re.findall(r'reading sources\.\.\. \[[ \d]+%\] (\S+)', log))))

    def cleanup(self) -> None:
        try:
            self.soak.stop()
        finally:
            for page in (self.first, self.second):
                if page is not None:
                    page.restore()
            # Catalogues a --po-after round left edited (a failed round).
            for lang in sorted(self.soak.modified):
                self.soak.write_po(lang, self.soak.original[lang])
            self.soak.events.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('checkout', type=Path)
    parser.add_argument('bench', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--page', required=True)
    parser.add_argument('--second', help='a second page, edited while the first stays edited')
    parser.add_argument('--po-after', action='store_true',
                        help='save vi and fr catalogues while the English edit is current, then restore them')
    parser.add_argument('--po-page', default='interface/undo_redo', help='the page whose messages --po-after edits')
    parser.add_argument('--restart-kill', action='store_true',
                        help='in the last round, SIGKILL LiveHTML during the English publication and start it again')
    parser.add_argument('--kill-before-find', metavar='LANG',
                        help="in the last round, SIGKILL LiveHTML when LANG's edit is published, before its Find update")
    parser.add_argument('--baseline-wait', type=float, default=0,
                        help="in the last round, keep the edit saved this many seconds before restoring it")
    parser.add_argument('--interrupt', action='store_true',
                        help='SIGKILL the English renderer at a varying moment after each first-page save')
    parser.add_argument('--rounds', type=int, default=10)
    parser.add_argument('--pause', type=float, default=1.0)
    parser.add_argument('--build-root', default='build/tests')
    parser.add_argument('--locale-dir', default='tests/locale')
    parser.add_argument('--source-dir', default='tests/manual')
    parser.add_argument('--workloads', type=Path, required=True)
    harness.add_lane_options(parser)
    opts = parser.parse_args()
    opts.per_page, opts.rotate = 1, 0  # one message per catalogue save (--po-after)
    if not any((opts.checkout / name).is_file() for name in ('.conductor-soak-owned', '.reduced-manual-owned')):
        raise SystemExit('Refusing to run outside a marked disposable soak checkout')
    opts.out.mkdir(parents=True, exist_ok=True)
    tool = EnglishEdit(opts)
    rows = []
    try:
        tool.soak.start('english')
        for index in range(opts.rounds):
            rows.append(tool.round(index))
            print(json.dumps(rows[-1]), flush=True)
            time.sleep(opts.pause)
    finally:
        tool.cleanup()
    (opts.out / 'english-edit.json').write_text(json.dumps(rows, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
