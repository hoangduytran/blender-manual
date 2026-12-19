import subprocess, sys
from pathlib import Path
import os; WT = Path(os.environ.get('MUT_WT', '/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5a-review/wt'))
PY = '/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3'
M = [
 ('M1 None-not-a-change (image_delta)', 'tools/resources/image_geometry.py', 'is_changed = before != after or after is None', 'is_changed = before != after'),
 ('M2 drop other-language records (geometry_snapshot)', 'tools/resources/image_geometry.py', 'new = {key: value for key, value in old.items() if _is_other_owner(key, codes)}', 'new = {}'),
 ('M3 override never shadows shared (affected_documents)', 'tools/resources/image_geometry.py', "return state.get((None, name), MISSING_IMAGE) if own == MISSING_IMAGE else own", "return state.get((None, name), MISSING_IMAGE)"),
 ('M4 removed image keeps record (save_geometry_changes)', 'tools/resources/image_geometry.py', 'new.pop(key, None)', 'pass'),
 ('M5 no suffix-less ancestor (touches_any)', 'tools/resources/image_geometry.py', 'path.is_relative_to(root) or (not path.suffix and root.is_relative_to(path))', 'path.is_relative_to(root)'),
 ('M6 directory event not expanded (save_geometry_changes)', 'tools/resources/image_geometry.py', 'wanted.update((owner, name) for owner, name in images if owner == code)', 'pass'),
 ('M7 render size always measured (_render_size)', 'tools/resources/image_geometry.py', '    if size is not None:\n        return size\n    from sphinx', '    from sphinx'),
 ('M8 locale alias order reversed', 'tools/resources/resource_names.py', 'LOCALE_IMAGE_DIRECTORIES = (IMAGES_DIR, MANUAL_IMAGES_DIR)', 'LOCALE_IMAGE_DIRECTORIES = (MANUAL_IMAGES_DIR,)'),
 ('M9 shared-writes widen ignored (reload_languages)', 'tools/resources/prepared_tree.py', '    elif has_shared_writes:\n        languages.update(codes)\n', ''),
 ('M10 STATIC_PUBLICATION wrong', 'tools/resources/prepared_tree.py', "STATIC_PUBLICATION = PUBLICATION_PREFIX + STATIC_DIR.removeprefix('_')", "STATIC_PUBLICATION = 'existing-statics'"),
 ('M11 launcher keeps unresolved build root', 'tools/launcher.py', '            args.build_root = probe.build_root\n', '            pass\n'),
 ('M12 is_english_preparation ignores languages', 'tools/resources/prepared_tree.py', '            and report[PreparationReport.LANGUAGES] == list(codes))', '            )'),
 ('M13 published_images ignored (image_delta)', 'tools/resources/image_geometry.py', 'elif published_images is not None:', 'elif False:'),
 ('M14 startup changes empty (startup_geometry)', 'tools/resources/image_geometry.py', 'if previous.get(key, MISSING_IMAGE) != current.get(key, MISSING_IMAGE)}', 'if False}'),
 ('M15 read_geometry accepts invalid', 'tools/resources/image_geometry.py', '    if not is_valid_manifest:\n        return {}\n    return records', '    return records if isinstance(records, dict) else {}'),
 ('M16 watcher skips geometry save after STATIC publication check inverted', 'tools/livehtml/watcher.py', 'if report.get(PreparationReport.PUBLICATION) != STATIC_PUBLICATION:', 'if report.get(PreparationReport.PUBLICATION) == STATIC_PUBLICATION:'),
]
import os; tests = os.environ.get('MUT_TESTS', 'tests/architecture tests/resources tests/livehtml tests/build_config').split()
sel = sys.argv[1:]
for name, f, old, new in M:
    if sel and not any(name.startswith(s + ' ') for s in sel): continue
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
