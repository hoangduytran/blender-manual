"""L3c-3 qualification on the disposable Reduced Manual clone (legacy, unmanaged builds; shared_assets on).

1. An English build into a fresh root seeds shared/_static and shared/_images through the stage; no stage is left.
2. A vi build with a per-language override root (passed with -D, outside the clone's tests/locale) replaces vi's
   link to the shared theme CSS with the override: the vi file never goes missing (1 ms poller), the shared bytes
   and the English link are unchanged, and abandoned stages planted in the shared root and the vi output root are
   removed.
argv: CHECKOUT OUT
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

CHECKOUT = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()
if not (CHECKOUT / '.reduced-manual-owned').is_file():
    raise SystemExit('not a marked disposable clone')
sys.path.insert(0, str(CHECKOUT / 'tools'))
from common.scratch import OwnedScratch  # noqa: E402

ROOT = CHECKOUT / 'build' / 'l3c3'
EN, VI, SHARED = ROOT / 'en', ROOT / 'vi', ROOT / 'shared'
PREFIX = '.shared-assets-stage-'
REL = Path('_static') / 'css' / 'theme_overrides.css'
OVERRIDES = OUT / 'overrides'
ENV = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}
report = {}


def build(lang, out, tag, *extra):
    started = time.monotonic()
    r = subprocess.run([sys.executable, '-m', 'sphinx', '-q', '-b', 'html', '-D', f'language={lang}', *extra,
                        'tests/manual', str(out)], cwd=CHECKOUT, env=ENV, capture_output=True, text=True)
    (OUT / f'build-{tag}.txt').write_text(r.stdout + r.stderr)
    return {'rc': r.returncode, 'seconds': round(time.monotonic() - started, 2)}


def stages():
    return sorted(str(p.relative_to(ROOT)) for d in (ROOT, SHARED, EN, VI) if d.is_dir() for p in d.glob(PREFIX + '*'))


if ROOT.exists():
    raise SystemExit(f'{ROOT} exists: use a fresh root')
report['build_en'] = build('en', EN, 'en')
shared_css = SHARED / REL
report['seed'] = {
    'shared_css_regular': shared_css.is_file() and not shared_css.is_symlink(),
    'en_css_is_link_to_shared': (EN / REL).is_symlink() and os.path.samefile(EN / REL, shared_css),
    'shared_images': sum(1 for _ in (SHARED / '_images').rglob('*') if _.is_file()),
    'stages_after': stages(),
}
original = shared_css.read_bytes()

override = OVERRIDES / 'vi' / REL
override.parent.mkdir(parents=True, exist_ok=True)
override.write_bytes(b'/* L3c-3 vi override */\n' + original)
report['build_vi_plain'] = build('vi', VI, 'vi-1')
report['vi_link_before_override'] = (VI / REL).is_symlink()
abandoned = [OwnedScratch(SHARED, PREFIX), OwnedScratch(VI, PREFIX)]
for stage in abandoned:
    os.close(stage.owner)   # what a kill does to the lock; the folders stay
missing, polls, stop = [], [0], threading.Event()


def poll():
    while not stop.is_set():
        polls[0] += 1
        try:
            os.stat(VI / REL)
        except FileNotFoundError:
            missing.append(time.monotonic())
        time.sleep(0.001)


thread = threading.Thread(target=poll)
thread.start()
try:
    report['build_vi_override'] = build('vi', VI, 'vi-2', '-D', f'shared_assets_override_root={OVERRIDES}')
finally:
    stop.set()
    thread.join()
vi_css = VI / REL
report['override'] = {
    'vi_regular_with_override': vi_css.is_file() and not vi_css.is_symlink()
    and vi_css.read_bytes() == override.read_bytes(),
    'vi_nlink': vi_css.stat().st_nlink,
    'shared_unchanged': shared_css.read_bytes() == original and shared_css.stat().st_nlink == 1,
    'en_still_resolves_shared': (EN / REL).read_bytes() == original,
    'missing_observations': len(missing),
    'polls': polls[0],
    'abandoned_removed': [not s.path.exists() for s in abandoned],
    'stages_after': stages(),
}
print(json.dumps(report, indent=1))
