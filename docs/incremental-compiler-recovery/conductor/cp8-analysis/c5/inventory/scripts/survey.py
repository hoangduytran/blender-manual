"""Read-only survey of mihr.git stores: ref namespace counts, packs, sizes.

Only `git for-each-ref` and `git count-objects -v` are run (no writes). The
sanitized environment disables hooks, global config and auto maintenance.
"""
import json, os, re, subprocess, sys
from collections import Counter
from pathlib import Path
base = Path(sys.argv[1]); listing = Path(sys.argv[2])
ENV = {'PATH': '/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin', 'GIT_CONFIG_NOSYSTEM': '1', 'HOME': '/nonexistent',
       'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_OPTIONAL_LOCKS': '0'}
def git(repo, *args):
    return subprocess.run(['git', '--git-dir', str(repo), '-c', 'gc.auto=0', '-c', 'maintenance.auto=false', *args],
                          capture_output=True, text=True, env=ENV).stdout
def ns(ref):
    parts = ref.split('/')
    if ref.startswith('refs/mihr/'):
        leaf = parts[-1]
        kind = 'pin' if leaf.startswith('pin-') else ('staging' if leaf.startswith('staging-') else 'other')
        return 'refs/mihr/<build>/<lang>/' + kind if len(parts) >= 5 else 'refs/mihr/' + kind + ' (legacy)'
    if ref.startswith('refs/environment/'): return 'refs/environment/<build>/<lang>'
    if ref.startswith('refs/sources/observed/'): return 'refs/sources/observed/<lang>'
    if ref.startswith('refs/sources/published/'): return 'refs/sources/published/<build>/<lang>'
    if ref.startswith('refs/damaged/'): return 'refs/damaged/...'
    if ref.startswith('refs/heads/'): return 'refs/heads/*'
    return '/'.join(parts[:2]) + '/?'
out = []
for line in listing.read_text().splitlines():
    if not line.endswith('/mihr.git'): continue
    repo = base / line
    refs = git(repo, 'for-each-ref', '--format=%(refname)').split()
    co = dict(l.split(': ', 1) for l in git(repo, 'count-objects', '-v').splitlines() if ': ' in l)
    home = repo.parent
    extras = sorted(p.name for p in home.iterdir() if p.name != 'mihr.git')
    packdir = repo / 'objects' / 'pack'
    tmp = [p.name for p in packdir.glob('tmp_*')] if packdir.is_dir() else []
    pins_per_lang = Counter('/'.join(r.split('/')[2:4]) for r in refs if r.startswith('refs/mihr/') and r.split('/')[-1].startswith('pin-'))
    out.append({'store': line, 'refs': len(refs), 'namespaces': dict(Counter(map(ns, refs))),
                'pins_per_build_lang': dict(pins_per_lang), 'count_objects': co, 'home_entries': extras,
                'tmp_pack_files': tmp, 'midx': (packdir / 'multi-pack-index').is_file()})
print(json.dumps(out, indent=1))
