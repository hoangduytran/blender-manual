"""CP8 line-category measurement of committed revisions (read-only: blobs read through git, nothing written in the repo).

Usage:  python3 code_categories.py <repo> <outdir> <label>=<rev> [<label>=<rev> ...]
        python3 code_categories.py --explain <repo> <rev> <path>      (line-by-line listing for hand checks)

Two independent axes, both applied identically to every revision:

1. File group (whole file, by path; Python files only, other sources reported by physical lines):
   production   build_files/**, tools/**, manual/conf.py (the CODE-CONSOLIDATION-REPORT scope)
                minus the files named in GENERATED and DIAGNOSTIC below
   generated    GENERATED: tools/git/sha1_to_rev.py (inherited table, 9,284 of 9,287 lines are data rows)
   diagnostic   DIAGNOSTIC: opt-in diagnostics and test infrastructure living under tools/
                (classification of cp8-analysis/report-inventory-dead.md: Dg and T)
   test_suite   tests/**: test_*.py, conftest.py, mihr_fixture.py, tests/**/data/**/generate.py (pytest and its fixtures)
   test_harness tests/** otherwise: tests/conductor harnesses, Full-Manual harnesses, sitecustomize probes, exporters
   evidence     docs/**.py: reviewer-pack and cp8-analysis scripts (conductor evidence tooling)

2. Line category (every physical line exactly once, by its FIRST TOKEN, using tokenize + ast):
   blank        no token starts on the line and the line is not inside a multi-line token
   comment      first token is a COMMENT
   docstring    first token (or the multi-line string token covering the line) belongs to a module,
                class or function docstring (ast: body[0] is an Expr of a str Constant)
   import       first token lies in an Import / ImportFrom statement (any scope)
   all          first token lies in an assignment to __all__
   constant     first token lies in an assignment (Assign/AnnAssign with value) outside any function body,
                at module or class level, whose targets are all names and either every name is
                UPPER_CASE (PEP 8 constant) or the value is a literal (ast.literal_eval succeeds);
                this covers module constants and the configuration assignments of conf.py
   type_decl    type-only declarations: Enum members (class with an Enum/Flag base: plain name assignments),
                dataclass / NamedTuple fields (AnnAssign in the class body), the whole body of TypedDict and
                Protocol classes, bare annotations without value (`x: T`), __slots__, type aliases
   decorator    first token lies in a decorator expression (including the `@`)
   def_header   first token lies in a def / async def statement before its body (signature lines)
   class_header first token lies in a class statement before its body (bases, keywords)
   executable   everything else: statements in function bodies, control flow (including `else:`/`except:`),
                module- or class-level assignments that are neither constants nor declarations, calls, etc.
   Innermost statement wins: a statement paints the lines whose first token lies inside its span,
   its children repaint theirs. A continuation line of a multi-line string (or f-string part) takes the
   category of the line on which that token starts. Comments inside a multi-line expression are comments.

Derived groups:  declaration overhead = import + all + constant + type_decl + decorator
                 headers              = def_header + class_header (counted separately)
                 documentation        = comment + docstring
Self-check: for every file  blank+comment+docstring+import+all+constant+type_decl+decorator+def_header
            +class_header+executable == physical lines (len(readlines)); a failure aborts.
legacy_sloc reproduces the earlier metric (non-blank lines not starting with '#', str.splitlines) to tie out.
"""
import ast
import csv
import io
import json
import re
import subprocess
import sys
import tokenize
from collections import Counter

CATEGORIES = ('blank', 'comment', 'docstring', 'import', 'all', 'constant', 'type_decl', 'decorator',
              'def_header', 'class_header', 'executable')
DECLARATION = ('import', 'all', 'constant', 'type_decl', 'decorator')
GROUPS = ('production', 'generated', 'diagnostic', 'test_suite', 'test_harness', 'evidence', 'other')
PRODUCTION_ROOTS = ('build_files/', 'tools/', 'manual/conf.py')
GENERATED = frozenset({'tools/git/sha1_to_rev.py'})
DIAGNOSTIC = frozenset({'tools/livehtml/serving_trace.py', 'tools/translations/mihr_profile.py',
                        'tools/reduced_manual/fixture.py'})
OTHER_SOURCE_EXT = ('.js', '.css', '.html', '.sh')
CONSTANT_NAME = re.compile(r'_*[A-Z][A-Z0-9_]*')
ENUM_BASE = re.compile(r'.*(Enum|Flag)')
FIELD_CLASS_BASES = frozenset({'NamedTuple'})
BODY_TYPE_BASES = frozenset({'TypedDict', 'Protocol'})
SKIP_TOKENS = frozenset({tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER,
                         tokenize.ENCODING})


def group_of(path):
    if path in GENERATED:
        return 'generated'
    if path in DIAGNOSTIC:
        return 'diagnostic'
    if path.startswith(PRODUCTION_ROOTS):
        return 'production'
    if path.startswith('tests/'):
        name = path.rsplit('/', 1)[-1]
        suite = (name.startswith('test_') or name in ('conftest.py', 'mihr_fixture.py')
                 or ('/data/' in path and name == 'generate.py'))
        if suite:
            return 'test_suite'
        return 'test_harness'
    if path.startswith('docs/'):
        return 'evidence'
    return 'other'


def base_names(cls):
    names = set()
    for b in cls.bases:
        node = b.value if isinstance(b, ast.Subscript) else b
        if isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.Name):
            names.add(node.id)
    return names


def is_dataclass(cls):
    for d in cls.decorator_list:
        node = d.func if isinstance(d, ast.Call) else d
        name = node.attr if isinstance(node, ast.Attribute) else getattr(node, 'id', '')
        if name == 'dataclass':
            return True
    return False


def target_names(targets):
    names = []
    for t in targets:
        if isinstance(t, ast.Name):
            names.append(t.id)
        elif isinstance(t, (ast.Tuple, ast.List)) and all(isinstance(e, ast.Name) for e in t.elts):
            names.extend(e.id for e in t.elts)
        else:
            return None
    return names


def is_literal(value):
    try:
        ast.literal_eval(value)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return False
    return True


def is_docstring(stmt, parent_body):
    return (parent_body and parent_body[0] is stmt and isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str))


def statement_category(stmt, scope, cls_kind):
    """Category a statement paints over its own span (children repaint). scope: module|class|function."""
    if isinstance(stmt, (ast.Import, ast.ImportFrom)):
        return 'import'
    if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return 'type_decl' if cls_kind == 'body_type' else 'def_header'
    if isinstance(stmt, ast.ClassDef):
        return 'class_header'
    if cls_kind == 'body_type':
        return 'type_decl'
    if hasattr(ast, 'TypeAlias') and isinstance(stmt, ast.TypeAlias):
        return 'type_decl'
    if isinstance(stmt, ast.AnnAssign):
        if stmt.value is None:
            return 'type_decl'
        ann = stmt.annotation
        if getattr(ann, 'id', getattr(ann, 'attr', '')) == 'TypeAlias':
            return 'type_decl'
        if cls_kind == 'fields':
            return 'type_decl'
    if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
        targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
        names = target_names(targets)
        if names == ['__all__']:
            return 'all'
        if names == ['__slots__']:
            return 'type_decl'
        if cls_kind == 'enum' and names and isinstance(stmt, ast.Assign):
            return 'type_decl'
        if scope in ('module', 'class') and names and (
                all(CONSTANT_NAME.fullmatch(n) for n in names) or is_literal(stmt.value)):
            return 'constant'
    return 'executable'


def class_kind(cls):
    bases = base_names(cls)
    if bases & BODY_TYPE_BASES:
        return 'body_type'
    if any(ENUM_BASE.fullmatch(b) for b in bases):
        return 'enum'
    if is_dataclass(cls) or bases & FIELD_CLASS_BASES:
        return 'fields'
    return None


def first_positions(text):
    """line -> (start position of the line's first token, token type); multi-line tokens cover their lines."""
    first = {}
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type in SKIP_TOKENS:
            continue
        (sl, sc), (el, _) = tok.start, tok.end
        for line in range(sl, el + 1):
            if line not in first:
                first[line] = (tok.start, tok.type)
    return first


def categorize(text):
    lines = io.StringIO(text).readlines()
    first = first_positions(text)
    tree = ast.parse(text)
    cat = {}

    def paint(start, end, category):
        for line in range(start[0], end[0] + 1):
            entry = first.get(line)
            if entry and entry[1] != tokenize.COMMENT and start <= entry[0] < end:
                cat[line] = category

    def span(node):
        return (node.lineno, node.col_offset), (node.end_lineno, node.end_col_offset)

    def visit_body(body, scope, cls_kind, doc_allowed=True):
        for stmt in body:
            start, end = span(stmt)
            if doc_allowed and is_docstring(stmt, body):
                paint(start, end, 'docstring')
                continue
            paint(start, end, statement_category(stmt, 'module' if scope == 'block_module' else scope, cls_kind))
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                for dec in stmt.decorator_list:
                    d_start, d_end = span(dec)
                    paint((d_start[0], d_start[1] - 1), d_end, 'decorator')
                if isinstance(stmt, ast.ClassDef):
                    kind = class_kind(stmt) if cls_kind != 'body_type' else 'body_type'
                    visit_body(stmt.body, 'class', kind)
                else:
                    visit_body(stmt.body, 'function', 'body_type' if cls_kind == 'body_type' else None)
                continue
            inner_scope = 'block_module' if scope in ('module', 'block_module') else (
                'class' if scope == 'class' else 'function')
            for field in ('body', 'orelse', 'finalbody'):
                visit_body(getattr(stmt, field, None) or [], inner_scope, cls_kind, False)
            for handler in getattr(stmt, 'handlers', None) or []:
                visit_body(handler.body, inner_scope, cls_kind, False)
            for case in getattr(stmt, 'cases', None) or []:
                visit_body(case.body, inner_scope, cls_kind, False)

    visit_body(tree.body, 'module', None)
    result, unpainted = [], 0
    for line in range(1, len(lines) + 1):
        entry = first.get(line)
        if entry is None:
            result.append('blank')
        elif entry[1] == tokenize.COMMENT:
            result.append('comment')
        elif line in cat:
            result.append(cat[line])
        else:
            unpainted += 1
            result.append('executable')
    return lines, result, unpainted


def git(repo, *args):
    return subprocess.run(['git', '-C', repo, *args], check=True, capture_output=True).stdout


def measure(repo, rev):
    listing = git(repo, 'ls-tree', '-r', '-z', '--format=%(objectname)\t%(path)', rev).decode()
    files, others = [], Counter()
    for entry in listing.split('\0'):
        if not entry:
            continue
        oid, path = entry.split('\t', 1)
        if path.endswith(OTHER_SOURCE_EXT) and path.startswith(PRODUCTION_ROOTS):
            text = git(repo, 'cat-file', 'blob', oid).decode('utf-8', 'replace')
            ext = path.rsplit('.', 1)[-1]
            others[ext + '_files'] += 1
            others[ext + '_physical'] += len(io.StringIO(text).readlines())
            others[ext + '_blank'] += sum(1 for l in io.StringIO(text).readlines() if not l.strip())
            continue
        if not path.endswith('.py'):
            continue
        text = git(repo, 'cat-file', 'blob', oid).decode('utf-8', 'replace')
        row = {'path': path, 'group': group_of(path)}
        row['legacy_sloc'] = sum(1 for l in text.splitlines() if l.strip() and not l.strip().startswith('#'))
        try:
            lines, cats, unpainted = categorize(text)
        except (SyntaxError, tokenize.TokenError) as exc:
            row.update(physical=len(io.StringIO(text).readlines()), unparsable=1, error=str(exc))
            files.append(row)
            continue
        counts = Counter(cats)
        row['physical'] = len(lines)
        row.update({c: counts.get(c, 0) for c in CATEGORIES})
        row['unpainted'] = unpainted
        total = sum(row[c] for c in CATEGORIES)
        if total != row['physical']:
            raise SystemExit(f'self-check failed: {rev}:{path} categories {total} != physical {row["physical"]}')
        files.append(row)
    return files, others


def derive(row):
    row['declaration'] = sum(row.get(c, 0) for c in DECLARATION)
    row['headers'] = row.get('def_header', 0) + row.get('class_header', 0)
    row['documentation'] = row.get('comment', 0) + row.get('docstring', 0)
    return row


def totals(files):
    out = {g: Counter() for g in GROUPS}
    for row in files:
        t = out[row['group']]
        t['files'] += 1
        for key in ('physical', 'legacy_sloc', 'unpainted', 'unparsable', *CATEGORIES):
            t[key] += row.get(key, 0)
    return {g: derive(dict(t)) for g, t in out.items() if t}


def explain(repo, rev, path):
    text = git(repo, 'show', f'{rev}:{path}').decode()
    lines, cats, unpainted = categorize(text)
    for number, (line, category) in enumerate(zip(lines, cats), 1):
        print(f'{number:4d} {category:<12} | {line.rstrip()}')
    counts = Counter(cats)
    print('\n' + ', '.join(f'{c}={counts.get(c, 0)}' for c in CATEGORIES),
          f'| sum={sum(counts.values())} physical={len(lines)} unpainted={unpainted}')


def main(argv):
    if argv[0] == '--explain':
        return explain(*argv[1:4])
    repo, outdir, specs = argv[0], argv[1], [a.split('=', 1) for a in argv[2:]]
    summary = {}
    for label, rev in specs:
        files, others = measure(repo, rev)
        sha = git(repo, 'rev-parse', rev).decode().strip()
        summary[label] = {'rev': sha, 'groups': totals(files), 'other_sources': dict(others)}
        fields = ['path', 'group', 'physical', *CATEGORIES, 'declaration', 'headers', 'documentation',
                  'legacy_sloc', 'unpainted', 'unparsable']
        with open(f'{outdir}/files-{label}.csv', 'w', newline='') as fh:
            writer = csv.DictWriter(fh, fieldnames=fields, extrasaction='ignore')
            writer.writeheader()
            for row in sorted(files, key=lambda r: r['path']):
                writer.writerow(derive(row))
    with open(f'{outdir}/summary.json', 'w') as fh:
        json.dump(summary, fh, indent=1)


if __name__ == '__main__':
    main(sys.argv[1:])
