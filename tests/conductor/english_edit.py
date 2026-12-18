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


class EnglishEdit:
    def __init__(self, opts):
        self.opts = opts
        self.soak = harness.Soak(opts)
        self.source = self.soak.checkout / opts.source_dir / (opts.page + '.rst')
        self.original = self.source.read_bytes()
        self.line = paragraph_line(self.source, opts.page, self.soak.root / '.doctrees' / 'en')
        self.edited = False

    def write(self, data: bytes) -> None:
        fd, name = tempfile.mkstemp(prefix='.english-edit-', dir=self.source.parent)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
        os.replace(name, self.source)

    def served(self, lang: str, token: str) -> bool:
        try:
            status, body = self.soak.get(f'/{lang}/{self.opts.page}.html')
        except OSError:
            return False
        return status == 200 and token.encode() in body

    def round(self, index: int) -> dict:
        token = f'enedit{index:04d}x'
        lines = self.original.decode('utf-8').split('\n')
        lines[self.line] = lines[self.line].rstrip() + f' {token}'
        offset = len(self.soak.text())
        saved = time.monotonic()
        self.write('\n'.join(lines).encode('utf-8'))
        self.edited = True
        visible, found = {}, {}
        while (len(visible) < len(LANGUAGES) or 'en' not in found and time.monotonic() - saved < 30) and time.monotonic() - saved < 120:
            for lang in LANGUAGES:
                if lang not in visible and self.served(lang, token):
                    visible[lang] = round((time.monotonic() - saved) * 1000, 1)
            if 'en' not in found:
                try:
                    places = self.soak.served_places('en', token)
                except (OSError, ValueError):
                    places = []
                if places:
                    found['en'] = round((time.monotonic() - saved) * 1000, 1)
                    # Find before the page would be a torn view.
                    found['page_first'] = 'en' in visible
            time.sleep(.01)
        self.soak.wait(self.soak.idle, 300, f'round {index} idle')
        log = self.soak.text()[offset:]
        # Undo the edit and wait until every language serves the original again.
        self.write(self.original)
        self.edited = False
        restored = time.monotonic()
        while any(self.served(lang, token) for lang in LANGUAGES) and time.monotonic() - restored < 120:
            time.sleep(.01)
        self.soak.wait(self.soak.idle, 300, f'round {index} restore idle')
        return dict(round=index, visible_ms=visible, find_ms=found,
                    renders=re.findall(r'STAGE6 render acknowledged (\w+)', log),
                    mihr=len(re.findall(r'MIHR (?:durable|multi-document) .*?acknowledged', log)),
                    native_snapshots=re.findall(r'MIHR synchronized native snapshot (\w+)', log),
                    sphinx_runs=log.count('Running Sphinx v'),
                    reading=sorted(set(re.findall(r'reading sources\.\.\. \[[ \d]+%\] (\S+)', log))))

    def cleanup(self) -> None:
        try:
            self.soak.stop()
        finally:
            if self.source.read_bytes() != self.original:
                self.write(self.original)
            self.soak.events.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('checkout', type=Path)
    parser.add_argument('bench', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--page', required=True)
    parser.add_argument('--rounds', type=int, default=10)
    parser.add_argument('--pause', type=float, default=1.0)
    parser.add_argument('--build-root', default='build/tests')
    parser.add_argument('--locale-dir', default='tests/locale')
    parser.add_argument('--source-dir', default='tests/manual')
    parser.add_argument('--workloads', type=Path, required=True)
    harness.add_lane_options(parser)
    opts = parser.parse_args()
    opts.per_page = 0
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
