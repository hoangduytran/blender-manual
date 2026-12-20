"""No-op startup retention cost, HEAD vs patch: one store per tree, 64 pins, already maintained; n per arm alternated."""
import json, statistics, subprocess, sys, time
from pathlib import Path
ONE = r'''
import sys, time, json
from pathlib import Path
root, work = Path(sys.argv[1]), Path(sys.argv[2])
sys.path[:0] = [str(root / 'tools'), str(root / 'tests' / 'translations'), str(root / 'tests')]
from test_environment_git import workspace
from test_environment_git_retention import _history
store, native = workspace(work)
if sys.argv[3] == 'make':
    pins = _history(store, native, 64)
    store.retain({pins[0]['revision']}, minimum_packs=1)
    print(json.dumps(pins[0]['revision']))
else:
    start = time.perf_counter()
    result = store.retain({sys.argv[4]}, minimum_packs=128)
    print(json.dumps([round((time.perf_counter() - start) * 1000, 2), result]))
'''
arms = {name: Path(path) for name, path in (a.split('=') for a in sys.argv[2:])}
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
pins = {}
for name, root in arms.items():
    pins[name] = json.loads(subprocess.run([sys.executable, '-B', '-c', ONE, str(root), str(out / name), 'make'], capture_output=True, text=True, check=True).stdout)
times = {name: [] for name in arms}
for _ in range(15):
    for name, root in arms.items():
        ms, result = json.loads(subprocess.run([sys.executable, '-B', '-c', ONE, str(root), str(out / name), 'time', pins[name]], capture_output=True, text=True, check=True).stdout)
        assert result is None, result
        times[name].append(ms)
for name, values in times.items():
    values.sort()
    print(name, 'n', len(values), 'median', statistics.median(values), 'p90', values[int(0.9 * len(values)) - 1], 'min', values[0], 'max', values[-1])
