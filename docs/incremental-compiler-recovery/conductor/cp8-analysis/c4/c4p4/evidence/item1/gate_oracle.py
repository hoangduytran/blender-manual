#!/usr/bin/env python3
"""C4p-4 item 1 (b): drive edits of newly eligible messages through tests/conductor/oracle_check.py.

The Oracle harness (soak.py's Soak: managed warm build, ``launcher.py liveall`` with
MIHR, synchronized Find, DOM, authoritative environment Git; three rounds edit /
restore / edit; conventional ``launcher.py build`` oracle; body and doctree identity)
is used unchanged except for two things:

* one language per run (``soak.LANGS`` is narrowed), because the newly eligible
  messages of vi and fr are on different pages;
* the edit: instead of appending `` soak R<n>Z.`` (which would end the hint and so
  never reach the retired gate), the token is inserted before the msgstr's last
  bracket (workload entry ``edited``), so the hint stays terminal.

Run with the harness of the worktree under test (CHECKOUT is the synced copy):
    gate_oracle.py HARNESS_DIR CHECKOUT BENCH OUT --lang vi --workloads W.json --page A,B
Environment (as the C3 matrix): BF_LIVEHTML_MIHR_MARKERS=1 BF_LIVEHTML_PARALLEL_LANGUAGES=1
BF_LIVEHTML_MIHR_PARTITION=1.

cleanup() is the Oracle's: stops the LiveHTML process it started, writes the
original catalogues back, rebuilds the managed root; this script additionally
verifies the catalogue bytes against the copy taken before the run and restores
them if they differ.
"""
import json
from pathlib import Path
import re
import sys

HARNESS = Path(sys.argv[1]).resolve()
sys.argv = [sys.argv[0], *sys.argv[2:]]
sys.path.insert(0, str(HARNESS))
import oracle_check  # noqa: E402
harness = oracle_check.harness


class GateOracle(oracle_check.Oracle):
    def payload(self, lang, round_index):
        saves = self.saves.get(lang, 0)
        self.saves[lang] = saves + 1
        values = {}
        data = self.original[lang]
        token = f'R{round_index}Z'
        for doc in self.pages:
            group = next(item for item in self.workloads[lang] if item['doc'] == doc)
            chosen = group['entries'][:self.per_page]
            before = {entry['msgid']: entry['before'] for entry in chosen}
            if saves % 2:
                values[doc] = before
                continue
            self.tokens = getattr(self, 'tokens', {})
            self.tokens[lang] = token
            new = {entry['msgid']: entry['edited'].format(token=token) for entry in chosen}
            data = self.grouped.Catalogue(data, doc, before).edit(new)
            values[doc] = new
        self.expected = getattr(self, 'expected', {})
        self.expected[lang] = values
        return (self.original[lang] if saves % 2 else data), values, bool(saves % 2)


def main():
    parser = harness.argparse.ArgumentParser()
    for name in ('checkout', 'bench', 'out'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--lang', required=True, choices=('vi', 'fr'))
    parser.add_argument('--page', required=True)
    parser.add_argument('--per-page', type=int, default=3)
    parser.add_argument('--workloads', type=Path, required=True)
    for name, default in (('--rounds', 0), ('--idle', 0), ('--warmup', 0), ('--rotate', 0)):
        parser.add_argument(name, type=int, default=default)
    parser.add_argument('--pause', type=float, default=1.0)
    parser.add_argument('--build-root', default='build/tests')
    parser.add_argument('--locale-dir', default='tests/locale')
    parser.add_argument('--marker', default=harness.MARKER)
    harness.add_lane_options(parser)
    opts = parser.parse_args()
    if not (opts.checkout / '.reduced-manual-owned').is_file():
        raise SystemExit('Refusing to run outside the marked Reduced Manual')
    harness.LANGS = (opts.lang,)
    opts.out.mkdir(parents=True, exist_ok=True)
    (opts.out / 'private').mkdir(exist_ok=True)
    workloads = json.loads(opts.workloads.read_text())[opts.lang]
    selected = opts.out / 'workloads.json'
    selected.write_text(json.dumps([workloads], ensure_ascii=False, indent=1))
    opts.workloads = selected
    sys.path[:0] = [str(opts.checkout / 'build_files' / 'extensions'), str(opts.checkout / 'tools')]
    po = opts.checkout / opts.locale_dir / opts.lang / 'LC_MESSAGES' / 'blender_manual.po'
    pristine = po.read_bytes()
    oracle = GateOracle(opts)
    report = None
    try:
        report = oracle.check()
    finally:
        oracle.cleanup()
        if po.read_bytes() != pristine:
            po.write_bytes(pristine)
            print('cleanup: catalogue restored from the pre-run copy', file=sys.stderr)
    log = oracle.log.read_text(errors='replace') if oracle.log else ''
    report['refusals'] = sorted(set(re.findall(r'[^\n]*reading hint[^\n]*', log)))[:20]
    report['gate_lines'] = log.count('gains a reading hint')
    report['catalogue_restored'] = po.read_bytes() == pristine
    (opts.out / 'oracle-report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps({k: report[k] for k in ('rounds', 'ok', 'mihr_saves', 'gate_lines', 'refusals')}, indent=1))


if __name__ == '__main__':
    main()
