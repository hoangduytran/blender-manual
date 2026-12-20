"""C5 logging L2 microbenchmark (indicative, shared machine): per-call cost with the L2 configuration (root WARNING, project namespaces INFO).

Run in a fresh interpreter: stderr is redirected to /dev/null by the caller; results print on stdout.
best of 5 runs x 200k calls, ns per call.
"""
import logging, os, sys, timeit
sys.path.insert(0, sys.argv[1])
from common.process_logging import configure_process_logging, LOG_FORMAT
from sphinx.util.logging import getLogger as sphinx_logger
configure_process_logging()
std = logging.getLogger('search.bench')
adapter = sphinx_logger('serve_docs_bench')   # the shim's adapter outside Sphinx (propagates to root)
N, R = 200_000, 5
cases = {
    'stdlib logger.debug, disabled (project namespace at INFO; root at WARNING)': lambda: std.debug('%s %d', 'vi', 7),
    'sphinx adapter .debug outside Sphinx, disabled (today\'s shim path)': lambda: adapter.debug('%s %d', 'vi', 7),
    'stdlib logger.info, enabled, LOG_FORMAT to /dev/null': lambda: std.info('%s %d', 'vi', 7),
    "print(f-string, flush=True) to /dev/null (contract line, reference)": lambda: print(f'STAGE6 x {7}', flush=True, file=sys.stderr),
}
print(f'python {sys.version.split()[0]} BF_VERBOSE={os.environ.get("BF_VERBOSE")!r} format={LOG_FORMAT!r}')
for name, fn in cases.items():
    n = N // 10 if 'enabled' in name or 'print' in name else N
    best = min(timeit.repeat(fn, number=n, repeat=R)) / n * 1e9
    print(f'{best:9.0f} ns  {name}')
