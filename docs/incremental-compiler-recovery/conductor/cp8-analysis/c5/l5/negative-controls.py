"""L5 negative controls: plant retired PKZ names in a disposable worktree (argv[1]: dd3d91a77 plus the L5 patch); check h must fail (or, for the
qualified control, must not), then restore every file."""
import subprocess, sys
from pathlib import Path
M = Path(sys.argv[1]); PY = sys.argv[2]
PLANTS = [
 ('N1 definition of write_gzip_pickle', 'build_files/extensions/_doctree_extract.py', '\n\ndef write_gzip_pickle(payload, out_path):\n    return None\n', True),
 ('N2 import of REPEATABLE_PICKLE_FILENAME', 'tools/common/scratch.py', '\n\ndef _planted():\n    from common.constants import REPEATABLE_PICKLE_FILENAME\n    return REPEATABLE_PICKLE_FILENAME\n', True),
 ('N3 conf key string repeatable_pickle_filename', 'build_files/extensions/repeatable_builder.py', '\n\ndef _planted(app):\n    app.add_config_value("repeatable_pickle_filename", "repeatable.pkl.gz", "env")\n', True),
 ('N4 qualified _write_fingerprint in its former module', 'build_files/extensions/repeatable_builder.py', '\n\ndef _write_fingerprint(app, fingerprint):\n    return None\n', True),
 ('N5 PickleEnvelopeKey class', 'tools/common/constants.py', '\n\nclass PickleEnvelopeKey:\n    pass\n', True),
 ('N6 build_envelope imported from its former module', 'tools/translations/mihr_authoritative.py', '\n\ndef _planted():\n    from repeatable_extract import build_envelope\n    return build_envelope\n', True),
 ('N7 build_envelope read as an attribute of its former module', 'tools/translations/mihr_authoritative.py', '\n\ndef _planted():\n    import repeatable_extract\n    return repeatable_extract.build_envelope\n', True),
 ('N8 build_envelope read through the package spelling of its former module (review S2)', 'tools/translations/mihr_authoritative.py', '\n\ndef _planted():\n    import build_files.extensions.repeatable_extract\n    return build_files.extensions.repeatable_extract.build_envelope\n', True),
 ('C2 control: write_gzip_pickle outside its former module is allowed (review N3)', 'tools/search/index_builder.py', '\n\ndef write_gzip_pickle(payload, out_path):\n    return None\n', False),
 ('C1 control: the generic name _write_fingerprint elsewhere is allowed', 'tools/common/scratch.py', '\n\ndef _write_fingerprint(app, fingerprint):\n    return None\n', False),
]
for name, rel, text, must_fail in PLANTS:
    path = M / rel; original = path.read_text()
    path.write_text(original + text)
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'tests/architecture/test_architecture.py',
                            '-k', 'test_h_retired_symbols'], cwd=M, capture_output=True, text=True)
        failed = r.returncode != 0
        detail = [l for l in r.stdout.splitlines() if 'Retired symbol' in l or 'retired' in l.lower()][:2]
        verdict = 'OK' if failed == must_fail else 'WRONG'
        print((name, 'FAILED' if failed else 'PASSED', 'expected ' + ('fail' if must_fail else 'pass'), verdict, detail), flush=True)
    finally:
        path.write_text(original)
print(subprocess.run(['git', 'status', '--short'], cwd=M, capture_output=True, text=True).stdout)
