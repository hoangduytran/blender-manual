#!/usr/bin/env python3
"""C3f phase 2: summarise the qualification runs (read only). Usage: analyze_p2.py Q_DIR OUT.json"""
import json, math, re, sys
from collections import defaultdict
from pathlib import Path

PROFILE = 'MIHR phase profile '
PHASES = ('prepare_document', 'validate_and_render_fragments', 'marker_render', 'splice_html', 'bind_published',
          'validate_occurrence_table', 'validate_paragraph_table', 'discover_occurrences', 'load_doctree')


def pct(values, q):
    values = sorted(values)
    return values[max(0, math.ceil(q * len(values)) - 1)] if values else None


def stats(values):
    if not values:
        return None
    return dict(n=len(values), p50=round(pct(values, .5), 1), p90=round(pct(values, .9), 1),
                p95=round(pct(values, .95), 1), max=round(max(values), 1), min=round(min(values), 1))


def logs(run):
    return sorted(run.rglob('watcher-*.log'))


def phases(run):
    found = defaultdict(list)
    for log in logs(run):
        for line in log.read_text(errors='replace').splitlines():
            if line.startswith(PROFILE):
                event = json.loads(line[len(PROFILE):])
                if event.get('phase') in PHASES and 'wall_ns' in event:
                    found[event['phase']].append(event['wall_ns'] / 1e6)
    return {phase: stats(values) for phase, values in sorted(found.items())}


def counts(run):
    text = '\n'.join(log.read_text(errors='replace') for log in logs(run))
    return dict(
        mihr_generations=text.count('MIHR multi-document timings '),
        marker_refusals=text.count('MIHR marker boundary refused'),
        native_recovery=text.count('native recovery'),
        needs_native=len(re.findall(r'needs native processing', text)),
        traceback=text.count('Traceback (most recent call last)'),
        paragraph_table_words=len(re.findall(r'paragraph[ _-]table|native_occurrences', text)),
        renderer_ready=len(re.findall(r'prewarmed renderer (?:ready|started)', text, re.I)),
    )


def rounds(run):
    path = run / 'rounds.jsonl'
    if not path.is_file():
        return None
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    measured = [row for row in rows if not row.get('warmup')]
    result = {}
    for kind in ('mihr', 'native'):
        values = [row['ack_ms'][lang] for row in measured for lang in row['ack_ms'] if row['native'][lang] == (kind == 'native')]
        pages = [row['page_current_ms'][lang] for row in measured for lang in row.get('page_current_ms', {})
                 if row['native'].get(lang) == (kind == 'native')]
        if values:
            result[f'{kind}/ack'] = stats(values)
            result[f'{kind}/page_current'] = stats(pages)
    result['saves'] = sum(len(row['ack_ms']) for row in measured)
    result['native_saves'] = sum(sum(bool(v) for v in row['native'].values()) for row in measured)
    result['partition_saves'] = sum(sum(bool(v) for v in row.get('partition', {}).values()) for row in measured)
    result['warmup_native'] = [row['native'] for row in rows if row.get('warmup')]
    result['pin_recoveries'] = sum(len(w.get('pin_recoveries', [])) for row in rows for w in row.get('work', {}).values())
    result['full_native_rebuilds'] = sum(w.get('full_native_rebuilds', 0) or 0 for row in rows for w in row.get('work', {}).values())
    return result


def role(command):
    if 'prewarmed_sphinx.py' in command:
        return 'prewarmed_renderer'
    if 'launcher.py liveall' in command:
        return 'launcher'
    if 'livehtml' in command and 'watcher' in command or 'serve' in command:
        return 'watcher_or_server'
    if '-m sphinx' in command or 'sphinx-build' in command or 'sphinx_build' in command:
        return 'native_sphinx'
    if 'soak.py' in command or 'oracle_check.py' in command or 'english_edit.py' in command or 'partition_interrupt.py' in command:
        return 'harness'
    return 'other:' + command.split()[0].rsplit('/', 1)[-1][:30] + ' ' + ' '.join(command.split()[1:3])[-60:]


def memory(run):
    path = run / 'memory.txt'
    if not path.is_file():
        return None
    per_pid = {}
    for line in path.read_text(errors='replace').splitlines():
        parts = line.split(None, 4)
        if len(parts) < 5:
            continue
        stamp, pid, _, rss, command = parts
        entry = per_pid.setdefault(pid, dict(role=role(command), samples=0, peak_kib=0, last_kib=0))
        entry['samples'] += 1
        entry['peak_kib'] = max(entry['peak_kib'], int(rss))
        entry['last_kib'] = int(rss)
    by_role = defaultdict(list)
    for entry in per_pid.values():
        by_role[entry['role']].append(entry)
    return {r: dict(processes=len(es), peak_mib_max=round(max(e['peak_kib'] for e in es) / 1024, 1),
                    peak_mib_each=sorted(round(e['peak_kib'] / 1024, 1) for e in es),
                    resident_mib_last_each=sorted(round(e['last_kib'] / 1024, 1) for e in es),
                    samples=sum(e['samples'] for e in es)) for r, es in sorted(by_role.items())}


def main():
    q, out = Path(sys.argv[1]), Path(sys.argv[2])
    result = {}
    for run in sorted((q / 'runs').iterdir()):
        if not run.is_dir() or not (run / 'DONE').exists():
            continue
        item = dict(done=(run / 'DONE').read_text().strip(), counts=counts(run), phases=phases(run),
                    rounds=rounds(run), memory=memory(run))
        summary = run / 'summary.json'
        if summary.is_file():
            data = json.loads(summary.read_text())
            item['summary'] = {k: data[k] for k in data if k not in ('rounds', 'queue_ms', 'warmup')}
        for extra in ('oracle.json', 'report.json', 'result.json'):
            if (run / extra).is_file():
                item[extra] = json.loads((run / extra).read_text())
        item['po_final'] = (run / 'po-final.log').read_text().strip() if (run / 'po-final.log').exists() else None
        item['restore'] = (run / 'restore.log').read_text().strip() if (run / 'restore.log').exists() else None
        for extra in ('maintenance.out',):
            if (run / extra).is_file():
                item[extra] = (run / extra).read_text()[-1500:]
        item['harness_tail'] = (run / 'harness.out').read_text(errors='replace').splitlines()[-6:] if (run / 'harness.out').exists() else None
        result[run.name] = item
    out.write_text(json.dumps(result, indent=1) + '\n')
    for name, item in result.items():
        r = item['rounds'] or {}
        print(f"{name:32} {item['done']:22} saves={r.get('saves')} native={r.get('native_saves')} "
              f"part={r.get('partition_saves')} gens={item['counts']['mihr_generations']} "
              f"refused={item['counts']['marker_refusals']} tb={item['counts']['traceback']} "
              f"ack={ (r.get('mihr/ack') or {}).get('p50') }/{ (r.get('mihr/ack') or {}).get('p95') }")


main()
