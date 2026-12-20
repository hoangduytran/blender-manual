#!/usr/bin/env python3
"""One-time, reversible quarantine of legacy temporary folders after RC-2 (Conductor ruling, 2026-12-20).

A conductor tool kept in the scratchpad: not production code, not a sweeper, never run on a schedule.
The permanent rule is ``common.scratch`` (an owner-file lock held by the creator): the LiveHTML control
socket since L3, the render proof folder since RC-2. This tool handles only folders made BEFORE those
rules, which have no owner file and which no sweep will ever remove.

Kinds
- ``view``:  ``/private/tmp/manual-view-<8>``; checks are those of ``tests/conductor/legacy_view_quarantine.verify``
  (contents nothing or one ``control`` socket of this user, no holder, connection refused, no session).
- ``proof``: ``$TMPDIR/manual-render-proof-<8>``; contents only render-proof names (``ticket.json``,
  ``document-state.json``, ``partition.json``, ``seed-discarded``, ``<n>``, ``<n>.retired``), all regular
  files; no holder (lsof); no process whose command line or environment names the folder
  (``ps -E``: a running render passes it as ``BF_RENDER_PROOF_DIR``).

Every folder, both kinds: a real directory of this user, mode 0700, no ``.serving-owner`` (an owned folder
belongs to the permanent rule), on the quarantine device. Any doubt means skip.

Inactive window: the dry run and the apply both refuse to proceed while any translated-render or LiveHTML
process runs (``launcher.py``, ``serve_docs``, ``sphinx``, a prewarmed worker), and the apply checks it again
after the last move (before and after). Every folder is re-verified immediately before its rename, with its
(device, inode) unchanged since the dry run.

Destination: a new dated subfolder ``rc2-<UTC stamp>/{view,proof}/`` of the existing
``/Users/Shared/manual-view-quarantine-20261220/`` quarantine (mode 0700, same device as /private/tmp and
$TMPDIR; a rename never copies). Nothing is ever deleted.

Modes (default: dry run, moves nothing)
  rc2_quarantine.py [--out DIR]                                  dry run: list, sizes, owner, verdicts
  rc2_quarantine.py --apply REPORT --paused "WHO AND WHEN"       move exactly what REPORT accepted
  rc2_quarantine.py --verify-restore MANIFEST                    restore one folder of each kind and re-quarantine
  rc2_quarantine.py --restore-all MANIFEST                       full rollback
"""

import argparse
import datetime
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import time

TOOLS = Path('/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/tests/conductor')
sys.path.insert(0, str(TOOLS))
import legacy_view_quarantine as lvq   # noqa: E402  (the 04:05 tool: its view checks and its run lock)

QUARANTINE_ROOT = Path('/Users/Shared/manual-view-quarantine-20261220')
PROOF_DIR = Path(tempfile.gettempdir()).resolve()
PROOF_NAME = re.compile(r'manual-render-proof-[a-z0-9_]{8}')
PROOF_FILES = re.compile(r'ticket\.json|document-state\.json|partition\.json|seed-discarded|[0-9]+(\.retired)?')
ACTIVE_COMMANDS = ('launcher.py', 'serve_docs', 'sphinx', 'prewarmed_sphinx', 'sphinx-build')
DEFAULT_OUT = Path('/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5l/RC2/quarantine/out')
REPORT_MAX_AGE_SECONDS = 15 * 60


def environments():
    """(pid, command line plus environment) of every process of this user (``ps -E``)."""
    rows = []
    for line in lvq._run(['/bin/ps', '-xwwE', '-o', 'pid=,command=']).splitlines():
        pid, _, text = line.strip().partition(' ')
        if pid.isdigit():
            rows.append((int(pid), text))
    return rows


def active_processes():
    """Processes that could be rendering or serving now (the inactive-window check; command lines only)."""
    me = os.getpid()
    return [(pid, command[:160]) for pid, command in lvq.processes()
            if pid != me and any(name in command for name in ACTIVE_COMMANDS)]


def size_of(folder):
    total = 0
    for entry in os.scandir(folder):
        info = entry.stat(follow_symlinks=False)
        total += info.st_size
    return total


def verify_proof(folder, *, device, procs):
    facts = dict(path=str(folder), kind='proof', reasons=[])
    reasons = facts['reasons']
    if not PROOF_NAME.fullmatch(folder.name) or folder.parent != PROOF_DIR:
        reasons.append('name or location')
        return False, facts
    try:
        facts['node'] = found = lvq.node(folder)
    except FileNotFoundError:
        reasons.append('gone')
        return False, facts
    if not found['is_dir']:
        reasons.append('not a real directory')
    if found['uid'] != os.getuid():
        reasons.append('owned by another user')
    if found['mode'] != oct(lvq.PRIVATE_MODE):
        reasons.append('mode is not 0700')
    if found['dev'] != device:
        reasons.append('not on the quarantine device')
    if reasons:
        return False, facts
    entries = sorted(os.listdir(folder))
    facts['contents'] = entries
    if lvq.OWNER_FILE in entries:
        reasons.append('has an owner file (the RC-2 rule owns it)')
    unexpected = [name for name in entries if not PROOF_FILES.fullmatch(name)]
    not_regular = [name for name in entries if not stat.S_ISREG((folder / name).lstat().st_mode)]
    if unexpected or not_regular:
        reasons.append(f'unexpected contents: {unexpected + not_regular}')
    if reasons:
        return False, facts
    facts['size'] = size_of(folder)
    facts['holders'] = lvq.holders(folder, entries)
    if facts['holders']:
        reasons.append('open by a process (lsof)')
    facts['named_by'] = [pid for pid, text in procs if folder.name in text]
    if facts['named_by']:
        reasons.append('named by a running process (command line or environment)')
    return not reasons, facts


def verify_view(folder, *, device, sockets, procs):
    accepted, facts = lvq.verify(folder, device=device, sockets=sockets, procs=procs)
    facts['kind'] = 'view'
    if 'node' in facts and 'contents' in facts:
        facts['size'] = size_of(folder)
    return accepted, facts


def candidates():
    with os.scandir(lvq.TMP) as listing:
        views = sorted(lvq.TMP / e.name for e in listing if lvq.NAME.fullmatch(e.name))
    with os.scandir(PROOF_DIR) as listing:
        proofs = sorted(PROOF_DIR / e.name for e in listing if PROOF_NAME.fullmatch(e.name))
    return views, proofs


def check_one(folder, kind, device):
    procs = environments()
    if kind == 'view':
        return verify_view(folder, device=device, sockets=lvq.open_unix_socket_paths(), procs=procs)
    return verify_proof(folder, device=device, procs=procs)


def require_inactive(stage):
    active = active_processes()
    if active:
        raise SystemExit(f'{stage}: not an inactive window, active processes: {active}')
    return dict(stage=stage, at=time.time(), active=[])


def dry_run(run):
    now = datetime.datetime.now(datetime.UTC)
    stamp = now.strftime('%Y%m%dT%H%M%SZ')
    device = QUARANTINE_ROOT.lstat().st_dev
    devices = {str(p): p.lstat().st_dev for p in (lvq.TMP, PROOF_DIR, QUARANTINE_ROOT)}
    if len(set(devices.values())) != 1:
        raise SystemExit(f'abort: devices differ {devices}; nothing done')
    window = require_inactive('dry run')
    views, proofs = candidates()
    sockets, procs = lvq.open_unix_socket_paths(), environments()
    rows = [{**f, 'accepted': a} for a, f in (verify_view(v, device=device, sockets=sockets, procs=procs)
                                              for v in views)]
    rows += [{**f, 'accepted': a} for a, f in (verify_proof(p, device=device, procs=procs) for p in proofs)]
    accepted = [r for r in rows if r['accepted']]
    target = QUARANTINE_ROOT / f'rc2-{stamp}'
    report = dict(kind='rc2-dry-run', created=now.timestamp(), created_utc=stamp, user=os.getuid(),
                  devices=devices, quarantine=str(target), window=window, examined=len(rows),
                  accepted=len(accepted), skipped=len(rows) - len(accepted),
                  accepted_bytes=sum(r.get('size', 0) for r in accepted), folders=rows)
    path = run.out / f'dry-run-{stamp}.json'
    lvq.write_json(path, report)
    lines = [f'# RC-2 legacy quarantine dry run {stamp}', '',
             f"Examined {report['examined']} (view {len(views)}, proof {len(proofs)}): to quarantine "
             f"{report['accepted']} ({report['accepted_bytes']} bytes), skipped {report['skipped']}.",
             f'Owner: uid {os.getuid()}. Destination: `{target}`. Devices: {devices}.',
             'Inactive window at the dry run: no launcher, serve_docs, Sphinx or prewarmed process.', '',
             '| Kind | Folder | Inode | Mode | uid | Bytes | Modified (UTC) | Verdict | Contents | Reasons |',
             '|---|---|---|---|---|---|---|---|---|---|']
    for r in rows:
        n = r.get('node', {})
        mtime = (datetime.datetime.fromtimestamp(n['mtime_ns'] / 1e9, datetime.UTC).strftime('%m-%d %H:%M')
                 if n else '-')
        lines.append(f"| {r['kind']} | {Path(r['path']).name} | {n.get('ino', '-')} | {n.get('mode', '-')} | "
                     f"{n.get('uid', '-')} | {r.get('size', '-')} | {mtime} | "
                     f"{'quarantine' if r['accepted'] else 'skip'} | {','.join(r.get('contents', [])) or '(empty)'} | "
                     f"{'; '.join(r['reasons']) or '-'} |")
    path.with_suffix('.md').write_text('\n'.join(lines) + '\n')
    print(json.dumps({k: report[k] for k in ('examined', 'accepted', 'skipped', 'accepted_bytes', 'quarantine')}),
          path)
    return path


def _round_trip(manifest, record):
    original, quarantined = Path(record['original']), Path(record['quarantine'])
    if os.path.lexists(original):
        raise SystemExit(f'round trip impossible, original path taken: {original}')

    def snapshot(folder):
        return dict(folder=lvq.node(folder), entries={n: lvq.node(folder / n) for n in sorted(os.listdir(folder))})

    steps = [snapshot(quarantined)]
    os.rename(quarantined, original)
    steps.append(snapshot(original))
    os.rename(original, quarantined)
    steps.append(snapshot(quarantined))
    first = steps[0]
    ok = all(lvq._same(first['folder'], s['folder']) and s['entries'].keys() == first['entries'].keys()
             and all(lvq._same(first['entries'][n], s['entries'][n], ('dev', 'ino', 'is_socket', 'mode', 'mtime_ns'))
                     for n in first['entries']) for s in steps)
    ok = ok and first['folder']['ino'] == record['inode_at_dry_run']
    lvq.append(manifest, dict(action='round-trip', kind=record['kind'], original=str(original),
                              quarantine=str(quarantined), steps=steps, identical=ok, at=time.time()))
    return ok


def apply(run, report_path, paused):
    report = json.loads(Path(report_path).read_text())
    if report.get('kind') != 'rc2-dry-run' or report.get('user') != os.getuid():
        raise SystemExit('not an RC-2 dry-run report of this user')
    age = time.time() - report['created']
    if not 0 <= age <= REPORT_MAX_AGE_SECONDS:
        raise SystemExit(f'dry-run report is {age:.0f} s old (limit {REPORT_MAX_AGE_SECONDS} s): run a fresh dry run')
    device = QUARANTINE_ROOT.lstat().st_dev
    if any(Path(p).lstat().st_dev != device for p in report['devices']):
        raise SystemExit('abort: devices differ; nothing moved')
    root = Path(report['quarantine'])
    if root.parent != QUARANTINE_ROOT or not root.name.startswith('rc2-'):
        raise SystemExit(f'unexpected quarantine folder in the report: {root}')
    before = require_inactive('apply, before')
    for sub in ('', 'view', 'proof'):
        lvq.ensure_quarantine(root / sub if sub else root, device)
    manifest = run.out / f'manifest-{root.name}.jsonl'
    chosen = [r for r in report['folders'] if r['accepted']]
    lvq.append(manifest, dict(action='start', report=str(report_path), report_age_s=round(age, 1),
                              quarantine=str(root), device=device, candidates=len(chosen), coordination=paused,
                              window=before, at=time.time()))
    moved, skipped, tried = [], [], set()
    for row in chosen:   # explicit paths and inodes from the report; nothing is listed again
        folder = Path(row['path'])
        target = root / row['kind'] / folder.name
        accepted, facts = check_one(folder, row['kind'], device)
        reason = None
        if not accepted:
            reason = 'failed a check at move time: ' + '; '.join(facts['reasons'])
        elif (facts['node']['dev'], facts['node']['ino']) != (row['node']['dev'], row['node']['ino']):
            reason = 'inode changed since the dry run'
        elif os.path.lexists(target):
            reason = 'quarantine name already taken'
        elif lvq.node(folder)['ino'] != row['node']['ino']:
            reason = 'inode changed immediately before the move'
        if reason is not None:
            record = dict(action='skipped', kind=row['kind'], original=str(folder), reason=reason, checks=facts,
                          at=time.time())
            lvq.append(manifest, record)
            skipped.append(record)
            continue
        os.rename(folder, target)
        record = dict(action='moved', kind=row['kind'], original=str(folder), quarantine=str(target),
                      inode_at_dry_run=row['node']['ino'], inode_at_move=facts['node']['ino'], size=facts.get('size'),
                      node=facts['node'], contents=facts['contents'], checks=facts, at=time.time())
        lvq.append(manifest, record)
        moved.append(record)
        if row['kind'] not in tried:   # one round trip per kind, before the bulk of that kind
            tried.add(row['kind'])
            if not _round_trip(manifest, record):
                lvq.append(manifest, dict(action='stopped', reason='round trip differed', at=time.time()))
                raise SystemExit('round trip differed: stopped (moved folders stay in quarantine)')
    for sub in ('view', 'proof', ''):
        fd = os.open(root / sub if sub else root, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    try:
        after = require_inactive('apply, after')
    except SystemExit as exc:
        after = dict(stage='apply, after', at=time.time(), active=str(exc))
    totals = dict(action='totals', examined_at_dry_run=report['examined'], skipped_at_dry_run=report['skipped'],
                  candidates=len(chosen), moved=len(moved), skipped_at_move=len(skipped),
                  moved_by_kind={k: sum(r['kind'] == k for r in moved) for k in ('view', 'proof')},
                  moved_bytes=sum(r['size'] or 0 for r in moved), window_after=after,
                  reconciled=len(chosen) == len(moved) + len(skipped), at=time.time())
    lvq.append(manifest, totals)
    print(json.dumps({k: v for k, v in totals.items() if k != 'window_after'}), 'window after:', after, manifest)
    return manifest


def _moved(manifest):
    return [r for r in map(json.loads, Path(manifest).read_text().splitlines()) if r.get('action') == 'moved']


def verify_restore(manifest):
    seen, results = set(), {}
    for record in _moved(manifest):
        if record['kind'] not in seen:
            seen.add(record['kind'])
            results[record['kind']] = _round_trip(manifest, record)
    print(json.dumps(dict(restore_verified=results)))
    if not results or not all(results.values()):
        raise SystemExit('restoration check failed')


def restore_all(manifest):
    restored, not_restored = 0, []
    for record in _moved(manifest):
        original, quarantined = Path(record['original']), Path(record['quarantine'])
        if (not os.path.lexists(quarantined) or os.path.lexists(original)
                or lvq.node(quarantined)['ino'] != record['inode_at_move']):
            not_restored.append(record['original'])
            continue
        os.rename(quarantined, original)
        restored += 1
    lvq.append(manifest, dict(action='restore-all', restored=restored, not_restored=not_restored, at=time.time()))
    print(json.dumps(dict(restored=restored, not_restored=len(not_restored))))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', metavar='DRY_RUN_REPORT')
    mode.add_argument('--verify-restore', metavar='MANIFEST')
    mode.add_argument('--restore-all', metavar='MANIFEST')
    parser.add_argument('--paused', help='with --apply: which agents are paused and since when')
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    run = lvq.Run(args.out)
    try:
        if args.apply:
            if not args.paused:
                raise SystemExit('--apply needs --paused')
            apply(run, args.apply, args.paused)
        elif args.verify_restore:
            verify_restore(args.verify_restore)
        elif args.restore_all:
            restore_all(args.restore_all)
        else:
            dry_run(run)
    finally:
        run.cleanup()


if __name__ == '__main__':
    main()
