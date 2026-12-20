"""C5h live qualification check of one row (read-only).

Usage (PYTHONPATH=<clone>/tools):
    check.py baseline REAL_ROOT OUT.txt
    check.py REAL_ROOT LINK_ROOT START_EPOCH BASELINE.txt OUT.json LANG:DOC[,LANG:DOC...]

For each LANG:DOC: the page, doctree, searchindex.js and Find index of LANG exist under the real build root,
are regular files at their own resolved path (durability.file_version), whether they were replaced after
START (the row's publication), and that LINK_ROOT reaches the same files. It lists hidden entries under
REAL_ROOT that are not in BASELINE (a leftover stage or temporary file).
"""
import json
import os
from pathlib import Path
import sys

from common.durability import file_version

NEWLINE = '\n'


def hidden_entries(root: Path) -> set[str]:
    found = set()
    for directory, names, files in os.walk(root):
        if len(Path(directory).relative_to(root).parts) > 4:
            names[:] = []
            continue
        for name in [*names, *files]:
            if name.startswith('.'):
                found.add(str(Path(directory, name).relative_to(root)))
    return found


if sys.argv[1] == 'baseline':
    Path(sys.argv[3]).write_text(NEWLINE.join(sorted(hidden_entries(Path(sys.argv[2])))) + NEWLINE)
    sys.exit(0)

real, link, start = Path(sys.argv[1]), Path(sys.argv[2]), float(sys.argv[3])
baseline, out, wanted = Path(sys.argv[4]), Path(sys.argv[5]), sys.argv[6]
report = dict(rows=[], leftover=[])
for item in wanted.split(','):
    lang, doc = item.split(':')
    files = {'page': real / lang / f'{doc}.html', 'doctree': real / '.doctrees' / lang / f'{doc}.doctree',
             'searchindex': real / lang / 'searchindex.js', 'find': real / lang / 'searchindex.pkl.gz'}
    for kind, path in files.items():
        row = dict(lang=lang, doc=doc, kind=kind, path=str(path))
        try:
            version = file_version(path)
            row.update(regular_canonical=True, replaced_in_row=path.stat().st_mtime >= start,
                       same_through_link=(link / path.relative_to(real)).stat().st_ino == version[1])
        except (OSError, RuntimeError) as exc:
            row.update(regular_canonical=False, error=repr(exc))
        report['rows'].append(row)
report['leftover'] = sorted(hidden_entries(real) - (set(baseline.read_text().split(NEWLINE)) - {''}))
out.write_text(json.dumps(report, indent=2))
print(json.dumps(dict(ok=all(r.get('regular_canonical') and r.get('same_through_link') for r in report['rows']),
                      replaced=[f"{r['lang']}:{r['doc']}:{r['kind']}" for r in report['rows'] if r.get('replaced_in_row')],
                      leftover=report['leftover'])))
