"""CP8 C5 L3b: temporaries of the resource preparation that a killed process leaves are removed by their owner.

Rule (L3): a temporary is removed only when its owner is provably gone.

- **Exclusive root ``.lock``** (liveness rule c): ``.shared-publication-*`` (copy staging) and ``.link-*``
  (link staging) are created only under the managed root's ``.lock`` taken exclusively. The next holder of
  that lock therefore knows they are abandoned.
- **Owner-file lock** (liveness rule a): ``.actual-static-*`` lives in the checkout, which several build roots
  share. It carries its owner file (``common.scratch``).
- A killed copy stages outside the published trees, so it can no longer block the next preparation with an
  unmanaged file.
"""
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[2] / 'tools'
sys.path.insert(0, str(TOOLS))
from common.scratch import SCRATCH_OWNER, discard_abandoned_scratch, process_exists   # noqa: E402
from resources.prepared_tree import (ROOT, SHARED_PUBLICATION_PREFIX, prepare,   # noqa: E402
                                     refresh_shared_images)
from resources.resource_names import LOCK_FILENAME   # noqa: E402
from resources.sphinx_static_assets import REQUIRED, SCRATCH_PREFIX, prepare_actual   # noqa: E402

CHILD_TIMEOUT = 60

# Runs a preparation in a child that kills itself (SIGKILL) right after its first file copy:
# a process killed mid-publication, with no unwinding.
_KILLED_PREPARATION = '''
import os, shutil, signal, sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
repo, mode = Path(sys.argv[2]), sys.argv[3]
real_copy = shutil.copy2
def copy_then_die(*args, **kwargs):
    real_copy(*args, **kwargs)
    os.kill(os.getpid(), signal.SIGKILL)
if mode == 'shared':
    from resources.prepared_tree import prepare
    with patch('shutil.copy2', copy_then_die):
        prepare(repo, ['en'], roots=[repo / 'packages'])
else:
    from resources.sphinx_static_assets import REQUIRED, prepare_actual
    def runner(repo, code, codes, physical, scratch, config, *, owner):
        static = scratch / code / '_static'
        static.mkdir(parents=True)
        for name in REQUIRED | {'opensearch.xml', 'base-stemmer.js'} | ({'translations.js'} if code != 'en' else set()):
            (static / name).write_text(f"LANGUAGE: '{code}'," if name == 'documentation_options.js' else name + ' v2')
        return {'physical_paths_skipped': list(physical)}
    values = lambda code: {'language': code, 'html_use_opensearch': 'https://example.invalid/moved/' + code}
    config = SimpleNamespace(project_root=repo, sphinx_values=values)
    with patch('shutil.copy2', copy_then_die):
        prepare_actual(repo, ['en'], config, roots=[repo / 'packages'], runner=runner)
'''

# Holds an actual-static scratch folder (its owner lock) until stdin closes: a live preparation.
_LIVE_SCRATCH = '''
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from common.scratch import OwnedScratch
from resources.sphinx_static_assets import SCRATCH_PREFIX
with OwnedScratch(Path(sys.argv[2]), SCRATCH_PREFIX) as scratch:
    print(scratch.path, flush=True)
    sys.stdin.read()
'''


# The native worker in place of Sphinx: records its process id, then writes into its scratch for about 1.5 s.
_ORPHAN_WORKER = '''
import os, sys, time
from pathlib import Path
scratch, report = Path(sys.argv[2]), Path(os.environ['ORPHAN_REPORT'])
report.write_text(str(os.getpid()))
for i in range(30):
    (scratch / f'written-{i}').write_text('x')
    time.sleep(0.05)
'''

# The real prepare_actual and run_native, killed (SIGKILL) as soon as its worker runs; the worker lives on.
# In "control" mode the worker is started without the descriptors run_native passes.
_KILLED_PARENT = '''
import os, signal, sys, threading, time
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
repo, modules, mode = Path(sys.argv[2]), sys.argv[3], sys.argv[4]
from common.constants import HTML_BUILDER_NAME
from resources import sphinx_static_assets as assets
assets.WORKER_MODULE = 'orphan_worker'
if mode == 'control':
    real_run = assets.subprocess.run
    assets.subprocess.run = lambda *args, pass_fds=(), **kwargs: real_run(*args, **kwargs)
class Derived:
    builder = HTML_BUILDER_NAME
    def write_snapshots(self):
        pass
    def child_environment(self, code):
        return dict(os.environ, PYTHONPATH=modules)
values = lambda code: {'language': code, 'html_use_opensearch': 'https://example.invalid/' + code}
config = SimpleNamespace(project_root=repo, sphinx_values=values, derive=lambda **kwargs: Derived())
report = Path(os.environ['ORPHAN_REPORT'])
def kill_once_the_worker_runs():
    while not report.exists():
        time.sleep(0.01)
    os.kill(os.getpid(), signal.SIGKILL)
threading.Thread(target=kill_once_the_worker_runs, daemon=True).start()
assets.prepare_actual(repo, ['en'], config, roots=[repo / 'packages'])
'''

ORPHAN_EXIT_SECONDS = 30


def _runner(repo, code, codes, physical, scratch, config, *, owner):
    static = scratch / code / '_static'
    static.mkdir(parents=True)
    for name in REQUIRED | {'opensearch.xml', 'base-stemmer.js'} | ({'translations.js'} if code != 'en' else set()):
        (static / name).write_text(f"LANGUAGE: '{code}'," if name == 'documentation_options.js' else name)
    return {'physical_paths_skipped': list(physical)}


class ResourceTemporariesTests(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        for folder in ('manual/images', 'build_files/theme', 'packages', 'build_files/extensions'):
            (self.repo / folder).mkdir(parents=True)
        (self.repo / 'manual/images/a.svg').write_text('image')
        (self.repo / 'manual/conf.py').write_text('actual config')
        (self.repo / 'build_files/theme/favicon.png').write_text('icon')
        self.root = self.repo / ROOT
        self.config = SimpleNamespace(project_root=self.repo, sphinx_values=lambda code: {
            'language': code, 'html_use_opensearch': 'https://example.invalid/' + code})

    def prepare(self, languages=('en', 'vi')):
        with patch('subprocess.run', side_effect=AssertionError('No Sphinx allowed')):
            return prepare(self.repo, list(languages), roots=[self.repo / 'packages'])

    def prepare_actual(self):
        return prepare_actual(self.repo, ['en', 'vi'], self.config, roots=[self.repo / 'packages'], runner=_runner)

    def killed(self, mode):
        child = subprocess.run([sys.executable, '-c', _KILLED_PREPARATION, str(TOOLS), str(self.repo), mode],
                               capture_output=True, text=True, timeout=CHILD_TIMEOUT)
        self.assertEqual(child.returncode, -signal.SIGKILL, child.stderr)

    def publications(self):
        return sorted(self.root.glob(SHARED_PUBLICATION_PREFIX + '*'))

    def test_a_shared_copy_killed_midway_does_not_block_the_next_preparation(self):
        self.prepare()
        (self.repo / 'manual/images/a.svg').write_text('changed')
        self.killed('shared')
        # The interrupted copy is in the staging folder, not in the published shared tree.
        self.assertEqual([p.name for p in (self.root / 'shared/_images').iterdir()], ['a.svg'])
        self.assertEqual(len(self.publications()), 1)
        self.assertEqual(self.prepare(['en'])['shared']['_images']['copied'], 1)
        self.assertEqual((self.root / 'shared/_images/a.svg').read_text(), 'changed')
        self.assertEqual(self.publications(), [])

    def test_a_generated_copy_killed_midway_does_not_block_the_next_preparation(self):
        self.prepare_actual()
        published = sorted(p.name for p in (self.root / 'en/_static').iterdir())
        self.killed('generated')
        self.assertEqual(sorted(p.name for p in (self.root / 'en/_static').iterdir()), published)
        self.assertEqual(len(self.publications()), 1)
        killed_scratch = list(self.repo.glob(SCRATCH_PREFIX + '*'))
        self.assertEqual(len(killed_scratch), 1)
        self.assertTrue((killed_scratch[0] / SCRATCH_OWNER).is_file())
        self.prepare_actual()   # the killed run's key differs: this one regenerates English
        self.assertEqual(self.publications(), [])
        self.assertEqual(list(self.repo.glob(SCRATCH_PREFIX + '*')), [])

    def test_the_next_lock_holder_removes_only_staging_folders(self):
        self.prepare()
        outside = self.repo / 'outside'
        outside.mkdir()
        (outside / 'kept').write_text('kept')
        dead = self.root / (SHARED_PUBLICATION_PREFIX + 'dead')
        dead.mkdir()
        (dead / 'tmpcopy').write_text('partial')
        link = self.root / (SHARED_PUBLICATION_PREFIX + 'link')
        link.symlink_to(outside, target_is_directory=True)
        plain = self.root / (SHARED_PUBLICATION_PREFIX + 'file')
        plain.write_text('not a folder')
        self.prepare()
        self.assertFalse(dead.exists())
        self.assertTrue(link.is_symlink())
        self.assertEqual((outside / 'kept').read_text(), 'kept')
        self.assertTrue(plain.is_file())
        dead.mkdir()   # and a targeted refresh, the other holder of the exclusive lock
        source = self.repo / 'manual/images/a.svg'
        source.write_text('refreshed')
        self.assertEqual(refresh_shared_images(self.repo, self.root, ['en', 'vi'], {source})
                         ['shared']['_images']['copied'], 1)
        self.assertFalse(dead.exists())

    def test_every_sweep_runs_under_the_exclusive_root_lock(self):
        """Lock placement (L3b review M7): the staging sweeps run only while the root .lock is held exclusively,
        in the full preparation and in the targeted refresh."""
        from resources import prepared_tree
        swept = []

        def checked(sweep):
            def run(folder):
                fd = os.open(self.root / LOCK_FILENAME, os.O_RDONLY)
                try:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)   # even a reader waits
                finally:
                    os.close(fd)
                swept.append(sweep.__name__)
                return sweep(folder)
            return run

        self.prepare()
        with patch.object(prepared_tree, 'discard_publications', checked(prepared_tree.discard_publications)), \
                patch.object(prepared_tree, 'discard_link_staging', checked(prepared_tree.discard_link_staging)):
            self.prepare()
            source = self.repo / 'manual/images/a.svg'
            source.write_text('refreshed')
            refresh_shared_images(self.repo, self.root, ['en', 'vi'], {source})
        self.assertEqual(swept, ['discard_publications', 'discard_link_staging', 'discard_link_staging',
                                 'discard_publications'])

    def test_link_staging_left_in_a_language_folder_is_removed_by_shape(self):
        self.prepare()
        out = self.root / 'vi'
        self.assertTrue((out / '_images').is_symlink())   # the collapsed link whose staging lands in vi/
        with_link, empty, foreign = (out / '.link-aaaaaaaa', out / '.link-bbbbbbbb', out / '.link-cccccccc')
        for folder in (with_link, empty, foreign):
            folder.mkdir()
        (with_link / 'link').symlink_to('../../shared/_images', target_is_directory=True)
        (foreign / 'other').write_text('not ours')
        # Not folders (L3b review S2): a planted file, and a link to a folder that looks like a staging folder.
        planted = out / '.link-dddddddd'
        planted.write_text('a file')
        outside = self.repo / 'outside-link-target'
        outside.mkdir()
        linked = out / '.link-eeeeeeee'
        linked.symlink_to(outside, target_is_directory=True)
        self.prepare()
        self.assertFalse(with_link.exists())
        self.assertFalse(empty.exists())
        self.assertTrue((foreign / 'other').is_file())
        self.assertEqual(planted.read_text(), 'a file')
        self.assertTrue(linked.is_symlink() and outside.is_dir())

    def orphaned_worker(self, mode):
        """Kill a real preparation while its native worker runs; the worker's pid and its scratch folder."""
        modules = self.repo / 'modules'
        modules.mkdir()
        (modules / 'orphan_worker.py').write_text(_ORPHAN_WORKER)
        report = self.repo / 'orphan.pid'
        child = subprocess.run([sys.executable, '-c', _KILLED_PARENT, str(TOOLS), str(self.repo), str(modules), mode],
                               env=dict(os.environ, ORPHAN_REPORT=str(report)), capture_output=True, text=True,
                               timeout=CHILD_TIMEOUT)
        self.assertEqual(child.returncode, -signal.SIGKILL, child.stderr)
        pid = int(report.read_text())
        self.addCleanup(self.wait_for_exit, pid)
        [folder] = self.repo.glob(SCRATCH_PREFIX + '*')
        return pid, folder

    @staticmethod
    def wait_for_exit(pid):
        deadline = time.monotonic() + ORPHAN_EXIT_SECONDS
        while process_exists(pid):
            if time.monotonic() > deadline:
                raise AssertionError(f'orphaned worker {pid} still runs')
            time.sleep(0.05)

    def test_a_worker_orphaned_by_a_killed_preparation_keeps_its_scratch_until_it_exits(self):
        """L3b review B1: the native worker holds the scratch's owner lock; while it lives, a sweep keeps it."""
        pid, folder = self.orphaned_worker('owner')
        self.assertTrue(process_exists(pid))
        self.assertEqual(discard_abandoned_scratch(self.repo, SCRATCH_PREFIX), [])
        self.assertTrue((folder / SCRATCH_OWNER).is_file())
        self.wait_for_exit(pid)
        self.assertEqual(len(list(folder.glob('written-*'))), 30)   # it finished its writes in place
        self.assertEqual(discard_abandoned_scratch(self.repo, SCRATCH_PREFIX), [folder])

    def test_negative_control_a_worker_without_the_descriptor_leaves_its_scratch_unprotected(self):
        """The same run with the worker started without run_native's descriptors: nothing holds the lock."""
        pid, folder = self.orphaned_worker('control')
        self.assertTrue(process_exists(pid))
        owner = os.open(folder / SCRATCH_OWNER, os.O_RDONLY)
        try:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)   # free while the orphan still writes
        finally:
            os.close(owner)

    def test_actual_static_scratch_is_removed_only_when_its_owner_is_gone(self):
        legacy = Path(tempfile.mkdtemp(prefix=SCRATCH_PREFIX, dir=self.repo))   # pre-L3b: no owner file
        live = subprocess.Popen([sys.executable, '-c', _LIVE_SCRATCH, str(TOOLS), str(self.repo)],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            held = Path(live.stdout.readline().strip())
            self.prepare_actual()
            self.assertTrue((held / SCRATCH_OWNER).is_file())
            self.assertTrue(legacy.is_dir())
        finally:
            live.stdin.close()
            live.wait(timeout=CHILD_TIMEOUT)
        self.assertFalse(held.exists())
        self.assertEqual(os.listdir(legacy), [])


if __name__ == '__main__':
    unittest.main()
