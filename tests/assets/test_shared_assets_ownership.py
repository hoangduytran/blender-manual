"""Exclusive English ownership of build/shared (owner decision 2026-12-06).

English (the source language) is the only build that creates, updates or removes anything under
``build/shared``. Every other language only reads it: it links to a shared file whose bytes are
what it needs, and otherwise keeps a language-local file. Acceptance: a non-English build makes
ZERO modifications to build/shared (inventory, bytes, inode, size and mtime), even when the shared
files are missing, stale or different.

Each build is a real ``sphinx-build`` process over the fixture project in ``sphinx_fixture``.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import sphinx_fixture as fx  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from common import shared_resources  # noqa: E402


def shared_state(root: Path) -> dict[str, tuple]:
    """Every entry under build/shared: kind, bytes, size, inode, mtime (links not followed)."""
    base = root / "build" / "shared"
    state: dict[str, tuple] = {}
    if not base.exists():
        return state
    for dirpath, dirnames, filenames in os.walk(base):
        for name in dirnames + filenames:
            path = Path(dirpath) / name
            st = path.lstat()
            if path.is_symlink():
                state[path.relative_to(base).as_posix()] = ("link", os.readlink(path), st.st_mtime_ns)
            elif path.is_dir():
                state[path.relative_to(base).as_posix()] = ("dir", st.st_ino, st.st_mtime_ns)
            else:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                state[path.relative_to(base).as_posix()] = ("file", digest, st.st_size, st.st_ino, st.st_mtime_ns)
    return state


def build_reader(root: Path, lang: str) -> subprocess.CompletedProcess:
    """Build a non-English language and assert it left build/shared exactly as it found it."""
    before = shared_state(root)
    result = fx.build(root, lang)
    assert shared_state(root) == before, f"{lang} build modified build/shared"
    return result


def start(root: Path, lang: str) -> subprocess.Popen:
    env = {k: v for k, v in os.environ.items() if not k.startswith("BF_")}
    return subprocess.Popen(
        [sys.executable, "-m", "sphinx", "-b", "html", "-q", "-D", f"language={lang}", str(root / "manual"),
         str(root / "build" / lang), "-d", str(root / "build" / ".doctrees" / lang)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)


def test_english_then_vietnamese(tmp_path: Path) -> None:
    root = fx.make_project(tmp_path)
    fx.build(root, "en")
    assert shared_state(root)
    build_reader(root, "vi")
    assert fx.read(root, "vi/_images/shared.png") == fx.SHARED_PNG
    assert (root / "build/vi/_images/shared.png").is_symlink()


def test_only_english_publishes_build_shared(tmp_path: Path) -> None:
    root = fx.make_project(tmp_path)
    shared = root / "build" / "shared"
    fx.build(root, "en")
    assert shared_resources.readiness_problems(shared) == []
    stamp = shared_resources.stamp_path(shared).read_text()
    assert "_images/shared.png" in stamp and "_static/theme.js" in stamp
    build_reader(root, "vi")            # the stamp is part of build/shared: unchanged by vi
    assert shared_resources.stamp_path(shared).read_text() == stamp


def test_vietnamese_first_writes_nothing_then_english_populates(tmp_path: Path) -> None:
    root = fx.make_project(tmp_path)
    build_reader(root, "vi")
    assert not (root / "build" / "shared").exists()
    assert fx.read(root, "vi/_images/shared.png") == fx.SHARED_PNG
    assert fx.read(root, "vi/_images/overridden.png") == fx.VI_OVERRIDDEN_PNG
    fx.build(root, "en")
    assert fx.read(root, "shared/_images/shared.png") == fx.SHARED_PNG
    assert fx.read(root, "en/_images/overridden.png") == fx.EN_OVERRIDDEN_PNG
    build_reader(root, "vi")
    assert fx.read(root, "vi/_images/shared.png") == fx.SHARED_PNG


def test_repeated_vietnamese_builds(tmp_path: Path) -> None:
    root = fx.make_project(tmp_path)
    fx.build(root, "en")
    for _ in range(3):
        build_reader(root, "vi")
    assert fx.read(root, "vi/_static/theme.js") == fx.VI_THEME_JS


def test_concurrent_vietnamese_and_russian(tmp_path: Path) -> None:
    root = fx.make_project(tmp_path)
    fx.build(root, "en")
    before = shared_state(root)
    procs = {lang: start(root, lang) for lang in ("vi", "ru")}
    errors = {lang: p.communicate(timeout=120)[1] for lang, p in procs.items()}
    assert {lang: p.returncode for lang, p in procs.items()} == {"vi": 0, "ru": 0}, errors
    assert shared_state(root) == before
    assert fx.read(root, "ru/_images/shared.png") == fx.SHARED_PNG
    assert fx.read(root, "ru/_images/overridden.png") == fx.EN_OVERRIDDEN_PNG   # no ru override: English base
    assert fx.read(root, "vi/_images/overridden.png") == fx.VI_OVERRIDDEN_PNG


def test_english_rebuild_while_vietnamese_consumes(tmp_path: Path) -> None:
    root = fx.make_project(tmp_path)
    fx.build(root, "en")
    fx.build(root, "vi")
    for round_ in range(3):
        new_png = fx.PNG + f"shared round {round_}".encode() * 50
        (root / "manual/images/shared.png").write_bytes(new_png)
        (root / "build_files/theme/theme.js").write_bytes(f"/* theme round {round_} */\n".encode())
        procs = {lang: start(root, lang) for lang in ("en", "vi")}
        errors = {lang: p.communicate(timeout=120)[1] for lang, p in procs.items()}
        assert {lang: p.returncode for lang, p in procs.items()} == {"en": 0, "vi": 0}, errors
        assert fx.read(root, "shared/_images/shared.png") == new_png
        assert fx.read(root, "en/_images/shared.png") == new_png
        assert fx.read(root, "vi/_images/shared.png") == new_png


def test_missing_shared_resources_are_not_repaired_by_vietnamese(tmp_path: Path) -> None:
    root = fx.make_project(tmp_path)
    fx.build(root, "en")
    (root / "build/shared/_images/shared.png").unlink()
    (root / "build/shared/_static/doctools.js").unlink()
    result = build_reader(root, "vi")
    assert not (root / "build/shared/_images/shared.png").exists()
    assert fx.read(root, "vi/_images/shared.png") == fx.SHARED_PNG          # language-local fallback
    assert not (root / "build/vi/_images/shared.png").is_symlink()
    assert (root / "build/vi/_static/doctools.js").is_file()
    assert "not in build/shared" in result.stderr


def test_stale_shared_resource_is_not_replaced_by_vietnamese(tmp_path: Path) -> None:
    root = fx.make_project(tmp_path)
    fx.build(root, "en")
    (root / "build/shared/_images/shared.png").write_bytes(fx.PNG + b"stale")
    build_reader(root, "vi")
    assert (root / "build/shared/_images/shared.png").read_bytes() == fx.PNG + b"stale"
    assert fx.read(root, "vi/_images/shared.png") == fx.SHARED_PNG


def test_vietnamese_additions_and_overrides(tmp_path: Path) -> None:
    root = fx.make_project(tmp_path)
    fx.build(root, "en")
    build_reader(root, "vi")
    assert fx.read(root, "vi/_images/vi_only.png") == fx.VI_ONLY_PNG
    assert fx.read(root, "vi/_static/vi_only.js") == fx.VI_ONLY_JS
    assert fx.read(root, "vi/_images/overridden.png") == fx.VI_OVERRIDDEN_PNG
    assert fx.read(root, "vi/_static/theme.js") == fx.VI_THEME_JS
    assert fx.read(root, "en/_static/theme.js") == fx.THEME_JS
    owned = {fx.VI_ONLY_PNG, fx.VI_ONLY_JS, fx.VI_OVERRIDDEN_PNG, fx.VI_THEME_JS}
    shared = root / "build" / "shared"
    assert not [p for p in shared.rglob("*") if p.is_file() and p.read_bytes() in owned]


def test_removing_a_vietnamese_override_leaves_shared_untouched(tmp_path: Path) -> None:
    root = fx.make_project(tmp_path)
    fx.build(root, "en")
    fx.build(root, "vi")
    (root / "locale/vi/_images/overridden.png").unlink()
    (root / "locale/vi/_static/theme.js").unlink()
    build_reader(root, "vi")
    # Which bytes vi then serves is follow-up B2 (a removed override is not reverted).
    assert fx.read(root, "shared/_images/overridden.png") == fx.EN_OVERRIDDEN_PNG


def test_english_refreshes_a_stale_sphinx_static_file_in_shared(tmp_path: Path) -> None:
    """Not only html_static_path files: a Sphinx static file (doctools.js) left stale in
    build/shared (e.g. by a Sphinx upgrade) is refreshed by English, the only writer."""
    root = fx.make_project(tmp_path)
    fx.build(root, "en")
    fresh = fx.read(root, "shared/_static/doctools.js")
    (root / "build/shared/_static/doctools.js").write_bytes(b"/* old sphinx */\n")
    fx.build(root, "en")
    assert fx.read(root, "shared/_static/doctools.js") == fresh
    assert not (root / "build/en/_static/doctools.js").is_symlink()   # English keeps real files
    build_reader(root, "vi")
    assert (root / "build/vi/_static/doctools.js").is_symlink()


def test_failed_english_build_withdraws_readiness(tmp_path: Path) -> None:
    """An English build that fails part-way leaves build/shared unpublished, so the launcher
    builds English again before any other language instead of trusting an older stamp."""
    root = fx.make_project(tmp_path)
    shared = root / "build" / "shared"
    fx.build(root, "en")
    assert shared_resources.readiness_problems(shared) == []
    conf = root / "manual" / "conf.py"
    conf.write_text(conf.read_text() + (
        "\n\ndef _fail(app, env):\n    raise RuntimeError('english build failed part-way')\n"
        "\n\ndef setup(app):\n    app.connect('env-updated', _fail)\n"))
    (root / "manual" / "index.rst").write_text((root / "manual" / "index.rst").read_text() + "\nchanged\n")
    failing = start(root, "en")
    failing.communicate(timeout=120)
    assert failing.returncode != 0
    assert shared_resources.readiness_problems(shared) != []


def links_under(path: Path) -> int:
    return sum(1 for p in path.rglob("*") if p.is_symlink())


def test_english_images_are_one_directory_link_and_static_has_no_links(tmp_path: Path) -> None:
    """English produces build/shared: no per-file links for it, only _images -> ../shared/_images."""
    root = fx.make_project(tmp_path)
    fx.build(root, "en")
    fx.build(root, "en")                                      # incremental: layout kept
    images, static_dir = root / "build/en/_images", root / "build/en/_static"
    assert images.is_symlink() and os.readlink(images) == "../shared/_images"
    assert links_under(static_dir) == 0
    assert fx.read(root, "en/_images/shared.png") == fx.SHARED_PNG
    build_reader(root, "vi")
    assert (root / "build/vi/_images/shared.png").is_symlink()    # consumers: per-file links


def test_english_with_its_own_image_overrides_keeps_the_per_file_layout(tmp_path: Path) -> None:
    root = fx.make_project(tmp_path)
    en_override = root / "locale/en/_images/overridden.png"
    en_override.parent.mkdir(parents=True)
    en_override.write_bytes(fx.PNG + b"en-own")
    fx.build(root, "en")
    images = root / "build/en/_images"
    assert not images.is_symlink()
    assert fx.read(root, "en/_images/overridden.png") == fx.PNG + b"en-own"
    assert not (images / "overridden.png").is_symlink()
    assert (images / "shared.png").is_symlink()
    assert fx.read(root, "shared/_images/overridden.png") == fx.EN_OVERRIDDEN_PNG   # source, not the override


def test_per_file_english_images_migrate_to_the_directory_link(tmp_path: Path) -> None:
    """An English tree from the per-file layout becomes one link; no image is lost."""
    root = fx.make_project(tmp_path)
    en_override = root / "locale/en/_images/overridden.png"
    en_override.parent.mkdir(parents=True)
    en_override.write_bytes(fx.PNG + b"en-own")
    fx.build(root, "en")
    assert not (root / "build/en/_images").is_symlink()
    en_override.unlink()
    en_override.parent.rmdir()
    (root / "manual/images/shared.png").write_bytes(fx.PNG + b"edited")
    fx.build(root, "en")
    assert (root / "build/en/_images").is_symlink()
    assert fx.read(root, "en/_images/shared.png") == fx.PNG + b"edited"
    assert fx.read(root, "en/_images/overridden.png") == fx.EN_OVERRIDDEN_PNG
    assert shared_resources.readiness_problems(root / "build" / "shared") == []


LATE_WRITER = '''
import os


def rewrite_pygments_css(app, exception):
    """What Furo's _overwrite_pygments_css does: an in-place write at build-finished."""
    if exception is None:
        with open(os.path.join(app.builder.outdir, "_static", "pygments.css"), "w", encoding="utf-8") as f:
            f.write("/* light and dark highlighting, written at build-finished */\\n")


def setup(app):
    app.connect("build-finished", rewrite_pygments_css)
    return {"parallel_read_safe": True}
'''


def test_static_files_rewritten_at_build_finished_are_published_and_never_written_through(tmp_path: Path) -> None:
    """A theme that rewrites a _static file at build-finished (Furo: pygments.css).

    English must publish the final bytes, not Sphinx's earlier copy. A consumer must not have
    linked that file to build/shared before the theme writes it, or the write goes through the
    link into build/shared.
    """
    root = fx.make_project(tmp_path)
    (root / "manual/late_writer.py").write_text(LATE_WRITER, encoding="utf-8")
    with open(root / "manual/conf.py", "a", encoding="utf-8") as conf:
        conf.write("sys.path.insert(0, __import__('os').path.dirname(__file__))\n"
                   "extensions.append('late_writer')\n")
    final = b"/* light and dark highlighting, written at build-finished */\n"
    fx.build(root, "en")
    assert fx.read(root, "en/_static/pygments.css") == final
    assert fx.read(root, "shared/_static/pygments.css") == final
    build_reader(root, "vi")
    assert fx.read(root, "vi/_static/pygments.css") == final
    build_reader(root, "vi")
    assert fx.read(root, "vi/_static/pygments.css") == final
