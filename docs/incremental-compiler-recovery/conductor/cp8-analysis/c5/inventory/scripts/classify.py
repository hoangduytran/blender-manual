"""Classify every ref of a COPY of a MIHR store (read-only Git commands on the copy).

argv: <copy git dir> <out json> [<receipt json> ...]
Classes follow the code: see mihr-git-inventory.md section 3.
"""
import json, subprocess, sys
from collections import Counter, defaultdict
from pathlib import Path
repo, out, *receipts = sys.argv[1:]
ENV = {'PATH': '/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin', 'GIT_CONFIG_NOSYSTEM': '1', 'HOME': '/nonexistent',
       'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_OPTIONAL_LOCKS': '0'}
def git(*a): return subprocess.run(['git', '--git-dir', repo, *a], capture_output=True, text=True, env=ENV)
refs = [l.split() for l in git('for-each-ref', '--format=%(refname) %(objectname)').stdout.splitlines()]
parents = {}
for line in git('rev-list', '--parents', '--all').stdout.splitlines():
    c, *ps = line.split(); parents[c] = ps
children = defaultdict(set)
for c, ps in parents.items():
    for p in ps: children[p].add(c)
protected = {}
for path in receipts:
    data = json.loads(Path(path).read_text())
    lang = Path(path).name.split('.')[0]
    pin = data.get('environment_git'); done = data.get('environment_git_completed')
    if pin: protected[pin['revision']] = f'{lang} receipt pin (kind {pin.get("kind")}, pending {len(pin.get("pending") or [])})'
    if done: protected.setdefault(done['revision'], f'{lang} completed pin')
def manifest(sha):
    r = git('cat-file', 'blob', f'{sha}:manifest.json')
    return json.loads(r.stdout) if r.returncode == 0 else None
def descendants_hit(sha, targets):
    seen, stack = set(), [sha]
    while stack:
        for ch in children.get(stack.pop(), ()):
            if ch in targets: return True
            if ch not in seen: seen.add(ch); stack.append(ch)
    return False
rows, classes = [], Counter()
for name, sha in refs:
    kind = 'other'
    if name.startswith('refs/sources/'): kind = 'source snapshot (observed/published)'
    elif name.startswith('refs/environment/') or name == 'refs/heads/environment': kind = 'environment HEAD'
    elif name.startswith('refs/damaged/'): kind = 'damaged (set aside)'
    elif '/staging-' in name: kind = 'temporary transaction (staging ref)'
    elif '/pin-' in name:
        lang_prefix = name.rsplit('/pin-', 1)[0]
        same = {s for n, s in refs if n.startswith(lang_prefix + '/pin-') and s != sha}
        heads = {s for n, s in refs if n.startswith('refs/environment/') and n.endswith('/' + lang_prefix.split('/')[-1]) or n == 'refs/heads/environment'}
        m = manifest(sha) or {}
        native = bool(m.get('native_signature'))
        if sha in protected: kind = 'protected: ' + protected[sha]
        elif sha in heads: kind = 'newest pin (= environment HEAD)'
        elif descendants_hit(sha, same | heads):
            kind = 'superseded completed (ancestor of a later pin or HEAD)' if not native else 'superseded completed native pin (ancestor of a later pin or HEAD)'
        elif native: kind = 'superseded completed native pin (no descendant ref)'
        else: kind = 'unproven: authoritative pin with no descendant ref (failed transaction, rollback casualty, or the newest pin)'
    classes[kind] += 1
    rows.append({'ref': name, 'sha': sha, 'class': kind})
Path(out).write_text(json.dumps({'classes': classes, 'refs': rows}, indent=1))
print(json.dumps(classes, indent=1))
