"""The profilers' string targets still name the functions they mean (auditor LN-3, CP8 C5j Group A).

``tests/manual_phase_profile/sitecustomize.py`` and ``tests/manual_read_audit/sitecustomize.py`` attribute time
and counts to phases by matching the running code object's name and file against strings: their tables
(``{name: (path suffix, label)}``) and their inline tests (``function == 'run' and filename.endswith(...)``). A
retirement, rename or move of a function leaves such a string matching nothing, and the profile silently loses
the phase. Each target must name a function its file defines, by the name the profiler compares:
``co_qualname`` (``Class.method``, ``outer.<locals>.inner``; a plain name is then a top-level function) or
``co_name`` (any function or method of that name). Which one is read from the profiler itself.

Covered: every table entry and inline test naming a file of this repository (an inline test naming several
files passes when one of them defines the name; a file outside the repository is read where Python finds it),
and the read audit's resource-digest names, which match any file.
"""

import ast
import hashlib
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROFILERS = ('tests/manual_phase_profile/sitecustomize.py', 'tests/manual_read_audit/sitecustomize.py')
PROJECT_PREFIXES = ('/tools/', '/build_files/')
# A suffix may also start at a package of tools/ (``/search/section_map.py``).
TOOL_PACKAGES = frozenset(path.name for path in (ROOT / 'tools').iterdir() if path.is_dir())
QUALIFIED, PLAIN = 'co_qualname', 'co_name'
# The read audit's resource-digest names match any file. Those defined outside this repository, by owner.
EXTERNAL_DIGESTS = {'digest': 'hashlib hash objects (C)', 'file_digest': 'hashlib.file_digest',
                    '_file_checksum_inner': 'sphinx.builders.html._assets'}


class Target:
    """A name the profiler compares, how it compares it, and the files it accepts (empty: any file)."""

    def __init__(self, name: str, kind: str, suffixes: tuple[str, ...], line: int):
        self.name, self.kind, self.suffixes, self.line = name, kind, suffixes, line

    def __repr__(self):
        return f'{self.name} ({self.kind}, line {self.line}, {", ".join(self.suffixes) or "any file"})'


def _strings(node) -> tuple[str, ...] | None:
    """The string constants of a constant, tuple or set, or None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return (node.value,)
    if isinstance(node, (ast.Tuple, ast.Set)) and all(
            isinstance(element, ast.Constant) and isinstance(element.value, str) for element in node.elts):
        return tuple(element.value for element in node.elts)
    return None


def _kind_of(node, kinds: dict[str, str]) -> str | None:
    """co_qualname or co_name when *node* reads one: directly, or through a variable assigned from it."""
    if isinstance(node, ast.Attribute) and node.attr in (QUALIFIED, PLAIN):
        return node.attr
    return kinds.get(node.id) if isinstance(node, ast.Name) else None


def _ends_with(node) -> tuple[str, ...] | None:
    """The suffixes of ``filename.endswith(...)``."""
    is_call = (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
               and node.func.attr == 'endswith' and len(node.args) == 1)
    return _strings(node.args[0]) if is_call else None


def _is_project(suffix: str) -> bool:
    parts = suffix.split('/')
    return suffix.startswith(PROJECT_PREFIXES) or (len(parts) > 1 and parts[1] in TOOL_PACKAGES)


def _at(node) -> tuple[int, int]:
    return node.lineno, node.col_offset


def _project_file_sites(tree) -> dict[tuple[int, int], str]:
    """Where the profiler names a project ``.py`` file to match a running function's file: position -> source.

    A ``<name>.endswith(...)`` test on a variable, and a table whose values start with a suffix. A test on a
    computed value (``str(arg).endswith(...)`` over a command's arguments) matches a command, not a function.
    """
    def names_project_file(suffixes):
        return bool(suffixes) and any(_is_project(s) and s.endswith('.py') for s in suffixes)

    sites = {}
    for node in ast.walk(tree):
        is_variable_test = (_ends_with(node) is not None and isinstance(node.func.value, ast.Name)
                            and names_project_file(_ends_with(node)))
        is_table = isinstance(node, ast.Dict) and any(
            isinstance(value, ast.Tuple) and value.elts and names_project_file(_strings(value.elts[0]))
            for value in node.values)
        if is_variable_test or is_table:
            sites[_at(node)] = ast.unparse(node)[:100]
    return sites


def _comparison(node, kinds) -> tuple[str, tuple[str, ...]] | None:
    """(kind, names) of ``<name> == 'x'`` or ``<name> in {'x', 'y'}``."""
    if not (isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.Eq, ast.In))):
        return None
    kind, names = _kind_of(node.left, kinds), _strings(node.comparators[0])
    return (kind, names) if kind and names else None


def _assigned(tree, accepts) -> dict[str, ast.AST]:
    """Variable -> assigned value, for every simple assignment whose value *accepts* takes."""
    return {target.id: node.value for node in ast.walk(tree) if isinstance(node, ast.Assign) and accepts(node.value)
            for target in node.targets if isinstance(target, ast.Name)}


def _table_kinds(tree, tables, kinds) -> dict[str, str]:
    """Table -> the name kind it is looked up by: ``TABLE.get(name)``, ``TABLE[name]`` or ``name in TABLE``."""
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'get':
            table, key = node.func.value, node.args[0]
        elif isinstance(node, ast.Subscript):
            table, key = node.value, node.slice
        elif isinstance(node, ast.Compare) and isinstance(node.ops[0], ast.In):
            table, key = node.comparators[0], node.left
        else:
            continue
        if isinstance(table, ast.Name) and table.id in tables and _kind_of(key, kinds):
            found[table.id] = _kind_of(key, kinds)
    return found


def _targets(profiler: str) -> list[Target]:
    """Every name the profiler compares against a code object's name, with its kind and accepted files."""
    return _scan(profiler)[0]


def _scan(profiler: str) -> tuple[list[Target], set[tuple[int, int]], dict[tuple[int, int], str]]:
    """(targets, the positions of the file tests and tables they were read from, every project-file site)."""
    tree = ast.parse((ROOT / profiler).read_text(encoding='utf-8'))
    read = set()
    kinds = {name: value.attr for name, value in _assigned(
        tree, lambda value: isinstance(value, ast.Attribute) and value.attr in (QUALIFIED, PLAIN)).items()}
    tables = _assigned(tree, lambda value: isinstance(value, ast.Dict))
    found = []
    for table, kind in _table_kinds(tree, tables, kinds).items():
        read.add(_at(tables[table]))
        for key, value in zip(tables[table].keys, tables[table].values):
            suffix = _strings(value.elts[0]) if isinstance(value, ast.Tuple) and value.elts else None
            if suffix and _is_project(suffix[0]):
                found.append(Target(key.value, kind, suffix, key.lineno))
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and (match := _comparison(node.test, kinds)):    # a name test alone
            found.extend(Target(name, match[0], (), node.lineno) for name in match[1])
        if not (isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And)):
            continue
        matches = [match for value in node.values if (match := _comparison(value, kinds))]
        tests = [value for value in node.values if _ends_with(value)]
        if len(matches) == 1 and len(tests) == 1 and any(map(_is_project, _ends_with(tests[0]))):
            read.add(_at(tests[0]))
            found.extend(Target(name, matches[0][0], _ends_with(tests[0]), node.lineno) for name in matches[0][1])
    return found, read, _project_file_sites(tree)


def _defined(path: Path) -> dict[str, set[str]]:
    """The qualified names (co_qualname) and the plain names (co_name) of every function *path* defines."""
    names = {QUALIFIED: set(), PLAIN: set()}

    def visit(node, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names[QUALIFIED].add(prefix + child.name)
                names[PLAIN].add(child.name)
                visit(child, f'{prefix}{child.name}.<locals>.')
            elif isinstance(child, ast.ClassDef):
                visit(child, f'{prefix}{child.name}.')
            else:
                visit(child, prefix)

    visit(ast.parse(path.read_text(encoding='utf-8')), '')
    return names


def _file(suffix: str) -> Path | None:
    """The file a suffix names: in this repository, or (outside it) where Python imports it from."""
    if suffix.startswith(PROJECT_PREFIXES):
        return ROOT / suffix.lstrip('/')
    if _is_project(suffix):
        return ROOT / 'tools' / suffix.lstrip('/')
    try:
        spec = importlib.util.find_spec(suffix.strip('/').removesuffix('.py').replace('/', '.'))
    except ImportError:
        return None
    return Path(spec.origin) if spec and spec.origin and spec.origin.endswith('.py') else None


def _project_names(kind: str) -> set[str]:
    files = (path for prefix in PROJECT_PREFIXES for path in (ROOT / prefix.strip('/')).rglob('*.py'))
    return set().union(*(_defined(path)[kind] for path in files))


def _unresolved(targets: list[Target]) -> list[str]:
    missing, anywhere = [], {}
    for target in targets:
        if target.suffixes:
            files = [path for path in map(_file, target.suffixes) if path is not None and path.is_file()]
            if not files:
                missing.append(f'{target}: no such file')
            elif not any(target.name in _defined(path)[target.kind] for path in files):
                missing.append(f'{target}: not defined there')
        elif target.name not in EXTERNAL_DIGESTS:
            if target.kind not in anywhere:
                anywhere[target.kind] = _project_names(target.kind)
            if target.name not in anywhere[target.kind]:
                missing.append(f'{target}: defined in no project file')
    return missing


@pytest.mark.parametrize('profiler', PROFILERS)
def test_every_target_of_the_profiler_resolves(profiler):
    targets = _targets(profiler)
    assert targets, f'{profiler}: no targets found; the profiler changed shape'
    assert _unresolved(targets) == []


@pytest.mark.parametrize('profiler', PROFILERS)
def test_every_project_file_the_profiler_names_is_read(profiler):
    """Completeness (C5J-A2-N1): a file test or table in a shape this reader does not know is reported, not skipped.

    For example ``function == 'f' and (filename.endswith(a) or filename.endswith(b))``.
    """
    _, read, sites = _scan(profiler)
    assert sites, f'{profiler}: no project file named; the profiler changed shape'
    assert {at: source for at, source in sites.items() if at not in read} == {}


def test_each_profiler_is_read_with_its_own_name_semantics():
    """The phase profiler compares co_qualname, the read audit co_name; tables and inline tests are both read."""
    phase, audit = (_targets(profiler) for profiler in PROFILERS)
    assert {t.kind for t in phase} == {QUALIFIED}
    assert ('run', ('/tools/launcher.py',)) in {(t.name, t.suffixes) for t in phase}
    assert {('Coordinator.process', QUALIFIED), ('_validate_resource', PLAIN), ('_scan_rst', PLAIN),
            ('refresh_shared_static', PLAIN), ('run', PLAIN), ('_sha256_file', PLAIN)} <= {
        (t.name, t.kind) for t in audit}
    digests = {t.name for t in audit if not t.suffixes}
    assert set(EXTERNAL_DIGESTS) <= digests, 'an external digest name is no longer compared: drop it here'


def test_the_external_digest_names_exist_where_recorded():
    assert hasattr(hashlib, 'file_digest') and hasattr(hashlib.sha256(), 'digest')
    assert '_file_checksum_inner' in _defined(_file('/sphinx/builders/html/_assets.py'))[PLAIN]


def test_a_retired_or_moved_target_is_reported():
    """Negative controls: a missing name, a missing file, and a plain name that exists only as a method."""
    module = '/tools/translations/smart_mo_compile.py'
    assert _unresolved([Target('IncrementalCompiler._compile_locked', QUALIFIED,
                               ('/tools/translations/incremental_compiler.py',), 1),
                        Target('_write_cache', QUALIFIED, (module,), 2)]) == []
    assert _unresolved([Target('_msgid_of', PLAIN, (module,), 1),
                        Target('run', PLAIN, ('/tools/translations/no_such_module.py',), 2),
                        Target('run', QUALIFIED, ('/tools/translations/prewarmed_sphinx.py',), 3)]) == [
        f'_msgid_of (co_name, line 1, {module}): not defined there',
        'run (co_name, line 2, /tools/translations/no_such_module.py): no such file',
        'run (co_qualname, line 3, /tools/translations/prewarmed_sphinx.py): not defined there']
