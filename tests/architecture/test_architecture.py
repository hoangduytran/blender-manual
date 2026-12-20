"""Permanent architecture regression checks (architecture-technique-guidelines §17, owner 2026-12-19).

One walker parses every production module once (``tools/**``, ``build_files/**``,
``manual/conf.py``) without importing it; the checks read its records.

Import kinds:

``top``        an import executed when the module is imported (class bodies,
               ``try``/``if`` included; an annotation-only name still runs)
``function``   an import inside a function or lambda: a runtime dependency all the same
``dynamic``    ``importlib.import_module``/``__import__``/``setup_extension`` with a
               constant internal name, and conf.py's ``ManualExtension`` list
``type-only``  under ``if TYPE_CHECKING:``; reported, never part of the runtime graph

Checks (each fails the suite; each has a negative control that plants the
violation in a temporary tree):

a. Import cycles: every runtime edge between two modules of one cycle is in
   :data:`CYCLE_EDGES` (no new edge inside a cycle, no new module joining one,
   no kind gained); the runtime graph minus :data:`ALLOWED_FEEDBACK_EDGES` is
   acyclic and the top-level graph has no cycle at all; no import of a
   re-exported internal name; no computed dynamic import; no import of a
   module of an internal package that does not exist (a retired module
   imported again, even lazily).
b. Layers (§2): ``common`` imports nothing above it, ``translations`` never
   imports ``livehtml``, no module imports an orchestrator
   (:data:`ORCHESTRATORS`), production never imports test code (also through
   ``importlib``/``__import__`` with a constant name).
c. Private cross-module names (``_name`` imported or read through a module alias).
d. Durability and locking: every function that renames a file into place is
   catalogued in :data:`RENAMES` (the one rename catalogue: whether it syncs
   the directory itself, and why it is not ``common.durability.replace_file``);
   ``flock``/``lockf`` only in the lock owners and exceptions.
e. PO I/O (§15): Babel's ``read_po``/``write_po``/``PoFileParser`` and polib only in
   the owner and the recorded §15 exception.
f. Git: a Git command (``"git"``, a path ending in ``/git``, a string starting
   ``git ``, or a ``git_command``/``git_executable`` name heading an argument
   list) only in the Git owner and the recorded per-function exceptions.
g. Configuration (§16): every ``BF_*`` name in production is in the switch
   inventory (:data:`SWITCH_INVENTORY`) and not on its retired list
   (:data:`RETIRED_SWITCHES`).
h. Retired symbols: production code neither defines nor uses a name of
   :data:`RETIRED_SYMBOLS` again (identifiers, attributes, definitions,
   arguments, keywords, imported names, global/nonlocal, except-as and match
   captures, read through the AST, and identifier-shaped string constants
   outside docstrings: ``getattr``, ``__all__``, ``importlib`` keys). An entry
   ``module::pattern`` retires a generic name of that module only: its
   definition or use there, an import of it from there, or a read of it
   through that module elsewhere.
i. Logging (CP8 C5, owner 2026-12-20 03:06):
   - Only ``common.process_logging`` configures logging, apart from the recorded
     :data:`LOGGING_CONFIG_EXCEPTIONS`. Configuration is ``basicConfig``/``dictConfig``/``fileConfig`` and
     ``logging.disable``, called through the module or imported by name, and ``setLevel``/``addHandler``/
     ``removeHandler`` on a stdlib logger: ``logging.root``, a stdlib ``getLogger(...)`` call, or a plain name
     assigned one in the same module.
   - The module-level functions ``logging.debug/info/warning/warn/error/exception/critical/log(...)`` (through
     the module or imported by name) count as configuration, since they run ``basicConfig()`` when the root has no
     handler, and as obtaining a stdlib logger, the root (L3b review N1).
   - Not detectable here (reviews R2, L3b N2): a logger reached through an attribute (``self._log``), a parameter,
     a container or another function's return value; ``getattr``/``importlib`` access to ``logging``; direct edits
     of ``Logger.manager``, ``handlers`` lists or ``propagate``; ``logging.root`` used to log rather than to
     configure; ``logging.Logger("x")`` and ``logging.getLoggerClass()("x")``; ``sphinx.util.logging`` reached
     through ``from sphinx import util`` or ``import sphinx.util``; ``logging`` bound only by ``import
     logging.handlers`` (its calls are not seen); and, as a false positive, a parameter or local that shadows a name
     imported by ``from logging import info`` (LOG-CHK review N3). The runtime tests (tests/test_logging_setup.py)
     pin the behaviour; reviews cover the rest.
   - The project's logger namespaces (:data:`LOGGING_NAMESPACES_NAME`) are named once, in the owner, and equal the
     top-level packages and modules that the entry points import (plus ``__main__``), so that no project logger
     is left at the WARNING of third-party libraries.
   - Nothing configures logging at import time.
   - ``configure_process_logging`` and ``use_debug_level`` are named only at the process entry points of
     :data:`LOGGING_ENTRY_POINTS` (``<main>`` is a module's ``if __name__ == '__main__':`` block). Each entry calls
     ``configure_process_logging()`` as its first statement, apart from the Pool initializer entries, which only
     pass it as ``initializer=``.
   - Every module under tools/ with a ``__main__`` block is an entry point, a configuration exception, or a
     recorded :data:`LOGGING_MAIN_EXEMPTIONS` entry. ``multiprocessing.Process(target=...)`` targets are not
     discovered: they are recorded by hand (``_regex_worker``).
   - A module an exemption covers obtains no logger, stdlib or Sphinx (``sphinx.util.logging.getLogger``): the
     exemption holds only "while it obtains no logger" (review V5).
   - Code that runs inside Sphinx (the runtime import closure of ``conf``, its extensions included) obtains no
     stdlib logger: it uses ``sphinx.util.logging.getLogger``, so that Sphinx keeps its warnings, locations and
     ``-W`` (LR-1). Conversely, code outside that closure obtains no Sphinx logger: it runs in processes the owner
     configures, and under a live Sphinx application its records would reach Sphinx's ``-W`` stream (L3d review
     N1).

Every baseline and exception entry is an :class:`Entry`: owner, retirement
(the increment that removes it, or ``permanent: <condition>`` for a different
operation kept on purpose) and reason. Every collection fails when an entry no
longer matches (delete it), and :data:`CEILINGS` pins each collection's size,
so growth is a visible edit with a reason. Serialization
(``PickledPayloadKeyTests``, ``test_old_compiler_pickles``) and recovery (the
fault-injection tests) are checked where they live, not here.

Not detectable here (review): a ``getattr`` with a computed name; a rename
through a helper of another module; a Git command built at run time; a
``BF_*`` name built in an f-string; a logger or a logging configuration reached through a
computed name; a second name on a cycle edge that is not
a feedback edge (:data:`CYCLE_EDGES` is per pair; the feedback edges pin
their names); a qualified retired name read from a computed receiver, such as
``importlib.import_module("resources.sphinx_static_assets").configure``.

``python3 tests/architecture/test_architecture.py`` prints the measured state;
``docs/incremental-compiler-recovery/conductor/reviewer-pack/scripts/dependency-graph.py``
reports the graph (SCCs, elementary cycles, private uses) of any tree.
"""

from __future__ import annotations

import ast
from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[2]
TOP, FUNCTION, DYNAMIC, TYPE_ONLY = 'top', 'function', 'dynamic', 'type-only'
RUNTIME_KINDS = frozenset({TOP, FUNCTION, DYNAMIC})
TIME_LIMIT_SECONDS = 5.0
INCREMENTS = frozenset({'C3', 'C4', 'C5'})
PERMANENT = 'permanent: '
T = 'translations.'
# The documented switch inventory (§16): every name read in production is listed there.
SWITCH_INVENTORY = Path('docs/incremental-compiler-recovery/conductor/cp8-analysis/report-switches.md')
# A line of the inventory that starts with this lists retired switches: production must not read them,
# whatever else the inventory says about them (history).
RETIRED_SWITCHES = 'Retired switches (production must not read them):'


@dataclass(frozen=True)
class Entry:
    """Why a baseline or exception entry exists: its owner, its retirement and the reason."""

    owner: str
    retirement: str   # an increment of INCREMENTS, or PERMANENT + the condition under which it would go
    reason: str


# ---------------------------------------------------------------- a. cycles
_MIHR = 'MIHR renderer'
_COMPILER = 'compiler (receipt, pending, recovery)'
# (importer, imported) -> (kinds allowed, names imported (None: the module), entry). Removing every entry
# leaves the runtime graph acyclic
# (report-cycles-ab537aa5.md §4). Start: 35842e5f9.
# CP8 C5d retired the last one (pending_invalidations -> compiler_receipt is now a top-level downward edge).
ALLOWED_FEEDBACK_EDGES: dict[tuple[str, str], tuple[set[str], set[str | None], Entry]] = {}
# Every runtime edge between two modules of one cycle (SCC), with its kinds ('top+function': both).
# A new edge inside a cycle, a module joining one, or a kind gained (function -> top) fails.
# CP8 C5d dissolved the last cycle, the compiler knot (compiler_receipt <-> pending_invalidations): the
# pending-state model moved to compiler_receipt, its receipt fields to compiler_keys.ReceiptField.
CYCLE_EDGES: dict[tuple[str, str], tuple[str, Entry]] = {}
# (importer, module imported from, name): imports of a name the module only re-imports.
_FORWARD = Entry('importer', 'C5', 'import the name from its owner, then delete the re-export')
ALLOWED_FORWARDING = {
    (T + 'mihr_authoritative', 'ext.repeatable_builder', 'extract_repeatable_records'): _FORWARD,
}
# (module, argument as written): dynamic imports with a computed name, each external only.
ALLOWED_UNRESOLVED_DYNAMIC = {
    ('conf', 'module_name'): Entry('manual conf.py', PERMANENT + 'while conf probes optional extensions',
                                   'has_module() probes optional third-party Sphinx extensions'),
}

# ---------------------------------------------------------------- b. layers
# Composition roots and entry points: no module below them may import them.
ORCHESTRATORS = {'livehtml.watcher': {'launcher'}, 'launcher': set()}  # orchestrator -> importers allowed
# (importer, imported) -> entry.
# Empty since CP8 C5e-2 (the control protocol in common.serving_control, the patch builder in translations).
LAYER_BASELINE: dict[tuple[str, str], Entry] = {}
# Import heads that name test code: tests/** module names (harnesses are imported flat) and the package.
_TEST_PACKAGES = {'tests', 'conftest'}

# ---------------------------------------------------------------- c. private names
# (importer, owner module, name) -> entry. An entry is an accepted exception, not a permanent one (owner 13:25,
# C5j Option 1, "consolidate responsibilities, not names"): it names its justification, owning module and known
# consumers. It goes when a real consolidation removes the use; renaming the name public only to satisfy this
# check is not one (LN-4), and a new private use is not admitted by adding an entry here (see
# PRIVATE_BASELINE_DECIDED). The list: docs/incremental-compiler-recovery/conductor/cp8-closure/
# C5J-PRIVATE-API-EXCEPTIONS.md. An entry names its production consumers only; the tests and string patch targets
# (sitecustomize profilers) that also use these names are listed in that document's §4, checked before a retirement.
_ACCEPTED = 'accepted, not permanent (C5j Option 1): '
_SMC = T + 'smart_mo_compile'
_IC = 'incremental_compiler'


def _compiler_internal(justification: str, consumers: str) -> Entry:
    """A compiler internal the warm tier shares so its shards stay byte-identical to tier-4's (C5j §1)."""
    return Entry(_SMC, 'C5', f'{_ACCEPTED}{justification}; production consumers: {consumers}')


# The search package shares private helpers between sibling modules of one subsystem; each has one owner and
# no copy. They go when the responsibility moves (for example the resident index owning its worker count), not by
# renaming.
_SEARCH = Entry('search', 'C5', _ACCEPTED + 'a helper shared by sibling search modules, owned once (no copy); it '
                'goes when its responsibility moves, not by a rename')
# An existing exception accepted under the same principle (owner-proxy answer to review C5jb-S1): the MIHR
# authoritative check rebuilds a page's REPEAT records with the repeatable builder's own extraction context.
_MIHR_PRIVATE = Entry('ext.repeatable_builder', 'C5', _ACCEPTED + 'the extraction context of REPEAT records, owned by '
                      'the repeatable builder and reused so the check compares like with like; production consumers: '
                      'translations.mihr_authoritative (mihr_authoritative.py:318-323, the REPEAT check)')
PRIVATE_BASELINE = {
    ('ext.search_index_builder', 'search.index_builder', '_strip_tones'): _SEARCH,
    ('search.heading_cache', 'search.section_map', '_scan_rst'): _SEARCH,
    ('search.index_builder', _SMC, '_read_cache'): Entry(
        _SMC, 'C5', _ACCEPTED + 'search reads the compiler tier cache through the one validating reader (C5j §2 '
                    'row 14); production consumers: search.index_builder (build_compiled_index)'),
    ('search.index_searcher', 'search.index_builder', '_PRECOMPOSED'): _SEARCH,
    ('search.resident_index', 'search.index_builder', '_strip_tones'): _SEARCH,
    ('search.resident_index', 'search.index_loader', '_n_workers'): _SEARCH,
    # Group B (C5j §2 rows 4-12): the shard projection and publication of the tier-4 commit sequence.
    **{(T + _IC, _SMC, name): _compiler_internal(justification, consumers) for name, justification, consumers in (
        ('_index_messages_by_id', 'the {identity: message} projection of effective translations tier-4 builds',
         f'{_IC} (warm start, IncrementalCompiler.prime)'),
        ('_build_msgid_to_docs', 'document ownership from #: locations and included_sources, compared with the '
         'cached MSGID_TO_DOCS', f'{_IC} (changed-identity check)'),
        ('_build_doc_shard', "one document's sub-catalogue in tier-4's message order",
         f'{_IC} (shard rebuild and byte check)'),
        ('_serialize_catalog_to_bytes', 'the canonical MO bytes tier-4 writes', f'{_IC} (shard byte check)'),
        ('_hash_sub_catalog', 'the DOC_HASHES value (the alias of _hash_catalog, a profiling patch target)',
         f'{_IC} (DOC_HASHES update)'),
        ('_shard_target_path', 'the shard path geometry <shard_lc_dir>/<slug>.mo', f'{_IC} (shard target)'),
        ('_rst_path_for_slug', 'the source path of a shard slug (a live document)', f'{_IC} (orphan shard test)'),
        ('_write_shard_if_changed', 'the atomic, receipt-recorded shard replace that skips identical bytes '
         '(durable=True, sync_parent=False; the caller syncs each directory once)', f'{_IC} (shard publication)'),
        ('_existing_shard_slugs', 'the shard slugs on disk, checked against the cached DOC_HASHES keys',
         f'{_IC} (cache validation)'),
        # Group C (C5j §2 rows 13-14): the tier-cache schema.
        ('_partial_cache_inputs', 'the validation of the four cache indexes', f'{_IC} (cache validation)'),
        ('_read_cache', 'the one validating reader of the pickled tier cache (never raises)',
         f'{_IC} (warm start); search.index_builder has its own entry'),
    )},
    (T + 'mihr_authoritative', 'ext.repeatable_builder', '_build_context'): _MIHR_PRIVATE,
}
# The keys the owner accepted (13:25, C5j Option 1), written out on purpose: PRIVATE_BASELINE may only lose keys,
# so a new private use is not admitted by adding an entry, even in place of one that went (condition 3; CEILINGS
# bounds only the count). Delete a key here when its entry goes; adding one needs the owner's decision.
PRIVATE_BASELINE_DECIDED = frozenset({
    ('ext.search_index_builder', 'search.index_builder', '_strip_tones'),
    ('search.heading_cache', 'search.section_map', '_scan_rst'),
    ('search.index_builder', T + 'smart_mo_compile', '_read_cache'),
    ('search.index_searcher', 'search.index_builder', '_PRECOMPOSED'),
    ('search.resident_index', 'search.index_builder', '_strip_tones'),
    ('search.resident_index', 'search.index_loader', '_n_workers'),
    *((T + 'incremental_compiler', T + 'smart_mo_compile', name) for name in (
        '_index_messages_by_id', '_build_msgid_to_docs', '_build_doc_shard', '_serialize_catalog_to_bytes',
        '_hash_sub_catalog', '_shard_target_path', '_rst_path_for_slug', '_write_shard_if_changed',
        '_existing_shard_slugs', '_partial_cache_inputs', '_read_cache')),
    (T + 'mihr_authoritative', 'ext.repeatable_builder', '_build_context'),
})

# ---------------------------------------------------------------- d. durability and locking
# The owner of atomic replacement and of syncing: its functions are not catalogued.
DURABILITY_OWNER = 'common.durability'
# Calls that make a rename durable by syncing its directory (``fsync_path`` only with ``directory=True``;
# ``replace_file`` unless given ``durable=False`` or ``sync_parent=False``).
DIRECTORY_SYNCS = {'sync_directory', 'durable_json', 'atomic_json', 'write_po_atomic'}
# Keywords of ``replace_file`` that, given as ``False``, leave the rename unsynced (a rename to catalogue).
_UNSYNCED_REPLACE_KEYWORDS = {'durable', 'sync_parent'}
SYNCS_DIRECTORY, NOT_SYNCED_HERE = 'syncs its directory', 'directory not synced here'
# The one rename catalogue: ``module::Qualified.name`` -> (whether it syncs the renamed entry's directory
# itself, entry). Every function outside DURABILITY_OWNER that renames a file into place is listed.
_FIXTURE = Entry('reduced_manual', PERMANENT + 'fixture tooling', 'test-fixture preparation, outside the product')
_UPSTREAM = Entry('upstream maintenance', PERMANENT + 'upstream script', 'upstream maintenance script')
RENAMES = {
    # Durable here: renames and syncs the directory itself, as an operation replace_file cannot do.
    'common.po_catalog::write_po_atomic': (SYNCS_DIRECTORY, Entry(
        'common.po_catalog', PERMANENT + 'while dump_po writes by path',
        'dump_po (the one PO writer, §15) writes by path, so the temporary is a named file, not a stream')),
    'search.index_builder::write_index': (SYNCS_DIRECTORY, Entry(
        'search', PERMANENT + 'while the index is staged in an owned stage folder',
        'the temporary lives in an owned stage folder (OwnedScratch) whose abandoned stages the next write '
        'reclaims; CP8 C5g2 retired the concurrent publication (guarded_publish) that renamed it elsewhere')),
    T + 'incremental_compiler::DeferredCache.persist': (SYNCS_DIRECTORY, Entry(
        _COMPILER, PERMANENT + 'while the cache is published in two phases',
        'two-phase cache publication: every file staged before any rename, all renamed inside the render lock')),
    T + 'environment_git::EnvironmentGit._retire_legacy': (SYNCS_DIRECTORY, Entry(
        'environment_git', PERMANENT + 'a directory, not a file', 'a directory renamed aside (never deleted)')),
    T + 'mihr_repository::MihrRepository.initialize': (SYNCS_DIRECTORY, Entry(
        _MIHR, PERMANENT + 'a directory, not a file', 'a prepared repository directory renamed into place')),
    T + 'mihr_repository::MihrRepository.salvage': (SYNCS_DIRECTORY, Entry(
        _MIHR, PERMANENT + 'a directory, not a file', 'a damaged repository directory renamed aside (never deleted)')),
    'resources.images::atomic_copy': (NOT_SYNCED_HERE, Entry(
        'resources', PERMANENT + 'while every reuse re-verifies the copy',
        'shutil.copy2 by path (metadata kept); data synced, directory not: every reuse re-verifies the copy '
        '(prepared_tree.sync_shared, _verify_shared_files), so a lost rename is copied again')),
    'resources.images::set_link': (NOT_SYNCED_HERE, Entry(
        'resources', PERMANENT + 'a symbolic link', 'a link to the shared folder; the manifest written after it is '
                                                    'durable')),
    # Deliberately not durable: regenerated or verified on use.
    'search.heading_cache::cached_sections': (NOT_SYNCED_HERE, Entry(
        'search', PERMANENT + 'a verified cache', 'section-range cache; an unreadable cache is discarded and each '
                                                  'record is verified against its RST signature')),
    'common.build_config::MultiLanguageBuildConfig.to_json': (NOT_SYNCED_HERE, Entry(
        'common.build_config', PERMANENT + 'a regenerated snapshot',
        'configuration snapshot, rewritten by every invocation before its children read it')),
    'ext.repeatable_builder::_write_text_atomic': (NOT_SYNCED_HERE, Entry(
        'ext.repeatable_builder', PERMANENT + 'a regenerated report',
        'REPEAT QA report, rewritten with the catalogue (one Sphinx build per outdir)')),
    # Tools outside LiveHTML and the managed build.
    **{'reduced_manual.fixture::' + name: (NOT_SYNCED_HERE, _FIXTURE) for name in (
        'copy_if_changed', '_sync_implementation', 'write_source_inventory', '_sync_sources', '_write_manifest')},
    'utils_maintenance.image_optimize::exec': (NOT_SYNCED_HERE, _UPSTREAM),
    'utils_maintenance.update_screenshots::move_old_to_preview': (NOT_SYNCED_HERE, _UPSTREAM),
}
# Functions (``module::Qualified.name``) that call flock/lockf.
LOCKS = {
    'resources.prepared_tree::lock': Entry('resources.prepared_tree', PERMANENT + 'the owner',
                                           'the prepared-tree lock (one owner per shared tree)'),
    T + 'pending_invalidations::render_lock': Entry(_COMPILER, PERMANENT + 'the owner', 'the language render lock'),
    T + 'smart_mo_compile::_main_shard': Entry(_COMPILER, PERMANENT + 'the owner',
                                               'the language lock render_lock also takes'),
    'search.heading_cache::cached_sections': Entry('search', PERMANENT + 'the owner', 'the section-cache lock'),
    T + 'private_git::timed_flock': Entry('translations.private_git', PERMANENT + 'the owner',
                                          'the private repository lock (private_git owns the lock order)'),
    'common.scratch::OwnedScratch.__init__': Entry(
        'common.scratch', PERMANENT + 'the owner', 'the owner lock of a temporary folder, held for its life (C5 L3)'),
    'common.scratch::discard_abandoned_scratch': Entry(
        'common.scratch', PERMANENT + 'the owner', 'nonblocking probe of a folder owner lock before removal'),
}

# ---------------------------------------------------------------- e. PO I/O
PO_IO_NAMES = {'read_po', 'write_po', 'PoFileParser'}
PO_IO_OWNERS = {
    'common.po_catalog': Entry('common.po_catalog', PERMANENT + 'the owner (§15)',
                               'the one complete-catalogue reader and writer (load_po/dump_po; serialized bytes)'),
    T + 'po_delta': Entry('translations.po_delta', PERMANENT + 'the §15 recorded exception (Hoang 2026-12-18)',
                          'duplicate detection and bounded record parsing (test_po_io.py)'),
}

# ---------------------------------------------------------------- f. Git
GIT_OWNER = T + 'git_commands'   # the one Git command runner of the private repositories
_USER_GIT = Entry('make update', PERMANENT + 'Git of the user checkout',
                  'make update / checkout_locale: Git of the user checkout, user-chosen --git-command')
# ``module::Qualified.name`` (``<module>`` for module level) -> entry.
GIT_EXCEPTIONS = {
    **{'build_files.utils.make_update::' + name: _USER_GIT for name in (
        'parse_arguments', 'run_git', 'get_manual_git_root', 'git_update_skip', 'use_upstream_workflow',
        'work_tree_update_upstream_workflow')},
    **{'build_files.utils.make_utils::' + name: _USER_GIT for name in (
        'git_branch', 'git_local_branch_exists', 'git_remote_branch_exists')},
    **{'build_files.utils.checkout_locale::' + name: _USER_GIT for name in (
        'parse_arguments', 'run_git', 'get_manual_git_root', 'sparse_checkout_enabled')},
    **{T + 'update_po::' + name: Entry('translations.update_po', PERMANENT + 'Git of the user checkout',
                                       'sphinx-intl update helper: Git of the user checkout, not a private repository')
       for name in ('run_git', 'main')},
    'reduced_manual.fixture::_commit': Entry('reduced_manual', PERMANENT + 'fixture tooling',
                                             'test-fixture tooling: commits the fixture repository'),
}
_GIT_ARGV_NAME = re.compile(r'git_?(command|executable)', re.IGNORECASE)
_GIT_STRING = re.compile(r'git(\s.*)?|.*/git', re.DOTALL)

_BF_NAME = re.compile(r'BF_[A-Z0-9_]+')
_DOCUMENTED_BF = re.compile(r'\b(BF_[A-Z0-9_]*?)(?:\{([A-Z0-9_,]+)\}([A-Z0-9_]*)|(?![A-Z0-9_{]))')

# ---------------------------------------------------------------- h. retired symbols
# Names (full-match patterns) production code must not define or use again (skill code-retirement). A
# string constant counts only when it is a Python identifier outside a docstring (getattr, __all__,
# importlib keys): the hyphenated pill class values ("i18n-en-hint") are still the browser's live classes
# (theme CSS, client JS), and prose in docstrings and comments keeps the history. Server-side pill markup
# is checked on the output by the MIHR tests. The switches have their own list (check g).
# A key ``module::pattern`` retires a generic name of one module only: the module must not define or use it
# again, and no module may import it from there or read it through that module (alias, dotted path, getattr).
_RETIRED = PERMANENT + 'retired: never defined or used again'
_NO_PIN_DELETION = ('CP8 C5 L1: the count-based pin deletion (EnvironmentGit.retain keep, _retire_pins); '
                    'startup maintenance keeps every pin and packs refs')
_SERVER_PILLS = 'CP8 C4p-3 (4f1512040): the server-side reading-hint mechanisms; the browser draws the pills'
_PARAGRAPH_TABLE = 'CP8 C3f (owner 01:23): the paragraph table; markers are the only MIHR element locator'
_PO_SNAPSHOT_RETIRED = ('CP8 C5 L4: the <lang>.po.snapshot catalogue copy and its writers, reader and fields; '
                        'retire_po_snapshot only removes copies an earlier build left')
_DEBUG_LOG_SHIM = ('CP8 C5 logging L3c: the debug_log shim; the module logs through _logger at the level each '
                   'message needs, under common.process_logging')
_PKZ_RETIRED = ('CP8 C5 L5 (32710d5d2; owner 2026-12-20 02:03 §3): the REPEAT PKZ package has no writer or '
                'reader; REPEAT records are JSON in the MIHR environment commits')
RETIRED_SYMBOLS = {
    'gains_reading_hint': Entry(_MIHR, _RETIRED, _SERVER_PILLS + ' (the MIHR reading-hint gate)'),
    r'PILL_(?:\w+_)?CSS_CLASS': Entry('common.constants', _RETIRED, _SERVER_PILLS + ' (server pill class names, '
                                                                                 'PILL_CSS_CLASS included)'),
    'i18n_en_hint': Entry('ext.repeatable_builder', _RETIRED, _SERVER_PILLS + ' (legacy pill node; R23-1, '
                                                                            'env_version 6)'),
    'i18n_native_hint': Entry('ext.repeatable_builder', _RETIRED, _SERVER_PILLS + ' (legacy pill node; R23-1, '
                                                                                'env_version 6)'),
    'is_reading_hints_document': Entry('ext.repeatable_json', _RETIRED,
                                       'CP8 C4p-2b-2 (580345c7f) F4: no production caller left'),
    'mark_seed_discarded': Entry(T + 'render_acknowledgement', _RETIRED,
                                 'CP8 C4p-4c: replaced by stop_if_seed_discarded and the fresh native build'),
    'UNBUILT_OUTPUT_FILES': Entry('incremental_build.warm_start', _RETIRED,
                                  'CP8 C4p-2b-3 (5324400b4): client documents publish only into existing outputs'),
    '_install_reading_hints': Entry(T + 'prewarmed_sphinx', _RETIRED, _SERVER_PILLS + ' (prewarmed hint setup)'),
    'message_reading_hint': Entry('ext.repeatable_extract', _RETIRED, _SERVER_PILLS + ' (per-message hint)'),
    'is_reading_label': Entry('ext.repeatable_extract', _RETIRED, _SERVER_PILLS + ' (label test of the hint)'),
    **{name: Entry('ext.reading_hint_metadata', _RETIRED, _SERVER_PILLS + ' (the retired hint metadata module)')
       for name in ('reset_navigation_cache', 'ReadingHintTranslator', 'ReadingHintAttr', 'ReadingHintSide')},
    # Qualified: ``configure`` is a generic name (logging, Sphinx APIs); only this module's is retired.
    'resources.sphinx_static_assets::configure': Entry(
        'resources.sphinx_static_assets', _RETIRED,
        'CP8 C5b: re-parsed the launcher command line inside resources (cycle edge C10); callers pass the '
        'configuration they resolved, derived for the scratch root by MultiLanguageBuildConfig.derive'),
    # CP8 C5 L4 (owner 2026-12-20 02:03 §3; review of L4, S2): the full catalogue copy <lang>.po.snapshot is
    # retired; the touch fallback reads the shards on disk.
    **{name: Entry(T + 'smart_mo_compile', _RETIRED, _PO_SNAPSHOT_RETIRED) for name in (
        '_write_po_snapshot', '_publish_po_snapshot', '_touch_rsts_for_snapshot_diff', '_changed_msgids_vs_snapshot',
        '_msgid_to_translation', 'catalogue_in_git')},
    # Generic: retired as the translation record's field only (MultiLanguageBuildConfig.snapshot_path is live).
    'common.build_config::SNAPSHOT_PATH': Entry('common.build_config', _RETIRED, _PO_SNAPSHOT_RETIRED),
    # CP8 C5 L5 (owner 2026-12-20 02:03 §3, "no PKZ"): the REPEAT records package (repeatable.pkl.gz and its
    # fingerprint) was retired in 32710d5d2; REPEAT records are JSON in the MIHR environment commits.
    **{name: Entry(owner, _RETIRED, _PKZ_RETIRED) for name, owner in (
        ('PickleEnvelopeKey', 'common.constants'),
        ('REPEATABLE_PICKLE_FILENAME', 'common.constants'),
        ('REPEATABLE_FINGERPRINT_FILENAME', 'common.constants'),
        ('CONF_REPEATABLE_PICKLE_FILENAME', 'common.constants'),
        ('REPEATABLE_SCHEMA_VERSION', 'common.constants'),
        ('repeatable_pickle_filename', 'manual/conf.py and common.build_config'),
    )},
    # Generic names: retired in their former module only. write_gzip_pickle is a plausible future helper name
    # (search writes gzip pickles), so it is retired in its former module (32710d5d2^:
    # build_files/extensions/_doctree_extract.py:101; review of L5, N3).
    'ext._doctree_extract::write_gzip_pickle': Entry('ext._doctree_extract', _RETIRED, _PKZ_RETIRED),
    'ext.repeatable_extract::build_envelope': Entry('ext.repeatable_extract', _RETIRED, _PKZ_RETIRED),
    **{f'ext.repeatable_builder::{name}': Entry('ext.repeatable_builder', _RETIRED, _PKZ_RETIRED)
       for name in ('_records_fingerprint', '_fingerprint_path', '_artifacts_match', '_write_fingerprint')},
    # CP8 C5 L1 (RET-1, owner 2026-12-19 23:25 and 2026-12-20 02:03): pin refs are never deleted by count.
    **{name: Entry(T + 'environment_git', _RETIRED, _NO_PIN_DELETION)
       for name in ('_retire_pins', 'RETAINED_PINS', 'PINS_DROPPED')},
    # Qualified: ``keep`` is generic; the retention count parameter of this module is retired.
    T + 'environment_git::keep': Entry(T + 'environment_git', _RETIRED, _NO_PIN_DELETION + ' (the keep parameter)'),
    **{name: Entry(T + owner, _RETIRED, _PARAGRAPH_TABLE + f' ({what})') for name, owner, what in (
        ('native_occurrences', 'mihr_multi_occurrences', 'the paragraph-table locator'),
        ('_native_positions', 'mihr_multi_occurrences', 'its <p> scan of the page'),
        ('render_paragraph', 'mihr_paragraph_group', 'its lone-node partial render'),
        ('is_plain_paragraph', 'mihr_paragraph_group', 'its eligibility rule'),
        ('PARAGRAPH_PARENTS', 'mihr_paragraph_group', 'its standalone-paragraph parents'),
        ('_plain_parent', 'mihr_paragraph_group', 'its parent test'),
    )},
    **{name: Entry('common.constants', _RETIRED, _PARAGRAPH_TABLE + f' ({what})') for name, what in (
        ('ENV_MIHR_MARKERS', 'the BF_LIVEHTML_MIHR_MARKERS switch; BF_LIVEHTML_MIHR is the only MIHR control'),
        ('MAX_MIHR_DOCUMENTS_MARKERS', 'the duplicate document limit; MAX_MIHR_DOCUMENTS is the one limit'),
        ('mihr_document_limit', 'the switch-dependent limit; MAX_MIHR_DOCUMENTS is the one limit'),
    )},
    # CP8 C5 logging L3c (owner 2026-12-20 03:06: no debug_log copied from find-replace; review LOG-1): the
    # debug_log shims, which logged every message at DEBUG on an unconfigured logger. Qualified: debug_log is a
    # generic name; serve_docs's own is retired with logging L3e.
    **{f'{module}::debug_log': Entry(module, _RETIRED, _DEBUG_LOG_SHIM) for module in (
        'search.index_builder', 'search.index_loader', 'search.po_watcher', T + 'po_shortcuts')},
    # CP8 C5e-1: the verified-HTML-write recorder moved below both users as the public record_page_writes.
    '_record_page_writes': Entry('ext.i18n_shards', _RETIRED,
                                 'CP8 C5e-1: incremental_build.document_removals.record_page_writes (cycle edge C6)'),
    # Auditor R71-1: one owner of the process-id parse; serve_docs's own copy is retired.
    'serve_docs::_process_id': Entry('serve_docs', _RETIRED, 'CP8 C5e-1 (R71-1): common.scratch.parse_process_id'),
    # CP8 C5 L3c-3: the theme refresh's stage prefix, now the stage of every shared_assets copy.
    'SHARED_THEME_STAGE_PREFIX': Entry('ext.shared_assets', _RETIRED,
                                       'CP8 C5 L3c-3: SHARED_ASSETS_STAGE_PREFIX (theme, seed and override stages)'),
    # CP8 C5 logging L3e: serve_docs's shim, the last one, is gone, so the name is retired everywhere: a debug_log
    # shim is not copied into any production module again (owner 03:06).
    'debug_log': Entry('serve_docs', _RETIRED, 'CP8 C5 logging L3e: the last debug_log shim (serve_docs); every '
                       'module logs through its own logger under common.process_logging'),
    # CP8 C5h: one stage-and-publish mechanism, common.durability.stage_file / publish_staged. Qualified: the
    # names are generic.
    **{f'{T}{module}::{name}': Entry(T + module, _RETIRED, f'CP8 C5h: common.durability.{owner}') for module, name, owner in (
        ('mihr_english', '_stage', 'stage_file'), ('mihr_english', '_replace', 'publish_staged'),
        ('mihr_english', '_stat', 'previous_version'), ('mihr_multi_render', '_publish', 'publish_staged'),
        ('mihr_multi_render', '_sync', 'stage_file'))},
    # Review of C5h, N1: the one permission mask is the durability owner's (common cannot import translations).
    T + 'mihr_keys::PERMISSION_BITS': Entry(T + 'mihr_keys', _RETIRED, 'CP8 C5h: common.durability.PERMISSION_BITS'),
    # CP8 C5e-2: the control-socket client moved below both of its users; the server module keeps only the server.
    'livehtml.serving::serving_call': Entry('livehtml.serving', _RETIRED, 'CP8 C5e-2: common.serving_control.serving_call'),
    # CP8 D-1 (review D1-1): the mtime reuse of sphinx.mo hid a changed fuzzy setting; the interface catalogue is
    # compiled on every call and replaced only when its bytes change.
    '_source_changed_ns': Entry(T + 'sphinx_ui', _RETIRED,
                                'CP8 D-1: mtime reuse of sphinx.mo retired; always compile, replace on byte change'),
    # CP8 C5c (M4-a): the managed mode is resolved once by common.build_config.ManagedBuildOptions; the stage
    # aliases of BF_MANAGED_BUILD and the partition switch are retired (their names are on check g's list too).
    # Qualified: SHARED_STAGE* are also Sphinx tag members (translations.sphinx_ui), one_shot is generic.
    **{f'common.build_config::{name}': Entry('common.build_config', _RETIRED, 'CP8 C5c: BF_MANAGED_BUILD alone '
                                             'selects the managed producer (ManagedBuildOptions.managed)')
       for name in ('SHARED_STAGE5D', 'SHARED_STAGE6', 'one_shot')},
    'ENV_MIHR_PARTITION': Entry('common.constants', _RETIRED, 'CP8 C5c: the per-document fallback is mandatory '
                                '(decision 3); mihr_multi_render.partition_possible keeps its structural terms'),
    'livehtml.watcher::DESTRUCTIVE_SERVER_OPTIONS': Entry(
        'livehtml.watcher', _RETIRED, 'CP8 C5c: common.build_config.DESTRUCTIVE_SERVER_OPTIONS, checked by '
        'ManagedBuildOptions.validate'),
    # CP8 C5c (M4-b): synchronized Find, live DOM updates, incremental compiler recovery and the warm renderers
    # are part of BF_LIVEHTML_MIHR; C5g2 retired the warm-native single-document writer and the background Find
    # (their switch names are on check g's list too). Unqualified where the name is unique; the deleted modules
    # (livehtml.maintenance, translations.sidebar_cache) cannot be qualified owners, so their classes are not.
    **{name: Entry('common.constants', _RETIRED, 'CP8 C5c: part of BF_LIVEHTML_MIHR (ENV_LIVEHTML_MIHR)')
       for name in ('ENV_MIHR_SYNC_FIND', 'ENV_MIHR_DOM', 'ENV_INCREMENTAL_RECOVERY')},
    **{name: Entry('livehtml.watcher', _RETIRED, 'CP8 C5g2: the background Find; search publishes in the '
                                                 'foreground batch, under the render lock')
       for name in ('SearchMaintenance', 'ActivePublication', 'poll_maintenance', 'background_search',
                    'MAINTENANCE_POLL_SECONDS', 'guarded_publish')},
    'SidebarCache': Entry(T + 'prewarmed_sphinx', _RETIRED, 'CP8 C5g2: the per-page navigation cache of the '
                                                            'retired warm-native writer'),
    **{f'{T}prewarmed_sphinx::{name}': Entry(T + 'prewarmed_sphinx', _RETIRED, 'CP8 C5g2: the warm-native '
                                             'single-document writer; a separate native process renders instead')
       for name in ('_environment_snapshot', '_atomic_target_page', '_TARGET_PAGE_PROOF')},
    **{f'common.build_config::{name}': Entry('common.build_config', _RETIRED, 'CP8 C5c: BF_LIVEHTML_MIHR alone '
                                             'selects the warm lane (ManagedBuildOptions.mihr)')
       for name in ('LIVEHTML_FAST', 'LIVEHTML_BACKGROUND_SEARCH')},
    # Qualified: fast is generic elsewhere.
    'livehtml.watcher::fast': Entry('livehtml.watcher', _RETIRED, 'CP8 C5c: the warm lane is MIHR (mihr)'),
    # CP8 D-2 (review D2-7): one owner of the Find time bound, search.index_searcher.REGEX_TIMEOUT_SECONDS.
    'search.resident_index::_REGEX_TIMEOUT': Entry('search.resident_index', _RETIRED,
                                                   'CP8 D-2: search.index_searcher.REGEX_TIMEOUT_SECONDS'),
    # CP8 C5d: the pending-state model moved to compiler_receipt (schema, validation, every transition) and its
    # receipt fields to compiler_keys.ReceiptField; nothing of it may come back to pending_invalidations.
    **{f'{T}pending_invalidations::{name}': Entry(T + 'pending_invalidations', _RETIRED, f'CP8 C5d: {owner}')
       for name, owner in (
           ('FIELD', 'compiler_keys.ReceiptField.INVALIDATION_STATE'),
           ('FRAGMENT_BASE', 'compiler_keys.ReceiptField.MIHR_FRAGMENT_BASE'),
           ('VERSION', 'compiler_receipt.PENDING_SCHEMA'), ('empty_state', 'compiler_receipt.empty_pending_state'),
           ('validate', 'compiler_receipt.validate_pending'), ('load', 'compiler_receipt.load_pending'),
           ('prepare', 'compiler_receipt.prepare_pending'), ('complete', 'compiler_receipt.complete_pending'),
           ('_ticket_current', 'compiler_receipt.acknowledge_pending'),
           ('_pin_covers', 'compiler_receipt.acknowledge_pending'),
           ('_integer', 'compiler_receipt (private to the pending-state model)'),
           ('_docs', 'compiler_receipt (private to the pending-state model)'),
           ('_slug', 'compiler_receipt (private: one rule over safe_slug)'),
           ('_SLUG_SEPARATOR', 'compiler_receipt.safe_slug'),
           ('_UNSAFE_SLUG_CHARACTERS', 'compiler_receipt.safe_slug'),
           ('_UNSAFE_SLUG_SEGMENTS', 'compiler_receipt.safe_slug'))},
    # CP8 C5j Group A (owner 13:25, condition 4): the forwarders over common.semantic_identity; callers use the
    # owner. Qualified: retired in smart_mo_compile only.
    **{f'{T}smart_mo_compile::{name}': Entry(T + 'smart_mo_compile', _RETIRED, f'CP8 C5j Group A: {owner}')
       for name, owner in (('_msgid_of', 'common.semantic_identity.message_key'),
                           ('_msgstr_of', 'common.semantic_identity.message_value'),
                           ('_is_effective_translation', 'common.semantic_identity.effective_translation'))},
    # CP8 C5i-g: the one-letter module alias of EnglishStage; the module names the vocabulary itself.
    f'{T}mihr_english::S': Entry(T + 'mihr_english', _RETIRED, 'CP8 C5i-g: translations.mihr_keys.EnglishStage'),
}
_QUALIFIER = '::'
_RETIRED_SYMBOL = re.compile('|'.join(f'(?:{pattern})' for pattern in RETIRED_SYMBOLS if _QUALIFIER not in pattern))


def _retired_by_module(symbols: Collection[str]) -> dict[str, list[re.Pattern]]:
    """The qualified entries of *symbols*: owner module -> its retired name patterns."""
    found = defaultdict(list)
    for owner, _, pattern in (key.partition(_QUALIFIER) for key in symbols if _QUALIFIER in key):
        found[owner].append(re.compile(pattern))
    return dict(found)


_RETIRED_IN_MODULE = _retired_by_module(RETIRED_SYMBOLS)
# A floor, not a ceiling (auditor R37-1): retired symbols only accumulate. Shrinking RETIRED_SYMBOLS means
# allowing a retired name back, which needs the owner's approval (raise the floor when an entry is added).
RETIRED_SYMBOLS_FLOOR = 105

# ---------------------------------------------------------------- i. logging
LOGGING_OWNER = 'common.process_logging'
LOGGING_CONFIGURE = 'configure_process_logging'
LOGGING_DEBUG = 'use_debug_level'   # an entry point's own --verbose; named only at entry points, after the call
LOGGING_NAMESPACES_NAME = 'PROJECT_LOGGER_NAMESPACES'
_ENTRY_SCRIPT = '__main__'
_SPHINX_SIDE_HEADS = {'ext', 'conf'}   # extensions and conf log through sphinx.util.logging (LR-1)
MAIN_BLOCK = '<main>'   # the module's ``if __name__ == '__main__':`` block
_LOGGING_CONFIG_CALLS = {'basicConfig', 'dictConfig', 'fileConfig'}
_LOGGING_MODULE_CALLS = _LOGGING_CONFIG_CALLS | {'disable'}   # module functions of logging / logging.config
# logging's module-level level functions: they log through the root logger and run basicConfig() when it has no
# handler, so each is a configuration and obtains a logger (L3b review N1).
_LOGGING_ROOT_CALLS = {'debug', 'info', 'warning', 'warn', 'error', 'exception', 'critical', 'log'}
_ROOT_LOGGER_CHANGES = {'addHandler', 'removeHandler', 'setLevel'}   # on any stdlib logger
_SPHINX_LOGGING = 'sphinx.util.logging'   # Sphinx's logging module: its getLogger obtains a logger too
_SPHINX_UTIL = _SPHINX_LOGGING.rpartition('.')[0]

_PROCESS = PERMANENT + 'while this function starts a process'
_TOOLS = 'tools/'
# module::function -> entry: the process entry points that configure logging. Each calls configure_process_logging
# as its first statement, apart from the initializer entries, which only pass it as ``initializer=``.
LOGGING_ENTRY_POINTS = {
    'launcher::main': Entry('launcher', _PROCESS, 'the launcher process; it also hosts livehtml.watcher.run_live'),
    'serve_docs::main': Entry('serve_docs', _PROCESS, 'the LiveHTML server process'),
    T + 'smart_mo_compile::main': Entry(T + 'smart_mo_compile', _PROCESS, 'the compiler process'),
    'search.index_builder::_main': Entry('search.index_builder', _PROCESS, 'the search index builder process'),
    T + 'prewarmed_sphinx::' + MAIN_BLOCK: Entry(T + 'prewarmed_sphinx', _PROCESS,
                                                 'the prewarmed renderer worker, before any Sphinx object'),
    'search.index_searcher::get_pool': Entry('search.index_searcher', _PROCESS,
                                             'the Pool initializer: the entry of each search worker process'),
    'search.resident_index::_regex_worker': Entry('search.resident_index', _PROCESS,
                                                  'the target of the spawned regex worker process'),
    'resources.sphinx_static_assets::main': Entry('resources.sphinx_static_assets', _PROCESS,
                                                  'the static-asset CLI and its --worker process, before any '
                                                  'Sphinx object'),
    'resources.prepared_tree::main': Entry('resources.prepared_tree', _PROCESS, 'the prepared-tree CLI'),
    T + 'update_po::' + MAIN_BLOCK: Entry(T + 'update_po', _PROCESS, 'the PO update CLI (make update_po)'),
    T + 'po_shortcuts::' + MAIN_BLOCK: Entry(T + 'po_shortcuts', _PROCESS, 'the PO shortcut rewrite CLI'),
}
_INITIALIZER_ENTRIES = {'search.index_searcher::get_pool'}   # pass it as initializer=, never call it
# Module, or package prefix, under tools/ -> entry: a ``__main__`` module that does not configure logging.
_UPSTREAM_CLI = ('an upstream Blender Manual developer utility, outside the build programme: it prints its report '
                 'and obtains no project logger; configure it if it ever logs')
LOGGING_MAIN_EXEMPTIONS = {
    'check_source': Entry('check_source', PERMANENT + 'while it obtains no logger', _UPSTREAM_CLI),
    'utils_ide': Entry('utils_ide', PERMANENT + 'while it obtains no logger', _UPSTREAM_CLI),
    'utils_maintenance': Entry('utils_maintenance', PERMANENT + 'while it obtains no logger', _UPSTREAM_CLI),
    T + 'report_translation_progress': Entry(
        T + 'report_translation_progress', PERMANENT + 'while it obtains no logger',
        'the upstream translation-progress report (make report_po): its output is the stdout report'),
    'reduced_manual.fixture': Entry(
        'reduced_manual.fixture', PERMANENT + 'while it obtains no logger',
        'the Reduced Manual fixture CLI (tests only): it prints JSON reports; reduced_manual is no project '
        'logger namespace'),
}
# module::function -> entry: logging configured outside the owner. Empty since C5 logging L3c: the two developer
# CLIs (update_po, po_shortcuts) call configure_process_logging (LOGGING_ENTRY_POINTS).
LOGGING_CONFIG_EXCEPTIONS: dict[str, Entry] = {}

# The size of each collection: lower it when an entry goes; raising it needs a reason in the same change.
CEILINGS = {
    'ALLOWED_FEEDBACK_EDGES': 0, 'CYCLE_EDGES': 0, 'ALLOWED_FORWARDING': 1, 'ALLOWED_UNRESOLVED_DYNAMIC': 1,
    'LAYER_BASELINE': 0, 'PRIVATE_BASELINE': 18, 'RENAMES': 18, 'LOCKS': 7, 'PO_IO_OWNERS': 2,
    'GIT_EXCEPTIONS': 16, 'LOGGING_ENTRY_POINTS': 11, 'LOGGING_MAIN_EXEMPTIONS': 5,
    'LOGGING_CONFIG_EXCEPTIONS': 0,
}


@dataclass(frozen=True)
class Edge:
    """One imported name (or module) resolved to an internal module."""

    src: str
    dst: str
    kind: str
    line: int
    symbol: str | None


@dataclass(frozen=True)
class Import:
    """One import as written, internal or external (for the PO and test-code checks)."""

    src: str
    dotted: str
    names: tuple[str, ...]
    line: int


@dataclass
class Graph:
    """The parsed production tree: modules, resolved edges and the raw records the checks read."""

    root: Path
    modules: dict[str, Path]
    trees: dict[str, ast.Module] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)
    imports: list[Import] = field(default_factory=list)
    unresolved_dynamic: list[tuple[str, str, int]] = field(default_factory=list)
    defined: dict[str, set[str]] = field(default_factory=dict)
    # Every node of each module in ``ast.walk`` order, and the ids of its docstring constants: one walk per
    # module per run, read by every check instead of walking the tree again (R66-1).
    nodes: dict[str, list[ast.AST]] = field(default_factory=dict)
    docstrings: dict[str, set[int]] = field(default_factory=dict)
    reads: list[tuple[str, int, str, str]] | None = None   # module_reads, computed on first use

    def pairs(self, kinds: Collection[str] = RUNTIME_KINDS) -> dict[tuple[str, str], set[str]]:
        """Module edges of *kinds*, each with the kinds that make it."""
        out = defaultdict(set)
        for edge in self.edges:
            if edge.kind in kinds:
                out[(edge.src, edge.dst)].add(edge.kind)
        return out

    def where(self, src: str, dst: str) -> list[str]:
        """``file:line (kind, name)`` of each import from *src* to *dst*, for failure messages."""
        return [f'{self.modules[src].as_posix()}:{e.line} ({e.kind}{", " + e.symbol if e.symbol else ""})'
                for e in self.edges if e.src == src and e.dst == dst]


def module_name(rel: str) -> str | None:
    """The import name of a production file (extensions as ``ext.<name>``), or ``None``."""
    if rel.startswith('tools/'):
        name = rel[len('tools/'):-3].replace('/', '.')
    elif rel.startswith('build_files/extensions/'):
        name = 'ext.' + rel[len('build_files/extensions/'):-3].replace('/', '.')
    elif rel.startswith('build_files/'):
        name = 'build_files.' + rel[len('build_files/'):-3].replace('/', '.')
    elif rel == 'manual/conf.py':
        name = 'conf'
    else:
        return None
    return name[:-len('.__init__')] if name.endswith('.__init__') else name


def discover(root: Path) -> dict[str, Path]:
    """Every production module of *root*: name -> path relative to *root*."""
    modules = {}
    for top in ('tools', 'build_files'):
        for path in sorted((root / top).rglob('*.py')):
            name = module_name(path.relative_to(root).as_posix())
            if name:
                modules[name] = path.relative_to(root)
    if (root / 'manual/conf.py').is_file():
        modules['conf'] = Path('manual/conf.py')
    return modules


class _Resolver:
    """Maps an import as written to an internal module, or ``None`` (external)."""

    EXT_PACKAGE = 'build_files.extensions.'

    @classmethod
    def ext_spelling(cls, dotted: str) -> str:
        """*dotted* with the package spelling of an extension (``build_files.extensions.X``) as ``ext.X``."""
        return 'ext.' + dotted[len(cls.EXT_PACKAGE):] if dotted.startswith(cls.EXT_PACKAGE) else dotted

    def __init__(self, modules):
        self.modules = modules
        # Extensions are imported flat (sys.path holds build_files/extensions) or as build_files.extensions.X.
        self.flat_ext = {n[len('ext.'):].split('.')[0]: n for n in modules if n.startswith('ext.')}

    def __call__(self, current: str, dotted: str | None, level: int = 0) -> str | None:
        if level:
            parts = current.split('.')
            base = parts if self.modules[current].name == '__init__.py' else parts[:-1]
            base = base[:len(base) - (level - 1)] if level > 1 else base
            dotted = '.'.join(base + ([dotted] if dotted else []))
        if not dotted:
            return None
        dotted = self.ext_spelling(dotted)
        if dotted in self.modules:
            return dotted
        head = dotted.split('.')[0]
        if head in self.flat_ext:
            return self.flat_ext[head]
        parts = dotted.split('.')
        for i in range(len(parts) - 1, 0, -1):
            prefix = '.'.join(parts[:i])
            if prefix in self.modules:
                return prefix
        return None


def _is_type_checking(test: ast.expr) -> bool:
    return any(isinstance(n, ast.Name) and n.id == 'TYPE_CHECKING' or
               isinstance(n, ast.Attribute) and n.attr == 'TYPE_CHECKING' for n in ast.walk(test))


def _manual_extensions(root: Path) -> dict[str, str]:
    path = root / 'tools/common/constants.py'
    if not path.is_file():
        return {}
    for node in ast.parse(path.read_text(encoding='utf-8')).body:
        if isinstance(node, ast.ClassDef) and node.name == 'ManualExtension':
            return {s.targets[0].id: s.value.value for s in node.body
                    if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name)
                    and isinstance(s.value, ast.Constant) and isinstance(s.value.value, str)}
    return {}


def _top_level_names(tree: ast.Module) -> set[str]:
    """Names a module defines itself (an ``__all__`` facade counts as defining what it lists)."""
    names = set()

    def bind(target):
        if isinstance(target, ast.Name):
            names.add(target.id)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for element in target.elts:
                bind(element)

    def walk(body):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(node.name)
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    bind(target)
            elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
                bind(node.target)
            elif isinstance(node, (ast.If, ast.Try, ast.With)):
                walk(node.body)
                walk(getattr(node, 'orelse', []))
                for handler in getattr(node, 'handlers', []):
                    walk(handler.body)
    walk(tree.body)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == '__all__' for t in node.targets):
            names |= {c.value for c in ast.walk(node.value) if isinstance(c, ast.Constant)}
    return names


def build_graph(root: Path = ROOT) -> Graph:
    """Parse every production module of *root* once and record its imports."""
    graph = Graph(root, discover(root))
    resolve = _Resolver(graph.modules)
    extensions = _manual_extensions(root)

    for current, rel in graph.modules.items():
        source = (root / rel).read_text(encoding='utf-8')
        tree = graph.trees[current] = ast.parse(source, filename=str(rel))
        nodes = graph.nodes[current] = list(ast.walk(tree))
        graph.docstrings[current] = _docstrings(nodes)
        graph.defined[current] = _top_level_names(tree)

        def add(dst, kind, line, symbol=None):
            if dst is not None and dst != current:
                graph.edges.append(Edge(current, dst, kind, line, symbol))

        def extension_target(arg):
            match = re.fullmatch(r'ManualExtension\.(\w+)\.value', ast.unparse(arg))
            if match:
                return extensions.get(match.group(1))
            return arg.value if isinstance(arg, ast.Constant) and isinstance(arg.value, str) else None

        def visit(node, kind):
            for child in ast.iter_child_nodes(node):
                child_kind = FUNCTION if kind == TOP and isinstance(
                    child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) else kind
                if isinstance(child, ast.If) and _is_type_checking(child.test):
                    for statement in child.body:
                        visit(ast.Module(body=[statement], type_ignores=[]), TYPE_ONLY)
                    for statement in child.orelse:
                        visit(ast.Module(body=[statement], type_ignores=[]), kind)
                    continue
                if isinstance(child, ast.Import):
                    for alias in child.names:
                        graph.imports.append(Import(current, alias.name, (), child.lineno))
                        add(resolve(current, alias.name), kind, child.lineno)
                elif isinstance(child, ast.ImportFrom):
                    graph.imports.append(Import(current, '.' * child.level + (child.module or ''),
                                                tuple(a.name for a in child.names), child.lineno))
                    base = resolve(current, child.module, child.level)
                    for alias in child.names:
                        dotted = f'{child.module}.{alias.name}' if child.module else alias.name
                        sub = resolve(current, dotted, child.level)
                        if sub and sub != base and sub.endswith('.' + alias.name):
                            add(sub, kind, child.lineno)  # from package import submodule
                        else:
                            add(base, kind, child.lineno, alias.name)
                elif isinstance(child, ast.Call):
                    func = ast.unparse(child.func)
                    dynamic_kind = TYPE_ONLY if kind == TYPE_ONLY else DYNAMIC
                    if func in ('importlib.import_module', 'import_module', '__import__') and child.args:
                        arg = child.args[0]
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                            graph.imports.append(Import(current, arg.value, (), child.lineno))
                            add(resolve(current, arg.value), dynamic_kind, child.lineno)
                        else:
                            graph.unresolved_dynamic.append((current, ast.unparse(arg), child.lineno))
                    elif func.endswith('.setup_extension') and child.args:
                        add(resolve(current, extension_target(child.args[0]) or ''), dynamic_kind, child.lineno)
                visit(child, child_kind)

        visit(tree, TOP)
        if current == 'conf':  # Sphinx loads conf.extensions by name
            for match in re.finditer(r'ManualExtension\.(\w+)\.value', source):
                name = extensions.get(match.group(1))
                if name:
                    add(resolve(current, name), DYNAMIC, source.count('\n', 0, match.start()) + 1)
    return graph


def strongly_connected(pairs) -> list[list[str]]:
    """Components of more than one module (iterative Tarjan), each sorted."""
    adjacency = defaultdict(set)
    for a, b in pairs:
        adjacency[a].add(b)
    index, low, on_stack, stack, components = {}, {}, set(), [], []
    for start in sorted({n for p in pairs for n in p}):
        if start in index:
            continue
        index[start] = low[start] = len(index)
        stack.append(start)
        on_stack.add(start)
        work = [(start, iter(sorted(adjacency[start])))]
        while work:
            node, children = work[-1]
            for child in children:
                if child not in index:
                    index[child] = low[child] = len(index)
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(sorted(adjacency[child]))))
                    break
                if child in on_stack:
                    low[node] = min(low[node], index[child])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    component = []
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        component.append(member)
                        if member == node:
                            break
                    if len(component) > 1:
                        components.append(sorted(component))
    return components


def find_cycle(pairs, component) -> list[str]:
    """One shortest cycle through the first module of *component*, for the failure message."""
    members = set(component)
    adjacency = defaultdict(list)
    for a, b in sorted(pairs):
        if a in members and b in members:
            adjacency[a].append(b)
    start = component[0]
    parent, frontier = {start: None}, [start]
    while frontier:
        following = []
        for node in frontier:
            for child in adjacency[node]:
                if child == start:
                    path = [node]
                    while parent[path[-1]] is not None:
                        path.append(parent[path[-1]])
                    return path[::-1] + [start]
                if child not in parent:
                    parent[child] = node
                    following.append(child)
        frontier = following
    return component


def _describe(graph: Graph, pairs, components) -> str:
    lines = []
    for component in components:
        cycle = find_cycle(pairs, component)
        lines.append(f'cycle among {len(component)} modules: ' + ' -> '.join(cycle))
        for a, b in zip(cycle, cycle[1:]):
            lines.extend(f'    {a} -> {b}: {where}' for where in graph.where(a, b))
    return '\n'.join(lines)


def forwarding_imports(graph: Graph) -> set[tuple[str, str, str]]:
    """(importer, module, name) where the module only re-imports *name* (not an ``__init__``/``__all__`` facade)."""
    return {(e.src, e.dst, e.symbol) for e in graph.edges
            if e.symbol and e.symbol != '*' and e.kind != TYPE_ONLY
            and graph.modules[e.dst].name != '__init__.py'
            and e.symbol not in graph.defined.get(e.dst, ())}



def _stale(entries, found, label) -> list[str]:
    return [f'{label} entry {entry!r} no longer matches: delete it' for entry in sorted(set(entries) - set(found))]


def cycle_violations(graph: Graph, allowed=ALLOWED_FEEDBACK_EDGES, cycle_edges=CYCLE_EDGES) -> list[str]:
    """Check a: edges inside cycles, the feedback cut, top-level cycles, re-exports, computed imports."""
    problems = []
    runtime = graph.pairs()
    inside = {pair: kinds for component in strongly_connected(runtime) for pair, kinds in runtime.items()
              if pair[0] in component and pair[1] in component}
    for pair, kinds in sorted(inside.items()):
        listed = set(cycle_edges[pair][0].split('+')) if pair in cycle_edges else set()
        if not kinds <= listed:
            problems.append(f'New import inside a cycle {pair} ({sorted(kinds - listed)}): {graph.where(*pair)}')
    problems += _stale(cycle_edges, inside, 'CYCLE_EDGES')
    remaining = {p for p in runtime if p not in allowed}
    if components := strongly_connected(remaining):
        problems.append('Unlisted runtime import cycle(s):\n' + _describe(graph, remaining, components))
    top = graph.pairs({TOP})
    if components := strongly_connected(top):
        problems.append('Top-level import cycle(s):\n' + _describe(graph, top, components))
    for pair, (kinds, names, entry) in sorted(allowed.items()):
        imported = {edge.symbol for edge in graph.edges if (edge.src, edge.dst) == pair and edge.kind in kinds}
        if pair not in inside:
            problems.append(f'Allowlisted edge {pair} ({entry.retirement}) is no longer on a cycle: delete it')
        elif not runtime[pair] <= kinds:
            problems.append(f'Allowlisted edge {pair} gained kind(s) {sorted(runtime[pair] - kinds)}: '
                            f'{graph.where(*pair)}')
        elif imported != names:
            problems.append(f'Allowlisted edge {pair} imports {sorted(imported, key=str)}, listed '
                            f'{sorted(names, key=str)}: a widened debt edge, or a narrowed one to record')
    forwarding = forwarding_imports(graph)
    if new := forwarding - set(ALLOWED_FORWARDING):
        problems.append(f'Import of a re-exported internal name (import it from its owner): {sorted(new)}')
    problems += _stale(ALLOWED_FORWARDING, forwarding, 'ALLOWED_FORWARDING')
    computed = {(m, arg) for m, arg, _ in graph.unresolved_dynamic}
    if new := computed - set(ALLOWED_UNRESOLVED_DYNAMIC):
        problems.append(f'Dynamic import with a computed internal name: {sorted(new)}')
    return problems + _stale(ALLOWED_UNRESOLVED_DYNAMIC, computed, 'ALLOWED_UNRESOLVED_DYNAMIC')


def _test_module_names(root: Path) -> set[str]:
    tests = root / 'tests'
    names = {path.stem for path in tests.rglob('*.py')} if tests.is_dir() else set()
    return names | _TEST_PACKAGES


def layer_edges(graph: Graph) -> dict[tuple[str, str], list[str]]:
    """Check b: imports against the layering (§2), runtime and type-only alike."""
    found = {}
    for (src, dst) in graph.pairs(RUNTIME_KINDS | {TYPE_ONLY}):
        is_upward_from_common = src.startswith('common') and not dst.startswith('common.')
        is_translations_to_livehtml = src.startswith(T) and dst.startswith('livehtml.')
        is_orchestrator_import = dst in ORCHESTRATORS and src not in ORCHESTRATORS[dst]
        if is_upward_from_common or is_translations_to_livehtml or is_orchestrator_import:
            found[(src, dst)] = graph.where(src, dst)
    test_names = _test_module_names(graph.root) - set(graph.modules) - {m.split('.')[-1] for m in graph.modules}
    for record in graph.imports:
        head = record.dotted.lstrip('.').split('.')[0]
        if not record.dotted.startswith('.') and head in test_names:
            found[(record.src, record.dotted)] = [f'{graph.modules[record.src].as_posix()}:{record.line}']
    return found


def layer_violations(graph: Graph, baseline=LAYER_BASELINE) -> list[str]:
    """Check b failures: a new upward or orchestrator import, production importing tests, or a stale entry."""
    found = layer_edges(graph)
    return ([f'Layering violation {pair}: {where}' for pair, where in sorted(found.items()) if pair not in baseline]
            + _stale(baseline, found, 'LAYER_BASELINE'))


def private_uses(graph: Graph) -> list[tuple[str, int, str, str]]:
    """Check c: every use of another module's ``_name`` as (importer, line, owner, name)."""
    uses = [(e.src, e.line, e.dst, e.symbol) for e in graph.edges
            if e.symbol and e.symbol.startswith('_') and not e.symbol.startswith('__') and e.kind != TYPE_ONLY]
    uses += [(current, line, owner, name) for current, line, owner, name in module_reads(graph)
             if name.startswith('_') and not name.startswith('__') and owner != current]
    return sorted(set(uses))


def module_reads(graph: Graph) -> list[tuple[str, int, str, str]]:
    """Every name read through a module, as (reader, line, module, name): an attribute of an import alias or of
    a dotted module path, or a constant ``getattr`` key (checks c and h). Computed once per graph (R66-1)."""
    if graph.reads is None:
        graph.reads = _module_reads(graph)
    return graph.reads


def _module_reads(graph: Graph) -> list[tuple[str, int, str, str]]:
    resolve = _Resolver(graph.modules)
    reads = []
    for current, nodes in graph.nodes.items():
        aliases = {}
        for node in nodes:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    target = resolve(current, alias.name)
                    head = alias.name.split('.')[0]
                    # ``import X`` binds X; a flat extension import (``import repeatable_extract``) binds
                    # the extension ``ext.repeatable_extract`` (CP8 C5 L5, N7).
                    if target and (alias.asname or target == head or target == resolve.flat_ext.get(head)):
                        aliases[alias.asname or head] = target
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    dotted = f'{node.module}.{alias.name}' if node.module else alias.name
                    target = resolve(current, dotted, node.level)
                    if target and target.endswith(alias.name) and target != resolve(current, node.module, node.level):
                        aliases[alias.asname or alias.name] = target
        def owner_of(value: ast.expr) -> str | None:   # an alias, or a dotted module path
            if isinstance(value, ast.Name):
                return aliases.get(value.id)
            # The package spelling of an extension reads the same module (review of L5, S2).
            dotted = resolve.ext_spelling(ast.unparse(value)) if isinstance(value, ast.Attribute) else None
            return dotted if dotted in graph.modules else None

        for node in nodes:
            if isinstance(node, ast.Attribute):
                value, name = node.value, node.attr
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'getattr'
                  and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant)
                  and isinstance(node.args[1].value, str)):
                value, name = node.args[0], node.args[1].value
            else:
                continue
            owner = owner_of(value)
            if owner is not None:
                reads.append((current, node.lineno, owner, name))
    return reads


def private_violations(graph: Graph, baseline=PRIVATE_BASELINE) -> list[str]:
    """Check c failures: a private name used across modules without an entry, or a stale entry."""
    found = {(src, dst, name): line for src, line, dst, name in private_uses(graph)}
    return ([f'Private name {name} of {dst} used by {src} (line {line}): move the responsibility to its owner '
             f'module; neither a rename nor a PRIVATE_BASELINE entry is a fix'
             for (src, dst, name), line in sorted(found.items()) if (src, dst, name) not in baseline]
            + _stale(baseline, found, 'PRIVATE_BASELINE'))


def _functions(tree: ast.Module):
    """(qualified name, calls made directly in its body) for the module body and every function.

    Names are ``Class.method``/``outer.inner`` (``<module>`` for module level),
    so a method is never confused with a same-named one of another class.
    """
    def direct_calls(body_owner):
        stack, calls = list(ast.iter_child_nodes(body_owner)), []
        while stack:
            node = stack.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                continue
            if isinstance(node, ast.Call):
                calls.append(node)
            stack.extend(ast.iter_child_nodes(node))
        return calls

    def walk(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                yield prefix + child.name, child, direct_calls(child)
                yield from walk(child, prefix + child.name + '.')
            elif isinstance(child, ast.ClassDef):
                yield from walk(child, prefix + child.name + '.')
            else:
                yield from walk(child, prefix)

    yield '<module>', tree, direct_calls(tree)
    yield from walk(tree, '')


def _call_name(call: ast.Call) -> str | None:
    func = call.func
    return func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else None


def _unsynced_replace(call: ast.Call) -> bool:
    return _call_name(call) == 'replace_file' and any(
        keyword.arg in _UNSYNCED_REPLACE_KEYWORDS and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is False for keyword in call.keywords)


def renames(call: ast.Call, bare: Collection[str] = ()) -> bool:
    """``os.replace``/``os.rename``, ``shutil.move``, ``Path.rename(x)``, ``Path.replace(x)`` (not
    ``str``/``dataclasses``), a *bare* name imported from ``os``/``shutil``, or a ``replace_file`` that
    leaves the rename unsynced."""
    if _unsynced_replace(call):
        return True
    func = call.func
    if isinstance(func, ast.Name):
        return func.id in bare
    if isinstance(func, ast.Attribute) and func.attr == 'move':
        return isinstance(func.value, ast.Name) and func.value.id == 'shutil'
    if not isinstance(func, ast.Attribute) or func.attr not in {'replace', 'rename'}:
        return False
    if func.attr == 'rename':
        return True
    if isinstance(func.value, ast.Constant):
        return False
    if isinstance(func.value, ast.Name) and func.value.id in {'os', 'dataclasses'}:
        return func.value.id == 'os'
    return len(call.args) == 1 and not call.keywords and not isinstance(call.args[0], ast.Constant)


def syncs_directory(call: ast.Call) -> bool:
    """Whether *call* makes a rename durable: it syncs the directory (a file sync alone does not count)."""
    name = _call_name(call)
    if name == 'replace_file':
        return not _unsynced_replace(call)
    return name in DIRECTORY_SYNCS or name == 'fsync_path' and any(
        keyword.arg == 'directory' and isinstance(keyword.value, ast.Constant) and keyword.value.value is True
        for keyword in call.keywords)


_LOCK_CALLS = {'flock', 'lockf'}


def _is_git_command(node: ast.AST, docstrings: set[int]) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
        return _GIT_STRING.fullmatch(node.value) is not None
    if isinstance(node, (ast.List, ast.Tuple)) and node.elts:
        first = node.elts[0]
        return not isinstance(first, ast.Constant) and _GIT_ARGV_NAME.search(ast.unparse(first)) is not None
    return False


def _docstrings(nodes: Iterable[ast.AST]) -> set[int]:
    """The ids of the docstring constants among *nodes* (a module's nodes, :attr:`Graph.nodes`)."""
    found = set()
    for node in nodes:
        body = getattr(node, 'body', None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
            found.add(id(body[0].value))
    return found


def infrastructure_sites(graph: Graph) -> dict[str, dict[str, object]]:
    """Checks d and f: ``module::Qualified.name`` of each rename (and whether it syncs), lock and Git command."""
    sites: dict[str, dict[str, object]] = {'rename': {}, 'lock': {}, 'git': {}}
    for module, tree in graph.trees.items():
        docstrings = graph.docstrings[module]
        bare = {alias.asname or alias.name for node in graph.nodes[module]
                if isinstance(node, ast.ImportFrom) and node.module in {'os', 'shutil'}
                for alias in node.names if alias.name in {'replace', 'rename', 'move'}}
        for name, node, calls in _functions(tree):
            key = f'{module}::{name}'
            if module != DURABILITY_OWNER and any(renames(c, bare) for c in calls):
                sites['rename'][key] = SYNCS_DIRECTORY if any(syncs_directory(c) for c in calls) else NOT_SYNCED_HERE
            if any(_call_name(c) in _LOCK_CALLS for c in calls):
                sites['lock'][key] = [c.lineno for c in calls if _call_name(c) in _LOCK_CALLS]
            if module != GIT_OWNER:
                body = [node] if name == '<module>' else node.body
                lines = sorted({n.lineno for statement in body for n in _own_nodes(statement)
                                if isinstance(n, ast.expr) and _is_git_command(n, docstrings)})
                if lines:
                    sites['git'][key] = lines
    return sites


def _own_nodes(statement: ast.AST):
    """The nodes of *statement* outside nested functions and classes (they have their own key)."""
    stack = [statement]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(child for child in ast.iter_child_nodes(node)
                     if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)))


def infrastructure_violations(graph: Graph) -> list[str]:
    """Checks d and f: an uncatalogued rename, lock or Git command; a changed classification; a stale entry."""
    sites = infrastructure_sites(graph)
    problems = []
    for key, how in sorted(sites['rename'].items()):
        if key not in RENAMES:
            problems.append(f'New rename into place in {key} ({how}): use common.durability.replace_file, '
                            f'or catalogue it in RENAMES with its reason')
        elif RENAMES[key][0] != how:
            problems.append(f'{key} now {how}; RENAMES says it {RENAMES[key][0]}: revisit the entry')
    for kind, catalogue, what in (('lock', LOCKS, 'flock/lockf (use a lock owner)'),
                                  ('git', GIT_EXCEPTIONS, 'Git command (use translations.git_commands)')):
        problems += [f'New {what} in {key}, lines {lines}'
                     for key, lines in sorted(sites[kind].items()) if key not in catalogue]
    return (problems + _stale(RENAMES, sites['rename'], 'RENAMES') + _stale(LOCKS, sites['lock'], 'LOCKS')
            + _stale(GIT_EXCEPTIONS, sites['git'], 'GIT_EXCEPTIONS'))


def po_io_violations(graph: Graph) -> list[str]:
    """Check e: Babel's PO reader/writer and polib only in the PO owners (§15)."""
    problems = []
    for record in graph.imports:
        is_polib = record.dotted.split('.')[0] == 'polib'
        is_pofile = record.dotted == 'babel.messages.pofile'
        is_babel_po = (is_pofile and (not record.names or PO_IO_NAMES & set(record.names))
                       or record.dotted == 'babel.messages' and 'pofile' in record.names)
        if (is_polib or is_babel_po) and record.src not in PO_IO_OWNERS:
            problems.append(f'PO catalogue I/O outside its owner: {graph.modules[record.src].as_posix()}:'
                            f'{record.line} imports {record.dotted} {record.names} (use common.po_catalog)')
    used = {r.src for r in graph.imports if r.dotted == 'babel.messages.pofile'}
    return problems + _stale(PO_IO_OWNERS, used, 'PO_IO_OWNERS')


def _switch_names(text: str) -> set[str]:
    """``BF_*`` names in *text*, with its brace lists (``BF_SHARED_{ROOT,…}``) expanded."""
    names = set()
    for match in _DOCUMENTED_BF.finditer(text):
        prefix, choices, suffix = match.group(1), match.group(2), match.group(3) or ''
        names |= {prefix + choice + suffix for choice in choices.split(',')} if choices else {prefix}
    return names


def _inventory(root: Path) -> str:
    """The text of the switch inventory under *root* (empty when it is missing)."""
    path = root / SWITCH_INVENTORY
    return path.read_text(encoding='utf-8') if path.is_file() else ''


def retired_switches(root: Path) -> set[str]:
    """``BF_*`` names on the inventory's :data:`RETIRED_SWITCHES` lines."""
    return set().union(*(_switch_names(line) for line in _inventory(root).splitlines()
                         if line.startswith(RETIRED_SWITCHES)))


def documented_switches(root: Path) -> set[str]:
    """``BF_*`` names of the switch inventory that are not retired (:func:`retired_switches`)."""
    return _switch_names(_inventory(root)) - retired_switches(root)


def switch_violations(graph: Graph) -> list[str]:
    """Check g: every ``BF_*`` name in production code is in the documented inventory (§16), and none is retired."""
    used = defaultdict(list)
    for module, nodes in graph.nodes.items():
        for node in nodes:
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and _BF_NAME.fullmatch(node.value):
                used[node.value].append(f'{graph.modules[module].as_posix()}:{node.lineno}')
    documented, retired = documented_switches(graph.root), retired_switches(graph.root)
    return [f'Switch {name} ({where[0]}) is retired in {SWITCH_INVENTORY}: do not read it again'
            if name in retired else f'Switch {name} ({where[0]}) is not in {SWITCH_INVENTORY}: record it (§16)'
            for name, where in sorted(used.items()) if name not in documented]


def _names(node: ast.AST, docstrings: Collection[int] = ()) -> tuple[str, ...]:
    """The names *node* defines, uses or imports (an attribute by its last part, a dotted import by each part).

    A string constant outside *docstrings* (ids of docstring nodes) counts when it is a Python identifier:
    the key of ``getattr``, ``__all__`` or ``importlib``.
    """
    if isinstance(node, ast.Name):
        return (node.id,)
    if isinstance(node, ast.Attribute):
        return (node.attr,)
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return (node.name,)
    if isinstance(node, ast.arg):
        return (node.arg,)
    if isinstance(node, ast.alias):
        return (*node.name.split('.'), *((node.asname,) if node.asname else ()))
    if isinstance(node, (ast.Global, ast.Nonlocal)):
        return tuple(node.names)
    if isinstance(node, ast.MatchMapping):
        return (node.rest,) if node.rest else ()
    if isinstance(node, (ast.keyword, ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
        name = node.arg if isinstance(node, ast.keyword) else node.name
        return (name,) if name else ()
    is_identifier = (isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.isidentifier()
                     and id(node) not in docstrings)
    return (node.value,) if is_identifier else ()


def retired_list_violations(symbols=RETIRED_SYMBOLS, floor=RETIRED_SYMBOLS_FLOOR) -> list[str]:
    """Check h: the retired list keeps at least *floor* entries, each with its :class:`Entry`."""
    problems = [] if len(symbols) >= floor else [
        f'RETIRED_SYMBOLS has {len(symbols)} entries, fewer than its floor {floor}: '
        'letting a retired symbol back needs the owner\'s approval']
    return problems + [f'Retired symbol {pattern} lacks an owner, a permanent retirement or a reason'
                       for pattern, entry in symbols.items()
                       if not (entry.owner and entry.reason and entry.retirement.startswith(PERMANENT))]


def retired_owner_violations(graph: Graph, symbols=RETIRED_SYMBOLS) -> list[str]:
    """Check h: the module of every qualified entry (``module::pattern``) exists, or the entry enforces nothing."""
    return [f'Retired symbol {key}: no module {owner} in the graph; a renamed or moved owner must be named again '
            '(the retired name could come back under the new path)'
            for key in symbols for owner, separator, _ in (key.partition(_QUALIFIER),)
            if separator and owner not in graph.modules]


def retired_symbol_violations(graph: Graph) -> list[str]:
    """Check h: no production module defines, uses or imports a name of :data:`RETIRED_SYMBOLS`.

    A qualified entry (``module::pattern``) applies inside its module, and to imports of the name from that
    module and reads of it through that module anywhere else.
    """
    def is_retired(module: str, name: str) -> bool:
        return bool(_RETIRED_SYMBOL.fullmatch(name)) or any(
            pattern.fullmatch(name) for pattern in _RETIRED_IN_MODULE.get(module, ()))

    def problem(name: str, module: str, line: object) -> str:
        return (f'Retired symbol {name} ({graph.modules[module].as_posix()}:{line}): '
                'it was retired; do not define or use it again')

    found = [problem(name, module, getattr(node, 'lineno', '?'))
             for module, nodes in sorted(graph.nodes.items()) for docstrings in (graph.docstrings[module],)
             for node in nodes for name in _names(node, docstrings) if is_retired(module, name)]
    elsewhere = {(e.src, e.line, e.dst, e.symbol) for e in graph.edges if e.symbol} | set(module_reads(graph))
    return found + [problem(f'{owner}{_QUALIFIER}{name}', reader, line)
                    for reader, line, owner, name in sorted(elsewhere)
                    if reader != owner and any(p.fullmatch(name) for p in _RETIRED_IN_MODULE.get(owner, ()))]


def _is_main_block(node: ast.AST) -> bool:
    """Whether *node* is ``if __name__ == '__main__':``."""
    return (isinstance(node, ast.If) and isinstance(node.test, ast.Compare)
            and ast.unparse(node.test).replace('"', "'") == "__name__ == '__main__'")


def _scoped_nodes(tree: ast.Module):
    """(scope, node) for every node: ``Class.method``/``outer.inner``, :data:`MAIN_BLOCK` or ``<module>``."""
    def walk(node, scope):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                inner = child.name if scope in ('<module>', MAIN_BLOCK) else f'{scope}.{child.name}'
                yield inner, child
                yield from walk(child, inner)
            else:
                child_scope = MAIN_BLOCK if scope == '<module>' and _is_main_block(child) else scope
                yield child_scope, child
                yield from walk(child, child_scope)
    yield from walk(tree, '<module>')


class _LoggingNames:
    """What the imports and assignments of one module bind to the stdlib ``logging`` package.

    - ``modules``: names of ``logging`` and ``logging.config`` (``import logging``, ``import logging.config as c``);
    - ``calls``: names bound by ``from logging(.config) import basicConfig|dictConfig|fileConfig|disable``;
    - ``get_logger``: names bound by ``from logging import getLogger``;
    - ``root_calls``: names bound by ``from logging import info`` (any of :data:`_LOGGING_ROOT_CALLS`);
    - ``loggers``: plain names assigned a stdlib logger anywhere in the module (``_l = logging.getLogger(...)``);
    - ``sphinx_modules`` and ``sphinx_get_logger``: names bound to ``sphinx.util.logging`` (``from sphinx.util import
      logging``, ``import sphinx.util.logging as x``) and to its ``getLogger``; ``sphinx_root`` is set when ``import
      sphinx.util.logging`` binds ``sphinx``.
    """

    def __init__(self, nodes: list[ast.AST]):
        self.modules, self.calls, self.get_logger, self.loggers, self.root_calls = set(), set(), set(), set(), set()
        self.sphinx_modules, self.sphinx_get_logger, self.sphinx_root = set(), set(), False
        for node in nodes:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name in ('logging', 'logging.config'):
                        self.modules.add(alias.asname or 'logging')
                    elif alias.name == _SPHINX_LOGGING:
                        if alias.asname:
                            self.sphinx_modules.add(alias.asname)
                        else:
                            self.sphinx_root = True
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module in (_SPHINX_LOGGING, _SPHINX_UTIL):
                for alias in node.names:
                    if node.module == _SPHINX_LOGGING and alias.name == 'getLogger':
                        self.sphinx_get_logger.add(alias.asname or alias.name)
                    elif node.module == _SPHINX_UTIL and alias.name == 'logging':
                        self.sphinx_modules.add(alias.asname or alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module in ('logging', 'logging.config') and not node.level:
                for alias in node.names:
                    bound = alias.asname or alias.name
                    if alias.name in _LOGGING_MODULE_CALLS:
                        self.calls.add(bound)
                    elif alias.name == 'getLogger':
                        self.get_logger.add(bound)
                    elif alias.name in _LOGGING_ROOT_CALLS and node.module == 'logging':
                        self.root_calls.add(bound)
                    elif alias.name == 'config':
                        self.modules.add(bound)
        for node in nodes:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(
                node, ast.AnnAssign) and node.value else []
            if targets and self.is_logger(node.value):
                self.loggers |= {t.id for t in targets if isinstance(t, ast.Name)}

    def is_module(self, node: ast.expr) -> bool:
        """``logging``, ``logging.config``, or a name bound to either."""
        return (isinstance(node, ast.Name) and node.id in self.modules
                or isinstance(node, ast.Attribute) and node.attr == 'config' and self.is_module(node.value))

    def is_get_logger(self, func: ast.expr) -> bool:
        return (isinstance(func, ast.Attribute) and func.attr == 'getLogger' and self.is_module(func.value)
                or isinstance(func, ast.Name) and func.id in self.get_logger)

    def is_sphinx_get_logger(self, func: ast.expr) -> bool:
        """``sphinx.util.logging.getLogger``, through a name bound to it or to its module."""
        if isinstance(func, ast.Name):
            return func.id in self.sphinx_get_logger
        if not (isinstance(func, ast.Attribute) and func.attr == 'getLogger'):
            return False
        owner = func.value
        return (isinstance(owner, ast.Name) and owner.id in self.sphinx_modules
                or self.sphinx_root and ast.unparse(owner) == _SPHINX_LOGGING)

    def obtains_logger(self, func: ast.expr) -> bool:
        """A stdlib or a Sphinx ``getLogger`` call target."""
        return self.is_get_logger(func) or self.is_sphinx_get_logger(func)

    def is_logger(self, node: ast.expr) -> bool:
        """``logging.root``, a stdlib ``getLogger(...)`` call, or a name assigned one."""
        return (isinstance(node, ast.Attribute) and node.attr == 'root' and self.is_module(node.value)
                or isinstance(node, ast.Call) and self.is_get_logger(node.func)
                or isinstance(node, ast.Name) and node.id in self.loggers)

    def is_root_call(self, call: ast.Call) -> bool:
        """``logging.info(...)`` and its siblings, through the module or a name imported from it."""
        func = call.func
        if isinstance(func, ast.Name):
            return func.id in self.root_calls
        return (isinstance(func, ast.Attribute) and func.attr in _LOGGING_ROOT_CALLS
                and isinstance(func.value, ast.Name) and func.value.id in self.modules)

    def is_config(self, call: ast.Call) -> bool:
        """A logging configuration call: a module function (a root call too: its implicit ``basicConfig()``), or a
        handler or level change on a stdlib logger."""
        func = call.func
        if self.is_root_call(call):
            return True
        if isinstance(func, ast.Name):
            return func.id in self.calls
        return isinstance(func, ast.Attribute) and (
            func.attr in _LOGGING_CONFIG_CALLS
            or func.attr == 'disable' and self.is_module(func.value)
            or func.attr in _ROOT_LOGGER_CHANGES and self.is_logger(func.value))


def _closure(graph: Graph, roots) -> set[str]:
    """The modules of the runtime import closure of *roots* (the roots included, when they exist)."""
    following = defaultdict(set)
    for src, dst in graph.pairs():
        following[src].add(dst)
    found, stack = set(), [root for root in roots if root in graph.modules]
    while stack:
        module = stack.pop()
        if module not in found:
            found.add(module)
            stack.extend(following[module])
    return found


def sphinx_side_modules(graph: Graph) -> set[str]:
    """Modules that run inside Sphinx: the runtime import closure of ``conf`` (with the extensions it loads)."""
    return _closure(graph, ['conf'])


def _first_statement(body: list[ast.stmt]) -> ast.stmt | None:
    """The first statement of *body* after its docstring."""
    rest = body[1:] if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and \
        isinstance(body[0].value.value, str) else body
    return rest[0] if rest else None


def _entry_body(tree: ast.Module, scope: str) -> list[ast.stmt] | None:
    """The statements of ``scope`` (a top-level function, or the last :data:`MAIN_BLOCK`: an earlier one only
    bootstraps ``sys.path`` for the imports) in *tree*."""
    if scope == MAIN_BLOCK:
        return next((node.body for node in reversed(tree.body) if _is_main_block(node)), None)
    return next((node.body for node in tree.body
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == scope), None)


def _calls_configure(statement: ast.stmt | None) -> bool:
    return (isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call)
            and isinstance(statement.value.func, ast.Name) and statement.value.func.id == LOGGING_CONFIGURE
            and not statement.value.args and not statement.value.keywords)


def logging_sites(graph: Graph) -> dict[str, dict[str, list[int]]]:
    """Check i: ``module::scope`` -> lines of each configuration, owner function reference, ``initializer=`` use,
    stdlib logger on the Sphinx side, Sphinx logger outside it, and logger in an exempt module."""
    sites: dict[str, dict[str, list[int]]] = {kind: defaultdict(list) for kind in (
        'configure', 'called', 'initializer', 'config', 'stdlib_logger', 'sphinx_logger', 'exempt_logger')}
    sphinx_side = sphinx_side_modules(graph)
    for module, tree in graph.trees.items():
        nodes = graph.nodes[module]
        names = _LoggingNames(nodes)
        initializers = {id(k.value) for k in nodes if isinstance(k, ast.keyword) and k.arg == 'initializer'}
        callees = {id(n.func) for n in nodes if isinstance(n, ast.Call)}
        for scope, node in _scoped_nodes(tree):
            key = f'{module}{_QUALIFIER}{scope}'
            named = (node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute)
                     else None)
            if named in (LOGGING_CONFIGURE, LOGGING_DEBUG):
                sites['configure'][key].append(node.lineno)
                if id(node) in initializers:
                    sites['initializer'][key].append(node.lineno)
                elif id(node) in callees:
                    sites['called'][key].append(node.lineno)
            if not isinstance(node, ast.Call):
                continue
            if names.is_config(node):
                sites['config'][key].append(node.lineno)
            stdlib = names.is_get_logger(node.func) or names.is_root_call(node)
            # The owner configures loggers (it runs at entry points only) and logs nothing itself.
            if stdlib and module in sphinx_side and module != LOGGING_OWNER:
                sites['stdlib_logger'][key].append(node.lineno)
            exempt = _exemption(module) is not None
            if names.is_sphinx_get_logger(node.func) and module not in sphinx_side and not exempt:
                sites['sphinx_logger'][key].append(node.lineno)
            if (stdlib or names.obtains_logger(node.func)) and exempt:
                sites['exempt_logger'][key].append(node.lineno)
    return {kind: dict(found) for kind, found in sites.items()}


def project_logger_namespaces(graph: Graph) -> set[str]:
    """The namespaces the owner must name: top-level names of the entry points' import closure, and ``__main__``."""
    found = _closure(graph, [key.partition(_QUALIFIER)[0] for key in LOGGING_ENTRY_POINTS])
    return {module.split('.')[0] for module in found} - _SPHINX_SIDE_HEADS | {_ENTRY_SCRIPT}


def main_modules(graph: Graph) -> set[str]:
    """Modules under ``tools/`` with an ``if __name__ == '__main__':`` block: each can start a process."""
    return {module for module, tree in graph.trees.items()
            if graph.modules[module].as_posix().startswith(_TOOLS) and any(map(_is_main_block, tree.body))}


def _exemption(module: str) -> str | None:
    return next((key for key in LOGGING_MAIN_EXEMPTIONS if module == key or module.startswith(key + '.')), None)


def main_module_violations(graph: Graph) -> list[str]:
    """Check i: every ``__main__`` module under tools/ configures logging or is a recorded exemption."""
    configured = {key.partition(_QUALIFIER)[0] for key in (*LOGGING_ENTRY_POINTS, *LOGGING_CONFIG_EXCEPTIONS)}
    mains = main_modules(graph)
    problems = [f'{module} ({graph.modules[module].as_posix()}) can run as a process but neither configures '
                f'logging (LOGGING_ENTRY_POINTS) nor is a recorded LOGGING_MAIN_EXEMPTIONS entry'
                for module in sorted(mains - configured) if _exemption(module) is None]
    used = {_exemption(module) for module in mains} - {None}
    return problems + [f'LOGGING_MAIN_EXEMPTIONS entry {key} exempts no __main__ module: delete it'
                       for key in sorted(set(LOGGING_MAIN_EXEMPTIONS) - used)]


def _named_namespaces(graph: Graph) -> dict[str, tuple[int, set[str] | None]]:
    """Module -> (line, constant strings) of each assignment to :data:`LOGGING_NAMESPACES_NAME`."""
    found = {}
    for module, nodes in graph.nodes.items():
        for node in nodes:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(
                node, ast.AnnAssign) else []
            if any(isinstance(t, ast.Name) and t.id == LOGGING_NAMESPACES_NAME for t in targets):
                value = node.value
                is_literal = isinstance(value, (ast.Tuple, ast.List, ast.Set)) and all(
                    isinstance(e, ast.Constant) and isinstance(e.value, str) for e in value.elts)
                found[module] = (node.lineno, {e.value for e in value.elts} if is_literal else None)
    return found


def namespace_violations(graph: Graph) -> list[str]:
    """Check i: the project's logger namespaces are named once, in the owner, as the entry points' closure."""
    named = _named_namespaces(graph)
    problems = [f'{LOGGING_NAMESPACES_NAME} named outside {LOGGING_OWNER}: {graph.modules[module].as_posix()}:'
                f'{line}; name the project logger namespaces only in the owner'
                for module, (line, _) in sorted(named.items()) if module != LOGGING_OWNER]
    if LOGGING_OWNER not in graph.modules:
        return problems
    if LOGGING_OWNER not in named or named[LOGGING_OWNER][1] is None:
        return problems + [f'{LOGGING_OWNER} has no literal {LOGGING_NAMESPACES_NAME} of strings']
    expected, actual = project_logger_namespaces(graph), named[LOGGING_OWNER][1]
    if actual != expected:
        problems.append(f'{LOGGING_OWNER}.{LOGGING_NAMESPACES_NAME} differs from the entry points\' import closure: '
                        f'missing {sorted(expected - actual)} (their INFO would be hidden), '
                        f'extra {sorted(actual - expected)}')
    return problems


def entry_point_violations(graph: Graph, sites: dict[str, dict[str, list[int]]]) -> list[str]:
    """Check i: each recorded entry point still configures, as its first statement (or as ``initializer=``)."""
    problems = []
    for key in sorted(LOGGING_ENTRY_POINTS):
        module, _, scope = key.partition(_QUALIFIER)
        if key not in sites['configure']:
            problems.append(f'LOGGING_ENTRY_POINTS entry {key} no longer configures logging: every process entry '
                            f'point calls {LOGGING_CONFIGURE} first (or delete the entry if the process is gone)')
        elif key in _INITIALIZER_ENTRIES:
            if key in sites['called'] or key not in sites['initializer']:
                problems.append(f'{key} must only pass {LOGGING_CONFIGURE} as initializer=: calling it there would '
                                'configure the parent process from library code')
        elif module in graph.trees and not _calls_configure(_first_statement(
                _entry_body(graph.trees[module], scope) or [])):
            problems.append(f'{key} does not call {LOGGING_CONFIGURE}() as its first statement: records before it '
                            'would be lost or unformatted')
    return problems


def logging_violations(graph: Graph) -> list[str]:
    """Check i: configuration only in the owner and at entry points, never at import; every entry point configures
    first; every __main__ module is covered; the Sphinx logger in Sphinx and only there; the namespaces named once, in
    the owner."""
    sites = logging_sites(graph)
    problems = namespace_violations(graph)
    for key, lines in sorted(sites['config'].items()):
        module, _, scope = key.partition(_QUALIFIER)
        if scope == '<module>':
            problems.append(f'Logging configured at import time in {key}, lines {lines}: configure it at the '
                            f'process entry point through {LOGGING_OWNER}.{LOGGING_CONFIGURE}')
        elif module != LOGGING_OWNER and key not in LOGGING_CONFIG_EXCEPTIONS:
            problems.append(f'Logging configured outside {LOGGING_OWNER} in {key}, lines {lines}: call '
                            f'{LOGGING_CONFIGURE} at the process entry point')
    for key, lines in sorted(sites['configure'].items()):
        if key not in LOGGING_ENTRY_POINTS:
            problems.append(f'{LOGGING_CONFIGURE} named in {key}, lines {lines}, which is not a process entry '
                            'point of LOGGING_ENTRY_POINTS (never at import, never in library code)')
    problems += [f'Stdlib logger in {key}, lines {lines}: this module runs inside Sphinx; use '
                 'sphinx.util.logging.getLogger so that Sphinx keeps its warnings, locations and -W (LR-1)'
                 for key, lines in sorted(sites['stdlib_logger'].items())]
    problems += [f'Sphinx logger in {key}, lines {lines}: this module runs outside Sphinx (not in the import closure '
                 'of conf); use logging.getLogger(__name__), so that its records stay off Sphinx\'s -W stream (LR-1)'
                 for key, lines in sorted(sites['sphinx_logger'].items())]
    problems += [f'Logger obtained in {key}, lines {lines}: {_exemption(key.partition(_QUALIFIER)[0])} is exempt '
                 'from configuring logging only while it obtains no logger (LOGGING_MAIN_EXEMPTIONS); record its '
                 'entry point in LOGGING_ENTRY_POINTS instead'
                 for key, lines in sorted(sites['exempt_logger'].items())]
    return (problems + entry_point_violations(graph, sites) + main_module_violations(graph)
            + _stale(LOGGING_CONFIG_EXCEPTIONS, sites['config'], 'LOGGING_CONFIG_EXCEPTIONS'))


def _absolute_import(graph: Graph, record: Import) -> str:
    """The absolute dotted name *record* imports (a relative import resolved against its module)."""
    level = len(record.dotted) - len(record.dotted.lstrip('.'))
    if not level:
        return record.dotted
    parts = record.src.split('.')
    base = parts if graph.modules[record.src].name == '__init__.py' else parts[:-1]
    base = base[:len(base) - (level - 1)]
    rest = record.dotted[level:]
    return '.'.join(base + ([rest] if rest else []))


def _bound_names(tree: ast.Module) -> set[str]:
    """Names a package's ``__init__`` defines or binds by importing them."""
    imported = {alias.asname or alias.name.split('.')[0] for node in ast.walk(tree)
                if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names}
    return _top_level_names(tree) | imported


def missing_module_violations(graph: Graph) -> list[str]:
    """Check a: no import names a module of an internal package that does not exist (review of C3c/C3d S6).

    An internal package is one production code imports through its name
    (``translations``, ``livehtml``, ``common`` …; ``build_files.extensions.X``
    is the extension ``ext.X``). Such an import, even a lazy one inside a
    function, names an existing module, package, or a name its package's
    ``__init__`` binds; a retired module imported again would otherwise fail
    only at run time. A flat extension import (``import i18n_shards``) looks
    like an external one and is not checked.
    """
    packages = {edge.dst.split('.')[0] for edge in graph.edges if '.' in edge.dst} | {'build_files'}
    containers = {'.'.join(name.split('.')[:i]) for name in graph.modules for i in range(1, name.count('.') + 1)}
    known = set(graph.modules) | containers
    problems = []
    for record in graph.imports:
        dotted = _absolute_import(graph, record)
        if dotted == 'build_files.extensions' or dotted.startswith('build_files.extensions.'):
            dotted = 'ext' + dotted[len('build_files.extensions'):]
        if dotted.split('.')[0] not in packages:
            continue
        missing = [] if dotted in known else [dotted]
        if not missing and dotted in containers:
            bound = _bound_names(graph.trees[dotted]) if dotted in graph.modules else set()
            missing = [f'{dotted}.{name}' for name in record.names
                       if name != '*' and f'{dotted}.{name}' not in known and name not in bound]
        problems += [f'Import of a module that does not exist: {name} '
                     f'({graph.modules[record.src].as_posix()}:{record.line}); a retired module must not be '
                     'imported again' for name in missing]
    return problems


def all_violations(graph: Graph) -> list[str]:
    """Every failure of checks a to i."""
    return (cycle_violations(graph) + missing_module_violations(graph) + layer_violations(graph)
            + private_violations(graph) + infrastructure_violations(graph) + po_io_violations(graph)
            + switch_violations(graph) + retired_symbol_violations(graph) + retired_owner_violations(graph)
            + logging_violations(graph))


def _entries(name: str) -> list[Entry]:
    """The :class:`Entry` values of the collection *name* (feedback and cycle edges carry kinds first)."""
    values = globals()[name].values()
    return [value[-1] if isinstance(value, tuple) else value for value in values]


class ArchitectureTests(unittest.TestCase):
    """The production tree conforms; every entry is justified and still matches."""

    @classmethod
    def setUpClass(cls):
        started = time.perf_counter()
        cls.graph = build_graph()
        cls.results = {
            'cycles': cycle_violations(cls.graph), 'missing': missing_module_violations(cls.graph),
            'layers': layer_violations(cls.graph),
            'private': private_violations(cls.graph), 'infrastructure': infrastructure_violations(cls.graph),
            'po_io': po_io_violations(cls.graph), 'switches': switch_violations(cls.graph),
            'retired_symbols': (retired_symbol_violations(cls.graph) + retired_list_violations()
                                + retired_owner_violations(cls.graph)),
            'logging': logging_violations(cls.graph),
        }
        cls.elapsed = time.perf_counter() - started

    def _assert_clean(self, check):
        self.assertEqual([], self.results[check], '\n\n'.join(self.results[check]))

    def test_runs_quickly(self):
        self.assertLess(self.elapsed, TIME_LIMIT_SECONDS)

    def test_graph_is_complete(self):
        """A discovery bug must not silently empty the graph."""
        self.assertGreater(len(self.graph.modules), 100)
        self.assertIn(T + 'compiler_receipt', self.graph.modules)
        self.assertGreater(len(documented_switches(ROOT)), 40)

    def test_a_no_unjustified_cycles(self):
        self._assert_clean('cycles')

    def test_a_no_import_of_a_missing_module(self):
        self._assert_clean('missing')

    def test_b_layers(self):
        self._assert_clean('layers')

    def test_c_private_names(self):
        self._assert_clean('private')

    def test_d_f_durability_locking_and_git(self):
        self._assert_clean('infrastructure')

    def test_e_po_io(self):
        self._assert_clean('po_io')

    def test_g_switches(self):
        self._assert_clean('switches')

    def test_h_retired_symbols(self):
        self._assert_clean('retired_symbols')

    def test_i_logging(self):
        self._assert_clean('logging')

    def test_i_the_sphinx_side_holds_the_extensions_and_the_dual_use_search_modules(self):
        """A discovery bug must not empty the Sphinx side: the dual-use modules keep the Sphinx logger (LR-1).

        ``search.index_loader`` left it with CP8 C5e-2: only the upward import mihr_multi_render ->
        livehtml.serving put it there, and it never ran inside Sphinx."""
        sphinx_side = sphinx_side_modules(self.graph)
        self.assertLessEqual({'conf', 'ext.search_index_builder', 'ext.repeatable_builder', 'search.index_builder'},
                             sphinx_side)
        self.assertFalse({'serve_docs', 'livehtml.serving', 'search.index_loader'} & sphinx_side)

    def test_every_entry_has_an_owner_a_retirement_and_a_reason(self):
        for name in CEILINGS:
            for entry in _entries(name):
                is_retirement = entry.retirement in INCREMENTS or (
                    entry.retirement.startswith(PERMANENT) and len(entry.retirement) > len(PERMANENT))
                self.assertTrue(entry.owner and entry.reason and is_retirement, (name, entry))

    def test_debt_baselines_name_the_increment_that_removes_them(self):
        for name in ('ALLOWED_FEEDBACK_EDGES', 'CYCLE_EDGES', 'ALLOWED_FORWARDING', 'LAYER_BASELINE',
                     'PRIVATE_BASELINE'):
            self.assertTrue(all(entry.retirement in INCREMENTS for entry in _entries(name)), name)

    def test_private_baseline_admits_no_key_beyond_the_owner_decision(self):
        """C5j Option 1, condition 3: PRIVATE_BASELINE only loses keys; a swap at the same count fails too."""
        self.assertEqual(set(), set(PRIVATE_BASELINE) - PRIVATE_BASELINE_DECIDED)

    def test_private_exceptions_are_accepted_with_their_consumers(self):
        """Every entry says it is accepted, not permanent; all but the search family name their production
        consumers."""
        for (_, owner, name), entry in PRIVATE_BASELINE.items():
            self.assertTrue(entry.reason.startswith(_ACCEPTED), name)
            self.assertTrue(entry is _SEARCH or 'production consumers: ' in entry.reason, name)
            self.assertEqual(entry.owner, 'search' if entry is _SEARCH else owner, name)

    def test_no_collection_grows(self):
        """CEILINGS pins each size: lower it when an entry goes; raising it is a visible, reasoned edit."""
        for name, ceiling in CEILINGS.items():
            self.assertLessEqual(len(globals()[name]), ceiling, name)


class NegativeControls(unittest.TestCase):
    """Each check fails when the prohibited pattern is planted in a temporary tree."""

    def _tree(self, files: dict[str, str], *, real: bool = False) -> Graph:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        if real:  # the production tree plus the planted files
            for top in ('tools', 'build_files', 'manual/conf.py', str(SWITCH_INVENTORY)):
                source = ROOT / top
                if source.is_dir():
                    shutil.copytree(source, root / top, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
                else:
                    (root / top).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, root / top)
        for rel, text in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if text.startswith('+'):   # append to the copied file
                text = path.read_text(encoding='utf-8') + text[1:]
            path.write_text(text, encoding='utf-8')
        return build_graph(root)

    def test_a_function_level_cycle_is_found(self):
        graph = self._tree({'tools/pkg/a.py': 'from pkg.b import x\n',
                            'tools/pkg/b.py': 'def x():\n    from pkg.a import y\n'})
        self.assertEqual([['pkg.a', 'pkg.b']], strongly_connected(graph.pairs()))
        self.assertEqual([], strongly_connected(graph.pairs({TOP})))

    def test_a_dynamic_cycle_is_found(self):
        graph = self._tree({'tools/pkg/a.py': 'import pkg.b\n',
                            'tools/pkg/b.py': 'import importlib\ndef f():\n    importlib.import_module("pkg.a")\n'})
        self.assertEqual([['pkg.a', 'pkg.b']], strongly_connected(graph.pairs()))

    def test_a_type_checking_and_external_imports_are_ignored(self):
        graph = self._tree({'tools/pkg/a.py': 'import os, sphinx\nfrom pkg.b import x\n',
                            'tools/pkg/b.py': 'from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n'
                                              '    from pkg.a import y\nx = 1\n'})
        self.assertEqual([], strongly_connected(graph.pairs()))
        self.assertEqual({TYPE_ONLY}, {e.kind for e in graph.edges if e.src == 'pkg.b'})

    def test_a_reexport_is_found(self):
        graph = self._tree({'tools/pkg/owner.py': 'X = 1\n', 'tools/pkg/middle.py': 'from pkg.owner import X\n',
                            'tools/pkg/user.py': 'from pkg.middle import X\n'})
        self.assertEqual({('pkg.user', 'pkg.middle', 'X')}, forwarding_imports(graph))

    def test_a_planted_cycles_fail_on_the_real_tree(self):
        """Review of C2c B1: also a cycle closed through an allowlisted edge, and a kind gained."""
        for planted, expected in (
                ({'tools/common/durability.py': '+\n\ndef _planted():\n'
                                                '    from translations.compiler_receipt import receipt_path\n'},
                 'Unlisted runtime import cycle'),
                ({'tools/translations/mihr_multi_proof.py': '+\n\ndef _planted():\n'
                                                            '    from translations import render_acknowledgement\n'},
                 'New import inside a cycle'),
                # The reciprocal edge C3 retired: mihr_reconciliation is no longer on a cycle.
                ({'tools/translations/mihr_reconciliation.py': '+\n\ndef _planted():\n'
                                                               '    from translations import mihr_multi_proof\n'},
                 'Unlisted runtime import cycle'),
                # C5e-1 back edges: the knot comes back if either move is undone.
                ({'tools/incremental_build/document_removals.py': '+\n\ndef _planted():\n'
                                                                  '    from i18n_shards import record_page_writes\n'},
                 'Unlisted runtime import cycle'),
                ({'tools/translations/smart_mo_compile.py': '+\n\ndef _planted():\n'
                                                            '    from incremental_build.document_removals import '
                                                            'JOURNAL\n'},
                 'Unlisted runtime import cycle'),
                # CP8 C5d: the compiler knot comes back if the receipt imports the render side again.
                ({'tools/translations/compiler_receipt.py':
                  '+\n\ndef _planted():\n    from translations.pending_invalidations import render_lock\n'},
                 'Unlisted runtime import cycle')):
            problems = cycle_violations(self._tree(planted, real=True))
            self.assertTrue(any(expected in p for p in problems), (planted, problems))

    def test_a_a_retired_module_imported_again_fails(self):
        """Review of C3c/C3d S6: a lazy production import of a retired module, in each written form."""
        lazy = '+\n\ndef _planted():\n    {}\n'
        for rel, statement, missing in (
                ('tools/translations/mihr_multi_occurrences.py',
                 'from translations.mihr_fragment import FragmentUpdate', T + 'mihr_fragment'),
                ('tools/translations/mihr_multi_occurrences.py',
                 'from translations import mihr_fragment', T + 'mihr_fragment'),
                ('tools/translations/mihr_multi_occurrences.py', 'import translations.mihr_fragment',
                 T + 'mihr_fragment'),
                ('tools/search/index_builder.py', 'from .gone import x', 'search.gone'),
                ('tools/livehtml/watcher.py', 'from build_files.extensions.gone import x', 'ext.gone'),
                # CP8 C4p-3 retired the server-side reading-hint marking.
                ('tools/translations/mihr_authoritative.py',
                 'from build_files.extensions.reading_hint_metadata import mark_document',
                 'ext.reading_hint_metadata'),
                ('tools/livehtml/watcher.py', 'import importlib; importlib.import_module("livehtml.gone")',
                 'livehtml.gone')):
            problems = missing_module_violations(self._tree({rel: lazy.format(statement)}, real=True))
            self.assertEqual(1, len(problems), (statement, problems))
            self.assertIn(f'does not exist: {missing} ', problems[0])
            self.assertIn(rel, problems[0])

    def test_a_existing_modules_and_package_names_pass(self):
        graph = self._tree({'tools/pkg/__init__.py': 'from pkg.inner import BOUND\nDEFINED = 1\n',
                            'tools/pkg/inner.py': 'BOUND = 1\n',
                            'tools/pkg/user.py': 'import pkg.inner\nfrom pkg import inner, BOUND, DEFINED\n'
                                                 'from . import inner\nfrom .inner import BOUND\n'
                                                 'from pkg import *\nimport sphinx.gone\n'
                                                 'from pkg import absent\n'})
        self.assertEqual(['pkg.absent'], [p.split(': ', 1)[1].split(' ')[0]
                                          for p in missing_module_violations(graph)])

    def test_a_entries_must_still_match(self):
        """S1: an extra entry in every cycle collection fails (CP8 C5d: no cycle and no feedback edge is left)."""
        graph = build_graph()
        self.assertEqual([], cycle_violations(graph, ALLOWED_FEEDBACK_EDGES, CYCLE_EDGES))
        extra = Entry('x', 'C5', 'planted')
        cases = (('ALLOWED_FEEDBACK_EDGES', ('common.utils', 'common.constants'), ({TOP}, {None}, extra)),
                 ('CYCLE_EDGES', ('common.utils', 'common.constants'), ('top', extra)),
                 ('ALLOWED_FORWARDING', ('a', 'b', 'c'), extra),
                 ('ALLOWED_UNRESOLVED_DYNAMIC', ('a', 'name'), extra))
        for name, key, value in cases:
            planted = {**globals()[name], key: value}
            with unittest.mock.patch.dict(globals(), {name: planted}):
                problems = cycle_violations(graph, ALLOWED_FEEDBACK_EDGES, CYCLE_EDGES)
            self.assertTrue(any(repr(key) in p or str(key) in p for p in problems), (name, problems))

    def test_b_upward_imports_and_test_code_are_found(self):
        graph = self._tree({
            'tools/common/low.py': 'from translations import high\n',
            'tools/translations/high.py': 'from livehtml import serving\n',
            'tools/livehtml/serving.py': '', 'tools/livehtml/watcher.py': '', 'tools/launcher.py': '',
            'tools/resources/lower.py': 'def f():\n    from livehtml import watcher\n    import launcher\n',
            'tools/search/probe.py': 'import soak\nfrom tests.conductor import oracle_check\n'
                                     'import importlib\nimportlib.import_module("tests.conductor.oracle_check")\n'
                                     '__import__("soak_sampler")\n',
            'tests/conductor/soak.py': '', 'tests/conductor/soak_sampler.py': ''})
        self.assertEqual({('common.low', T + 'high'), (T + 'high', 'livehtml.serving'),
                          ('resources.lower', 'livehtml.watcher'), ('resources.lower', 'launcher'),
                          ('search.probe', 'soak'), ('search.probe', 'tests.conductor'),
                          ('search.probe', 'tests.conductor.oracle_check'), ('search.probe', 'soak_sampler')},
                         set(layer_edges(graph)))
        self.assertTrue(layer_violations(graph))

    def test_c_a_new_private_import_fails(self):
        graph = self._tree({'tools/pkg/owner.py': '_hidden = 1\n',
                            'tools/pkg/user.py': 'from pkg.owner import _hidden\nimport pkg.owner as o\n'
                                                 'o._hidden\nimport pkg.owner\npkg.owner._hidden\n'
                                                 'getattr(o, "_hidden")\n'})
        self.assertEqual([('pkg.user', line, 'pkg.owner', '_hidden') for line in (1, 3, 5, 6)],
                         private_uses(graph))
        self.assertTrue(any('Private name _hidden' in p for p in private_violations(graph)))

    def test_d_the_rename_matcher(self):
        """Review of 2b59f799b and 0cd0b3d26: per function; a file sync beside a bare rename is not enough."""
        module = ast.parse(
            'import os\n'
            'def durable(a, b):\n    sync_fd(1)\n    os.replace(a, b)\n    sync_directory(b.parent)\n'
            'def not_durable(a, b):\n    os.replace(a, b)\n'
            'def file_only(a, b):\n    sync_fd(1)\n    os.replace(a, b)\n'
            'def file_path_only(a, b):\n    fsync_path(a)\n    os.replace(a, b)\n'
            'def path_directory(a, b):\n    os.replace(a, b)\n    fsync_path(b.parent, directory=True)\n'
            'def unsynced_owner(a):\n    replace_file(a, b"", durable=False)\n'
            'def owner(a):\n    replace_file(a, b"")\n'
            'def moved(a, b):\n    shutil.move(a, b)\n'
            'def bare(a, b):\n    replace(a, b)\n'
            'def copy(c):\n    return dataclasses.replace(c, x=1), "a".replace("a", "b")\n')
        found = {name: any(syncs_directory(c) for c in calls)
                 for name, _, calls in _functions(module) if any(renames(c, {'replace'}) for c in calls)}
        self.assertEqual({'durable': True, 'not_durable': False, 'file_only': False, 'file_path_only': False,
                          'path_directory': True, 'unsynced_owner': False, 'moved': False, 'bare': False}, found)

    def test_d_f_a_second_durable_write_lock_and_git_runner_fail(self):
        graph = self._tree({'tools/pkg/writer.py': (
            'import os, fcntl, subprocess\nGIT = "git"\n'
            'def save(a, b):\n    sync_fd(1)\n    os.replace(a, b)\n    sync_directory(b)\n'
            'class Guard:\n    def __init__(self, f):\n        fcntl.flock(f, fcntl.LOCK_EX)\n'
            'def run():\n    subprocess.run(["git", "status"])\n'
            'def shell():\n    subprocess.run("git gc --auto", shell=True)\n'
            'def absolute():\n    subprocess.run(["/usr/bin/git", "status"])\n'
            'def named(git_command):\n    subprocess.run([git_command, "status"])\n'
            'def unrelated():\n    """git is mentioned in a docstring."""\n    return "github", "gitignore"\n')})
        sites = infrastructure_sites(graph)
        self.assertEqual({'pkg.writer::save': SYNCS_DIRECTORY}, sites['rename'])
        self.assertEqual({'pkg.writer::Guard.__init__': [9]}, sites['lock'])
        self.assertEqual({'pkg.writer::<module>', 'pkg.writer::run', 'pkg.writer::shell', 'pkg.writer::absolute',
                          'pkg.writer::named'}, set(sites['git']))
        problems = infrastructure_violations(graph)
        for expected in ('New rename into place in pkg.writer::save', 'flock/lockf', 'Git command'):
            self.assertTrue(any(expected in p for p in problems), expected)

    def test_f_a_new_runner_in_an_excepted_module_fails(self):
        """S4: exceptions are per function, so a second runner beside an excepted one is new."""
        graph = self._tree({'tools/translations/update_po.py': '+\n\ndef _planted():\n'
                                                               '    import subprocess\n'
                                                               '    subprocess.run(["git", "gc"])\n'}, real=True)
        problems = [p for p in infrastructure_violations(graph) if 'Git command' in p]
        self.assertEqual(1, len(problems), problems)
        self.assertIn('translations.update_po::_planted', problems[0])

    def test_i_logging_configured_outside_an_entry_point_or_at_import_fails(self):
        graph = self._tree({'tools/pkg/lib.py': (
            'import logging\n'
            'from common.process_logging import configure_process_logging\n'
            'logging.basicConfig()\n'                                      # import time
            'configure_process_logging()\n'                                # import time, not an entry point
            'def helper():\n'
            '    logging.getLogger().addHandler(None)\n'                    # root handler outside the owner
            '    logging.root.setLevel(10)\n'
            '    logging.getLogger("pkg").setLevel(10)\n'                   # a named logger's level: configuration
            '    configure_process_logging()\n'                            # library code
            'if __name__ == "__main__":\n'
            '    configure_process_logging()\n')}, real=True)            # an entry point nobody recorded
        problems = [p for p in logging_violations(graph) if 'pkg.lib' in p]
        self.assertEqual(6, len(problems), problems)   # the last: an unrecorded __main__ module
        self.assertEqual(1, sum('at import time in pkg.lib::<module>, lines [3]' in p for p in problems), problems)
        self.assertEqual(1, sum('outside common.process_logging in pkg.lib::helper, lines [6, 7, 8]' in p
                                for p in problems), problems)
        self.assertEqual({'pkg.lib::<module>', 'pkg.lib::helper', 'pkg.lib::<main>'},
                         {p.split(' named in ')[1].split(',')[0] for p in problems if ' named in ' in p})

    def test_i_project_logger_namespaces_are_named_once_in_the_owner(self):
        """A namespace missing from the owner (its INFO hidden), an extra one, or a second list elsewhere fails."""
        source = (ROOT / 'tools/common/process_logging.py').read_text(encoding='utf-8')
        self.assertEqual(1, source.count(" 'search',"))
        graph = self._tree({'tools/common/process_logging.py': source.replace(" 'search',", " 'planted_extra',"),
                            'tools/livehtml/planted.py': "PROJECT_LOGGER_NAMESPACES = ('livehtml',)\n"}, real=True)
        problems = namespace_violations(graph)
        self.assertEqual(2, len(problems), problems)
        self.assertIn("missing ['search']", problems[1])
        self.assertIn("extra ['planted_extra']", problems[1])
        self.assertIn('named outside common.process_logging: tools/livehtml/planted.py:1', problems[0])
        self.assertEqual([], namespace_violations(build_graph()))

    def test_i_an_entry_point_that_stops_configuring_fails(self):
        """The negative control of the entry-point rule: serve_docs.main without its call."""
        source = (ROOT / 'tools/serve_docs.py').read_text(encoding='utf-8')
        call = '    """\n    configure_process_logging()\n'
        self.assertEqual(1, source.count(call))
        graph = self._tree({'tools/serve_docs.py': source.replace(call, '    """\n')}, real=True)
        problems = logging_violations(graph)
        self.assertEqual(1, len(problems), problems)
        self.assertIn('LOGGING_ENTRY_POINTS entry serve_docs::main no longer configures logging', problems[0])

    def test_i_indirect_configuration_forms_fail(self):
        """Review R2: imported config functions, a logger held in a name, getLogger imported, logging.disable."""
        graph = self._tree({'tools/pkg/forms.py': (
            'import logging\n'
            'import logging.config as logging_config\n'
            'from logging import basicConfig, getLogger\n'
            'from logging.config import dictConfig\n'
            'basicConfig()\n'                                              # 5: M1
            'dictConfig({"version": 1})\n'                                 # 6: M2
            '_log = logging.getLogger(__name__)\n'
            '_log.setLevel(logging.DEBUG)\n'                               # 8: M3, a module-level logger
            '_root = logging.getLogger()\n'
            '_root.addHandler(logging.NullHandler())\n'                    # 10: M4, a handler through a name
            'getLogger().setLevel(10)\n'                                   # 11: M5
            'logging.disable(logging.INFO)\n'                              # 12: M6
            'logging_config.fileConfig("x")\n'                             # 13
            'def helper():\n'
            '    from common.process_logging import use_debug_level\n'
            '    use_debug_level()\n'                                      # library code
            '    _log.removeHandler(None)\n'                               # 17: outside the owner
            'button = object()\n'
            'button.disable = print\n'
            'button.disable()\n')}, real=True)                            # not logging: not counted
        problems = [p for p in logging_violations(graph) if 'pkg.forms' in p]
        self.assertEqual(3, len(problems), problems)
        self.assertIn('at import time in pkg.forms::<module>, lines [5, 6, 8, 10, 11, 12, 13]', problems[0])
        self.assertIn('outside common.process_logging in pkg.forms::helper, lines [17]', problems[1])
        self.assertIn('configure_process_logging named in pkg.forms::helper, lines [16]', problems[2])

    def test_i_an_unrecorded_main_module_and_a_stale_exemption_fail(self):
        """Review R3: a module under tools/ that can run as a process configures logging or is recorded."""
        graph = self._tree({'tools/pkg/cli.py': 'def main():\n    print(1)\nif __name__ == "__main__":\n    main()\n',
                            'tools/check_source/planted.py': 'if __name__ == "__main__":\n    print(1)\n'},
                           real=True)
        planted = {**LOGGING_MAIN_EXEMPTIONS, 'gone.cli': LOGGING_MAIN_EXEMPTIONS['reduced_manual.fixture']}
        with unittest.mock.patch.dict(globals(), {'LOGGING_MAIN_EXEMPTIONS': planted}):
            problems = main_module_violations(graph)
        self.assertEqual(2, len(problems), problems)
        self.assertIn('pkg.cli (tools/pkg/cli.py) can run as a process but neither configures logging', problems[0])
        self.assertIn('LOGGING_MAIN_EXEMPTIONS entry gone.cli exempts no __main__ module', problems[1])

    def test_i_an_entry_point_that_configures_late_or_calls_its_initializer_fails(self):
        """Review N1/N2: the call is the first statement; get_pool only passes it as initializer=."""
        compiler = (ROOT / 'tools/translations/smart_mo_compile.py').read_text(encoding='utf-8')
        searcher = (ROOT / 'tools/search/index_searcher.py').read_text(encoding='utf-8')
        call, pool = '    configure_process_logging()\n    try:\n', 'initializer=configure_process_logging)'
        self.assertEqual((1, 1), (compiler.count(call), searcher.count(pool)))
        graph = self._tree({
            'tools/translations/smart_mo_compile.py': compiler.replace(call, '    x = 1\n' + call),
            'tools/search/index_searcher.py': searcher.replace(pool, pool + '; configure_process_logging()')},
            real=True)
        problems = logging_violations(graph)
        self.assertEqual(2, len(problems), problems)
        self.assertIn('search.index_searcher::get_pool must only pass configure_process_logging as initializer=',
                      problems[0])
        self.assertIn('translations.smart_mo_compile::main does not call configure_process_logging() as its first',
                      problems[1])

    def test_i_a_stdlib_logger_inside_sphinx_fails(self):
        """LR-1: an extension or a module it imports (index_builder) keeps the Sphinx logger; serve_docs may not."""
        stdlib_logger = '+\nimport logging as std_logging\n_planted = std_logging.getLogger(__name__)\n'
        graph = self._tree({'tools/search/index_builder.py': stdlib_logger, 'tools/serve_docs.py': stdlib_logger,
                            'build_files/extensions/peertube.py': '+\nfrom logging import getLogger\n'
                                                                  '_planted = getLogger("x")\n'}, real=True)
        problems = logging_violations(graph)
        self.assertEqual(2, len(problems), problems)
        self.assertTrue(all(p.startswith('Stdlib logger in ') and 'LR-1' in p for p in problems), problems)
        self.assertEqual({'search.index_builder::<module>', 'ext.peertube::<module>'},
                         {p.split()[3].rstrip(',') for p in problems})

    def test_i_module_level_logging_calls_configure_and_obtain_the_root_logger(self):
        """L3b review N1: logging.info(...) and its siblings run basicConfig() when the root has no handler."""
        graph = self._tree({
            'tools/pkg/rooted.py': ('import logging\n'
                                    'from logging import warning as warn_root\n'
                                    'logging.info("x")\n'                       # 3: import time
                                    'def helper(log):\n'
                                    '    warn_root("x")\n'                      # 5: outside the owner
                                    '    logging.log(20, "x")\n'                # 6
                                    '    log.info("x")\n'                       # a logger parameter: not counted
                                    '    logging.getLogger("pkg").info("x")\n'),  # a named logger: not counted
            'tools/search/index_builder.py': '+\ndef _planted():\n    import logging as std\n    std.error("x")\n',
            'tools/utils_maintenance/planted_cli.py': 'import logging\nif __name__ == "__main__":\n'
                                                      '    logging.warning("x")\n'}, real=True)
        problems = logging_violations(graph)
        rooted = [p for p in problems if 'pkg.rooted' in p]
        self.assertEqual(2, len(rooted), rooted)
        self.assertIn('at import time in pkg.rooted::<module>, lines [3]', rooted[0])
        self.assertIn('outside common.process_logging in pkg.rooted::helper, lines [5, 6]', rooted[1])
        builder = [p for p in problems if 'search.index_builder' in p]
        self.assertEqual(2, len(builder), builder)   # a configuration outside the owner, and a stdlib logger
        self.assertTrue(builder[0].startswith('Logging configured outside common.process_logging in '
                                              'search.index_builder::_planted'), builder)
        self.assertTrue(builder[1].startswith('Stdlib logger in search.index_builder::_planted, lines ['), builder)
        exempt = [p for p in problems if 'utils_maintenance.planted_cli' in p]
        self.assertEqual(['Logger obtained in utils_maintenance.planted_cli::<main>'],
                         [p.split(', lines')[0] for p in exempt if p.startswith('Logger obtained')], exempt)

    def test_i_a_sphinx_logger_outside_sphinx_fails(self):
        """L3d review N1, the converse of LR-1: serve_docs and the renderer use logging.getLogger."""
        graph = self._tree({
            'tools/serve_docs.py': '+\nfrom sphinx.util.logging import getLogger as _planted_get\n'
                                   '_planted = _planted_get(__name__)\n',
            'tools/translations/prewarmed_sphinx.py': '+\ndef _planted():\n    from sphinx.util import logging as sl\n'
                                                      '    return sl.getLogger(__name__)\n',
            'tools/search/index_builder.py': '+\nfrom sphinx.util import logging as _planted_sl\n'
                                            '_planted = _planted_sl.getLogger(__name__)\n',   # Sphinx side: allowed
            'tools/check_source/planted_sphinx.py': 'from sphinx.util.logging import getLogger as get\n'
                                                    '_log = get(__name__)\n'}, real=True)    # exempt: V5 only
        problems = logging_violations(graph)
        sphinx = [p for p in problems if p.startswith('Sphinx logger in ')]
        self.assertEqual(['serve_docs::<module>', 'translations.prewarmed_sphinx::_planted'],
                         [p.split()[3].rstrip(',') for p in sphinx], problems)
        self.assertTrue(all('runs outside Sphinx' in p for p in sphinx), sphinx)
        self.assertEqual(['Logger obtained in check_source.planted_sphinx::<module>'],
                         [p.split(', lines')[0] for p in problems if 'check_source.planted_sphinx' in p])

    def test_i_the_sphinx_logger_back_in_index_loader_fails(self):
        """CP8 C5e-2 (Conductor ruling, option A): index_loader runs only in the LiveHTML server, so its old Sphinx
        logger is refused there, and the plant also proves no import put it back on the Sphinx side."""
        graph = self._tree({'tools/search/index_loader.py': '+\nfrom sphinx.util.logging import getLogger as _get\n'
                                                             '_planted = _get(__name__)\n'}, real=True)
        sphinx = [p for p in logging_violations(graph) if p.startswith('Sphinx logger in ')]
        self.assertEqual(['search.index_loader::<module>'], [p.split()[3].rstrip(',') for p in sphinx], sphinx)

    def test_i_every_module_level_logging_function_is_a_root_call(self):
        """LOG-CHK review N1: each name of _LOGGING_ROOT_CALLS, through the module, configures."""
        calls = ''.join(f'    logging.{name}({"20, " if name == "log" else ""}"x")\n'
                        for name in sorted(_LOGGING_ROOT_CALLS))
        graph = self._tree({'tools/pkg/levels.py': 'import logging\ndef helper():\n' + calls}, real=True)
        self.assertEqual({'debug', 'info', 'warning', 'warn', 'error', 'exception', 'critical', 'log'},
                         _LOGGING_ROOT_CALLS)
        problems = [p for p in logging_violations(graph) if 'pkg.levels' in p]
        self.assertEqual(1, len(problems), problems)
        self.assertIn(f'pkg.levels::helper, lines {list(range(3, 3 + len(_LOGGING_ROOT_CALLS)))}', problems[0])

    def test_i_a_logging_import_late_and_deep_in_a_module_is_found(self):
        """LOG-CHK review N2: the import pass reads every node of the module, not a prefix of the walk."""
        earlier = ''.join(f'value_{n} = [{n}, ({n}, {{"k": {n}}})]\n' for n in range(40))
        graph = self._tree({'tools/pkg/late_import.py': (
            earlier +
            'def outer():\n'
            '    class Holder:\n'
            '        def method(self):\n'
            '            import logging as late_logging\n'
            '            late_logging.info("x")\n'   # a root call: found only through the import
            '    return Holder\n')}, real=True)
        problems = [p for p in logging_violations(graph) if 'pkg.late_import' in p]
        self.assertEqual(1, len(problems), problems)
        self.assertIn(f'lines [{len(earlier.splitlines()) + 5}]', problems[0])

    def test_i_a_logger_assigned_late_and_deep_in_a_module_is_found(self):
        """R66 review N2: the assignment pass reads every node of the module, not a prefix of the walk."""
        earlier = ''.join(f'value_{n} = [{n}, ({n}, {{"k": {n}}})]\n' for n in range(40))
        graph = self._tree({'tools/pkg/late.py': (
            'import logging\n' + earlier +
            'def outer():\n'
            '    class Holder:\n'
            '        def method(self):\n'
            '            _late = logging.getLogger("pkg.late")\n'
            '            _late.addHandler(logging.NullHandler())\n'
            '    return Holder\n')}, real=True)
        problems = [p for p in logging_violations(graph) if 'pkg.late' in p]
        self.assertEqual(1, len(problems), problems)
        self.assertIn('outside common.process_logging in pkg.late::', problems[0])
        self.assertIn(f'lines [{len(earlier.splitlines()) + 6}]', problems[0])

    def test_i_an_exempted_module_that_obtains_a_logger_fails(self):
        """Review V5: an exemption holds "while it obtains no logger", stdlib or Sphinx, in any import form."""
        graph = self._tree({
            'tools/utils_maintenance/planted_cli.py': 'import logging\n_log = logging.getLogger(__name__)\n'
                                                      'if __name__ == "__main__":\n    _log.warning("x")\n',
            'tools/check_source/planted_sphinx.py': 'from sphinx.util.logging import getLogger as get\n'
                                                    '_log = get(__name__)\n',
            'tools/reduced_manual/fixture.py': '+\ndef _planted():\n    from sphinx.util import logging as sl\n'
                                               '    return sl.getLogger("x")\n',
            'tools/check_source/planted_module.py': 'import sphinx.util.logging\n'
                                                    '_log = sphinx.util.logging.getLogger(__name__)\n',
            # Not exempt: a recorded entry point may obtain a logger.
            'tools/resources/prepared_tree.py': '+\nimport logging as _planted_logging\n'
                                                '_planted = _planted_logging.getLogger(__name__)\n'}, real=True)
        problems = [p for p in logging_violations(graph) if p.startswith('Logger obtained in ')]
        self.assertEqual(['check_source.planted_module::<module>', 'check_source.planted_sphinx::<module>',
                          'reduced_manual.fixture::_planted', 'utils_maintenance.planted_cli::<module>'],
                         [p.split()[3].rstrip(',') for p in problems], problems)
        self.assertTrue(all('only while it obtains no logger' in p for p in problems), problems)
        self.assertIn(': utils_maintenance is exempt', problems[3])

    def test_e_babel_po_io_outside_the_owner_fails(self):
        graph = self._tree({'tools/pkg/reader.py': 'from babel.messages.pofile import read_po\n',
                            'tools/pkg/other.py': 'import polib\n'})
        self.assertEqual(2, sum('PO catalogue I/O outside its owner' in p for p in po_io_violations(graph)))

    def test_g_an_undocumented_switch_fails(self):
        graph = self._tree({'tools/pkg/flags.py': "ENV_NEW = 'BF_PLANTED_SWITCH'\n",
                            str(SWITCH_INVENTORY): 'BF_LIVE and BF_SHARED_{ROOT,LINK_MODE} are documented.\n'})
        self.assertEqual({'BF_LIVE', 'BF_SHARED_ROOT', 'BF_SHARED_LINK_MODE'}, documented_switches(graph.root))
        self.assertEqual(1, len(switch_violations(graph)))

    def test_g_a_retired_switch_read_again_fails(self):
        """Review of C3e SF4: a name the inventory lists as retired fails, though its history still names it."""
        graph = self._tree({'tools/pkg/flags.py': "ENV_OLD = 'BF_OLD_SWITCH'\nENV_KEPT = 'BF_KEPT'\n",
                            str(SWITCH_INVENTORY): '| BF_OLD_SWITCH and BF_KEPT | history |\n'
                                                   f'{RETIRED_SWITCHES} BF_OLD_{{SWITCH,OTHER}}.\n'})
        self.assertEqual({'BF_OLD_SWITCH', 'BF_OLD_OTHER'}, retired_switches(graph.root))
        self.assertEqual({'BF_KEPT'}, documented_switches(graph.root))
        problems = switch_violations(graph)
        self.assertEqual(1, len(problems), problems)
        self.assertIn('Switch BF_OLD_SWITCH (tools/pkg/flags.py:1) is retired', problems[0])

    def test_g_the_c3e_lane_switches_are_retired(self):
        """CP8 C3e: the four folded MIHR lane switches are listed as retired in the real inventory."""
        self.assertLessEqual({'BF_LIVEHTML_MIHR_FRAGMENT', 'BF_LIVEHTML_MIHR_AUTHORITATIVE', 'BF_LIVEHTML_MIHR_GROUPED',
                              'BF_LIVEHTML_MIHR_MULTIDOC'}, retired_switches(ROOT))
        graph = self._tree({'tools/translations/mihr_reconciliation.py':
                            "+\n\ndef _planted():\n    return 'BF_LIVEHTML_MIHR_MULTIDOC'\n"}, real=True)
        self.assertTrue(any('BF_LIVEHTML_MIHR_MULTIDOC' in p and 'retired' in p for p in switch_violations(graph)))

    def test_g_the_c5c_managed_mode_switches_are_retired(self):
        """CP8 C5c (M4-a): the stage aliases and the partition switch are listed as retired in the real inventory."""
        names = {'BF_SHARED_STAGE5D', 'BF_SHARED_STAGE6', 'BF_LIVEHTML_MIHR_PARTITION'}
        self.assertLessEqual(names, retired_switches(ROOT))
        self.assertFalse(names & documented_switches(ROOT))
        graph = self._tree({'tools/common/build_config.py': "+\n\ndef _planted():\n    return 'BF_SHARED_STAGE6'\n"},
                           real=True)
        self.assertTrue(any('BF_SHARED_STAGE6' in p and 'retired' in p for p in switch_violations(graph)))

    def test_g_the_c5c_folded_mihr_switches_are_retired(self):
        """CP8 C5c (M4-b): the switches folded into BF_LIVEHTML_MIHR are listed as retired in the real inventory."""
        names = {'BF_LIVEHTML_MIHR_SYNC_FIND', 'BF_LIVEHTML_MIHR_DOM', 'BF_LIVEHTML_FAST',
                 'BF_LIVEHTML_BACKGROUND_SEARCH', 'BF_LIVEHTML_INCREMENTAL_RECOVERY'}
        self.assertLessEqual(names, retired_switches(ROOT))
        self.assertFalse(names & documented_switches(ROOT))
        graph = self._tree({'tools/serve_docs.py': "+\n\ndef _planted():\n    return 'BF_LIVEHTML_MIHR_DOM'\n"},
                           real=True)
        self.assertTrue(any('BF_LIVEHTML_MIHR_DOM' in p and 'retired' in p for p in switch_violations(graph)))

    def test_h_a_retired_symbol_reintroduced_fails(self):
        """RET-2: a definition, an import, an attribute and a pattern match of a retired name each fail."""
        graph = self._tree({
            'tools/pkg/gate.py': 'def gains_reading_hint(node):\n    return False\n',
            'tools/pkg/user.py': 'from translations.render_acknowledgement import mark_seed_discarded as mark\n',
            'tools/pkg/attr.py': 'import warm_start\nFILES = warm_start.UNBUILT_OUTPUT_FILES\n',
            'tools/pkg/css.py': 'PILL_PLANTED_CSS_CLASS = "x"\n',
            'tools/pkg/bare.py': 'PILL_CSS_CLASS = "x"\n',
        })
        problems = retired_symbol_violations(graph)
        for name, where in (('gains_reading_hint', 'tools/pkg/gate.py:1'), ('mark_seed_discarded', 'user.py:1'),
                            ('UNBUILT_OUTPUT_FILES', 'tools/pkg/attr.py:2'),
                            ('PILL_PLANTED_CSS_CLASS', 'tools/pkg/css.py:1'), ('PILL_CSS_CLASS', 'tools/pkg/bare.py:1')):
            self.assertEqual(1, sum(f'Retired symbol {name} (' in p and where in p for p in problems), problems)
        self.assertEqual(5, len(problems), problems)

    def test_h_the_count_based_pin_deletion_cannot_come_back(self):
        """CP8 C5 L1 (RET-1, auditor R45-2): the retention count, its helper, constant and report field.

        ``keep`` is retired in ``translations.environment_git`` only (a parameter there, an import from it); a
        ``keep=`` keyword in another module's call is not caught by check h, but ``EnvironmentGit.retain``
        would then reject it with a ``TypeError``.
        """
        graph = self._tree({'tools/translations/environment_git.py':
                            '+\n\ndef _planted(self, protected, keep=None):\n    return RETAINED_PINS, keep\n',
                            'tools/pkg/user.py': 'from translations.environment_git import RetentionMetric\n'
                                                'DROPPED = RetentionMetric.PINS_DROPPED\n'
                                                'def _retire_pins():\n    pass\n'}, real=True)
        problems = retired_symbol_violations(graph)
        for name, where in (('keep', 'environment_git.py'), ('RETAINED_PINS', 'environment_git.py'),
                            ('PINS_DROPPED', 'tools/pkg/user.py:2'), ('_retire_pins', 'tools/pkg/user.py:3')):
            self.assertTrue(any(f'Retired symbol {name} (' in p and where in p for p in problems), (name, problems))

    def test_h_every_binding_form_of_a_retired_name_fails(self):
        """C2: keyword arguments, global/nonlocal, except-as and match captures are names too."""
        planted = {
            'keyword.py': 'f(gains_reading_hint=1)\n',
            'global.py': 'def f():\n    global ReadingHintAttr\n',
            'nonlocal.py': 'def f():\n    is_reading_label = 1\n    def g():\n        nonlocal is_reading_label\n',
            'except.py': 'try:\n    pass\nexcept Exception as message_reading_hint:\n    pass\n',
            'match_as.py': 'match x:\n    case [ReadingHintSide]:\n        pass\n',
            'match_star.py': 'match x:\n    case [*reset_navigation_cache]:\n        pass\n',
            'match_rest.py': 'match x:\n    case {**ReadingHintTranslator}:\n        pass\n',
        }
        graph = self._tree({f'tools/pkg/{name}': source for name, source in planted.items()})
        problems = retired_symbol_violations(graph)
        for name in planted:
            self.assertTrue(any(f'tools/pkg/{name}:' in p for p in problems), (name, problems))

    def test_h_an_identifier_string_naming_a_retired_symbol_fails(self):
        """Strings: getattr, __all__ and importlib keys; docstrings and hyphenated class values do not count."""
        graph = self._tree({
            'tools/pkg/dyn.py': 'import translations.render_acknowledgement as ra\n'
                                "mark = getattr(ra, 'mark_seed_discarded')\n",
            'tools/pkg/api.py': "__all__ = ['gains_reading_hint']\n",
            'tools/pkg/imp.py': "import importlib\nm = importlib.import_module('x')._install_reading_hints\n"
                                "n = vars(m)['UNBUILT_OUTPUT_FILES']\n",
        })
        problems = retired_symbol_violations(graph)
        for name, where in (('mark_seed_discarded', 'dyn.py:2'), ('gains_reading_hint', 'api.py:1'),
                            ('_install_reading_hints', 'imp.py:2'), ('UNBUILT_OUTPUT_FILES', 'imp.py:3')):
            self.assertEqual(1, sum(f'Retired symbol {name} (' in p and where in p for p in problems), problems)

    def test_h_a_qualified_retired_symbol_fails_only_for_its_module(self):
        """C5b: ``configure`` is retired in resources.sphinx_static_assets only; elsewhere it is a free name."""
        owner = 'tools/resources/sphinx_static_assets.py'
        graph = self._tree({
            owner: '+\n\ndef configure(repo, root, codes):\n    return None\n',
            'tools/pkg/user.py': 'def f():\n    from resources.sphinx_static_assets import configure\n',
            'tools/pkg/alias.py': 'import resources.sphinx_static_assets as s\ns.configure\n',
            'tools/pkg/dotted.py': 'import resources.sphinx_static_assets\nresources.sphinx_static_assets.configure\n',
            'tools/pkg/key.py': 'import resources.sphinx_static_assets as s\ngetattr(s, "configure")\n',
            'tools/pkg/other.py': 'import logging\ndef configure():\n    logging.basicConfig()\nconfigure()\n',
        }, real=True)
        problems = retired_symbol_violations(graph)
        for where in (owner + ':', 'tools/pkg/user.py:2', 'tools/pkg/alias.py:2', 'tools/pkg/dotted.py:2',
                      'tools/pkg/key.py:2'):
            self.assertTrue(any('configure' in p and where in p for p in problems), (where, problems))
        self.assertFalse(any('tools/pkg/other.py' in p for p in problems), problems)
        alone = self._tree({'tools/pkg/other.py': 'def configure():\n    pass\n'})
        self.assertEqual([], retired_symbol_violations(alone))

    def test_h_a_qualified_extension_symbol_read_through_a_flat_import_fails(self):
        """CP8 C5 L5 N7: an extension imported by its bare name (``import repeatable_extract``) is ``ext.*``."""
        for planted in ('    import repeatable_extract\n    return repeatable_extract.build_envelope\n',
                        '    import repeatable_builder as rb\n    return rb._write_fingerprint\n',
                        '    from repeatable_extract import build_envelope\n    return build_envelope\n',
                        # S2: the package spelling of the same extension.
                        '    import build_files.extensions.repeatable_extract\n'
                        '    return build_files.extensions.repeatable_extract.build_envelope\n'):
            graph = self._tree({'tools/translations/mihr_authoritative.py': '+\n\ndef _planted():\n' + planted},
                               real=True)
            problems = retired_symbol_violations(graph)
            self.assertTrue(any('mihr_authoritative.py' in p and 'ext.repeatable_' in p for p in problems),
                            (planted, problems))
        # Control C1: the generic name outside its former module is not retired.
        other = self._tree({'tools/common/scratch.py': '+\n\ndef _write_fingerprint(app, fingerprint):\n'
                                                      '    return None\n'}, real=True)
        self.assertEqual([], retired_symbol_violations(other))
        # Control N4: ``import a.b`` binds ``a``, not ``a.b``, so ``a.x`` is no read of ``a.b``.
        dotted = self._tree({'tools/translations/mihr_authoritative.py':
                             '+\n\ndef _planted():\n    import common.durability\n    return common.scratch\n'},
                            real=True)
        misread = [r for r in module_reads(dotted)
                   if r[0] == 'translations.mihr_authoritative' and r[2:] == ('common.durability', 'scratch')]
        self.assertEqual([], misread)

    def test_h_a_qualified_entry_whose_module_is_gone_fails(self):
        """S6: a moved or renamed owner would silently stop enforcing its qualified entry."""
        moved = self._tree({'tools/resources/other_assets.py': 'X = 1\n'})
        problems = retired_owner_violations(moved)
        qualified = [key for key in RETIRED_SYMBOLS if '::' in key]
        self.assertEqual(len(qualified), len(problems), problems)
        for key in qualified:
            self.assertTrue(any(key in problem for problem in problems), (key, problems))
        self.assertEqual([], retired_owner_violations(self._tree({}, real=True)))

    def test_b_resources_importing_the_launcher_again_fails(self):
        """C5b: the resources-to-launcher edge (C10) is gone; planting it back fails layers, cycles and _parse."""
        graph = self._tree({'tools/resources/sphinx_static_assets.py':
                            '+\n\ndef _planted():\n    import launcher\n    return launcher._parse\n'}, real=True)
        self.assertTrue(any("('resources.sphinx_static_assets', 'launcher')" in p for p in layer_violations(graph)))
        self.assertTrue(cycle_violations(graph))
        self.assertTrue(any('_parse' in p for p in private_violations(graph)))

    def test_h_the_retired_list_never_shrinks(self):
        """R37-1: removing an entry below the floor fails; so does an entry without its reason."""
        fewer = dict(list(RETIRED_SYMBOLS.items())[1:])
        self.assertEqual(1, len(retired_list_violations(fewer)), retired_list_violations(fewer))
        unexplained = {**RETIRED_SYMBOLS, 'planted_name': Entry('owner', PERMANENT + 'x', '')}
        self.assertEqual(1, len(retired_list_violations(unexplained)))
        self.assertEqual([], retired_list_violations())

    def test_h_history_in_strings_and_docstrings_is_not_a_symbol(self):
        """Docstrings, prose and non-identifier values (the browser's live pill class) do not use a retired name."""
        graph = self._tree({'tools/pkg/doc.py': '"""gains_reading_hint and i18n_en_hint were retired."""\n'
                                                "CLASS = 'i18n-en-hint'  # was PILL_EN_CSS_CLASS\n"
                                                "NOTE = 'mark_seed_discarded was retired'\n"
                                                'def f():\n    """ReadingHintAttr"""\n'})  # an identifier-only docstring
        self.assertEqual([], retired_symbol_violations(graph))


def report(root: Path = ROOT) -> None:
    """Print the measured state of every check (used to record the graph after each increment)."""
    graph = build_graph(root)
    runtime, top = graph.pairs(), graph.pairs({TOP})
    print(f'{len(graph.modules)} modules, {len(runtime)} runtime module edges, {len(top)} top-level')
    for component in strongly_connected(runtime):
        print(f'runtime SCC ({len(component)}): {", ".join(component)}')
    uses = private_uses(graph)
    print(f'private cross-module uses: {len(uses)} ({len({(s, d, n) for s, _, d, n in uses})} distinct names)')
    for kind, found in infrastructure_sites(graph).items():
        for key, value in sorted(found.items()):
            print(f'{kind} {key}: {value}')
    for problem in all_violations(graph):
        print('PROBLEM', problem)


if __name__ == '__main__':
    report(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT)
