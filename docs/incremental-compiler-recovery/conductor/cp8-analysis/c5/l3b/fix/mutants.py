"""L3b negative controls after the review fixes (own B*/R5*, adapted to the merged helpers) and reviewer M1, M2, M7.

Run in the disposable L3+L3b worktree only; each mutant is restored from the index.
"""
import subprocess, sys
from pathlib import Path
W = Path(sys.argv[1]); PY = sys.argv[2]
RES = ['tests/resources']
PRE = ['tests/translations/test_prewarmed_sphinx.py']
MUT = [
 ('B1 no publication sweep in prepare', 'tools/resources/prepared_tree.py',
  "            raise ValueError('Resource marker changed')\n        discard_publications(root)\n", "            raise ValueError('Resource marker changed')\n", RES),
 ('B1b no publication sweep in _refresh_shared', 'tools/resources/prepared_tree.py',
  "        managed_root(repo, root)\n        discard_publications(root)\n", "        managed_root(repo, root)\n", RES),
 ('B2 sync_shared stages in the published folder', 'tools/resources/prepared_tree.py',
  'atomic_copy(src, target, scratch=scratch)', 'atomic_copy(src, target, scratch=target.parent)', RES),
 ('B3 publish stages in _static', 'tools/resources/sphinx_static_assets.py',
  'atomic_copy(source,p,scratch=Path(staging))', 'atomic_copy(source,p,scratch=p.parent)', RES),
 ('B4 no link-staging sweep', 'tools/resources/prepared_tree.py', '            discard_link_staging(out)\n', '', RES),
 ('B5 link staging of any shape removed', 'tools/resources/images.py',
  "        if not is_staging_shape:\n            continue\n        if content:\n            link.unlink()\n        folder.rmdir()", "        shutil.rmtree(folder)", RES),
 ('B6 actual-static scratch without owner file', 'tools/resources/sphinx_static_assets.py',
  'scratch=OwnedScratch(repo,SCRATCH_PREFIX)\n        try:\n            work=scratch.path.resolve()\n            result=runner(repo,code,codes,physical,work,config,owner=scratch.owner)',
  'import tempfile\n        scratch=tempfile.TemporaryDirectory(prefix=SCRATCH_PREFIX,dir=repo)\n        try:\n            work=Path(scratch.name).resolve()\n            result=runner(repo,code,codes,physical,work,config,owner=0)', RES),
 ('B7 no actual-static sweep', 'tools/resources/sphinx_static_assets.py', '    discard_abandoned_scratch(repo,SCRATCH_PREFIX)\n', '', RES),
 ('B8 own_folders accepts links, files and other users', 'tools/common/scratch.py',
  "        if stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid():\n            found.append(path)", "        found.append(path)",
  RES + PRE),
 ('L3b-B1 native worker without the owner descriptor', 'tools/resources/sphinx_static_assets.py',
  "stderr=subprocess.PIPE,\n                        pass_fds=(owner,))", "stderr=subprocess.PIPE)", RES),
 ('M1 atomic_copy stages beside the destination when unset', 'tools/resources/images.py',
  "    with tempfile.NamedTemporaryFile(dir=scratch, delete=False) as f:", "    with tempfile.NamedTemporaryFile(dir=dst.parent, delete=False) as f:", RES),
 ('M2 link-staging sweep without the ownership scan', 'tools/resources/images.py',
  "    for folder in own_folders(directory, _STAGING_LINK_PREFIX):", "    for folder in sorted(directory.glob(_STAGING_LINK_PREFIX + '*')):", RES),
 ('M7 publication sweep before the root lock', 'tools/resources/prepared_tree.py',
  "    with lock(root/LOCK_FILENAME):\n        if root.is_symlink() or not is_marked_dir(root, MARKER):\n            raise ValueError('Resource marker changed')\n        discard_publications(root)\n",
  "    discard_publications(root)\n    with lock(root/LOCK_FILENAME):\n        if root.is_symlink() or not is_marked_dir(root, MARKER):\n            raise ValueError('Resource marker changed')\n", RES),
 ('R5a renderer start does not sweep', 'tools/translations/prewarmed_sphinx.py',
  "        discard_abandoned_environment_stages(self.doctree_dir)\n", '', PRE),
 ('R5b owner liveness ignored', 'tools/translations/prewarmed_sphinx.py',
  "        if _stage_owner_alive(path.name, kind) or not is_leftover(path):", "        if not is_leftover(path):", PRE),
 ('R5c sweep without the ownership scan', 'tools/translations/prewarmed_sphinx.py',
  "    for path in own_folders(directory, kind):", "    for path in sorted(Path(directory).glob(kind + '*')):", PRE),
 ('R5d prefix without the creator pid', 'tools/translations/prewarmed_sphinx.py',
  "    return f'{kind}{os.getpid()}{_PID_SEPARATOR}'", "    return kind", PRE),
 ('S3a English stage content rule dropped', 'tools/translations/prewarmed_sphinx.py',
  "lambda path: all(_is_staged_file(entry) for entry in path.iterdir()),", "lambda path: True,", PRE),
]
for name, rel, old, new, tests in MUT:
    f = W / rel; text = f.read_text()
    assert text.count(old) == 1, (name, text.count(old))
    f.write_text(text.replace(old, new))
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', *tests], cwd=W, capture_output=True, text=True, timeout=1800)
        last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-300:]
        print(f"{name}: {'KILLED' if r.returncode else 'SURVIVED'} ({last})", flush=True)
    finally:
        subprocess.run(['git', 'checkout', '--', rel], cwd=W, check=True)
r = subprocess.run(['git', 'diff', '--stat'], cwd=W, capture_output=True, text=True); print('worktree vs index after restore:', r.stdout or 'clean')
