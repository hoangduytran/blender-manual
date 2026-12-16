import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from resources.generated_assets import prepare, ROOT_NAME, REQUIRED


class GeneratedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.root = self.repo / ROOT_NAME
        self.calls = []

    def fake(self, src, out, doctrees, code):
        self.calls.append(code)
        static = out / '_static'; static.mkdir(parents=True)
        for name in REQUIRED | ({'translations.js'} if code == 'vi' else set()):
            (static / name).write_text(f"LANGUAGE: '{code}'" if name == 'documentation_options.js' else code)
        (static / 'ordinary.js').write_text('not generated')
        return 'fixture log'

    def test_english_first_and_separate_files(self):
        result = prepare(self.repo, self.root, ['vi', 'en', 'vi'], runner=self.fake)
        self.assertEqual(self.calls, ['en', 'vi'])
        self.assertEqual(result['manual_rst_read'], 0)
        self.assertEqual(result['fixture_rst_documents'], 2)
        self.assertNotEqual(result['assets']['en']['files']['documentation_options.js'],
                            result['assets']['vi']['files']['documentation_options.js'])
        self.assertFalse((self.root / 'en/_static/translations.js').exists())
        self.assertTrue((self.root / 'vi/_static/translations.js').is_file())
        self.assertFalse((self.root / 'vi/_static/ordinary.js').exists())
        self.assertFalse(any(self.repo.glob('.generated-static-stage-*')))

    def test_reject_wrong_language_and_preserve_previous(self):
        prepare(self.repo, self.root, ['vi'], runner=self.fake)
        previous = (self.root / 'report.json').read_bytes()
        def wrong(src, out, doctrees, code):
            self.fake(src, out, doctrees, code)
            (out / '_static/documentation_options.js').write_text("LANGUAGE: 'en'")
        with self.assertRaises(ValueError):
            prepare(self.repo, self.root, ['vi'], runner=wrong)
        self.assertEqual(previous, (self.root / 'report.json').read_bytes())
        self.assertFalse(any(self.repo.glob('.generated-static-stage-*')))

    def test_guard_and_english_failure(self):
        with self.assertRaises(ValueError):
            prepare(self.repo, self.repo / 'build', ['vi'], runner=self.fake)
        self.root.mkdir()
        with self.assertRaises(ValueError):
            prepare(self.repo, self.root, ['vi'], runner=self.fake)
        self.root.rmdir()
        def fail(src, out, doctrees, code):
            self.calls.append(code)
            raise RuntimeError('english failed')
        with self.assertRaises(RuntimeError):
            prepare(self.repo, self.root, ['vi'], runner=fail)
        self.assertEqual(self.calls, ['en'])
        self.assertFalse(self.root.exists())
        self.assertFalse(any(self.repo.glob('.generated-static-stage-*')))
