"""Opt-in timing across the LiveHTML renderer's process boundary."""

from contextlib import contextmanager
import gc
import json
import os
from pathlib import Path
import resource
import time

from common.build_config import mihr_profiling_enabled


class RenderProfile:
    def __init__(self, proof):
        self.enabled = mihr_profiling_enabled()
        self.request = Path(proof).name if self.enabled else None

    def point(self, phase, **fields):
        if self.enabled:
            self._emit(phase, time.monotonic_ns(), **fields)

    def _emit(self, phase, started, **fields):
        record = dict(request=self.request, phase=phase, pid=os.getpid(), start_ns=started, **fields)
        print('MIHR phase profile ' + json.dumps(record), flush=True)

    @contextmanager
    def span(self, phase, **fields):
        if not self.enabled:
            yield fields
            return
        before = resource.getrusage(resource.RUSAGE_SELF)
        cpu = time.process_time_ns()
        started = time.monotonic_ns()
        try:
            yield fields
        finally:
            ended = time.monotonic_ns()
            cpu = time.process_time_ns() - cpu
            after = resource.getrusage(resource.RUSAGE_SELF)
            self._emit(phase, started, wall_ns=ended - started, cpu_ns=cpu,
                       minor_faults=after.ru_minflt - before.ru_minflt,
                       major_faults=after.ru_majflt - before.ru_majflt,
                       voluntary_switches=after.ru_nvcsw - before.ru_nvcsw,
                       involuntary_switches=after.ru_nivcsw - before.ru_nivcsw,
                       block_reads=after.ru_inblock - before.ru_inblock,
                       block_writes=after.ru_oublock - before.ru_oublock,
                       peak_rss=after.ru_maxrss, **fields)

    @contextmanager
    def garbage_collection(self):
        if not self.enabled:
            yield
            return
        starts = {}

        def record(phase, info):
            generation = info['generation']
            if phase == 'start':
                starts[generation] = time.monotonic_ns()
            elif (started := starts.pop(generation, None)) is not None:
                self._emit('gc', started, wall_ns=time.monotonic_ns() - started,
                           generation=generation, collected=info.get('collected', 0))

        gc.callbacks.append(record)
        try:
            yield
        finally:
            gc.callbacks.remove(record)
