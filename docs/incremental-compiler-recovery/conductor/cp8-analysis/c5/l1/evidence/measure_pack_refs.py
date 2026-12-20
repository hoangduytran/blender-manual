"""Cost of MihrRepository.pack_refs at startup, on disposable synthetic stores (C5 L1). argv: repo work N..."""
import json, statistics, sys, time
from pathlib import Path
root, work = Path(sys.argv[1]), Path(sys.argv[2])
sys.path[:0] = [str(root / 'tools'), str(root / 'tests' / 'translations'), str(root / 'tests')]
from test_environment_git import workspace
from translations import environment_authority
from translations.environment_git import _stamp
def ms(fn, n):
    out = []
    for _ in range(n):
        t = time.perf_counter(); fn(); out.append((time.perf_counter() - t) * 1000)
    return round(statistics.median(out), 1)
results = []
for n in map(int, sys.argv[3:]):
    tmp = work / f'n{n}'; tmp.mkdir(parents=True)
    store, native = workspace(tmp)
    store.bootstrap(native); pin = None
    for g in range(1, n + 1):
        c = {'generation': g}
        rev, _ = store.commit_authoritative(pin, _stamp(native) if pin is None else None, {'one': g + 1}, compiler=c, serving=None)
        pin = dict(revision=rev, compiler=c)
        if g % 16 == 0: store.compact(minimum_packs=16)
    refs = store.repo / 'refs'
    loose_kib = sum(p.stat().st_blocks * 512 for p in refs.rglob('*') if p.is_file()) // 1024
    pins_loose = ms(store._pins, 10)
    t = time.perf_counter(); report = store.retain({pin['revision']}); first = round((time.perf_counter() - t) * 1000, 1)
    pins_packed = ms(store._pins, 10)
    nxt = ms(lambda: environment_authority.retain(store, 'vi', {pin['revision']}), 5)
    # One new save leaves two loose refs (pin, HEAD): the usual next startup.
    rev, _ = store.commit_authoritative(pin, None, {'one': n + 2}, compiler={'generation': n + 1}, serving=None)
    t = time.perf_counter(); r2 = store.retain({rev}); after_save = round((time.perf_counter() - t) * 1000, 1)
    row = dict(pins=n, loose_ref_kib=loose_kib, first_start_retain_ms=first, first_report=report,
               pins_listing_loose_ms=pins_loose, pins_listing_packed_ms=pins_packed, next_start_noop_ms_median5=nxt,
               start_after_one_save_ms=after_save, after_save_report=r2,
               packed_refs_kib=(store.repo / 'packed-refs').stat().st_size // 1024)
    print(json.dumps(row), flush=True); results.append(row)
