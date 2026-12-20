"""Summarise the C5 logging L2 qualification runs: outcome, latency, and every process-format log record."""
import json, re, sys, statistics
from collections import Counter
from pathlib import Path
Q = Path(sys.argv[1])
RECORD = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} ([A-Z]+) ([\w-]+)\[\d+\] ([\w.]+): (.*)$")
rows = {}
for run in sorted((Q / (sys.argv[2] if len(sys.argv) > 2 else 'runs')).iterdir()):
    done = (run / 'DONE').read_text().strip() if (run / 'DONE').exists() else 'RUNNING'
    out = {'done': done}
    s = run / 'summary.json'
    if s.exists():
        d = json.loads(s.read_text())
        r = d.get('rounds', {})
        out['ack_median'] = {k.split('/')[1]: v['median'] for k, v in r.items()
                             if k.count('/') == 1 and isinstance(v, dict) and 'median' in v}
        out['ack_p95'] = {k.split('/')[1]: v['p95'] for k, v in r.items()
                          if k.count('/') == 1 and isinstance(v, dict) and 'p95' in v}
        out['startup_s'] = d.get('startup_s'); out['restart_startup_s'] = d.get('restart', {}).get('startup_s')
        out['native_rollback'] = {k: d.get('native_rollback', {}).get(k) for k in ('status', 'managed_build_verified')}
        out['git_disabled'] = {k: d.get('git_disabled_livehtml', {}).get(k) for k in ('git_mentioned', 'private_store_unchanged')}
    recs, tracebacks, lines = Counter(), 0, 0
    examples = {}
    for log in sorted(run.glob('*.log')) + [run / 'harness.out']:
        if not log.exists():
            continue
        for line in log.read_text(errors='replace').splitlines():
            lines += 1
            tracebacks += line.startswith('Traceback')
            m = RECORD.match(line)
            if m:
                key = (log.name.split('-')[0], m[1], m[2].split('-')[0], m[3])
                recs[key] += 1
                examples.setdefault(key, m[4][:140])
    sock = []
    for log in sorted(run.glob('watcher-*.log')):
        text = log.read_text(errors='replace').splitlines()
        for i, line in enumerate(text):
            if "no attribute '_sock'" in line:
                window = text[max(0, i - 40):i + 1]
                start = max((j for j, l in enumerate(window) if l.startswith('Exception ignored while finalizing')), default=0)
                sock.append({'log': log.name, 'line': i + 1, 'context': window[start:]})
    out['socketio_sock_errors'] = sock
    out['log_lines'] = lines
    out['tracebacks'] = tracebacks
    out['process_format_records'] = {' '.join(k): [n, examples[k]] for k, n in sorted(recs.items())}
    rows[run.name] = out
print(json.dumps(rows, indent=1, ensure_ascii=False))
# latency pairs
def med(prefix):
    vals = {lang: [rows[r]['ack_median'].get(lang) for r in rows if r.startswith(prefix) and 'ack_median' in rows[r]]
            for lang in ('vi', 'fr')}
    return vals
print('base medians per rep', med('lat-base'), file=sys.stderr)
print('l2 medians per rep', med('lat-l2'), file=sys.stderr)
