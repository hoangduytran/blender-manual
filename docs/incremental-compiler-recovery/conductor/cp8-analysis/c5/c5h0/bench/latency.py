"""C5h-0 indicative latency: English single-paragraph save through mihr_english.publish_edit, A/B in one run.

argv: worktree, rounds, page-paragraph count. Each round publishes one paragraph edit with the page sync
(after) and one without it (base: fsync_path replaced by a no-op), alternating, in the same process and
hour, on a fresh small project on the internal SSD ($TMPDIR). Reports Published.ms (publish_edit's own timer)
and, separately, the page sync alone. Policy: BF_DURABILITY as set in the environment (default: standard)."""
import os, statistics, sys, tempfile, time
from pathlib import Path
W = Path(sys.argv[1]); ROUNDS = int(sys.argv[2]); PARAS = int(sys.argv[3])
sys.path[:0] = [str(W / 'tools'), str(W / 'tests' / 'translations')]
import test_mihr_english as t  # the permanent test's own project builder
from translations import catalogue_capture, mihr_english
from common import durability
page = t.PAGE.replace('Last paragraph.', '\n\n'.join(f'Paragraph {i} with some *emphasis* and ``code`` '
                      'and enough words to make a realistic Manual paragraph of a few lines.' for i in range(PARAS))
                      + '\n\nLast paragraph.')
root = Path(tempfile.mkdtemp(prefix='c5h0-bench-'))
t.make(root, page)
app = t.app_for(root, fresh=True); app.build(force_all=True)
source = root / 'src' / 'page.rst'
real = mihr_english.fsync_path
sync_ms = []
def timed(path, **kw):
    s = time.perf_counter_ns(); r = real(path, **kw); sync_ms.append((time.perf_counter_ns() - s) / 1e6); return r
results = {'base': [], 'after': []}
before = catalogue_capture.read(source)
current, n = 'Last paragraph.', 0
for i in range(ROUNDS):
    for arm in ('base', 'after'):
        mihr_english.fsync_path = timed if arm == 'after' else (lambda path, **kw: None)
        replacement = f'Last paragraph, edit {n}.'
        after = t.edit(source, current, replacement)
        published = t.publish(root, before, after, old_published=n > 0)
        results[arm].append(published.milliseconds)
        before, current, n = after, replacement, n + 1
mihr_english.fsync_path = real
size = (root / 'html' / 'page.html').stat().st_size
def q(xs, p): xs = sorted(xs); return xs[min(len(xs) - 1, int(p * len(xs)))]
print(f'policy={durability.policy()} rounds={ROUNDS} page.html={size} bytes root={root}')
for arm, xs in results.items():
    print(f'{arm:5}: publish_edit ms p50 {statistics.median(xs):.2f} p90 {q(xs, .9):.2f} max {max(xs):.2f} mean {statistics.mean(xs):.2f}')
print(f'page sync alone (fsync_path): p50 {statistics.median(sync_ms):.3f} p90 {q(sync_ms, .9):.3f} max {max(sync_ms):.3f} ms')
print(f'difference of medians: {statistics.median(results["after"]) - statistics.median(results["base"]):+.2f} ms')
