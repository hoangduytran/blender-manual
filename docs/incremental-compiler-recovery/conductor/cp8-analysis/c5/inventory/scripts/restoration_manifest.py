"""Task A (owner 02:03): exact restoration manifest and qualification on disposable copies.

Originals are only read: ``cp -Rp`` copies them, and ``for-each-ref`` / ``rev-list`` digests are taken before and
after to show they did not change. Everything that writes (update-ref, pack-refs, repack, fsck) runs on copies.
"""
import hashlib, json, re, shutil, subprocess, sys
from pathlib import Path

DL = Path('/Volumes/1TB_BK/hoangduytran/Downloads')
OUT = Path('/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5-inventory/restoration')
COPIES = OUT / 'copies'
ENV = {'PATH': '/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin', 'GIT_CONFIG_NOSYSTEM': '1', 'HOME': '/nonexistent',
       'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_OPTIONAL_LOCKS': '0'}
COMMITTED = re.compile(r'environment Git (?:committed (\w[\w-]*) ([0-9a-f]{40})|(?:prepared|reused) (\w[\w-]*) ([0-9a-f]{40}) \([^)]*completed pin\))')
GEN = re.compile(r'^Environment generation (\d+)$')


def git(repo, *a, inp=None, check=True):
    r = subprocess.run(['git', '--git-dir', str(repo), *a], capture_output=True, text=True, env=ENV, input=inp)
    if check and r.returncode:
        raise RuntimeError(f'{repo}: git {a}: {r.stderr}')
    return r


def digest(repo):
    refs = git(repo, 'for-each-ref', '--format=%(refname) %(objectname)').stdout
    commits = git(repo, 'rev-list', '--all').stdout
    return hashlib.sha256(refs.encode()).hexdigest(), hashlib.sha256(''.join(sorted(commits.splitlines(True))).encode()).hexdigest(), len(refs.splitlines())


rows = [l.rstrip('\n').split('\t') for l in (OUT / 'restorable-pins.tsv').open()][1:]
stores = {}
for store, lang, ref, sha in rows:
    stores.setdefault(store, []).append((lang, ref, sha))

COPIES.mkdir(exist_ok=True)
manifest, unverified, qual = [], [], []
for store_rel, entries in stores.items():
    orig = DL / store_rel
    run = DL / store_rel.split('/private/')[0]
    before = digest(orig)
    copy = COPIES / store_rel.replace('/', '__')
    if copy.exists():
        raise SystemExit(f'copy exists, refusing to reuse: {copy}')
    subprocess.run(['cp', '-Rp', str(orig), str(copy)], check=True)
    roots = sorted(git(copy, 'rev-list', '--max-parents=0', '--all').stdout.split())
    pre_refs = dict(reversed(l.split(' ', 1)) for l in git(copy, 'for-each-ref', '--format=%(objectname) %(refname)').stdout.splitlines())
    pre_refs = {k: v for k, v in pre_refs.items()}
    # evidence: every logged pin line with file and line number
    evidence = {}
    for log in sorted(p for p in run.rglob('*.log') if 'maintenance' not in p.parts):
        for n, line in enumerate(log.read_text(errors='replace').splitlines(), 1):
            if m := COMMITTED.search(line):
                evidence.setdefault((m[1] or m[3], m[2] or m[4]), []).append(f'{log}:{n}')
    children = {}
    for line in git(copy, 'rev-list', '--parents', '--all').stdout.splitlines():
        c, *ps = line.split()
        for p in ps:
            children.setdefault(p, []).append(c)
    current_pins = {sha for ref, sha in pre_refs.items() if '/pin-' in ref}
    verified_here = []
    for lang, ref, sha in entries:
        subj = git(copy, 'log', '-1', '--format=%s', sha).stdout.strip()
        gm = GEN.match(subj)
        mj = json.loads(git(copy, 'cat-file', 'blob', f'{sha}:manifest.json').stdout)
        mgen = mj.get('generation')
        kids = children.get(sha, [])
        kid_pins = [k for k in kids if (lang, k) in evidence or k in current_pins]
        row = dict(store_path=str(orig), root_commits=','.join(roots), lang=lang, original_ref=ref, commit=sha,
                   generation=int(gm[1]) if gm else None, manifest_generation=mgen,
                   evidence=';'.join(evidence.get((lang, sha), [])), child_pin=','.join(kid_pins),
                   non_pin_children=','.join(k for k in kids if k not in kid_pins))
        if row['evidence'] and kid_pins and gm and ref.endswith('pin-' + sha):
            manifest.append(row); verified_here.append((ref, sha))
        else:
            row['status'] = 'UNVERIFIED: ' + ('no completion log' if not row['evidence'] else 'no child pin (child is not a logged/current pin)' if not kid_pins else 'other')
            unverified.append(row)
    # restore verified refs on the copy
    for ref, _ in verified_here:
        if ref in pre_refs:
            raise SystemExit(f'ref already exists in copy: {ref}')
    git(copy, 'update-ref', '--stdin', inp=''.join(f'create {r} {s}\n' for r, s in verified_here))
    stage_results = {}
    for stage in ('loose', 'after pack-refs --all', 'after repack -a -d'):
        if stage == 'after pack-refs --all':
            git(copy, 'pack-refs', '--all')
        if stage == 'after repack -a -d':
            git(copy, 'repack', '-a', '-d')
        refs = dict(reversed(l.split(' ', 1)) for l in git(copy, 'for-each-ref', '--format=%(objectname) %(refname)').stdout.splitlines())
        exact = sum(1 for r, s in verified_here if refs.get(r) == s)
        resolved = sum(1 for r, s in verified_here if git(copy, 'rev-parse', '--verify', '--quiet', r + '^{commit}', check=False).stdout.strip() == s)
        reach = set(git(copy, 'rev-list', '--all').stdout.split())
        all_reach = sum(1 for _, _, s in entries if s in reach)
        preserved = sum(1 for r, s in pre_refs.items() if refs.get(r) == s)
        fsck = git(copy, 'fsck', '--full', '--strict', '--no-dangling', check=False)
        loose = sum(1 for p in (copy / 'refs').rglob('*') if p.is_file())
        packed = (copy / 'packed-refs').exists()
        stage_results[stage] = dict(restored_exact=exact, rev_parse_exact=resolved, of=len(verified_here),
                                    manifest_commits_reachable=all_reach, entries=len(entries),
                                    pre_existing_refs_unchanged=preserved, pre_existing_refs=len(pre_refs),
                                    total_refs=len(refs), loose_ref_files=loose, packed_refs_file=packed,
                                    fsck_rc=fsck.returncode, fsck_output=(fsck.stdout + fsck.stderr).strip()[:500])
    after = digest(orig)
    qual.append(dict(store=str(orig), copy=str(copy), root_commits=roots, verified_restored=len(verified_here),
                     unverified=len(entries) - len(verified_here), original_digest_before=before,
                     original_digest_after=after, original_unchanged=before == after, stages=stage_results))
    print(store_rel, len(verified_here), len(entries) - len(verified_here), before == after, file=sys.stderr)

cols = ['store_path', 'root_commits', 'lang', 'original_ref', 'commit', 'generation', 'manifest_generation', 'evidence', 'child_pin', 'non_pin_children']
for name, data, extra in (('manifest', manifest, []), ('unverified', unverified, ['status'])):
    with (OUT / f'{name}.tsv').open('w') as f:
        f.write('\t'.join(cols + extra) + '\n')
        for r in data:
            f.write('\t'.join('' if r.get(c) is None else str(r.get(c)) for c in cols + extra) + '\n')
    (OUT / f'{name}.json').write_text(json.dumps(data, indent=1))
(OUT / 'qualification.json').write_text(json.dumps(qual, indent=1))
print(len(manifest), len(unverified))
