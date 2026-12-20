#!/usr/bin/env python3
"""M7 per-process load sampler (for a possible owner option 2: load from outside the soak's process tree).

Every 5 s appends one line to proctree.csv: UTC time, 1/5/15-min load, the M7 soak pid (if any), and for the soak's
process tree and for every other process: the number in run state (R) and the summed ps %CPU. Reads `ps` only;
writes only proctree.csv. Stops when m7/proctree.stop exists. Measurement record only; no rule uses it.
"""
import subprocess, time, re
from pathlib import Path
D = Path('/private/tmp/claude-501/s/796286061145/scratchpad/cp8/m7')
F = D / 'proctree.csv'
SOAK = re.compile(r'/cp8/m7/wt-[a-z]+/tests/conductor/soak\.py')
if not F.exists():
    F.write_text('utc,load1,load5,load15,soak_pid,tree_procs,tree_running,tree_cpu,other_running,other_cpu,top_other_cpu,top_other\n')
while not (D / 'proctree.stop').exists():
    out = subprocess.run(['/bin/ps', '-Ao', 'pid=,ppid=,stat=,pcpu='], capture_output=True, text=True).stdout
    args = dict(l.strip().split(None, 1) if len(l.split()) > 1 else (l.strip(), '') for l in
                subprocess.run(['/bin/ps', '-Ao', 'pid=,args='], capture_output=True, text=True).stdout.splitlines())
    procs = {}
    for line in out.splitlines():
        f = line.split()
        if len(f) == 4:
            a = args.get(f[0], '')
            procs[int(f[0])] = (int(f[1]), f[2], float(f[3]), a.split(' ', 1)[0], a)
    soak = [p for p, v in procs.items() if SOAK.search(v[4]) and not v[3].endswith('zsh')]
    tree = set(soak)
    changed = True
    while changed:
        changed = False
        for p, v in procs.items():
            if p not in tree and v[0] in tree:
                tree.add(p); changed = True
    others = [(v[2], v[3].rsplit('/', 1)[-1][:40]) for p, v in procs.items() if p not in tree]
    top = max(others, default=(0.0, ''))
    load = subprocess.run(['sysctl', '-n', 'vm.loadavg'], capture_output=True, text=True).stdout.strip('{} \n').split()
    row = [time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()), *load[:3], ' '.join(map(str, soak)), len(tree),
           sum(procs[p][1].startswith('R') for p in tree), round(sum(procs[p][2] for p in tree), 1),
           sum(v[1].startswith('R') for p, v in procs.items() if p not in tree),
           round(sum(c for c, _ in others), 1), top[0], '"' + top[1].replace('"', '') + '"']
    with open(F, 'a') as fh:
        fh.write(','.join(map(str, row)) + '\n')
    time.sleep(5)
