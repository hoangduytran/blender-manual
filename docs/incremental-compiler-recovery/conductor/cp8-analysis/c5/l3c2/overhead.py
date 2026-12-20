"""L3c-2 overhead, a microbenchmark (not end-to-end save latency): what each write and each theme sync adds.

argv: TOOLS BUILD_DIR (the Reduced Manual clone's build/l3c2/en, ~30 entries) N
"""
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from common.scratch import OwnedScratch, discard_abandoned_scratch  # noqa: E402

directory, n = Path(sys.argv[2]), int(sys.argv[3])


def timed(fn):
    samples = []
    for _ in range(n):
        start = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - start) * 1e6)
    return f'median {statistics.median(samples):.1f} us, p90 {sorted(samples)[int(n * 0.9)]:.1f} us'


def stage():
    with OwnedScratch(directory, '.search-index-stage-'):
        pass


print('sweep, nothing to remove (every write; every theme sync):',
      timed(lambda: discard_abandoned_scratch(directory, '.search-index-stage-')))
print('stage create + cleanup (every index write; a theme sync only when a file changed):', timed(stage))
