"""``common.process_logging``: the one logging configuration of this project's processes (CP8 C5 logging L2).

Each test runs a fresh interpreter. The test runner installs its own root handlers, and the subject is what a
real process entry point prints on its inherited stderr.

Protected behaviour:
- every record carries a timestamp, severity, process and logger name;
- INFO by default, DEBUG under BF_VERBOSE's compiler reading, for the project's own loggers only: a third-party
  library's INFO records stay hidden;
- configuration happens once, never at import;
- a Manual extension's located warning still fails ``-W``, printed once in Sphinx's own format while the root
  logger is configured (LR-1);
- a project worker started with the ``spawn`` method logs to the parent's stderr in the same format.

The static rule (configuration only at entry points, the Sphinx logger inside Sphinx) is check *i* of
``tests/architecture/test_architecture.py``.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
from textwrap import dedent

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
REPEATABLE_TESTS_DIR = REPO_ROOT / "tests" / "repeatable"
TIMEOUT_SECONDS = 120
# LOG_FORMAT as printed: '2026-12-20 03:06:11,123 WARNING MainProcess[4242] search.x: text'.
_RECORD = (r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} (?P<level>[A-Z]+) (?P<process>[\w-]+)\[(?P<pid>\d+)\] "
           r"(?P<name>[\w.]+): (?P<text>.*)$")
_PRELUDE = f"import logging, sys\nsys.path.insert(0, {str(TOOLS_DIR)!r})\n"


def _run(code: str, *, bf_verbose: "str | None" = None, args: tuple[str, ...] = ()) -> subprocess.CompletedProcess:
    """Run *code* (after :data:`_PRELUDE`) in a fresh interpreter, with BF_VERBOSE set or removed."""
    env = {k: v for k, v in os.environ.items() if k != "BF_VERBOSE"}
    if bf_verbose is not None:
        env["BF_VERBOSE"] = bf_verbose
    return subprocess.run([sys.executable, "-c", _PRELUDE + dedent(code), *args], capture_output=True, text=True,
                          env=env, timeout=TIMEOUT_SECONDS, check=False)


def _records(stderr: str) -> list[re.Match]:
    return [match for line in stderr.splitlines() if (match := re.match(_RECORD, line))]


_LOG_AT_EACH_LEVEL = """
    from common.process_logging import configure_process_logging
    configure_process_logging()
    logger = logging.getLogger("search.probe")
    logger.debug("debug %s", "probe")
    logger.info("info %s", "probe")
    logger.warning("warning %s", "probe")
"""


@pytest.mark.parametrize("bf_verbose, levels", [(None, ["INFO", "WARNING"]), ("0", ["INFO", "WARNING"]),
                                                ("1", ["DEBUG", "INFO", "WARNING"])])
def test_records_carry_time_severity_process_and_logger_at_the_bf_verbose_level(bf_verbose, levels):
    result = _run(_LOG_AT_EACH_LEVEL, bf_verbose=bf_verbose)
    assert result.returncode == 0, result.stderr
    records = _records(result.stderr)
    assert len(records) == len(result.stderr.splitlines()), result.stderr  # every line is a formatted record
    assert [r["level"] for r in records] == levels
    assert {(r["process"], r["name"]) for r in records} == {("MainProcess", "search.probe")}
    assert [r["text"] for r in records] == [f"{level.lower()} probe" for level in levels]
    assert result.stdout == ""  # diagnostics never share stdout with the contract lines


@pytest.mark.parametrize("bf_verbose", [None, "1"])
def test_third_party_info_stays_hidden_while_project_info_is_printed(bf_verbose):
    """``watchfiles`` reports every change at INFO; only its warnings reach the log (qualification L2, 26 per run)."""
    result = _run("""
        from common.process_logging import configure_process_logging
        configure_process_logging()
        for name in ("watchfiles.main", "urllib3.connectionpool"):
            logging.getLogger(name).info("third-party info")
            logging.getLogger(name).debug("third-party debug")
        logging.getLogger("watchfiles.main").warning("third-party warning")
        logging.getLogger("livehtml.watcher").info("project info")
        logging.getLogger("__main__").info("entry script info")
    """, bf_verbose=bf_verbose)
    assert result.returncode == 0, result.stderr
    assert [(r["name"], r["text"]) for r in _records(result.stderr)] == [
        ("watchfiles.main", "third-party warning"), ("livehtml.watcher", "project info"),
        ("__main__", "entry script info")]


def test_a_second_call_changes_nothing():
    result = _run("""
        import os
        from common.process_logging import configure_process_logging
        configure_process_logging()
        os.environ["BF_VERBOSE"] = "1"
        configure_process_logging()
        assert len(logging.getLogger().handlers) == 1, logging.getLogger().handlers
        logging.getLogger("search.probe").debug("hidden")
        logging.getLogger("search.probe").info("shown once")
    """)
    assert result.returncode == 0, result.stderr
    assert [r["text"] for r in _records(result.stderr)] == ["shown once"]


def test_importing_the_entry_modules_configures_nothing():
    """Configuration happens when an entry point runs, never when its module is imported."""
    result = _run("""
        import common.process_logging, launcher, serve_docs
        import search.index_builder, search.index_searcher, search.resident_index
        import translations.prewarmed_sphinx, translations.smart_mo_compile
        assert logging.getLogger().handlers == [], logging.getLogger().handlers
        assert logging.getLogger().level == logging.WARNING
    """)
    assert result.returncode == 0, result.stderr


_SPAWNED_POOL_WORKER = """
    import multiprocessing
    from common.process_logging import configure_process_logging
    from search import index_searcher
    if __name__ == "__main__":
        multiprocessing.set_start_method("spawn")
        configure_process_logging()
        logger = logging.getLogger("search.index_searcher")
        index_searcher.get_pool().apply(logger.warning, ("spawned worker %s", "sentinel"))
        index_searcher.shutdown_pool()
        logger.warning("parent after the pool")
"""


def test_a_spawned_search_pool_worker_logs_to_the_parents_stderr_in_the_process_format():
    """The project's search pool (spawn) configures each worker; its record reaches the inherited stderr.

    This is the project behaviour behind the retired library test ``test_sphinx_logging_multiprocessing.py``:
    a spawned child does not inherit the parent's handlers, so it must configure itself at its entry.
    """
    result = _run(_SPAWNED_POOL_WORKER)
    assert result.returncode == 0, result.stderr
    records = _records(result.stderr)
    assert len(records) == 2, result.stderr
    worker, parent = records
    assert (worker["level"], worker["name"], worker["text"]) == (
        "WARNING", "search.index_searcher", "spawned worker sentinel")
    assert worker["process"].startswith("SpawnPoolWorker-"), worker.group(0)
    assert (parent["process"], parent["name"]) == ("MainProcess", "search.index_searcher")
    assert worker["pid"] != parent["pid"]


# A Manual extension (repeatable_builder) reports a misaligned reading hint as a Sphinx warning with its location.
_LOCATED_WARNING_BUILD = f"""
    sys.path.insert(0, {str(REPEATABLE_TESTS_DIR)!r})
    from pathlib import Path
    from common.process_logging import configure_process_logging
    import repeatable_project
    configure_process_logging()
    root = Path(sys.argv[1])
    root.mkdir(parents=True)
    repeatable_project.write_project(root)
    (root / "index.rst").write_text(repeatable_project.INDEX_RST.replace(
        "Mask\\n", "Install from a Package Manager\\n    How to install.\\n\\nMask\\n", 1), encoding="utf-8")
    with (root / "locale/vi/LC_MESSAGES/messages.po").open("a", encoding="utf-8") as po:
        po.write('\\nmsgid "Install from a Package Manager"\\n'
                 'msgstr "Cài Đặt từ Trình Quản Lý Gói Phần Mềm (Install from Package Manager)"\\n')
    from sphinx.cmd.build import build_main
    sys.exit(build_main([*sys.argv[2:], "-q", "-b", "html", "-D", "language=vi", str(root), str(root / "out")]))
"""


@pytest.mark.parametrize("warning_is_error", [True, False])
def test_a_manual_extension_warning_keeps_its_location_and_fails_dash_w(tmp_path, warning_is_error):
    """With the root logger configured, Sphinx still owns its warnings: printed once, located, fatal under -W."""
    flags = ("-W",) if warning_is_error else ()
    result = _run(_LOCATED_WARNING_BUILD, args=(str(tmp_path / "project"), *flags))
    lines = [line for line in result.stderr.splitlines() if "reading-hint mismatch" in line]
    assert len(lines) == 1, result.stderr
    assert re.match(r"^.*index\.rst:\d+: WARNING: \[repeatable_builder\] reading-hint mismatch: ", lines[0]), lines
    assert _records(result.stderr) == [], result.stderr  # nothing of Sphinx went through the root handler
    assert (result.returncode != 0) is warning_is_error, result.stderr


# Review R1 (Conductor decision): a dual-use module (in the Sphinx closure, run by a project entry point) logs
# through the Sphinx logger ``sphinx.<module>``; the entry point's configuration gives it the project level.
_DUAL_USE_ENTRIES = """
    import types
    from sphinx.util import logging as sphinx_logging
    import translations.smart_mo_compile as compiler
    import search.index_builder as index_builder

    def log_and_stop(module, stop):
        def probe(*args, **kwargs):
            logger = sphinx_logging.getLogger(module)
            logger.info("%s info", module)
            logger.debug("%s debug", module)
            sphinx_logging.getLogger("builders.html").info("sphinx's own info")
            raise stop
        return probe

    if sys.argv[1] == "compiler":
        compiler._parse_args = log_and_stop("translations.smart_mo_compile", compiler.BuildConfigError("probe"))
        assert compiler.main() == 2
    else:
        index_builder.argparse = types.SimpleNamespace(
            ArgumentParser=log_and_stop("search.index_builder", SystemExit(0)))
        index_builder._main()
"""


@pytest.mark.parametrize("entry, module", [("compiler", "translations.smart_mo_compile"),
                                           ("index_builder", "search.index_builder")])
@pytest.mark.parametrize("bf_verbose", [None, "1"])
def test_a_dual_use_modules_sphinx_logger_logs_at_the_project_level_in_its_entry_process(entry, module, bf_verbose):
    """The real entry point runs; its module's Sphinx logger prints INFO, DEBUG under BF_VERBOSE. Sphinx's own
    loggers stay at WARNING."""
    result = _run(_DUAL_USE_ENTRIES, bf_verbose=bf_verbose, args=(entry,))
    assert result.returncode == 0, result.stderr
    levels = ["INFO", "DEBUG"] if bf_verbose else ["INFO"]
    assert [(r["level"], r["name"], r["text"]) for r in _records(result.stderr)] == [
        (level, f"sphinx.{module}", f"{module} {level.lower()}") for level in levels]


# Under sphinx-build nothing of process_logging runs: Sphinx's own verbosity decides. In a project process that
# hosts Sphinx (prewarmed renderer, static-asset worker) the project level gates first, then Sphinx's handlers.
_EXTENSION_LOGS_IN_SPHINX = """
    from pathlib import Path
    root = Path(sys.argv[1])
    root.mkdir(parents=True)
    (root / "conf.py").write_text(
        "from sphinx.util import logging\\n"
        "def _log(app):\\n"
        "    logging.getLogger('search.probe').info('extension info')\\n"
        "    logging.getLogger('search.probe').debug('extension debug')\\n"
        "def setup(app):\\n"
        "    app.connect('builder-inited', _log)\\n", encoding="utf-8")
    (root / "index.rst").write_text("Title\\n=====\\n", encoding="utf-8")
    if sys.argv[2] == "configured":
        from common.process_logging import configure_process_logging
        configure_process_logging()
    from sphinx.cmd.build import build_main
    sys.exit(build_main([*sys.argv[3:], "-b", "html", str(root), str(root / "out")]))
"""


@pytest.mark.parametrize("mode, bf_verbose, flags, shown", [
    ("sphinx-build", None, ("-q",), []),
    ("sphinx-build", None, (), ["extension info"]),
    ("sphinx-build", None, ("-vv",), ["extension info", "extension debug"]),
    ("configured", "1", ("-q",), []),                                     # Sphinx's -q still hides it
    ("configured", "1", ("-vv",), ["extension info", "extension debug"]),
    ("configured", None, ("-vv",), ["extension info"]),                    # the project level gates DEBUG first
])
def test_inside_sphinx_its_own_verbosity_governs_after_the_project_level(tmp_path, mode, bf_verbose, flags, shown):
    result = _run(_EXTENSION_LOGS_IN_SPHINX, bf_verbose=bf_verbose,
                  args=(str(tmp_path / "project"), mode, *flags))
    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    assert [text for text in ("extension info", "extension debug") if text in output] == shown, output
    assert _records(result.stderr) == [], result.stderr  # Sphinx's handlers print them, never the root handler


def test_the_compilers_own_verbose_flag_means_debug_too():
    """Review N3: ``smart_mo_compile --verbose`` (or the snapshot's ``translation.verbose``) lowers the level."""
    result = _run("""
        import types
        import translations.smart_mo_compile as compiler
        compiler._parse_args = lambda: types.SimpleNamespace(verbose=True, is_translated=False, quiet=True,
                                                             language="en")
        assert compiler.main() == 0
        logging.getLogger("translations.smart_mo_compile").debug("stdlib debug")
        from sphinx.util import logging as sphinx_logging
        sphinx_logging.getLogger("translations.smart_mo_compile").debug("sphinx logger debug")
    """)
    assert result.returncode == 0, result.stderr
    assert [r["text"] for r in _records(result.stderr)] == ["stdlib debug", "sphinx logger debug"]


def test_a_foreign_root_handler_still_gets_the_project_levels_and_no_second_handler():
    """Review N4: something configured the root first; the project namespaces still log at INFO, printed once."""
    result = _run("""
        foreign = logging.StreamHandler(sys.stdout)
        logging.getLogger().addHandler(foreign)
        from common.process_logging import configure_process_logging
        configure_process_logging()
        configure_process_logging()
        assert logging.getLogger().handlers == [foreign], logging.getLogger().handlers
        logging.getLogger("search.probe").info("project info")
        logging.getLogger("watchfiles.main").info("third-party info")
    """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["project info"]
    assert result.stderr == ""
