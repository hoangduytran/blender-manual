#!/usr/bin/env python3
"""Copy the Full Manual benchmark harness and add trace-aware observers.

The previous agent's harness (``bench/``) is evidence and is never edited.
This script clones it into DESTINATION and patches only the copy's
``resident_observer.py`` so that:

- every observer request sends ``X-Serving-Trace: <endpoint>-<n>``, which the
  server's opt-in serving trace records on admission;
- ``MANUAL_BENCH_OBSERVERS`` (default 1) concurrent observers poll each
  endpoint, staggered by the poll interval, to sample readiness more finely;
- each endpoint result also records the absolute monotonic request and
  receipt times and the trace id of the first new response, and uses the
  earliest new receipt and the latest old request across all its observers.

The patched file's SHA-256 is written next to it. ``cleanup()`` removes a
partially written DESTINATION only if this script created it and failed.
"""

from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys


PATCHES = [
    ("from threading import Condition, Event, Thread\nimport time\n",
     "from itertools import count\nfrom threading import Condition, Event, Thread\nimport time\n\n_TRACE_IDS = count(1)\n"),
    ("    generation: str | None\n    revision: str\n",
     "    generation: str | None\n    revision: str\n    trace: str | None = None\n"),
    ("        self.connection = HTTPConnection(path.hostname,path.port,timeout=timeout)\n",
     "        self.connection = HTTPConnection(path.hostname,path.port,timeout=timeout)\n"
     "        self.name = 'probe'\n        self.last_trace = None\n"),
    ("        started = time.monotonic_ns()\n        self.connection.request('GET',url,headers={'Cache-Control':'no-cache'})\n",
     "        self.last_trace = f'{self.name}-{next(_TRACE_IDS)}'\n"
     "        started = time.monotonic_ns()\n"
     "        self.connection.request('GET',url,headers={'Cache-Control':'no-cache','X-Serving-Trace':self.last_trace})\n"),
    ("        session = ProbeClient(self.base)\n        try:\n",
     "        session = ProbeClient(self.base)\n        session.name = name\n        try:\n"),
    ("                sample = Sample(start,session.headers_received,finish,generation,classify(body))\n",
     "                sample = Sample(start,session.headers_received,finish,generation,classify(body),session.last_trace)\n"),
    ("        for name,(url,classifier) in self.specifications.items():\n"
     "            worker = Thread(target=self.observe,args=(name,url,classifier),daemon=True)\n"
     "            self.threads.append(worker)\n            worker.start()\n",
     "        observers = int(os.environ.get('MANUAL_BENCH_OBSERVERS', '1'))\n"
     "        for copy in range(observers):\n"
     "            for name,(url,classifier) in self.specifications.items():\n"
     "                worker = Thread(target=self.observe,args=(name,url,classifier),daemon=True)\n"
     "                self.threads.append(worker)\n                worker.start()\n"
     "            time.sleep(self.poll_interval / max(1, observers))\n"),
    ("            fresh = next(sample for sample in rows if sample.revision=='new')\n"
     "            stale = [sample for sample in rows if sample.revision=='old']\n"
     "            early = stale[-1]\n",
     "            fresh = min((sample for sample in rows if sample.revision=='new'), key=lambda sample: sample.received)\n"
     "            stale = [sample for sample in rows if sample.revision=='old']\n"
     "            early = max(stale, key=lambda sample: sample.requested)\n"),
    ("                'observation_ms':(fresh.received-early.requested)/1e6,\n",
     "                'observation_ms':(fresh.received-early.requested)/1e6,\n"
     "                'first_new_requested_abs_ns':fresh.requested,\n"
     "                'first_new_received_abs_ns':fresh.received,\n"
     "                'first_new_client':fresh.trace,\n"
     "                'observers':int(os.environ.get('MANUAL_BENCH_OBSERVERS', '1')),\n"),
]


def cleanup(destination, created, succeeded):
    if created and not succeeded and destination.is_dir():
        shutil.rmtree(destination)


def main(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if destination.exists():
        raise SystemExit(f'{destination} already exists')
    created = succeeded = False
    try:
        destination.mkdir(parents=True)
        created = True
        for item in source.iterdir():
            if item.name.startswith('full-manual.'):
                continue
            subprocess.run(['cp', '-c', '-R', '-P', str(item), str(destination / item.name)], check=True)
        observer = destination / 'resident_observer.py'
        text = observer.read_text()
        for old, new in PATCHES:
            if text.count(old) != 1:
                raise SystemExit(f'Unexpected harness text: {old[:60]!r}')
            text = text.replace(old, new)
        observer.unlink()
        observer.write_text(text)
        (destination / 'resident_observer.sha256').write_text(sha256(text.encode()).hexdigest() + '\n')
        succeeded = True
    finally:
        cleanup(destination, created, succeeded)


if __name__ == '__main__':
    main(*sys.argv[1:3])
