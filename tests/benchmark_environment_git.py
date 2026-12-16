"""Compare warm full-pickle and Git persistence on a trusted Manual environment."""

import argparse
import gc
from hashlib import file_digest
import json
import os
from pathlib import Path
import pickle
import resource
from statistics import median
from tempfile import TemporaryDirectory
from time import monotonic_ns

from docutils.nodes import Node
from sphinx.domains.c import Symbol as CSymbol
from sphinx.domains.cpp import Symbol as CppSymbol

from translations.environment_git import EnvironmentGit, _stamp, write_native_environment


def measure(operation):
    """Run with the already loaded graph, isolating each lane's peak RSS."""
    read, write = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(read)
        status = 1
        try:
            gc.freeze()
            begin = monotonic_ns()
            result = operation()
            duration = (monotonic_ns() - begin) / 1e6
            worker = resource.getrusage(resource.RUSAGE_SELF)
            git = resource.getrusage(resource.RUSAGE_CHILDREN)
            result.update(ms=duration, cpu_ms=(worker.ru_utime + worker.ru_stime + git.ru_utime + git.ru_stime) * 1e3,
                          worker_peak_rss=worker.ru_maxrss, child_peak_rss=git.ru_maxrss)
            os.write(write, json.dumps(result).encode())
            status = 0
        finally:
            os.close(write)
            os._exit(status)
    os.close(write)
    with os.fdopen(read, 'rb') as stream:
        response = stream.read()
    _, status = os.waitpid(pid, 0)
    if status:
        raise RuntimeError('The benchmark worker failed')
    return json.loads(response)


def digest(file):
    with file.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()

def semantic(value):
    if isinstance(value, dict):
        return {key: semantic(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [semantic(item) for item in value]
    if isinstance(value, Node):
        return value.pformat()
    if isinstance(value, (CSymbol, CppSymbol)):
        return value.dump(0)
    return value


def benchmark(source, language, repetitions, scratch):
    checkout = scratch / 'checkout'
    build = checkout / 'build'
    build.mkdir(parents=True)
    native = build / 'environment.pickle'
    materialized = build / 'materialized.pickle'
    native.write_bytes(source.read_bytes())
    store = EnvironmentGit(scratch / 'private', checkout, build, language)

    def bootstrap():
        revision, size = store.bootstrap(native)
        return dict(revision=revision, written_bytes=size)

    cold = measure(bootstrap)
    used = measure(bootstrap)
    assert used['revision'] == cold['revision'] and used['written_bytes'] == 0
    with source.open('rb') as stream:
        env = pickle.load(stream)
    before = _stamp(native)
    docs = sorted(env.all_docs)
    assert len(docs) >= 50
    samples = []
    sequence = 0
    for repeat in range(repetitions):
        for count in (1, 5, 10, 50):
            sequence += 1
            selected = [docs[(repeat + i * (len(docs) // count)) % len(docs)] for i in range(count)]
            changed = {doc: env.all_docs[doc] + 100 for doc in selected}
            env.all_docs.update(changed)
            # Emulate the version advance in the measured replacement path.
            # The Git lane intentionally has no native pickle write.
            after = [*before[:3], before[3] + 1, before[4] + 1]

            def full_pickle():
                write_native_environment(env, native)
                return dict(written_bytes=native.stat().st_size)

            def semantic_git():
                revision, size = store.update(before, after, changed, compiler={'generation': sequence},
                                              serving=f'benchmark-{sequence}')
                return dict(revision=revision, written_bytes=size)

            lanes = [(key, action) for key, action in (('pickle', full_pickle), ('git', semantic_git))]
            row = {key: measure(action) for key, action in (lanes if repeat % 2 == 0 else reversed(lanes))}
            revision = row['git']['revision']

            def recover():
                store.materialize(revision, materialized)
                return dict(written_bytes=materialized.stat().st_size)

            def load_native():
                with native.open('rb') as stream:
                    assert pickle.load(stream).all_docs == env.all_docs
                return {}

            row['materialize'] = measure(recover)
            row['native_load'] = measure(load_native)
            if repeat == repetitions - 1:
                def verify():
                    with materialized.open('rb') as candidate, native.open('rb') as control:
                        rebuilt, original = pickle.load(candidate), pickle.load(control)
                    for field in ('all_docs', 'dependencies', 'included', 'metadata', 'toctree_includes',
                                  'files_to_rebuild', 'domaindata', 'repeatable_records', 'search_index_records'):
                        assert semantic(getattr(rebuilt, field, None)) == semantic(getattr(original, field, None)), field
                    assert {doc: title.astext() for doc, title in rebuilt.titles.items()} == {
                        doc: title.astext() for doc, title in original.titles.items()}
                    return dict(byte_identical=digest(materialized) == digest(native))

                row['byte_identical'] = measure(verify)['byte_identical']
            row.update(count=count, repeat=repeat + 1)
            samples.append(row)
            before = after
    assert store._head() == samples[-1]['git']['revision']
    store._git('fsck', '--full', '--no-dangling')
    summary = {}
    for count in (1, 5, 10, 50):
        summary[count] = {
            lane: {key: round(median(row[lane][key] for row in samples if row['count'] == count), 3)
                   for key in samples[0][lane] if key != 'revision'}
            for lane in ('pickle', 'git', 'materialize', 'native_load')
        }
    return dict(language=language, original_environment_bytes=source.stat().st_size,
                documents=len(docs), cold=cold, warm_reopen=used, summary=summary, samples=samples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('language')
    parser.add_argument('trusted_native_pickle', type=Path)
    parser.add_argument('--repeats', type=int, default=8)
    parser.add_argument('--scratch-parent', type=Path, required=True)
    args = parser.parse_args()
    if args.repeats < 1 or not args.scratch_parent.is_dir():
        parser.error('Use a positive repeat count and an existing disposable scratch directory')
    with TemporaryDirectory(prefix='environment-git-', dir=args.scratch_parent.resolve()) as folder:
        result = benchmark(args.trusted_native_pickle, args.language, args.repeats, Path(folder))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
