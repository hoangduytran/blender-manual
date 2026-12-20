#!/usr/bin/env python3
"""One-time, reversible quarantine of legacy /tmp/manual-view-* folders (owner approval 2026-12-20 04:05).

A conductor tool, not production code and not a sweeper: nothing in ``tools/`` references it. The permanent
rule is ``tools/common/scratch.py`` (an owner-file lock that the session holds). This tool handles only
folders made before that rule, which have no owner file.

Modes. The default is a dry run, which moves nothing.

  legacy_view_quarantine.py [--out DIR]
      Dry run: verify every folder and write the report (JSON and Markdown).
  legacy_view_quarantine.py --apply REPORT --paused "WHO AND WHEN" [--out DIR]
      Move exactly the folders (path and inode) that REPORT accepted, re-verifying each just before its move.
  legacy_view_quarantine.py --verify-restore MANIFEST
      Take one moved folder through restore, then quarantine again, comparing every time.
  legacy_view_quarantine.py --restore-all MANIFEST
      Full rollback: every moved folder back to its original path.

Checks, per folder. All are required; any doubt means the folder is skipped.

1. **name:** ``manual-view-`` plus the 8 characters tempfile uses.
2. **form:** a real directory (lstat, not a link), owned by this user, mode 0700, on the quarantine root's device.
3. **contents:** nothing, or exactly one entry ``control`` that is a socket of this user. A folder with an owner
   file (``.serving-owner``) belongs to the L3 rule and is skipped.
4. **handles:** no process has the folder or its entries open (``lsof``), and its socket is not in ``lsof -U``.
5. **listener:** a connection to ``control`` is refused (ECONNREFUSED). Any other outcome means skip.
6. **session:** no command line names the folder. An empty folder is skipped while any LiveHTML or serve_docs
   process runs, because it may be a session about to bind its socket.
7. **identity:** at apply, the (device, inode) recorded by the dry run must be unchanged just before the move.

Location (auditor LC-1):
- Quarantine is ``/Users/Shared/manual-view-quarantine-<UTC date>/``, mode 0700, owned by this user.
- ``/Users/Shared`` is on the same device as ``/private/tmp`` and is not cleaned periodically.
- A move is one ``rename(2)``, which fails (EXDEV) and never copies across devices. The device is also checked
  first.
- Nothing is ever deleted.
"""

import argparse
import datetime
import errno
import fcntl
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import sys
import time

TMP = Path('/private/tmp')
QUARANTINE_PARENT = Path('/Users/Shared')
QUARANTINE_PREFIX = 'manual-view-quarantine-'
NAME = re.compile(r'manual-view-[a-z0-9_]{8}')
CONTROL = 'control'
OWNER_FILE = '.serving-owner'
PRIVATE_MODE = 0o700
CONNECT_TIMEOUT = 0.5
COMMAND_TIMEOUT = 60
REPORT_MAX_AGE_SECONDS = 15 * 60
SESSION_COMMANDS = ('launcher.py liveall', 'launcher.py livehtml', 'serve_docs')
RUN_LOCK = '.legacy-view-quarantine.lock'
PARTIAL_SUFFIX = '.partial'
DEFAULT_OUT = Path('/private/tmp/claude-501/legacy-view-quarantine')


# ---------------------------------------------------------------- observation

def _run(argv):
    """stdout of *argv*. Raises on failure, except lsof's exit status 1, which means nothing was found."""
    result = subprocess.run(argv, capture_output=True, text=True, timeout=COMMAND_TIMEOUT)
    is_lsof_nothing = argv[0] == 'lsof' and result.returncode == 1
    if result.returncode != 0 and not is_lsof_nothing:
        raise RuntimeError(f'{argv[0]} failed ({result.returncode}): {result.stderr.strip()}')
    return result.stdout


def open_unix_socket_paths():
    """Paths of every Unix socket any process has open (lsof -U)."""
    return {line[1:] for line in _run(['lsof', '-nP', '-U', '-F', 'n']).splitlines() if line.startswith('n')}


def processes():
    """(pid, command line) of every process."""
    rows = []
    for line in _run(['/bin/ps', '-axww', '-o', 'pid=,command=']).splitlines():
        pid, _, command = line.strip().partition(' ')
        if pid.isdigit():
            rows.append((int(pid), command))
    return rows


def holders(folder, entries):
    """Process ids with the folder or one of its entries open."""
    paths = [str(folder), *(str(folder / name) for name in entries)]
    out = _run(['lsof', '-nP', '-F', 'p', '--', *paths])
    return sorted({int(line[1:]) for line in out.splitlines() if line.startswith('p')})


def listener(path):
    """'refused' when nobody listens on the socket *path*; otherwise what happened."""
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    probe.settimeout(CONNECT_TIMEOUT)
    try:
        probe.connect(str(path))
    except ConnectionRefusedError:
        return 'refused'
    except OSError as exc:
        return f'error:{errno.errorcode.get(exc.errno, exc.errno)}'
    else:
        return 'accepted'
    finally:
        probe.close()


def node(path):
    """What the comparisons use: device, inode, kind, mode, owner, modification time."""
    info = path.lstat()
    return dict(dev=info.st_dev, ino=info.st_ino, is_dir=stat.S_ISDIR(info.st_mode),
                is_socket=stat.S_ISSOCK(info.st_mode), mode=oct(stat.S_IMODE(info.st_mode)), uid=info.st_uid,
                mtime_ns=info.st_mtime_ns)


def verify(folder, *, device, sockets, procs):
    """Every check for one folder: (accepted, facts). *device* is the quarantine root's device."""
    facts = dict(path=str(folder), reasons=[])
    reasons = facts['reasons']
    if not NAME.fullmatch(folder.name) or folder.parent != TMP:
        reasons.append('name or location')
        return False, facts
    try:
        facts['node'] = node(folder)
    except FileNotFoundError:
        reasons.append('gone')
        return False, facts
    found = facts['node']
    if not found['is_dir']:
        reasons.append('not a real directory')
    if found['uid'] != os.getuid():
        reasons.append('owned by another user')
    if found['mode'] != oct(PRIVATE_MODE):
        reasons.append('mode is not 0700')
    if found['dev'] != device:
        reasons.append('not on the quarantine device')
    if reasons:
        return False, facts
    entries = sorted(os.listdir(folder))
    facts['contents'] = entries
    if OWNER_FILE in entries:
        reasons.append('has an owner file (the L3 rule owns it)')
    elif entries not in ([], [CONTROL]):
        reasons.append('unexpected contents')
    control = folder / CONTROL
    if entries == [CONTROL]:
        facts['control'] = node(control)
        is_our_socket = facts['control']['is_socket'] and facts['control']['uid'] == os.getuid()
        if not is_our_socket:
            reasons.append('control is not a socket of this user')
    if reasons:
        return False, facts
    facts['holders'] = holders(folder, entries)
    if facts['holders']:
        reasons.append('open by a process (lsof)')
    if entries == [CONTROL]:
        named_socket = {str(control), str(Path('/tmp', folder.name, CONTROL))} & sockets
        if named_socket:
            reasons.append('socket open by a process (lsof -U)')
        facts['listener'] = 'not probed' if reasons else listener(control)
        if facts['listener'] != 'refused':
            reasons.append(f"listener: {facts['listener']}")
    facts['named_by'] = [pid for pid, command in procs if folder.name in command]
    if facts['named_by']:
        reasons.append('named by a running process')
    if not entries:
        facts['sessions'] = [pid for pid, command in procs if any(name in command for name in SESSION_COMMANDS)]
        if facts['sessions']:
            reasons.append('empty folder while a LiveHTML or serve_docs process runs')
    return not reasons, facts


# ---------------------------------------------------------------- state of this tool

def write_json(path, value):
    partial = path.with_name(path.name + PARTIAL_SUFFIX)
    partial.write_text(json.dumps(value, indent=2) + '\n')
    os.replace(partial, path)


def append(manifest, record):
    with open(manifest, 'a') as stream:
        stream.write(json.dumps(record) + '\n')
        stream.flush()
        os.fsync(stream.fileno())


class Run:
    """One invocation. It holds a run lock so that two runs never overlap.

    :meth:`cleanup` removes only this tool's own temporary state.
    """

    def __init__(self, out):
        self.out = out
        out.mkdir(parents=True, exist_ok=True, mode=PRIVATE_MODE)
        self.lock_path = out / RUN_LOCK
        self.lock = os.open(self.lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self.lock)
            raise SystemExit('another legacy_view_quarantine run is active')

    def cleanup(self):
        """Remove partial report files and the run lock; never anything else."""
        for partial in self.out.glob('*' + PARTIAL_SUFFIX):
            partial.unlink(missing_ok=True)
        self.lock_path.unlink(missing_ok=True)
        os.close(self.lock)


def quarantine_root(date):
    return QUARANTINE_PARENT / (QUARANTINE_PREFIX + date)


def ensure_quarantine(root, device):
    """Create *root* (0700) or accept it if it is already ours; it must be on *device*."""
    try:
        root.mkdir(mode=PRIVATE_MODE)
    except FileExistsError:
        pass
    found = node(root)
    is_ours = (found['is_dir'] and found['uid'] == os.getuid() and found['mode'] == oct(PRIVATE_MODE)
               and found['dev'] == device)
    if not is_ours:
        raise SystemExit(f'quarantine root is not a private folder of ours on device {device}: {root}')
    return found


# ---------------------------------------------------------------- modes

def dry_run(run):
    """Verify every folder now in /private/tmp; write the report. Moves nothing."""
    now = datetime.datetime.now(datetime.UTC)
    source_device = TMP.lstat().st_dev
    quarantine_device = QUARANTINE_PARENT.lstat().st_dev
    root = quarantine_root(now.strftime('%Y%m%d'))
    if source_device != quarantine_device:
        raise SystemExit(f'abort: /private/tmp is on device {source_device}, {QUARANTINE_PARENT} on '
                         f'{quarantine_device}: a rename would fail; nothing done')
    sockets, procs = open_unix_socket_paths(), processes()
    with os.scandir(TMP) as listing:
        folders = sorted(TMP / entry.name for entry in listing if NAME.fullmatch(entry.name))
    rows = []
    for folder in folders:
        accepted, facts = verify(folder, device=quarantine_device, sockets=sockets, procs=procs)
        rows.append({**facts, 'accepted': accepted})
    stamp = now.strftime('%Y%m%dT%H%M%SZ')
    accepted = [row for row in rows if row['accepted']]
    report = dict(kind='dry-run', created=now.timestamp(), created_utc=stamp, user=os.getuid(),
                  source=str(TMP), source_device=source_device, quarantine=str(root),
                  quarantine_device=quarantine_device, devices_equal=True, examined=len(rows),
                  accepted=len(accepted), skipped=len(rows) - len(accepted), folders=rows)
    path = run.out / f'dry-run-{stamp}.json'
    write_json(path, report)
    lines = [f'# Legacy /tmp/manual-view-* dry run {stamp}', '',
             f"Examined {report['examined']}: to quarantine {report['accepted']}, skipped {report['skipped']}.",
             f'Quarantine root: `{root}` (device {quarantine_device} = source device {source_device}).', '',
             '| Folder | Inode | Verdict | Contents | Listener | Reasons |', '|---|---|---|---|---|---|']
    for row in rows:
        lines.append(f"| {Path(row['path']).name} | {row.get('node', {}).get('ino', '-')} | "
                     f"{'quarantine' if row['accepted'] else 'skip'} | "
                     f"{','.join(row.get('contents', [])) or '(empty)'} | {row.get('listener', '-')} | "
                     f"{'; '.join(row['reasons']) or '-'} |")
    path.with_suffix('.md').write_text('\n'.join(lines) + '\n')
    print(json.dumps({key: report[key] for key in ('examined', 'accepted', 'skipped', 'quarantine')}), path)
    return path


def _same(a, b, keys=('dev', 'ino', 'is_dir', 'mode', 'uid', 'mtime_ns')):
    return all(a[key] == b[key] for key in keys)


def _round_trip(manifest, moved_record):
    """LC-5: quarantine → restore → quarantine of one moved folder.

    Compares the node (device, inode, mode, mtime, socket kind) at every step.
    """
    original, quarantined = Path(moved_record['original']), Path(moved_record['quarantine'])
    steps = [dict(step='quarantined', folder=node(quarantined),
                  control=node(quarantined / CONTROL) if moved_record['contents'] else None)]
    if os.path.lexists(original):
        raise SystemExit(f'round trip impossible, original path taken: {original}')
    os.rename(quarantined, original)
    steps.append(dict(step='restored', folder=node(original),
                      control=node(original / CONTROL) if moved_record['contents'] else None))
    os.rename(original, quarantined)
    steps.append(dict(step='quarantined again', folder=node(quarantined),
                      control=node(quarantined / CONTROL) if moved_record['contents'] else None))
    first = steps[0]
    ok = all(_same(first['folder'], step['folder']) for step in steps)
    if moved_record['contents']:
        ok = ok and all(step['control']['is_socket'] and _same(first['control'], step['control'],
                                                               ('dev', 'ino', 'mode', 'mtime_ns'))
                        for step in steps)
    ok = ok and first['folder']['ino'] == moved_record['inode_at_dry_run']
    append(manifest, dict(action='round-trip', original=str(original), quarantine=str(quarantined),
                          steps=steps, identical=ok, at=time.time()))
    return ok


def apply(run, report_path, paused):
    """Move exactly the folders the dry run accepted (LC-3), each re-verified just before its move."""
    report = json.loads(Path(report_path).read_text())
    if report.get('kind') != 'dry-run' or report.get('user') != os.getuid():
        raise SystemExit('not a dry-run report of this user')
    age = time.time() - report['created']
    if not 0 <= age <= REPORT_MAX_AGE_SECONDS:
        raise SystemExit(f'dry-run report is {age:.0f} s old (limit {REPORT_MAX_AGE_SECONDS} s): run a fresh dry run')
    device = QUARANTINE_PARENT.lstat().st_dev
    if TMP.lstat().st_dev != device or report['quarantine_device'] != device or report['source_device'] != device:
        raise SystemExit('abort: source and quarantine devices differ; nothing moved')
    root = Path(report['quarantine'])
    if root.parent != QUARANTINE_PARENT or not root.name.startswith(QUARANTINE_PREFIX):
        raise SystemExit(f'unexpected quarantine root in the report: {root}')
    ensure_quarantine(root, device)
    manifest = run.out / f'manifest-{root.name}.jsonl'
    candidates = [row for row in report['folders'] if row['accepted']]
    append(manifest, dict(action='start', report=str(report_path), report_created_utc=report['created_utc'],
                          report_age_s=round(age, 1), quarantine=str(root), device=device,
                          candidates=len(candidates), coordination=paused, at=time.time()))
    moved, skipped = [], []
    for row in candidates:   # explicit paths and inodes from the report; nothing is listed again
        folder = Path(row['path'])
        target = root / folder.name
        accepted, facts = verify(folder, device=device, sockets=open_unix_socket_paths(), procs=processes())
        inode_now = facts.get('node', {}).get('ino')
        reason = None
        if not accepted:
            reason = 'failed a check at move time: ' + '; '.join(facts['reasons'])
        elif (facts['node']['dev'], inode_now) != (row['node']['dev'], row['node']['ino']):
            reason = 'inode changed since the dry run'
        elif os.path.lexists(target):
            reason = 'quarantine name already taken'
        else:
            current = node(folder)   # the last look, immediately before the rename
            if (current['dev'], current['ino']) != (row['node']['dev'], row['node']['ino']):
                reason = 'inode changed immediately before the move'
        if reason is not None:
            record = dict(action='skipped', original=str(folder), inode_at_dry_run=row['node']['ino'],
                          inode_at_move=inode_now, checks=facts, reason=reason, at=time.time())
            append(manifest, record)
            skipped.append(record)
            continue
        os.rename(folder, target)   # same device, checked: rename(2) never copies
        record = dict(action='moved', original=str(folder), quarantine=str(target),
                      inode_at_dry_run=row['node']['ino'], inode_at_move=inode_now, node=facts['node'],
                      contents=facts['contents'], checks=facts, at=time.time())
        append(manifest, record)
        moved.append(record)
        if len(moved) == 1 and not _round_trip(manifest, record):   # LC-5, before the bulk
            append(manifest, dict(action='stopped', reason='round trip differed', at=time.time()))
            raise SystemExit('round trip differed: stopped after the first move (it stays in quarantine)')
    fd = os.open(root, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    totals = dict(action='totals', examined_at_dry_run=report['examined'], skipped_at_dry_run=report['skipped'],
                  candidates=len(candidates), moved=len(moved), skipped_at_move=len(skipped),
                  reconciled=len(candidates) == len(moved) + len(skipped)
                  and report['examined'] == report['accepted'] + report['skipped'], at=time.time())
    append(manifest, totals)
    print(json.dumps(totals), manifest)
    return manifest


def _moved(manifest):
    records = [json.loads(line) for line in Path(manifest).read_text().splitlines()]
    return [record for record in records if record.get('action') == 'moved']


def verify_restore(manifest):
    """Restore one moved folder, compare, and quarantine it again (the restoration procedure itself)."""
    record = next(iter(_moved(manifest)), None)
    if record is None:
        raise SystemExit('nothing was moved')
    ok = _round_trip(manifest, record)
    print(json.dumps(dict(restore_verified=ok, folder=record['original'])))
    if not ok:
        raise SystemExit('restoration check failed')


def restore_all(manifest):
    """Full rollback: every moved folder back to its original path, never overwriting anything."""
    restored, not_restored = 0, []
    for record in _moved(manifest):
        original, quarantined = Path(record['original']), Path(record['quarantine'])
        if not os.path.lexists(quarantined) or os.path.lexists(original):
            not_restored.append(record['original'])
            continue
        if node(quarantined)['ino'] != record['inode_at_move']:
            not_restored.append(record['original'])
            continue
        os.rename(quarantined, original)
        restored += 1
    append(manifest, dict(action='restore-all', restored=restored, not_restored=not_restored, at=time.time()))
    print(json.dumps(dict(restored=restored, not_restored=len(not_restored))))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', metavar='DRY_RUN_REPORT')
    mode.add_argument('--verify-restore', metavar='MANIFEST')
    mode.add_argument('--restore-all', metavar='MANIFEST')
    parser.add_argument('--paused', help='with --apply: which agents are paused and since when (LC-2)')
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.apply and not args.paused:
        parser.error('--apply needs --paused (the coordination record, LC-2)')
    run = Run(args.out)
    try:
        if args.apply:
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
    sys.exit(main())
