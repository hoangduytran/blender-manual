"""Review of L4, S2: plant each retired L4 name in a disposable worktree; check h must fail (controls must pass)."""
import subprocess, sys
from pathlib import Path
M = Path(sys.argv[1]); PY = sys.argv[2]
SMC = 'tools/translations/smart_mo_compile.py'
PLANTS = [
 ('S2-1 _publish_po_snapshot defined again', SMC, '\n\ndef _publish_po_snapshot(config_record, catalog):\n    return None\n', True),
 ('S2-2 _write_po_snapshot defined again', SMC, '\n\ndef _write_po_snapshot(config_record, catalog):\n    return None\n', True),
 ('S2-3 _touch_rsts_for_snapshot_diff called', 'tools/translations/incremental_compiler.py', '\n\ndef _planted(cfg):\n    return compiler._touch_rsts_for_snapshot_diff(None, cfg)\n', True),
 ('S2-4 _changed_msgids_vs_snapshot defined', SMC, '\n\ndef _changed_msgids_vs_snapshot(a, b):\n    return set()\n', True),
 ('S2-5 _msgid_to_translation defined', SMC, '\n\ndef _msgid_to_translation(catalog):\n    return {}\n', True),
 ('S2-6 catalogue_in_git read', 'tools/translations/incremental_compiler.py', '\n\ndef _planted(cfg):\n    return cfg.catalogue_in_git\n', True),
 ('S2-7 SNAPSHOT_PATH in build_config', 'tools/common/build_config.py', '\n\nSNAPSHOT_PATH = "snapshot_path"\n', True),
 ('C-1 control: SNAPSHOT_PATH in another module is allowed', 'tools/common/scratch.py', '\n\nSNAPSHOT_PATH = "x"\n', False),
]
for name, rel, text, must_fail in PLANTS:
    path = M / rel; original = path.read_text()
    path.write_text(original + text)
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'tests/architecture/test_architecture.py',
                            '-k', 'test_h_retired_symbols'], cwd=M, capture_output=True, text=True)
        failed = r.returncode != 0
        why = [l.strip()[:160] for l in r.stdout.splitlines() if 'Retired symbol' in l][:1]
        print((name, 'FAILED' if failed else 'PASSED', 'OK' if failed == must_fail else 'WRONG', why), flush=True)
    finally:
        path.write_text(original)
print(subprocess.run(['git', 'status', '--short'], cwd=M, capture_output=True, text=True).stdout)
