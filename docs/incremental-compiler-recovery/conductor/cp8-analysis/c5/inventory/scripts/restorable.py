"""Read-only: for a run directory, which pin refs deleted by count retention can be restored exactly.

Evidence: 'LiveHTML environment Git committed <lang> <sha>' log lines (printed when
commit_authoritative created the pin ref ``pin-<sha>``) in the run's logs; the
retention line's pins_before; the store's current pins and commits. Only
for-each-ref, rev-list and merge-base --is-ancestor are run.
"""
import json, re, subprocess, sys
from pathlib import Path
ENV = {'PATH': '/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin', 'GIT_CONFIG_NOSYSTEM': '1', 'HOME': '/nonexistent',
       'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_OPTIONAL_LOCKS': '0'}
def git(repo, *a): return subprocess.run(['git', '--git-dir', str(repo), *a], capture_output=True, text=True, env=ENV)
run = Path(sys.argv[1]); stores = [Path(p) for p in sys.argv[2:]]
COMMITTED = re.compile(r'environment Git (?:committed (\w[\w-]*) ([0-9a-f]{40})|(?:prepared|reused) (\w[\w-]*) ([0-9a-f]{40}) \([^)]*completed pin\))')
RETENTION = re.compile(r'environment Git retention (\w[\w-]*): (\{[^}]*\})')
logged, retention = {}, {}
for log in sorted(p for p in run.rglob('*.log') if 'maintenance' not in p.parts):
    for line in log.read_text(errors='replace').splitlines():
        if m := COMMITTED.search(line): logged.setdefault(m[1] or m[3], {}).setdefault(m[2] or m[4], str(log.relative_to(run)))
        if m := RETENTION.search(line): retention.setdefault(m[1], []).append((str(log.relative_to(run)), json.loads(m[2])))
report = {}
for store in stores:
    refs = git(store, 'for-each-ref', '--format=%(refname) %(objectname)').stdout.split('\n')
    refs = [r.split() for r in refs if r]
    commits = set(git(store, 'rev-list', '--all').stdout.split())
    for lang in logged:
        if store.name.endswith('.git') and store.name != 'mihr.git' and store.name != f'{lang}.git':
            continue
        pins = {sha for name, sha in refs if '/pin-' in name and (store.name != 'mihr.git' or f'/{lang}/pin-' in name)}
        heads = [sha for name, sha in refs if name in ('refs/heads/environment',) or (name.startswith('refs/environment/') and name.endswith('/' + lang))]
        in_store = {s for s in logged[lang] if s in commits}
        deleted = sorted(in_store - pins)
        anc = sum(1 for s in deleted if any(git(store, 'merge-base', '--is-ancestor', s, h).returncode == 0 for h in heads))
        report[f'{store}:{lang}'] = dict(logged=len(logged[lang]), logged_in_store=len(in_store), current_pins=len(pins),
            current_pins_logged=len(pins & set(logged[lang])), deleted_restorable=len(deleted), deleted_ancestors_of_head=anc,
            retention=retention.get(lang, []), deleted=deleted)
print(json.dumps(report, indent=1))
