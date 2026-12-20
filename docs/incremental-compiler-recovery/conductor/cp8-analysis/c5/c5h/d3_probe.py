"""C5h D3 probe: are the English publication targets canonical when the build is reached through a link?

Run from a worktree with PYTHONPATH=tools:tests/translations.  argv[1]: an empty scratch directory.

Part A: the production derivation (MultiLanguageBuildConfig.from_inputs) with the project root and the
build root each reached through a symbolic link.
Part B: a live English publish (mihr_english.publish_edit) on a tmp root reached through a symbolic link,
with today's identity (catalogue_capture.signature) and with the C5h identity (durability.file_version),
the environment argument given (1) as production derives it and (2) through the link.
"""
import os
import sys
import tempfile
import traceback
from pathlib import Path

from common import durability
from common.build_config import MultiLanguageBuildConfig
from translations import mihr_english
import test_mihr_english as T

base = Path(sys.argv[1])
real, link = base / 'real', base / 'link'
real.mkdir()
link.symlink_to(real, target_is_directory=True)
worktree = Path.cwd()
wt_link = base / 'wt-link'
wt_link.symlink_to(worktree, target_is_directory=True)


def canonical(path: Path) -> bool:
    return path.resolve() == path


print('== Part A: production derivation through links')
for label, project, build in (
        ('project root linked, relative build root', wt_link, 'build'),
        ('absolute build root linked', worktree, link / 'b'),
        ('both linked', wt_link, link / 'b')):
    (real / 'b').mkdir(exist_ok=True)
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=['en'], build_root=build,
                                               _available_languages=['en'], _po_stats={'en': None})
    rec = cfg.for_language('en')
    env = rec.doctree_dir / 'environment.pickle'
    print(f'{label}: build_root {cfg.build_root} canonical={canonical(cfg.build_root)}; '
          f'output_dir canonical={canonical(rec.output_dir)}; doctree_dir canonical={canonical(rec.doctree_dir)}; '
          f'environment target canonical (parent)={canonical(env.parent)}')


def file_version_identity(path):
    try:
        return durability.file_version(path)
    except FileNotFoundError:
        return None


print('== Part B: live English publish on a root reached through a link')
for identity in ('signature (today)', 'file_version (C5h)'):
    for env_mode in ('production (resolved record.doctree_dir)', 'through the link'):
        root = Path(tempfile.mkdtemp(prefix='case-', dir=link))
        T.make(root, T.PAGE)
        T.app_for(root, fresh=True).build()
        source = root / 'src' / 'page.rst'
        old = T.catalogue_capture.read(source)
        new = T.edit(source, 'Last paragraph.', 'Last paragraph, edited.')
        warm = T.app_for(root)
        doctrees = Path(warm.doctreedir)
        environment = (doctrees if env_mode.startswith('production') else root / 'doctrees') / 'environment.pickle'
        out = Path(warm.outdir)
        targets = {'doctree': doctrees / 'page.doctree', 'page': Path(mihr_english.builder_page(warm, 'page')),
                   'searchindex': out / mihr_english.NATIVE_INDEX, 'find': out / mihr_english.SEARCH_INDEX_FILENAME,
                   'environment': environment}
        stage = Path(tempfile.mkdtemp(prefix='stage-', dir=root / 'doctrees'))
        saved = mihr_english._stat
        if identity.startswith('file_version'):
            mihr_english._stat = file_version_identity
        try:
            result = mihr_english.publish_edit(warm, 'page', old, new, stage, environment, old_published=False)
            page = targets['page'].read_bytes()
            outcome = f'published ({type(result).__name__}); edited text in page: {b"Last paragraph, edited." in page}'
        except Exception as exc:
            outcome = f'raised {type(exc).__name__}: {exc}'
            traceback.print_exc(limit=2, file=sys.stdout)
        finally:
            mihr_english._stat = saved
        print(f'[{identity} | environment {env_mode}] root={root} (linked; real {root.resolve()})')
        print('   app.outdir=%s app.doctreedir=%s' % (warm.outdir, warm.doctreedir))
        for name, path in targets.items():
            print(f'   {name}: {path} exists={path.exists()} canonical={canonical(path) if path.exists() else canonical(path.parent)}')
        print(f'   -> {outcome}')
