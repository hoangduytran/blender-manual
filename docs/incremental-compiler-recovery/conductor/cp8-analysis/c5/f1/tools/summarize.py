#!/usr/bin/env python3
"""Summarize the F1 qualification cells ($Q/cells/*/result.json) into qualification tables (Markdown)."""
import json
import statistics
import sys
from pathlib import Path

CELLS = Path(sys.argv[1])
PHASES = ['startup', 'socket', 'idle', 'compilation', 'rendering', 'publication', 'git', 'maintenance']


def load(name):
    path = CELLS / name / 'result.json'
    if not path.is_file():   # an incomplete cell is kept aside as failed-<name>-<time>; show its latest attempt
        failed = sorted(CELLS.glob(f'failed-{name}-[0-9]*/result.json'))
        path = failed[-1] if failed else path
    return json.loads(path.read_text()) if path.is_file() else None


def unclean(state, *, killed, base=False):
    """R81-2: what a stopped session left that it should not have. A killed session may leave its control and
    socket folders (the restart sweeps them, checked separately); a base session's server is the RC-1 finding."""
    if state is None:
        return ['no clean-state check']
    found = [name for name in ('session_lock_free', 'build_lock_free') if not state[name]]
    if not base:
        found += [name for name in ('server_port_closed', 'server_process_gone') if not state[name]]
    if not killed:
        found += ['control folder'] * state['control_folder_left'] + state['socket_folders_left']
    return found + state['pid_files']


def clean_note(r):
    after = r.get('clean_after_stop')
    if after is None:
        return 'not checked'
    left = (['control'] * after['control_folder_left'] + [f"{len(after['socket_folders_left'])} socket"]
            * bool(after['socket_folders_left']))
    swept = r.get('session_socket_folders_after_restart')
    return ('clean' if not left else 'left ' + '+'.join(left) + ('; swept at restart' if swept == [] else '')) + (
        '; restart stop clean' if not unclean(r.get('clean_after_restart_stop'), killed=False) else '')


def outcome(r):
    if r is None:
        return 'not run'
    log1 = r.get('log_1', {})
    bad = []
    if not r.get('completed'):
        bad.append(f"INCOMPLETE {r.get('error')}")
    if r.get('forced'):
        bad.append('FORCED (SIGKILL fallback)')
    if r.get('false_acknowledgement'):
        bad.append('FALSE ACK')
    if r.get('survivors_after_10s'):
        bad.append(f"{len(r['survivors_after_10s'])} survivors")
    # Children of the group get the same SIGINT and may print their own KeyboardInterrupt (limitation L1);
    # the watcher's own failures are a non-zero exit, a forced stop, or a half-built SocketIO.
    if log1.get('sock_finalizer'):
        bad.append(f"sock_finalizer={log1['sock_finalizer']}")
    expected = {'sigkill-group': -9, 'sigkill-pid': -9}.get(r.get('action'), 0)
    if r.get('exit_status') != expected and 'base' not in r.get('tree', '').rsplit('/', 1)[-1]:
        bad.append(f"exit {r.get('exit_status')} (expected {expected})")
    if 'restart_serves_edit' in r and not r['restart_serves_edit']:
        bad.append('restart did not serve the edit')
    if r.get('restart_ready') is not True:
        bad.append('restart not ready')
    bad += [f'stop left: {item}' for item in unclean(r.get('clean_after_stop'), killed=expected == -9,
                                                      base='base' in r.get('tree', '').rsplit('/', 1)[-1])]
    bad += [f'restart stop left: {item}' for item in unclean(r.get('clean_after_restart_stop'), killed=False)]
    if r.get('session_socket_folders_after_restart'):
        bad.append('socket folder not swept at restart')
    if bad and 'base' in r.get('tree', '').rsplit('/', 1)[-1]:
        return 'old behaviour: ' + '; '.join(bad)
    return 'FAIL: ' + '; '.join(bad) if bad else 'pass'


def row(name, r):
    if r is None:
        return f'| {name} | not run | | | | | | | |'
    log1 = r.get('log_1', {})
    ack = ('n/a' if 'false_acknowledgement' not in r else
           'FALSE' if r['false_acknowledgement'] else
           ('page+ack' if r.get('acknowledged_with_page') else 'not acked (pending)'))
    notes = ', '.join(f'{k}={v}' for k, v in log1.items() if v and k not in ('stop_requested',))
    return (f"| {name} | {r.get('evidence', '')[:90]} | {r.get('exit_status')} | {r.get('latency_seconds')} | "
            f"{ack} | {r.get('restart_serves_edit', 'n/a')} | {clean_note(r)} | {notes or '-'} | {outcome(r)} |")


header = ('| cell | phase evidence at the signal | exit | latency s | acknowledgement vs page | restart serves edit '
          '| locks, server, control/socket folders, pid files (R81-2) | log signatures (session 1) | outcome |'
          '\n|---|---|---|---|---|---|---|---|---|')
print('## F1-k: 16-cell matrix (F1 tree)\n')
print(header)
for phase in PHASES:
    for action in ('sigint-group', 'sigterm-pid'):
        print(row(f'{phase} / {action}', load(f'rm-{phase}-{action}')))
print('\n## F1-l: repeated signal, stuck child, SIGKILL (F1 tree)\n')
print(header)
for name in ('rm-idle-sigint-repeat', 'rm-rendering-sigint-repeat', 'rm-git-sigint-repeat', 'rm-rendering-stuck',
             'rm-compilation-stuck-compiler-nofast', 'rm-compilation-sigint-group-rejected',
             'rm-compilation-stuck-compiler-rejected', 'rm-rendering-stuck-worker',
             'rm-rendering-sigkill-group', 'rm-git-sigkill-group'):
    r = load(name)
    print(row(name, r))
    if r and 'stuck_child' in r:
        child = f"`...{r['stuck_child'][-110:]}`" if r['stuck_child'] else 'none seen within 15 s'
        print(f"|  | stuck child: {child} | | | | | | | |")
    if r and r.get('stop_tally') is not None and 'repeat' in name:
        print(f"|  | signals the session's handler counted: {r['stop_tally']} | | | | | | | |")
print('\n## Old behaviour (base tree c9408b06f), same cells\n')
print(header)
for phase in ('idle', 'rendering', 'git'):
    for action in ('sigint-group', 'sigterm-pid'):
        print(row(f'base {phase} / {action}', load(f'rm-base-{phase}-{action}')))
print('\n## RC-1: unsynchronized HTTP server after its watcher is killed (watcher pid only)\n')
print(header)
for tree in ('rm-base', 'rm'):
    for action in ('sigkill-pid', 'sigterm-pid'):
        r = load(f'{tree}-idle-{action}-unsync')
        print(row(f'{tree} {action} unsynchronized', r))
        if r:
            print(f"|  | survivors 10 s after the signal: {[s.split(None, 4)[-1][-60:] for s in r.get('survivors_after_10s', [])]} | | | | | | | |")
print('\n## Latency, idle, signal to exit: interleaved base/F1 pairs in one run-locked measure call (R81-1)\n')
lat = sorted((CELLS.parent / 'latency').glob('*/result.json'))
rows = [json.loads(path.read_text()) | {'cell': path.parent.name} for path in lat]
print('| pair | tree | action | latency s | exit | load at signal (1/5/15 min) | clean after stop |\n|---|---|---|---|---|---|---|')
for r in sorted(rows, key=lambda r: r['cell']):
    pair, tree, action = r['cell'].split('_')
    print(f"| {pair} | {tree} | {action} | {r.get('latency_seconds')} | {r.get('exit_status')} | {r.get('load_at_signal')} | "
          f"{'clean' if not unclean(r.get('clean_after_stop'), killed=False) else unclean(r.get('clean_after_stop'), killed=False)} |")
print('\n| tree | action | n | median s | min s | max s |\n|---|---|---|---|---|---|')
for tree in ('rm-base', 'rm'):
    for action in ('sigint-group', 'sigterm-pid'):
        samples = [r['latency_seconds'] for r in rows if r['cell'].split('_')[1:] == [tree, action]
                   and r.get('completed')]
        if samples:
            print(f'| {tree} | {action} | {len(samples)} | {statistics.median(samples)} | {min(samples)} | {max(samples)} |')
