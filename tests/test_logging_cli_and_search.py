"""C5 logging L3c: the search modules and the two developer CLIs log through their own loggers at the level each
message needs, under the one logging owner (``common.process_logging``); the ``debug_log`` shims are retired.

Protected behaviour:
- ``po_shortcuts`` and ``update_po`` configure their process like every entry point: records in the process format
  on stderr, INFO by default, DEBUG under BF_VERBOSE;
- ``po_shortcuts`` reports what it changed at INFO and fails visibly (ERROR);
- ``index_builder``'s CLI reports a missing input at ERROR before it exits 1;
- ``po_watcher`` reports a swallowed failure as a WARNING with its traceback, on a stdlib logger;
- ``index_loader`` reports a missing search index at INFO: visible, and never a Sphinx ``-W`` failure.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from search import index_loader, po_watcher  # noqa: E402

TIMEOUT_SECONDS = 120
# LOG_FORMAT as printed: '2026-12-20 03:06:11,123 INFO MainProcess[4242] __main__: text'.
_RECORD = re.compile(r'^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} (?P<level>[A-Z]+) [\w-]+\[\d+\] (?P<name>[\w.]+): '
                     r'(?P<text>.*)$')
_PO = ('msgid ""\nmsgstr ""\n"Language: xx\\n"\n"MIME-Version: 1.0\\n"\n'
       '"Content-Type: text/plain; charset=utf-8\\n"\n"Content-Transfer-Encoding: 8bit\\n"\n\n'
       '#: ../../manual/x.rst:1\nmsgid "Press :kbd:`Ctrl-A`"\nmsgstr "Nhấn :kbd:`Ctrl-A`"\n')


def _env(bf_verbose: str | None) -> dict[str, str]:
    """The environment ``make`` gives these CLIs: without conftest's PYTHONPATH, so each script's own tools-path
    bootstrap is what finds ``common`` (L3c S1)."""
    env = {k: v for k, v in os.environ.items() if k not in ('BF_VERBOSE', 'PYTHONPATH')}
    if bf_verbose is not None:
        env['BF_VERBOSE'] = bf_verbose
    return env


def _records(stderr: str) -> list[tuple[str, str, str]]:
    return [(m['level'], m['name'], m['text']) for line in stderr.splitlines() if (m := _RECORD.match(line))]


def _shortcuts_tree(tmp_path: Path) -> Path:
    """A copy of the CLI in the repository layout it expects (tools/translations, tools/common, locale/<lang>), so
    the real command runs without touching the checkout's locale/."""
    script_dir = tmp_path / 'tools' / 'translations'
    script_dir.mkdir(parents=True)
    shutil.copy2(TOOLS / 'translations' / 'po_shortcuts.py', script_dir)
    shutil.copytree(TOOLS / 'common', tmp_path / 'tools' / 'common',
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    (script_dir / 'po_shortcuts_tables.json').write_text(json.dumps({'xx': {'Ctrl': 'Cmd'}}), encoding='utf-8')
    messages = tmp_path / 'locale' / 'xx' / 'LC_MESSAGES'
    messages.mkdir(parents=True)
    (messages / 'blender_manual.po').write_text(_PO, encoding='utf-8')
    return script_dir / 'po_shortcuts.py'


def _shortcuts(script: Path, *args: str, bf_verbose: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True,
                          timeout=TIMEOUT_SECONDS, env=_env(bf_verbose), check=False)


def test_po_shortcuts_reports_its_changes_at_info_in_the_process_format(tmp_path):
    script = _shortcuts_tree(tmp_path)
    result = _shortcuts(script, 'xx')
    assert result.returncode == 0, result.stderr
    assert result.stdout == ''
    records = _records(result.stderr)
    assert [(level, name) for level, name, _ in records] == [('INFO', '__main__')] * 3, result.stderr
    assert records[0][2] == 'Loaded shortcut table for xx: 1 entr(y/ies)'
    assert records[1][2] == 'Compiled 1 shortcut pattern(s) for xx'
    assert records[2][2].startswith('/blender_manual.po: 1 shortcut change(s) in 1 message(s)')
    po = tmp_path / 'locale' / 'xx' / 'LC_MESSAGES' / 'blender_manual.po'
    assert ':kbd:`Cmd-A`' in po.read_text(encoding='utf-8')


def test_po_shortcuts_shows_its_per_file_scan_only_under_bf_verbose(tmp_path):
    script = _shortcuts_tree(tmp_path)
    result = _shortcuts(script, 'xx', bf_verbose='1')
    assert result.returncode == 0, result.stderr
    scans = [text for level, _, text in _records(result.stderr) if level == 'DEBUG']
    assert len(scans) == 1 and scans[0].startswith('Scanning ') and scans[0].endswith('blender_manual.po'), scans


def test_po_shortcuts_failures_are_errors(tmp_path):
    script = _shortcuts_tree(tmp_path)
    usage = _shortcuts(script)
    assert usage.returncode == 2
    assert [(level, text.split()[0]) for level, _, text in _records(usage.stderr)] == [('ERROR', 'Usage:')]
    missing = _shortcuts(script, 'zz')
    assert missing.returncode == 0
    assert _records(missing.stderr) == [('ERROR', '__main__', 'Language folder not found: zz')]
    (tmp_path / 'locale' / 'zz').mkdir()
    no_table = _shortcuts(script, 'zz')
    assert [(level, text) for level, _, text in _records(no_table.stderr)] == [
        ('ERROR', f'{script.parent / "po_shortcuts_tables.json"}: table not found')]
    table = script.parent / 'po_shortcuts_tables.json'
    table.write_text('{not json', encoding='utf-8')
    undecodable = _shortcuts(script, 'xx')
    assert [(level, text.split(': cannot decode data file: ')[0]) for level, _, text in
            _records(undecodable.stderr)] == [('ERROR', str(table))], undecodable.stderr


def test_update_po_configures_its_process_before_main(tmp_path):
    """``main()`` needs sphinx-intl and Git in the real checkout, so the ``__main__`` block runs with ``main``
    replaced by a probe of the logging state it leaves."""
    script = TOOLS / 'translations' / 'update_po.py'
    source = script.read_text(encoding='utf-8')
    call = '\n    main()\n'
    assert source.count(call) == 1
    probe = ('\n    import logging as _l\n'
             '    from common.process_logging import is_process_handler\n'
             '    _owned = [h for h in _l.getLogger().handlers if is_process_handler(h)]\n'
             '    assert len(_owned) == 1, _l.getLogger().handlers\n'
             '    _logger.info("probe info")\n'
             '    _logger.debug("probe debug")\n')
    code = (f'import sys\nsys.argv = [{str(script)!r}]\n__file__ = {str(script)!r}\n'
            f'exec(compile({source.replace(call, probe)!r}, __file__, "exec"))\n')
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, cwd=tmp_path,
                            timeout=TIMEOUT_SECONDS, env=_env(None), check=False)
    assert result.returncode == 0, result.stderr
    assert _records(result.stderr) == [('INFO', '__main__', 'probe info')], result.stderr


def test_index_builder_cli_reports_a_missing_input_as_an_error(tmp_path):
    result = subprocess.run(
        [sys.executable, str(TOOLS / 'search' / 'index_builder.py'), '--po', str(tmp_path / 'missing.po'),
         '--rst', str(tmp_path), '--build', str(tmp_path / 'build'), '--lang', 'xx'],
        capture_output=True, text=True, timeout=TIMEOUT_SECONDS, env=_env(None), check=False)
    assert result.returncode == 1, result.stderr
    assert _records(result.stderr) == [('ERROR', 'sphinx.__main__', f'PO file not found: {tmp_path / "missing.po"}')]
    po = tmp_path / 'present.po'
    po.write_text(_PO, encoding='utf-8')
    missing_rst = tmp_path / 'no-rst'
    result = subprocess.run(
        [sys.executable, str(TOOLS / 'search' / 'index_builder.py'), '--po', str(po), '--rst', str(missing_rst),
         '--build', str(tmp_path / 'build'), '--lang', 'xx'],
        capture_output=True, text=True, timeout=TIMEOUT_SECONDS, env=_env(None), check=False)
    assert result.returncode == 1, result.stderr
    assert _records(result.stderr) == [('ERROR', 'sphinx.__main__', f'RST root not found: {missing_rst}')]


def test_po_watcher_reports_an_unreadable_catalogue_as_a_warning_with_its_traceback(tmp_path, caplog, monkeypatch):
    po = tmp_path / 'broken.po'
    po.write_text('x', encoding='utf-8')

    def unreadable(path):
        raise ValueError(f'cannot parse {path}')

    monkeypatch.setattr(po_watcher, '_HAS_PO_PARSER', True)
    monkeypatch.setattr(po_watcher, '_read_po_file', unreadable)
    with caplog.at_level(logging.DEBUG, logger='search.po_watcher'):
        assert po_watcher._load_po_snapshot(po) == {}
    (record,) = [r for r in caplog.records if r.name == 'search.po_watcher']
    assert record.levelno == logging.WARNING and isinstance(record.exc_info[1], ValueError)
    assert record.getMessage().startswith('[POWatcher] snapshot load failed for broken.po: cannot parse')


def test_po_watcher_reports_an_unresolvable_configuration_once_per_change_without_a_traceback(tmp_path, caplog,
                                                                                              monkeypatch):
    """One save resolves up to twice (``_poll``, then ``_rebuild_html``): an unchanged error is reported once."""
    errors = ['no configuration']

    class _Failing:
        @staticmethod
        def from_environment(environ, root):
            raise po_watcher._BuildConfigError(errors[0])

    monkeypatch.setattr(po_watcher, '_BuildConfig', _Failing)
    monkeypatch.setattr(po_watcher, '_HAS_BUILD_CONFIG', True)
    monkeypatch.setattr(po_watcher, '_CONFIG_FAILURES', {})
    with caplog.at_level(logging.DEBUG, logger='search.po_watcher'):
        assert po_watcher._config_for(tmp_path, 'xx') is None
        assert po_watcher._config_for(tmp_path, 'xx') is None
        errors[0] = 'another configuration error'
        assert po_watcher._config_for(tmp_path, 'xx') is None
        assert po_watcher._config_for(tmp_path, 'xx') is None
    records = [r for r in caplog.records if r.name == 'search.po_watcher']
    assert [(r.levelno, r.getMessage(), r.exc_info) for r in records] == [
        (logging.WARNING, '[POWatcher] cannot resolve the build configuration: no configuration', None),
        (logging.WARNING, '[POWatcher] cannot resolve the build configuration: another configuration error', None)]


def test_index_loader_reports_a_missing_index_at_info(tmp_path, caplog):
    with caplog.at_level(logging.DEBUG, logger='sphinx.search.index_loader'):
        index_loader.prewarm(tmp_path, 'xx')
    records = [r for r in caplog.records if r.name == 'sphinx.search.index_loader']
    assert [(r.levelno, r.msg % r.args) for r in records] == [
        (logging.INFO, 'Search index not found for lang=xx (run make search-index)')]
