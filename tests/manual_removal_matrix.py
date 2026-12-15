"""Reference removal and physical removal checks for the warm Manual benchmark."""
import json
import time
from urllib.parse import urlencode

from manual_acceptance_metrics import output_changes, snapshot


def run_removal_matrix(job, po, image, conflict):
    languages = job.languages
    slug = job.key + '-removal-child'
    parent_slug = job.key + '-removal-parent'
    child = job.source(job.repo/'manual'/f'{slug}.rst', create=True)
    parent = job.source(job.repo/'manual'/f'{parent_slug}.rst', create=True)
    title = f'Temporary removal test {job.key}'
    msgid = f'Visible removal marker {job.key}.'
    msgstr = f'Nội dung kiểm tra xóa {job.key}.'
    child_text = f'{title}\n{"=" * len(title)}\n\n{msgid}\n\n.. image:: /images/{image}\n'.encode()
    parent_text = b':orphan:\n\nDocument removal parent\n=======================\n\nParent test paragraph.\n'
    parent_linked = parent_text + f'\n.. toctree::\n\n   {slug}\n'.encode()
    edited_po = po.original.rstrip(b'\n') + (
        f'\n\n#: ../../manual/{slug}.rst:4\nmsgid "{msgid}"\nmsgstr "{msgstr}"\n'
    ).encode()
    shards = [job.root/'.i18n_shards/locale'/lang/'LC_MESSAGES'/f'{slug}.mo'
              for lang in languages if lang != 'en']
    doctrees = [job.root/'.doctrees'/lang/f'{slug}.doctree' for lang in languages]
    artifacts = [*(job.root/lang/f'{slug}.html' for lang in languages), *doctrees, *shards]
    if any(path.exists() or path.is_symlink() for path in artifacts):
        raise conflict('Pre-existing temporary document output')

    def checks(present, linked):
        def check_document(lang):
            status, data = job.read_http(f'/{lang}/{slug}.html')
            return (status == (200 if present else 404)
                    and (not present or (msgstr if lang == 'vi' else msgid).encode() in data))

        def check_parent(lang):
            status, data = job.read_http(f'/{lang}/{parent_slug}.html')
            return status == 200 and ((f'{slug}.html'.encode() in data) == (present and linked))

        return {lang: lambda lang=lang: check_document(lang) and check_parent(lang)
                for lang in languages}

    def verify(present, linked, *, dangling=False, reference_only=False, physical=False):
        def validate(row):
            if any(path.is_symlink() or path.is_file() != present for path in artifacts):
                raise conflict('Incorrect HTML, doctree or MO shard ownership')
            if not all(check() for check in checks(present, linked).values()):
                raise conflict('Incorrect HTTP publication or parent navigation')
            for lang in languages:
                index = (job.root/lang/'searchindex.js').read_text().strip()
                documents = json.loads(index.removeprefix('Search.setIndex(').removesuffix(')'))['docnames']
                if (slug in documents) != present:
                    raise conflict(f'Incorrect native search ownership in {lang}')
                refs = json.loads((job.root/lang/'.stage6-image-references.json').read_text())
                if (slug in refs.get(image, [])) != present:
                    raise conflict(f'Incorrect image dependency ownership in {lang}')
            query = urlencode({'lang': 'vi', 'q': msgstr, 'regex': '0'})
            status, response = job.read_http('/api/search?' + query)
            if status != 200 or ((f'/vi/{slug}.html'.encode() in response) != present):
                raise conflict('Vietnamese search returned the wrong document state')
            reported = any(slug in line and '[toc.not_readable]' in line for line in row['warnings'])
            if reported != dangling:
                raise conflict('Missing-reference warning did not match the toctree state')
            if row['shared_files'] or row['link_changes'] or row['reported_resource_operations']:
                raise conflict('A document edit touched resource ownership')
            removed = [counts[2] for counts in row['source_counts_from_sphinx']]
            if physical and (removed != [1] * len(languages) or any(
                path.relative_to(job.root).as_posix() not in row['outputs_removed'] for path in artifacts
            )):
                raise conflict('Sphinx did not report and retire the single document in both languages')
            if reference_only and (any(removed) or any(
                path.relative_to(job.root).as_posix() in row['doctrees'] for path in doctrees
            ) or any(shard.relative_to(job.root).as_posix() in row['mo_files'] for shard in shards)):
                raise conflict('A reference edit affected the child’s RST, doctree or MO shard')
        return validate

    def transition(case, source, data, present, linked, *, edits=(), settled=False, **expected):
        job.measure(case, 1, source, data, checks(present, linked), edits=edits,
                    validate=verify(present, linked, **expected), grace=5, settled=settled)

    transition('Removal matrix setup', child, child_text, True, True,
               edits=((parent, parent_linked), (po, edited_po)))
    job.wait_idle()
    before = snapshot(job.root)
    offset = job.logfile.stat().st_size
    start = time.monotonic()
    http = {lang: time.monotonic() - start for lang, check in checks(True, True).items() if check()}
    time.sleep(.7)
    row = output_changes(job.root, before, snapshot(job.root), job.read_log(offset))
    unchanged = not any(row[name] for name in ('sphinx', 'compiler_invocations', 'html',
                                               'doctrees', 'mo_files', 'search_indexes',
                                               'shared_files', 'link_changes'))
    job.add({'case': 'T00 unchanged removal control', 'trial': 1, 'http_s': http,
             **row, 'status': 'PASS' if unchanged and len(http) == len(languages) else 'FAIL'})

    transition('T01 physical removal', child, None, False, True, dangling=True, physical=True)
    transition('T01-R restore physical source', child, child_text, True, True)
    transition('T10 reference removal', parent, parent_text, True, False, reference_only=True)
    transition('T10-R restore reference', parent, parent_linked, True, True, reference_only=True)
    transition('T11 simultaneous removals', parent, parent_text, False, False,
               edits=((child, None),), physical=True)
    transition('T11-R restore source and reference', child, child_text, True, True,
               edits=((parent, parent_linked),))
    transition('RR then PR / reference', parent, parent_text, True, False, reference_only=True)
    transition('RR then PR / physical', child, None, False, False, physical=True)
    transition('RR then PR / restore', child, child_text, True, True,
               edits=((parent, parent_linked),))
    transition('PR then RR / physical', child, None, False, True, dangling=True, physical=True)
    transition('PR then RR / reference', parent, parent_text, False, False,
               reference_only=True, settled=True)
    transition('PR then RR / restore', child, child_text, True, True,
               edits=((parent, parent_linked),))
    transition('Physical removal and recreation in one batch', child, None, True, True,
               edits=((child, child_text),), settled=True)
    job.measure('Removal matrix cleanup', 1, parent, None,
                {lang: lambda lang=lang: all(job.read_http(f'/{lang}/{doc}.html')[0] == 404
                                             for doc in (slug, parent_slug))
                 for lang in languages},
                edits=((child, None), (po, po.original)), grace=5)
