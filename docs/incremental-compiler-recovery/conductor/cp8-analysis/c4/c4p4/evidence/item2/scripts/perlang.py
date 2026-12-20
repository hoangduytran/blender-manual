#!/usr/bin/env python3
"""Per-language Sphinx phase of a timestamped one-shot build log (ts.py prefix).

A language's phase runs from its 'Running Sphinx' line to its 'build succeeded'
line; the language is the one named by the following 'loading translations [xx]'
line (English has none). Reports seconds, 'targets for N source files', and
whether the pickled environment was refused as 'version not current'.
"""
import re, sys, json
rows, cur = [], None
for line in open(sys.argv[1], errors='replace'):
    m = re.match(r'\s*([\d.]+) (.*)', line)
    if not m:
        continue
    t, text = float(m[1]), re.sub(r'\x1b\[[0-9;]*m', '', m[2])
    if 'Running Sphinx' in text:
        cur = dict(lang='en', start=t, targets=None, version_not_current=False, env_status='')
        rows.append(cur)
    elif cur is not None:
        if (lt := re.search(r'loading translations \[(\w+)\]', text)):
            cur['lang'] = lt[1]
        if 'loading pickled environment' in text:
            cur['env_status'] = text.split('loading pickled environment...', 1)[-1].strip()[:90]
        if 'version not current' in text:
            cur['version_not_current'] = True
        if (tg := re.search(r'targets for (\d+) source files', text)):
            cur['targets'] = int(tg[1])
        if 'build succeeded' in text:
            cur['seconds'] = round(t - cur.pop('start'), 2)
            cur = None
total = None
for line in open(sys.argv[1], errors='replace'):
    if line.split(' ', 2)[-1].startswith('real') or ' real ' in line:
        total = line.strip()
print(json.dumps(dict(languages=rows, total=total), indent=1))
