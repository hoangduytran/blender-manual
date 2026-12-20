"""CP8 RC-2: a render's proof folder is an owned scratch folder, so a killed render leaves nothing behind.

``run_sphinx`` made its proof folder with ``TemporaryDirectory`` in the system
temporary directory; a render killed mid-way (the kill matrices, partition
interrupts, a watcher stopped with SIGKILL) left it there for good. The folder
is now a ``common.scratch.OwnedScratch`` folder, and the first translated
render of a process removes the folders whose owner lock nobody holds.

Each test points the system temporary directory at its own folder, so the real
``$TMPDIR/manual-render-proof-*`` is never read or swept.
"""
import fcntl
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_gettext_identity_native as base
import test_render_acknowledgement_native as native
from common.scratch import SCRATCH_OWNER, OwnedScratch
from translations import render_acknowledgement
from translations.render_acknowledgement import RENDER_PROOF_PREFIX, discard_abandoned_render_proofs

# A process that creates an owned proof folder, prints it, and waits to be killed.
_OWNER = (
    "import sys, time\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "from common.scratch import OwnedScratch\n"
    "scratch = OwnedScratch(sys.argv[2], sys.argv[3])\n"
    "print(scratch.path, flush=True)\n"
    "time.sleep(60)\n"
)


def _is_locked(folder: Path) -> bool:
    """Whether some open file description holds *folder*'s owner lock."""
    fd = os.open(folder / SCRATCH_OWNER, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(fd)
    return False


class RenderProofScratchTests(unittest.TestCase):
    setUp = base.NativeIdentityTests.setUp
    make_catalog = base.NativeIdentityTests.make_catalog
    write = base.NativeIdentityTests.write
    compile = base.NativeIdentityTests.compile
    mo = base.NativeIdentityTests.mo
    mo_state = base.NativeIdentityTests.mo_state
    render = native.NativeRenderTests.render

    def private_temp(self) -> Path:
        """A private system temporary directory for this test, with a fresh once-per-process sweep."""
        folder = self.root / 'system-temp'
        folder.mkdir(mode=0o700)
        patcher = mock.patch.object(tempfile, 'gettempdir', return_value=str(folder))
        patcher.start()
        self.addCleanup(patcher.stop)
        discard_abandoned_render_proofs.cache_clear()
        self.addCleanup(discard_abandoned_render_proofs.cache_clear)
        return folder

    def proofs(self, folder: Path) -> list[Path]:
        return sorted(folder.glob(f'{RENDER_PROOF_PREFIX}*'))

    def killed_owner_folder(self, folder: Path) -> Path:
        """The proof folder of a render process killed with SIGKILL."""
        owner = subprocess.Popen([sys.executable, '-c', _OWNER, str(base.REPO / 'tools'), str(folder),
                                  RENDER_PROOF_PREFIX], stdout=subprocess.PIPE, text=True)
        try:
            path = Path(owner.stdout.readline().strip())
        finally:
            owner.send_signal(signal.SIGKILL)
            owner.wait()
            owner.stdout.close()
        self.assertTrue(path.is_dir())
        return path

    def test_the_proof_folder_is_owned_while_the_render_runs_and_removed_after_it(self):
        folder = self.private_temp()
        seen = []

        def during_child():
            seen.extend((path, (path / SCRATCH_OWNER).is_file(), _is_locked(path)) for path in self.proofs(folder))

        self.compile()
        self.assertEqual(self.render(during_child=during_child), 0)
        self.assertEqual(len(seen), 1, seen)
        path, has_owner_file, locked = seen[0]
        self.assertEqual(path.parent, folder)
        self.assertTrue(has_owner_file, 'the proof folder has no owner file')
        self.assertTrue(locked, 'nobody holds the proof folder owner lock during the render')
        self.assertEqual(self.proofs(folder), [])

    def test_a_killed_render_folder_is_removed_by_the_next_render_and_others_are_kept(self):
        folder = self.private_temp()
        abandoned = self.killed_owner_folder(folder)
        (abandoned / 'ticket.json').write_text('{}', encoding='utf-8')
        legacy = Path(tempfile.mkdtemp(prefix=RENDER_PROOF_PREFIX, dir=folder))   # before proofs had owners
        (legacy / 'ticket.json').write_text('{}', encoding='utf-8')
        with OwnedScratch(folder, RENDER_PROOF_PREFIX) as live:
            self.compile()
            self.assertEqual(self.render(), 0)
            self.assertFalse(abandoned.exists(), 'the killed render left its proof folder')
            self.assertTrue(live.path.is_dir(), 'a live owner lost its proof folder')
        self.assertTrue((legacy / 'ticket.json').is_file(), 'a folder without an owner file was swept')
        self.assertEqual(self.proofs(folder), [legacy])

    def test_the_sweep_runs_once_per_process(self):
        folder = self.private_temp()
        with mock.patch.object(render_acknowledgement, 'discard_abandoned_scratch', return_value=[]) as sweep:
            discard_abandoned_render_proofs()
            discard_abandoned_render_proofs()
        sweep.assert_called_once_with(str(folder), RENDER_PROOF_PREFIX)


if __name__ == '__main__':
    unittest.main()
