import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from resources.legacy_command import run_preview
from resources.legacy_preparation import BRANCH, ROOT_NAME


class LauncherPreviewTests(unittest.TestCase):
    def test_adapter_only_uses_preview_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            config = SimpleNamespace(language_codes=('en', 'vi'), build_root=repo/'build')
            prepare = Mock(return_value={'producer': 'en'})
            self.assertEqual(run_preview(config, repo, prepare_fn=prepare,
                branch_reader=lambda: BRANCH), {'producer': 'en'})
            prepare.assert_called_once_with(repo, repo/ROOT_NAME, ('en','vi'))
            self.assertFalse((repo/'build').exists())

    def test_wrong_branch_never_prepares(self):
        prepare = Mock()
        with self.assertRaises(ValueError):
            run_preview(SimpleNamespace(language_codes=('en',)), Path.cwd(),
                        prepare_fn=prepare, branch_reader=lambda: 'main')
        prepare.assert_not_called()

    def test_failure_propagates(self):
        prepare = Mock(side_effect=RuntimeError('English failed'))
        with self.assertRaisesRegex(RuntimeError, 'English failed'):
            run_preview(SimpleNamespace(language_codes=('en','vi')), Path.cwd(),
                        prepare_fn=prepare, branch_reader=lambda: BRANCH)
