"""Run each L4 mutant in the disposable worktree, restore the file, record killed/survived."""
import subprocess, sys, pathlib
M = pathlib.Path(sys.argv[1]); PY = sys.argv[2]
SMC = 'tools/translations/smart_mo_compile.py'; IC = 'tools/translations/incremental_compiler.py'
TESTS = ['tests/translations/test_touch_recovery_native.py', 'tests/translations/test_incremental_compiler_native.py',
         'tests/translations/test_gettext_identity_native.py', 'tests/build_config/test_build_config.py']
MUTANTS = [
 ('M1 fallback touches nothing', SMC, '    if changed:\n        _touch_rsts_for_doc_slugs(changed', '    if False:\n        _touch_rsts_for_doc_slugs(changed'),
 ('M2 deleted shards not counted (round 2: removed-document test)', SMC, '    changed = set(existing_slugs) - set(shards)\n', '    changed = set()\n'),
 ('M3 a document without a shard on disk is touched', SMC, '        except FileNotFoundError:\n            continue\n        except OSError:', '        except FileNotFoundError:\n            changed.add(slug); continue\n        except OSError:'),
 ('M4 comparison inverted', SMC, '        if previous != body:\n            changed.add(slug)', '        if previous == body:\n            changed.add(slug)'),
 ('M5 fallback not called', SMC, '        if touched is None:\n            serialized = _touch_rsts_for_changed_shards(', '        if False:\n            serialized = _touch_rsts_for_changed_shards('),
 ('M6 retire is a no-op', SMC, '    if path.is_file() and not path.is_symlink():\n        path.unlink(missing_ok=True)', '    if False:\n        path.unlink(missing_ok=True)'),
 ('M7 retire follows a link', SMC, '    if path.is_file() and not path.is_symlink():', '    if path.is_file():'),
 ('M8 compile does not retire', SMC, '    retire_po_snapshot(config_record)\n    first_shard_run', '    first_shard_run'),
 ('M9 prime does not retire', IC, '                compiler.retire_po_snapshot(cfg)\n', '                pass\n'),
 ('M10 emit ignores the touch step bytes for a wrong shard', SMC, "        new_bytes = serialized[slug] if serialized is not None else", "        new_bytes = b'' if serialized is not None else"),
 ('M11 persist installs nothing', IC, '            os.replace(staged, self.cfg.cache_path)\n', '            pass\n'),
 ('M13 an unreadable shard aborts the compile (S1)', SMC, '        except OSError:\n            changed.add(slug)   # unreadable', '        except ZeroDivisionError:\n            changed.add(slug)   # unreadable'),
 ('M14 an unreadable shard is not touched (S1)', SMC, '        except OSError:\n            changed.add(slug)   # unreadable', '        except OSError:\n            pass   # unreadable'),
]
rows = []
for name, rel, old, new in MUTANTS:
    path = M / rel; src = path.read_text()
    assert src.count(old) == 1, (name, src.count(old))
    path.write_text(src.replace(old, new))
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-x', '-n', '4', '-p', 'no:cacheprovider', *TESTS], cwd=M,
                           capture_output=True, text=True)
        tail = [l for l in r.stdout.splitlines() if l.startswith('FAILED') or ' passed' in l or ' failed' in l]
        rows.append((name, 'KILLED' if r.returncode else 'SURVIVED', tail[:2]))
    finally:
        path.write_text(src)
    print(rows[-1], flush=True)
print(subprocess.run(['git', 'status', '--short'], cwd=M, capture_output=True, text=True).stdout)
