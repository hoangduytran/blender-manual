#!/usr/bin/env python3
"""Sample resource use of a running LiveHTML soak until a stop file appears.

Every *interval* seconds it appends one JSON line with:

- the summed resident set size (KiB) and cumulative CPU seconds of every
  process whose command line contains *match* (from ``ps``);
- the summed kernel disk I/O counters (``proc_pid_rusage`` RUSAGE_INFO_V2
  ``ri_diskio_bytesread`` / ``ri_diskio_byteswritten``) and physical
  footprint of those processes (macOS; omitted where unavailable). These are
  per-process kernel counters of I/O issued to storage, not device-level
  physical writes, and they exclude processes that already exited;
- the apparent byte size and file count of each measured directory
  (logical bytes from ``lstat``; APFS clones and compression mean this is not
  physical disk usage).

It never modifies the measured directories. ``cleanup()`` only removes the
stop file this script was told to watch, after it has been seen.

Usage: soak_sampler.py OUTPUT.jsonl STOP_FILE MATCH [--interval S] [--measure DIR ...]
"""

import argparse
import ctypes
import json
import os
from pathlib import Path
import subprocess
import time


class _Usage(ctypes.Structure):
    _fields_ = [('uuid', ctypes.c_uint8 * 16)] + [(name, ctypes.c_uint64) for name in (
        'user_time', 'system_time', 'pkg_idle_wkups', 'interrupt_wkups', 'pageins', 'wired_size',
        'resident_size', 'phys_footprint', 'proc_start_abstime', 'proc_exit_abstime', 'child_user_time',
        'child_system_time', 'child_pkg_idle_wkups', 'child_interrupt_wkups', 'child_pageins',
        'child_elapsed_abstime', 'diskio_bytesread', 'diskio_byteswritten')]


try:
    _LIBPROC = ctypes.CDLL('/usr/lib/libproc.dylib')
except OSError:
    _LIBPROC = None


def usage(pid):
    """Return (bytes read, bytes written, physical footprint) or None."""
    if _LIBPROC is None:
        return None
    info = _Usage()
    if _LIBPROC.proc_pid_rusage(pid, 2, ctypes.byref(info)) != 0:
        return None
    return info.diskio_bytesread, info.diskio_byteswritten, info.phys_footprint


def processes(match):
    output = subprocess.run(['ps', '-ax', '-o', 'pid=,rss=,time=,command='],
                            capture_output=True, text=True, check=True).stdout
    found = []
    for line in output.splitlines():
        pid, rss, cpu, command = line.split(None, 3)
        if match in command and 'soak_sampler.py' not in command:
            found.append((int(pid), int(rss), _seconds(cpu), command[:160]))
    return found


def _seconds(value):
    days, _, clock = value.rpartition('-')
    parts = [float(part) for part in clock.split(':')]
    while len(parts) < 3:
        parts.insert(0, 0.0)
    return (int(days) * 86400 if days else 0) + parts[0] * 3600 + parts[1] * 60 + parts[2]


def footprint(folder):
    total = count = 0
    for root, dirs, files in os.walk(folder):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
                count += 1
            except FileNotFoundError:
                pass
    return total, count


def cleanup(stop):
    """Remove only the stop file, and only once it exists."""
    if stop.is_file() and not stop.is_symlink():
        stop.unlink()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    parser.add_argument('stop', type=Path)
    parser.add_argument('match')
    parser.add_argument('--interval', type=float, default=10.0)
    parser.add_argument('--measure', type=Path, action='append', default=[])
    opts = parser.parse_args()
    try:
        with opts.output.open('a') as stream:
            while not opts.stop.exists():
                found = processes(opts.match)
                sample = dict(time=time.time(), processes=len(found),
                              rss_kib=sum(item[1] for item in found),
                              cpu_seconds=round(sum(item[2] for item in found), 2),
                              largest=max(found, key=lambda item: item[1])[3] if found else None)
                counters = [value for value in (usage(item[0]) for item in found) if value is not None]
                if counters:
                    sample.update(disk_read_bytes=sum(item[0] for item in counters),
                                  disk_written_bytes=sum(item[1] for item in counters),
                                  phys_footprint_bytes=sum(item[2] for item in counters))
                for folder in opts.measure:
                    if folder.exists():
                        size, files = footprint(folder)
                        sample[str(folder)] = dict(bytes=size, files=files)
                stream.write(json.dumps(sample) + '\n')
                stream.flush()
                time.sleep(opts.interval)
    finally:
        cleanup(opts.stop)


if __name__ == '__main__':
    main()
