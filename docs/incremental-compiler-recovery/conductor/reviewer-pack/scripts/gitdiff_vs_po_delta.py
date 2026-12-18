"""Owner 16:31 UTC note 4: measure `git diff --unified=0` against po_delta's in-memory byte comparison.

Usage: python gitdiff_vs_po_delta.py <catalogue.po> <scratch dir>
Inserts one character into 1 and 10 msgstr values spread over the file,
then times CatalogueState.inspect and git diff (blobs already in a scratch
repository, as the MIHR snapshot has them; and two files with --no-index).
The catalogue is only read.
"""
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[5] / 'tools'))
from translations.po_delta import CatalogueState  # noqa: E402


def edit(data, count):
    starts = [m.start() for m in re.finditer(rb'\nmsgstr "[^"\n]+"', data)]
    step, out, shift = len(starts) // count, bytearray(data), 0
    for k in range(count):
        at = starts[k * step] + len(b'\nmsgstr "') + shift
        out[at:at] = b'X'
        shift += 1
    return bytes(out)


def main():
    catalogue, scratch = Path(sys.argv[1]), Path(sys.argv[2])
    scratch.mkdir(parents=True, exist_ok=True)
    old = catalogue.read_bytes()
    started = time.perf_counter()
    state = CatalogueState.load(old)
    print(f'CatalogueState.load {1000 * (time.perf_counter() - started):.0f} ms')
    (scratch / 'old.po').write_bytes(old)
    repo = scratch / 'r.git'
    if not repo.exists():
        subprocess.run(['git', 'init', '-q', '--bare', str(repo)], check=True)
    blob = lambda path: subprocess.run(['git', '--git-dir', str(repo), 'hash-object', '-w', str(path)],  # noqa: E731
                                       capture_output=True, check=True).stdout.decode().strip()
    before = blob(scratch / 'old.po')
    for count in (1, 10):
        new = edit(old, count)
        (scratch / f'new{count}.po').write_bytes(new)
        after = blob(scratch / f'new{count}.po')
        inspect, blobs, files = [], [], []
        for _ in range(9):
            started = time.perf_counter(); delta = state.inspect(new); inspect.append(time.perf_counter() - started)
            started = time.perf_counter()
            subprocess.run(['git', '--git-dir', str(repo), 'diff', '--unified=0', '--no-color', before, after],
                           capture_output=True, check=True)
            blobs.append(time.perf_counter() - started)
            started = time.perf_counter()
            subprocess.run(['git', 'diff', '--no-index', '--unified=0', '--no-color',
                            str(scratch / 'old.po'), str(scratch / f'new{count}.po')], capture_output=True)
            files.append(time.perf_counter() - started)
        med = lambda values: 1000 * statistics.median(values)  # noqa: E731
        print(f'{count} edits: po_delta.inspect {med(inspect):.2f} ms ({len(delta.changes)} changes); '
              f'git diff blobs {med(blobs):.1f} ms; git diff --no-index {med(files):.1f} ms')


if __name__ == '__main__':
    main()
