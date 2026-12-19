import subprocess, sys, os
from pathlib import Path
WT = Path('/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5a-review/basewt')
PY = '/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3'
W = 'tools/livehtml/watcher.py'
M = [
 ('B2 drop other-language records', W, "    new = {key: value for key, value in old.items()\n           if _is_other_owner(key, codes)}", "    new = {}"),
 ('B4 removed image keeps record', W, 'new.pop(key,None)', 'pass'),
 ('B5 no suffix-less ancestor', W, 'below(path, root) is not None or (not path.suffix and below(root, path) is not None)', 'below(path, root) is not None'),
 ('B6 directory event not expanded', W, 'wanted.update((c,n) for c,n in images if c==code)', 'pass'),
 ('B10 STATIC_PUBLICATION wrong', W, "EXISTING_STATIC_PUBLICATION = 'existing-static'", "EXISTING_STATIC_PUBLICATION = 'existing-statics'"),
 ('B11 launcher keeps unresolved build root', W, 'select(probe,repo,True);args.build_root=probe.build_root', 'select(probe,repo,True)'),
 ('B13 published_images ignored', W, 'elif published_images is not None:', 'elif False:'),
 ('B14 startup changes empty', W, 'if previous.get(key, MISSING_IMAGE) != current.get(key, MISSING_IMAGE)}', 'if False}'),
]
tests = os.environ.get('MUT_TESTS', 'tests/architecture tests/resources tests/livehtml tests/build_config').split()
for name, f, old, new in M:
    p = WT / f; src = p.read_text()
    assert src.count(old) == 1, (name, src.count(old))
    p.write_text(src.replace(old, new))
    try:
        r = subprocess.run([PY, '-B', '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', '-n', '4', *tests], cwd=WT, capture_output=True, text=True)
        tail = r.stdout.strip().splitlines()[-1]
        failed = [l for l in r.stdout.splitlines() if l.startswith('FAILED')][:3]
        print(('KILLED ' if r.returncode else 'SURVIVED ') + name + ' | ' + tail + ' | ' + '; '.join(failed), flush=True)
    finally:
        p.write_text(src)
