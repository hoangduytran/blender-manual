"""Startup retain/maintain cost against the number of pins, on DISPOSABLE synthetic stores.

Built with the existing test helpers (tests/translations/test_environment_git.workspace and
test_environment_git_retention._history); nothing outside argv[2] is written.
argv: <repo root> <work dir> <N> [<N> ...]
"""
import json, statistics, sys, time, subprocess
from pathlib import Path
repo_root, work = Path(sys.argv[1]), Path(sys.argv[2])
sys.path[:0] = [str(repo_root / 'tools'), str(repo_root / 'tests' / 'translations'), str(repo_root / 'tests')]
from test_environment_git import workspace  # noqa: E402
from test_environment_git_retention import _history  # noqa: E402
from translations import environment_authority  # noqa: E402
def ms(f, n=1):
    xs = []
    for _ in range(n):
        t = time.perf_counter(); f(); xs.append((time.perf_counter() - t) * 1000)
    return round(statistics.median(xs), 1)
def du(p): return int(subprocess.run(['du', '-sk', str(p)], capture_output=True, text=True).stdout.split()[0])
out = {}
for n in map(int, sys.argv[3:]):
    tmp = work / f'synthetic-{n}'
    tmp.mkdir(parents=True)
    store, native = workspace(tmp)
    t = time.perf_counter(); pins = _history(store, native, n); build_s = time.perf_counter() - t
    last = {pins[-1]['revision']}
    packs = len(store.store.pack_files())
    r = {'pins': len(store._pins()), 'packs_before_startup': packs, 'build_s': round(build_s, 1),
         'du_kib_before': du(store.repo), 'refs_kib_before': du(store.repo / 'refs')}
    t = time.perf_counter(); environment_authority.retain(store, 'vi', last); r['first_startup_retain_maintain_ms'] = round((time.perf_counter() - t) * 1000, 1)
    r['packs_after_first_startup'] = len(store.store.pack_files())
    r['du_kib_after'] = du(store.repo)
    r['pins_after'] = len(store._pins())
    r['next_startup_retain_maintain_ms_median5'] = ms(lambda: environment_authority.retain(store, 'vi', last), 5)
    r['retain_forced_repack_ms_median3'] = ms(lambda: store.retain(last, minimum_packs=1), 3)
    r['pins_listing_ms_median10'] = ms(store._pins, 10)
    r['verify_authoritative_oldest_ms_median10'] = ms(lambda: store.verify_authoritative(pins[0]), 10)
    r['verify_authoritative_newest_ms_median10'] = ms(lambda: store.verify_authoritative(pins[-1]), 10)
    r['compact_ms_median3'] = ms(store.compact, 3)
    out[n] = r
    print(n, json.dumps(r), flush=True)
(work / 'startup-results.json').write_text(json.dumps(out, indent=1))
