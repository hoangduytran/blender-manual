#!/usr/bin/env python3
"""C4p-4 item 3: per-commit and cumulative accounting of the C4p programme (read-only; git blobs only).

Inputs: the summary.json of C5a's code_categories.py run on base=579ff72ad^ and every commit up to e17494ad5.
Adds AST statements of production Python (C4p-3 ast_statements.py rule: every ast.stmt except docstrings,
imports and def/class statements) and documentation lines (git numstat of non-Python files under docs/,
tests/project_files/ and any *.md / *.txt / *.rst outside manual/ and locale/).
Usage: c4p_accounting.py REPO SUMMARY.json CODE_CATEGORIES.py OUT.json
Writes only OUT.json and prints a table; creates no temporary resources.
"""
import ast, importlib.util, json, subprocess, sys

repo, summary_path, cc_path, out_path = sys.argv[1:5]
spec = importlib.util.spec_from_file_location('cc', cc_path); cc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cc)
summary = json.load(open(summary_path))
labels = list(summary)


def git(*args):
    return subprocess.run(['git', '-C', repo, *args], check=True, capture_output=True).stdout


def ast_statements(rev):
    total = 0
    for entry in git('ls-tree', '-r', '-z', '--format=%(objectname)\t%(path)', rev).decode().split('\0'):
        if not entry:
            continue
        oid, path = entry.split('\t', 1)
        if not path.endswith('.py') or cc.group_of(path) != 'production':
            continue
        tree = ast.parse(git('cat-file', 'blob', oid).decode())
        docstrings = set()
        for node in ast.walk(tree):
            body = getattr(node, 'body', None)
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and body:
                first = body[0]
                if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                        and isinstance(first.value.value, str)):
                    docstrings.add(id(first))
        total += sum(1 for n in ast.walk(tree) if isinstance(n, ast.stmt) and id(n) not in docstrings
                     and not isinstance(n, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef,
                                            ast.ClassDef)))
    return total


def is_doc(path):
    if path.endswith('.py'):
        return False
    if path.startswith(('docs/', 'tests/project_files/')):
        return True
    return path.endswith(('.md', '.txt')) and not path.startswith(('manual/', 'locale/', 'tests/manual/'))


def doc_numstat(before, after):
    added = deleted = 0
    for line in git('diff', '--numstat', before, after).decode().splitlines():
        a, d, path = line.split('\t', 2)
        if a != '-' and is_doc(path):
            added += int(a); deleted += int(d)
    return added, deleted


def row(label):
    g, o = summary[label]['groups'], summary[label]['other_sources']
    p = g.get('production', {})
    tests = sum(g.get(k, {}).get('physical', 0) for k in ('test_suite', 'test_harness'))
    return dict(prod_physical=p.get('physical', 0), prod_executable=p.get('executable', 0),
                prod_declaration=p.get('declaration', 0), prod_headers=p.get('headers', 0),
                prod_documentation=p.get('documentation', 0), prod_blank=p.get('blank', 0),
                js=o.get('js_physical', 0), css=o.get('css_physical', 0), tests=tests,
                evidence_py=g.get('evidence', {}).get('physical', 0))


rows = {label: row(label) for label in labels}
for label in labels:
    rows[label]['ast_statements'] = ast_statements(summary[label]['rev'])
deltas = []
for previous, current in zip(labels, labels[1:]):
    d = {k: rows[current][k] - rows[previous][k] for k in rows[current]}
    d['docs_added'], d['docs_deleted'] = doc_numstat(summary[previous]['rev'], summary[current]['rev'])
    d['docs_net'] = d['docs_added'] - d['docs_deleted']
    d['commit'] = current
    d['subject'] = git('log', '-1', '--format=%s', summary[current]['rev']).decode().strip()
    deltas.append(d)
keys = [k for k in deltas[0] if k not in ('commit', 'subject')]
cumulative = {k: sum(d[k] for d in deltas) for k in keys}
c5a = {'1e17882db', '4cd6dfeaf', '11f9f810f', 'b2f8ac636'}
c4p_only = {k: sum(d[k] for d in deltas if d['commit'] not in c5a) for k in keys}
json.dump(dict(levels=rows, deltas=deltas, cumulative_all=cumulative, cumulative_c4p_only=c4p_only,
               excluded_c5a=sorted(c5a)), open(out_path, 'w'), indent=1)
cols = ['prod_physical', 'prod_executable', 'ast_statements', 'prod_declaration', 'prod_headers',
        'prod_documentation', 'prod_blank', 'js', 'css', 'tests', 'docs_net', 'evidence_py']
print('commit    ' + ' '.join(f'{c[:10]:>10}' for c in cols) + '  subject')
for d in deltas:
    mark = ' (C5a)' if d['commit'] in c5a else ''
    print(f"{d['commit']:<9} " + ' '.join(f'{d[c]:>+10}' for c in cols) + f"  {d['subject'][:60]}{mark}")
print('ALL       ' + ' '.join(f'{cumulative[c]:>+10}' for c in cols))
print('C4p only  ' + ' '.join(f'{c4p_only[c]:>+10}' for c in cols))
