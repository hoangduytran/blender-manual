#!/usr/bin/env python3
"""Launcher and renderer RSS per memx run (read-only). Usage: memx_analyze.py MEMX_DIR [OUT.json]

memory.txt lines: EPOCH PID PPID RSS_KIB COMMAND. The launcher of a LiveHTML start is a
``launcher.py liveall`` process whose parent is not itself a launcher; the first one is the main
start (the later ones are the soak's restart and Git-disabled starts). Renderer servers are
``prewarmed_sphinx.py`` processes. RSS only; no claim about disk I/O.
"""
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path


def load(path):
    series, command, parent = defaultdict(list), {}, {}
    for line in path.read_text(errors='replace').splitlines():
        parts = line.split(None, 4)
        if len(parts) < 5:
            continue
        stamp, pid, ppid, rss, cmd = parts
        series[pid].append((float(stamp), int(rss) / 1024))
        command[pid], parent[pid] = cmd, ppid
    return series, command, parent


def run_summary(run):
    series, command, parent = load(run / 'memory.txt')
    launchers = [pid for pid, cmd in command.items()
                 if 'launcher.py liveall' in cmd and 'launcher.py liveall' not in command.get(parent[pid], '')]
    launchers.sort(key=lambda pid: series[pid][0][0])
    out = {'launchers': []}
    for pid in launchers:
        values = [rss for _, rss in series[pid]]
        start = series[pid][0][0]
        # RSS at fixed offsets from the launcher's first sample (startup, first saves, steady state).
        at = {f'{t}s': round(next((rss for stamp, rss in series[pid] if stamp - start >= t), values[-1]))
              for t in (2, 4, 6, 8, 12, 16, 20, 25, 30)}
        out['launchers'].append(dict(pid=pid, samples=len(values), peak=round(max(values)),
                                     median=round(statistics.median(values)), at=at,
                                     seconds=round(series[pid][-1][0] - start, 1)))
    renderers = [pid for pid, cmd in command.items() if 'prewarmed_sphinx.py' in cmd]
    out['renderer_server_peaks'] = sorted(round(max(rss for _, rss in series[pid])) for pid in renderers)
    out['done'] = (run / 'DONE').read_text().strip() if (run / 'DONE').is_file() else 'missing'
    return out


def main():
    root = Path(sys.argv[1])
    result = {run.name: run_summary(run) for run in sorted((root / 'runs').iterdir(),
                                                           key=lambda p: int(p.name.split('-')[0]))
              if (run / 'memory.txt').is_file()}
    by_variant = defaultdict(list)
    for name, summary in result.items():
        if summary['launchers']:
            by_variant[name.split('-')[1]].append(summary['launchers'][0])
    for name, summary in result.items():
        main_launcher = summary['launchers'][0] if summary['launchers'] else {}
        print(f"{name:6} {summary['done']:6} launcher peak={main_launcher.get('peak')} median={main_launcher.get('median')} "
              f"at={main_launcher.get('at')} renderer servers max={max(summary['renderer_server_peaks'] or [0])}")
    for variant, rows in sorted(by_variant.items()):
        print(f"{variant}: peaks {[r['peak'] for r in rows]} medians {[r['median'] for r in rows]}")
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(json.dumps(result, indent=1))


if __name__ == '__main__':
    main()
