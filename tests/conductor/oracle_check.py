#!/usr/bin/env python3
"""Compare MIHR's output for an edited catalogue with conventional Sphinx.

On the Reduced Manual (or another marked disposable checkout):

1. start LiveHTML (the soak harness, same flags), save edit / restore / edit of
   the selected pages' messages so the last save is a MIHR save (the first is
   native and seeds MIHR's baseline);
2. stop LiveHTML and copy each affected page's HTML and doctree per language;
3. build the same sources and the same edited catalogues with a one-shot,
   conventional ``sphinx-build`` (no LiveHTML, no MIHR, no managed hooks) into
   ``OUT/oracle/<lang>``;
4. compare per page: the article body of the HTML byte for byte, and the
   doctree (``pformat``) after the same ``translated`` normalisation;
5. ``cleanup()``: put the original catalogues back (checksums verified) and
   leave the build root to the next managed build to re-anchor.

Usage: oracle_check.py CHECKOUT BENCH OUT --page A,B --workloads W.json [soak options]
Writes OUT/oracle-report.json.
"""

import gzip
import json
import os
from pathlib import Path
import pickle
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import soak as harness  # noqa: E402

BODY = re.compile(rb'<article role="main" id="furo-main-content">(.*?)</article>', re.S)


def body(html):
    match = BODY.search(html)
    return match.group(1) if match else html


def self_contained(path):
    """No node of the pickled doctree refers to another document (pformat cannot show this)."""
    tree = pickle.loads(path.read_bytes())
    return all(getattr(node, '_document', None) in (None, tree) for node in tree.findall())


def doctree_text(path):
    tree = pickle.loads(path.read_bytes())
    for node in tree.findall():
        if hasattr(node, 'attributes'):
            node.attributes.pop('translated', None)
    return tree.pformat()


class Oracle(harness.Soak):
    def check(self):
        report: dict = dict(pages=self.pages, languages={})
        # Re-anchor the managed root first, as the soak driver does (a root left
        # by an earlier run is otherwise refused at LiveHTML startup).
        env = {**os.environ, 'BF_MANAGED_BUILD': '1', 'BF_NO_TOUCH_RST': '1', 'BF_LIVEHTML_MIHR': '1',
               'BF_LIVEHTML_FAST': '1', 'PYTHONDONTWRITEBYTECODE': '1'}
        warm = subprocess.run([sys.executable, '-B', str(self.checkout / 'tools' / 'launcher.py'), 'build',
                               '--build-root', self.opts.build_root, '--langs', 'en,vi,fr', '--jobs', 'auto',
                               '--local'], cwd=self.checkout, env=env, capture_output=True, text=True)
        (self.out / 'warm-build.log').write_text(warm.stdout + warm.stderr)
        if warm.returncode:
            raise RuntimeError('warm managed build failed')
        self.start('oracle')
        rows = [self.round(index, harness.LANGS, warmup=index == 0) for index in range(3)]
        report['rounds'] = [dict(ack_ms=row['ack_ms'], native=row['native']) for row in rows]
        self.wait(self.idle, 300, 'idle before stop')
        # The Find view the serving process answers from (not the file on disk,
        # which the synchronized publisher does not rewrite on every save).
        served_find = {lang: {token: self.served_hits(lang, token) for token in ROUND_TOKENS}
                       for lang in harness.LANGS}
        self.stop()
        mihr = self.out / 'mihr'
        for lang in harness.LANGS:
            for doc in self.pages:
                for source, target in ((self.root / lang / f'{doc}.html', mihr / lang / f'{doc}.html'),
                                       (self.root / '.doctrees' / lang / f'{doc}.doctree',
                                        mihr / '.doctrees' / lang / f'{doc}.doctree')):
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target)
            (mihr / f'{lang}.po').write_bytes(self.po[lang].read_bytes())
            for name in FIND_FILES:
                if (self.root / lang / name).is_file():
                    shutil.copy2(self.root / lang / name, mihr / lang / name)
        # Conventional build: the project's own build command into a separate
        # build root, without LiveHTML or MIHR (same sources, same edited catalogues).
        oracle_root = 'build/oracle'
        oracle = self.checkout / oracle_root
        env = {key: value for key, value in os.environ.items() if not key.startswith('BF_LIVEHTML')}
        env.update(BF_MANAGED_BUILD='1', BF_NO_TOUCH_RST='1', PYTHONDONTWRITEBYTECODE='1')
        command = [sys.executable, '-B', str(self.checkout / 'tools' / 'launcher.py'), 'build', '--build-root',
                   oracle_root, '--langs', 'en,vi,fr', '--jobs', 'auto', '--local']
        result = subprocess.run(command, cwd=self.checkout, env=env, capture_output=True, text=True)
        (self.out / 'oracle-build.log').write_text(result.stdout + result.stderr)
        if result.returncode:
            raise RuntimeError('conventional build failed')
        for lang in harness.LANGS:
            pages = {}
            for doc in self.pages:
                served = (mihr / lang / f'{doc}.html').read_bytes()
                native = (oracle / lang / f'{doc}.html').read_bytes()
                expected = list(self.expected[lang].get(doc, {}).values())
                text = harness.unescape(native.decode())
                wanted = len(expected) * harness.token_occurrences(doc, self.opts.refuse_page)
                pages[doc] = dict(
                    body_identical=body(served) == body(native),
                    edited_text_in_native=bool(expected) and text.count(self.tokens[lang]) == wanted,
                    doctree_identical=doctree_text(mihr / '.doctrees' / lang / f'{doc}.doctree')
                    == doctree_text(oracle / '.doctrees' / lang / f'{doc}.doctree'),
                    doctree_self_contained=self_contained(mihr / '.doctrees' / lang / f'{doc}.doctree'))
                sizes = [(path / '.doctrees' / lang / f'{doc}.doctree').stat().st_size for path in (mihr, oracle)]
                pages[doc]['doctree_bytes'] = dict(mihr=sizes[0], native=sizes[1])
                if not pages[doc]['body_identical']:
                    (self.out / f'diff-{lang}-{doc.replace("/", "_")}.body').write_bytes(
                        b'--- MIHR\n' + body(served) + b'\n--- native\n' + body(native))
            report['languages'][lang] = pages
            report.setdefault('find', {})[lang] = compare_find(mihr / lang, oracle / lang)
            native = {token: native_hits(oracle / lang, token) for token in ROUND_TOKENS}
            report.setdefault('served_find', {})[lang] = dict(
                identical=all(served_find[lang][token] == native[token] for token in ROUND_TOKENS),
                served={token: len(found) for token, found in served_find[lang].items()},
                native={token: len(found) for token, found in native.items()},
                only_native={token: sorted(set(native[token]) - set(served_find[lang][token]))
                             for token in ROUND_TOKENS},
                only_served={token: sorted(set(served_find[lang][token]) - set(native[token]))
                             for token in ROUND_TOKENS})
        report['ok'] = all(page['body_identical'] and page['doctree_identical'] and page['doctree_self_contained']
                           for pages in report['languages'].values() for page in pages.values())
        report['mihr_saves'] = sum(1 for row in rows[1:] for native in row['native'].values() if not native)
        # Rounds in which MIHR published the eligible pages and native Sphinx only the refused ones.
        report['partition_saves'] = sum(1 for row in rows[1:] for done in row.get('partition', {}).values() if done)
        return report

    def served_hits(self, lang: str, token: str) -> list[str]:
        """The places (page and section) the serving process's Find returns for *token* (``/api/search``).

        The endpoint lists one hit per place, so two edited messages in one
        section are one hit; places, not messages, are compared.
        """
        _, body = self.get(f'/api/search?q={token}&lang={lang}&limit=1000')
        found = set()
        for line in body.decode('utf-8').splitlines():
            if line.startswith('data: '):
                found.update(f"{hit['html_page']}{hit['section_key']}" for hit in json.loads(line[6:]).get('hits', ()))
        return sorted(found)

    def cleanup(self):
        """Restore the catalogues, then rebuild the managed root from them.

        LiveHTML stops with the last edit rendered; without a rebuild the root
        would keep serving it, and a workload selection made afterwards would
        miss exactly the messages edited here.
        """
        super().cleanup()
        env = {**os.environ, 'BF_MANAGED_BUILD': '1', 'BF_NO_TOUCH_RST': '1', 'PYTHONDONTWRITEBYTECODE': '1'}
        result = subprocess.run([sys.executable, '-B', str(self.checkout / 'tools' / 'launcher.py'), 'build',
                                 '--build-root', self.opts.build_root, '--langs', 'en,vi,fr', '--jobs', 'auto',
                                 '--local'], cwd=self.checkout, env=env, capture_output=True, text=True)
        (self.out / 'restore-build.log').write_text(result.stdout + result.stderr)

    def payload(self, lang, round_index):
        data, values, restored = super().payload(lang, round_index)
        self.expected = getattr(self, 'expected', {})
        self.expected[lang] = values
        return data, values, restored


FIND_FILES = ('searchindex.pkl.gz', 'searchindex.js')


def find_records(path: Path) -> list[str] | None:
    """The Find records of one language's index, order-independent (``None`` if there is none)."""
    if not path.is_file():
        return None
    with gzip.open(path, 'rb') as stream:
        return sorted(repr(record) for record in pickle.load(stream))


# The oracle's three rounds mark their edits R0Z, R1Z, R2Z; only the last edit is current.
ROUND_TOKENS = ('R0Z', 'R1Z', 'R2Z')


def native_hits(language_dir: Path, token: str) -> list[str]:
    """The places the same Find engine returns for *token* from the conventional build's index."""
    from search.index_loader import load_index
    from search.index_searcher import run_parallel_search
    from search.searchable_record import SearchRequest

    index = load_index(language_dir / FIND_FILES[0], language_dir.name)
    request = SearchRequest.from_qs({'q': [token], 'lang': [language_dir.name], 'limit': ['1000']})
    return sorted({f'{hit.html_page}{hit.section_key}' for batch in run_parallel_search(index, request)
                   for hit in batch})


def compare_find(served: Path, native: Path) -> dict:
    """Compare the served Find state with a conventional build's (records, and Sphinx's own index)."""
    mine, theirs = find_records(served / FIND_FILES[0]), find_records(native / FIND_FILES[0])
    sphinx = [(path / FIND_FILES[1]).read_bytes() if (path / FIND_FILES[1]).is_file() else None
              for path in (served, native)]
    # On disk only: the synchronized publisher keeps the served view in memory,
    # so in that mode this file can lag; ``served_find`` checks what is served.
    return dict(records_identical=mine is not None and mine == theirs,
                records=dict(served=len(mine or ()), native=len(theirs or ()),
                             only_served=len(set(mine or ()) - set(theirs or ())),
                             only_native=len(set(theirs or ()) - set(mine or ()))),
                sphinx_index_identical=sphinx[0] is not None and sphinx[0] == sphinx[1])


def main():
    parser = harness.argparse.ArgumentParser(description=__doc__)
    for name in ('checkout', 'bench', 'out'):
        parser.add_argument(name, type=Path)
    for name, default in (('--rounds', 0), ('--idle', 0), ('--warmup', 0)):
        parser.add_argument(name, type=int, default=default)
    parser.add_argument('--pause', type=float, default=1.0)
    parser.add_argument('--build-root', default='build/tests')
    parser.add_argument('--locale-dir', default='tests/locale')
    parser.add_argument('--page', required=True)
    parser.add_argument('--per-page', type=int, default=2)
    parser.add_argument('--rotate', type=int, default=0)
    parser.add_argument('--workloads', type=Path, required=True)
    parser.add_argument('--marker', default=harness.MARKER,
                        help="text appended by each edit (e.g. \"l'essai\": an apostrophe SmartQuotes rewrites in French)")
    harness.add_lane_options(parser)
    opts = parser.parse_args()
    if opts.native:
        raise SystemExit('The oracle compares MIHR with a conventional build; --native has nothing to compare')
    harness.MARKER = opts.marker
    if not (opts.checkout / '.reduced-manual-owned').is_file():
        raise SystemExit('Refusing to run outside the marked Reduced Manual')
    opts.out.mkdir(parents=True, exist_ok=True)
    # Doctrees reference the project's Sphinx extensions; unpickling needs them importable.
    sys.path[:0] = [str(opts.checkout / 'build_files' / 'extensions'), str(opts.checkout / 'tools')]
    oracle = Oracle(opts)
    try:
        report = oracle.check()
    finally:
        oracle.cleanup()
    (opts.out / 'oracle-report.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
