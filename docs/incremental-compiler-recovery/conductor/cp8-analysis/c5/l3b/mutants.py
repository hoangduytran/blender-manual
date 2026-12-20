import subprocess, sys
from pathlib import Path
W = Path(sys.argv[1]); PY = sys.argv[2]
M = [
 ('OM1 run_live omits the owner descriptor', 'tools/livehtml/watcher.py', 'descriptors = (descriptor, socket_dir.owner)', 'descriptors = (descriptor,)', 'tests/livehtml/test_live_session_ownership.py'),
 ('B1 no publication sweep in prepare', 'tools/resources/prepared_tree.py', "            raise ValueError('Resource marker changed')\n        discard_publications(root)\n", "            raise ValueError('Resource marker changed')\n", 'tests/resources/test_resource_temporaries.py'),
 ('B1b no publication sweep in _refresh_shared', 'tools/resources/prepared_tree.py', "        managed_root(repo, root)\n        discard_publications(root)\n", "        managed_root(repo, root)\n", 'tests/resources/test_resource_temporaries.py'),
 ('B2 sync_shared stages in the published folder', 'tools/resources/prepared_tree.py', 'atomic_copy(src, target, scratch=scratch)', 'atomic_copy(src, target)', 'tests/resources/test_resource_temporaries.py'),
 ('B3 publish stages in _static', 'tools/resources/sphinx_static_assets.py', 'atomic_copy(source,p,scratch=Path(staging))', 'atomic_copy(source,p)', 'tests/resources/test_resource_temporaries.py'),
 ('B4 no link-staging sweep', 'tools/resources/prepared_tree.py', '            discard_link_staging(out)\n', '', 'tests/resources/test_resource_temporaries.py'),
 ('B5 link staging of any shape removed', 'tools/resources/images.py', "        if not is_staging_shape:\n            continue\n        if content:\n            link.unlink()\n        folder.rmdir()", "        shutil.rmtree(folder)", 'tests/resources/test_resource_temporaries.py'),
 ('B6 actual-static scratch without owner file', 'tools/resources/sphinx_static_assets.py', 'scratch=OwnedScratch(repo,SCRATCH_PREFIX)\n        try:\n            work=scratch.path.resolve()', 'import tempfile\n        scratch=tempfile.TemporaryDirectory(prefix=SCRATCH_PREFIX,dir=repo)\n        try:\n            work=Path(scratch.name).resolve()', 'tests/resources/test_resource_temporaries.py'),
 ('B7 no actual-static sweep', 'tools/resources/sphinx_static_assets.py', '    discard_abandoned_scratch(repo,SCRATCH_PREFIX)\n', '', 'tests/resources/test_resource_temporaries.py'),
 ('B8 publication sweep follows links/files', 'tools/resources/prepared_tree.py', "        if stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid():\n            shutil.rmtree(folder)", "        if True:\n            shutil.rmtree(folder, ignore_errors=True); folder.unlink(missing_ok=True) if not folder.is_dir() else None", 'tests/resources/test_resource_temporaries.py'),
]
for name, rel, old, new, test in M:
    f = W / rel; orig = f.read_text()
    assert orig.count(old) == 1, name
    f.write_text(orig.replace(old, new))
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', test], cwd=W, capture_output=True, text=True)
        tail = r.stdout.strip().splitlines()[-1]
        print(f"{'KILLED ' if r.returncode else 'SURVIVED'} {name}: {tail}", flush=True)
    finally:
        f.write_text(orig)
r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'tests/resources/test_resource_temporaries.py', 'tests/livehtml/test_live_session_ownership.py'], cwd=W, capture_output=True, text=True)
print('restored:', r.stdout.strip().splitlines()[-1])
