"""Code metrics of one git revision (CP8 comparison points). Reads blobs via git, writes nothing in the repo."""
import ast, json, re, subprocess, sys
from collections import Counter

REPO, REV = sys.argv[1], sys.argv[2]
PRODUCTION_ROOTS = ('build_files/', 'tools/', 'manual/conf.py')
ENV_NAME = re.compile(r'''\b(?:ENV_[A-Z0-9_]+)\s*(?::\s*str)?\s*=\s*["']([A-Z][A-Z0-9_]+)["']''')
ENV_SHAPE = re.compile(r'(?:BF|BLENDER|MIHR|MANUAL|SPHINX|LIVEHTML|FIND|REPEAT|GIT)_[A-Z0-9_]+')
ENV_LITERAL = re.compile(r'''environ(?:\.get)?\s*[\(\[]\s*["']([A-Z][A-Z0-9_]+)["']''')

def git(*args):
    return subprocess.run(['git', '-C', REPO, *args], check=True, capture_output=True).stdout

def kind(path):
    if path.startswith('tests/'):
        return 'test'
    if path.startswith(PRODUCTION_ROOTS):
        return 'production'
    return 'other'

files = [line.split('\t', 1) for line in git('ls-tree', '-r', '-z', '--format=%(objectname)\t%(path)', REV).decode().split('\0') if line]
stats = {k: Counter() for k in ('production', 'test', 'other')}
largest, env_names, modules, edges = [], set(), {}, set()
env_shaped = set()
docs = Counter()
for oid, path in files:
    if path.endswith('.md'):
        docs['md_files'] += 1
        docs['md_lines'] += git('cat-file', 'blob', oid).count(b'\n')
    if not path.endswith('.py'):
        if path.startswith('tests/'):
            stats['test']['fixture_files'] += 1
        continue
    text = git('cat-file', 'blob', oid).decode('utf-8', 'replace')
    k = kind(path)
    sloc = sum(1 for l in text.splitlines() if l.strip() and not l.strip().startswith('#'))
    s = stats[k]; s['files'] += 1; s['lines'] += text.count('\n'); s['sloc'] += sloc
    try:
        tree = ast.parse(text)
    except SyntaxError:
        s['unparsable'] += 1; continue
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)): s['functions'] += 1
        elif isinstance(node, ast.ClassDef): s['classes'] += 1
    if k == 'production':
        largest.append((text.count('\n'), path))
        if 'environ' in text or path.endswith('constants.py'):  # uniform: env-shaped string literals near environment use
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and ENV_SHAPE.fullmatch(node.value):
                    env_shaped.add(node.value)
        env_names.update(ENV_NAME.findall(text)); env_names.update(ENV_LITERAL.findall(text))
        for node in ast.walk(tree):  # members of an environment-name enum (class ...Env)
            if isinstance(node, ast.ClassDef) and node.name.endswith('Env'):
                for item in node.body:
                    if isinstance(item, ast.Assign) and isinstance(item.value, ast.Constant) and isinstance(item.value.value, str):
                        env_names.add(item.value.value)
        name = path.rsplit('/', 1)[-1][:-3]
        modules[path] = name
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names: edges.add((path, a.name.split('.')[-1] if '.' in a.name else a.name))
            elif isinstance(node, ast.ImportFrom) and node.module:
                edges.add((path, node.module.split('.')[-1]))
local = set(modules.values())
internal = {(a, b) for a, b in edges if b in local}
fan_in = Counter(b for _, b in internal)
result = {
    'rev': REV, 'production': dict(stats['production']), 'test': dict(stats['test']), 'other': dict(stats['other']),
    'docs': dict(docs), 'env_switches': len(env_names), 'env_shaped_literals': len(env_shaped), 'env_shaped_names': sorted(env_shaped),
    'internal_import_edges': len(internal),
    'largest_production': sorted(largest, reverse=True)[:12],
    'most_imported': fan_in.most_common(8),
}
json.dump(result, sys.stdout, indent=1)
