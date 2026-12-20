"""Measure ref lookup and repack cost against the number of pins on a DISPOSABLE COPY.

argv: <copy git dir> <pin ref prefix> <file of SHAs to pin (restored)> <label> <out json>
The copy is modified (pins added, repacked); the original is never touched.
Git runs with the production command configuration (git_commands.GIT_CONFIG).
"""
import json, statistics, subprocess, sys, time
from pathlib import Path
repo, prefix, shas_file, label, out = sys.argv[1:6]
ENV = {'PATH': '/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin', 'GIT_CONFIG_NOSYSTEM': '1', 'HOME': '/nonexistent',
       'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_TERMINAL_PROMPT': '0'}
CFG = ['-c', 'core.fsync=all', '-c', 'core.fsyncMethod=fsync', '-c', 'core.logAllRefUpdates=false',
       '-c', 'gc.auto=0', '-c', 'maintenance.auto=false']
def git(*a, data=None):
    return subprocess.run(['git', '--git-dir', repo, *CFG, *a], input=data, capture_output=True, env=ENV, check=True)
def timed(n, *a):
    xs = []
    for _ in range(n):
        t = time.perf_counter(); git(*a); xs.append((time.perf_counter() - t) * 1000)
    return {'n': n, 'median_ms': round(statistics.median(xs), 2), 'p90_ms': round(sorted(xs)[int(0.9 * (n - 1))], 2),
            'max_ms': round(max(xs), 2)}
def pins():
    return git('for-each-ref', '--format=%(refname)', prefix).stdout.decode().split()
def du(path):
    return int(subprocess.run(['du', '-sk', path], capture_output=True, text=True).stdout.split()[0])
def state():
    co = dict(l.split(': ', 1) for l in git('count-objects', '-v').stdout.decode().splitlines())
    return {'pins': len([p for p in pins() if '/pin-' in p]), 'packs': int(co['packs']), 'size_pack_kib': int(co['size-pack']),
            'du_kib': du(repo), 'refs_dir_kib': du(repo + '/refs')}
results = {'label': label, 'repo': repo}
some_pin = next(p for p in pins() if '/pin-' in p)
def measure(tag, repacks=3):
    r = {'state': state(),
         'for_each_ref_prefix': timed(30, 'for-each-ref', '--format=%(refname) %(objectname)', prefix),
         'show_ref_verify_one_pin': timed(30, 'show-ref', '--verify', '--hash', some_pin),
         'rev_list_count_all': timed(5, 'rev-list', '--count', '--all')}
    r['repack_a_d'] = timed(repacks, 'repack', '-a', '-d', '-q', '--write-midx', '--no-write-bitmap-index')
    r['state_after_repack'] = state()
    results[tag] = r
measure('before_restore')
shas = Path(shas_file).read_text().split()
existing = set(p.rsplit('pin-', 1)[1] for p in pins() if '/pin-' in p)
stdin = ''.join(f'create {prefix}pin-{s} {s}\n' for s in shas if s not in existing).encode()
t = time.perf_counter(); git('update-ref', '--stdin', data=stdin); results['restore_ms'] = round((time.perf_counter() - t) * 1000, 1)
results['restored'] = stdin.count(b'\n')
measure('after_restore')
# Git's own ref packing (not used by the code today): one packed-refs file instead of one file per pin.
git('pack-refs', '--all')
measure('after_pack_refs', repacks=1)
Path(out).write_text(json.dumps(results, indent=1))
print(json.dumps({k: (v if not isinstance(v, dict) else {kk: vv for kk, vv in v.items()}) for k, v in results.items()}, indent=None)[:3000])
