"""The build/shared producer-consumer contract (Feature B; owner decision 2026-12-06).

English (``SHARED_ASSETS_OWNER_LANGUAGE``) is the only producer of ``build/shared``: only an
English build creates, updates or removes anything there. Every other language is a read-only
consumer. The rule has two halves, and both are executable:

* **Resource management** (``build_files/extensions/shared_assets``): a non-English Sphinx build,
  however it was started, never writes under build/shared. A missing or stale shared file makes it
  keep a language-local copy and report it. After a successful English build the extension calls
  :func:`publish`, which records the shared inventory in ``SHARED_ASSETS_READY_STAMP``.
* **Orchestration** (``tools/launcher.py``): English is built first whatever order the caller gave
  (:func:`owner_first`). A non-English language starts only once :func:`readiness_problems` finds
  nothing wrong. If build/shared was never published, or a published file is missing, the launcher
  reports the dependency and builds English first. A failed English build stops every dependent
  language.

Once English has published, the consumers may build at the same time: each writes only its own
``build/<lang>``. Every shared file is replaced atomically (:func:`atomic_copy`), so a reader sees
the old bytes or the new ones, never a missing or half-written file.

Dependency on common infrastructure: only ``common.constants`` (names) and the launcher stage
functions. Nothing here depends on Find, Repeat Pills or Incremental LiveHTML.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from .constants import (
    FILE_ENCODING,
    SHARED_ASSETS_DIRNAME,
    SHARED_ASSETS_OWNER_LANGUAGE,
    SHARED_ASSETS_READY_STAMP,
)
from .feature_settings import SharedAssetsConfig


def owner_first(codes: Iterable[str]) -> tuple[str, ...]:
    """*codes* without duplicates, with the owner language first and the rest in caller order."""
    unique = tuple(dict.fromkeys(codes))
    return tuple(code for code in unique if code == SHARED_ASSETS_OWNER_LANGUAGE) + tuple(
        code for code in unique if code != SHARED_ASSETS_OWNER_LANGUAGE)


def resolve_shared_root(configured: str, confdir: Path, build_root: Path) -> Path:
    """The one rule for where build/shared is: ``shared_assets_root`` when set (relative to the
    Sphinx configuration directory), else ``<build_root>/shared``. Used by the extension
    (``shared_assets.paths.shared_root``) and by the launcher (:func:`shared_dir_for`)."""
    if configured:
        root = Path(configured)
        return root if root.is_absolute() else (Path(confdir) / root).resolve()
    return Path(build_root) / SHARED_ASSETS_DIRNAME


def shared_settings(config):
    """*config*'s shared-assets settings (``enabled``, ``root`` ...): the only place the
    orchestration reads them, so a change in how the build configuration stores feature settings
    is adapted here alone."""
    return config.feature(SharedAssetsConfig)


def shared_dir_for(config) -> Path:
    """The build/shared directory the extension uses for *config* (a MultiLanguageBuildConfig)."""
    return resolve_shared_root(shared_settings(config).root, config.source_dir, config.build_root)


def _replace_atomically(dst: Path, fill: Callable[[Path], object]) -> None:
    """Write through a unique temporary sibling *fill* populates, then ``os.replace`` it onto *dst*."""
    fd, name = tempfile.mkstemp(prefix=f".{dst.name}.", suffix=".tmp", dir=dst.parent)
    os.close(fd)
    tmp = Path(name)
    try:
        fill(tmp)
        os.replace(tmp, dst)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def atomic_copy(src: Path, dst: Path) -> None:
    """Copy *src* onto *dst* so a reader always finds *dst* whole (old bytes or new).

    The temporary name is unique per call, so two writers of the same file (two English builds,
    or two threads) never collide or fail on each other's removal; the last replace wins.
    """
    _replace_atomically(dst, lambda tmp: shutil.copy2(src, tmp))


def stamp_path(shared_dir: Path) -> Path:
    return shared_dir / SHARED_ASSETS_READY_STAMP


def _inventory(shared_dir: Path) -> list[str]:
    """Published shared files, relative and sorted; hidden names (stamp, temporaries) excluded."""
    return sorted(
        path.relative_to(shared_dir).as_posix()
        for path in shared_dir.rglob("*")
        if path.is_file() and not any(part.startswith(".") for part in path.relative_to(shared_dir).parts)
    )


def publish(shared_dir: Path) -> Path:
    """Record that the owner finished updating *shared_dir*. Only the owner's build calls this."""
    shared_dir.mkdir(parents=True, exist_ok=True)
    record = {"owner": SHARED_ASSETS_OWNER_LANGUAGE, "published_ns": time.time_ns(),
              "files": _inventory(shared_dir)}
    target = stamp_path(shared_dir)
    _replace_atomically(target, lambda tmp: tmp.write_text(
        json.dumps(record, indent=1) + "\n", encoding=FILE_ENCODING))
    return target


def withdraw(shared_dir: Path) -> None:
    """The owner starts updating *shared_dir*: consumers must not start until it publishes again."""
    stamp_path(shared_dir).unlink(missing_ok=True)


def _read_stamp(shared_dir: Path) -> dict | None:
    try:
        data = json.loads(stamp_path(shared_dir).read_text(encoding=FILE_ENCODING))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def published_ns(shared_dir: Path) -> int | None:
    """When the owner last published *shared_dir* (``time.time_ns``), or None."""
    data = _read_stamp(shared_dir)
    value = data.get("published_ns") if data else None
    return value if isinstance(value, int) else None


def readiness_problems(shared_dir: Path) -> list[str]:
    """Why consumers may not start yet: an empty list means the shared resources are ready."""
    if not stamp_path(shared_dir).is_file():
        return [f"{shared_dir} has not been published by a {SHARED_ASSETS_OWNER_LANGUAGE} build "
                f"({SHARED_ASSETS_READY_STAMP} missing)"]
    data = _read_stamp(shared_dir)
    if data is None or not isinstance(data.get("files"), list):
        return [f"{stamp_path(shared_dir)} is unreadable"]
    if data.get("owner") != SHARED_ASSETS_OWNER_LANGUAGE:
        return [f"{stamp_path(shared_dir)} names owner {data.get('owner')!r}, "
                f"expected {SHARED_ASSETS_OWNER_LANGUAGE!r}"]
    missing = [rel for rel in data["files"] if not (shared_dir / rel).is_file()]
    if missing:
        return [f"{len(missing)} published shared file(s) missing, e.g. {', '.join(missing[:3])}"]
    return []


def ensure_published(shared_dir: Path, build_owner: Callable[[list[str]], bool]) -> list[str]:
    """The consumers' gate, shared by every orchestrator (launcher, server-side rebuilds).

    Returns [] when *shared_dir* is published and complete. Otherwise it calls
    ``build_owner(problems)``: the orchestrator's own way to build English, which reports the
    dependency and returns False when English failed or must not be built again. Afterwards it
    checks once more. A non-empty result means: start no consumer.
    """
    problems = readiness_problems(shared_dir)
    if not problems:
        return []
    if not build_owner(problems):
        return problems
    return readiness_problems(shared_dir)


def wait_for_publication(
    shared_dir: Path,
    since_ns: int,
    owner_alive: Callable[[], bool],
    *,
    timeout_s: float,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    poll_s: float = 0.5,
) -> bool:
    """Wait until the owner publishes *shared_dir* after *since_ns* with nothing missing.

    Returns False as soon as the owner process has ended without publishing, or at *timeout_s*;
    the caller then starts no consumer.
    """
    deadline = clock() + timeout_s
    while True:
        stamp = published_ns(shared_dir)
        if stamp is not None and stamp >= since_ns and not readiness_problems(shared_dir):
            return True
        if not owner_alive() or clock() >= deadline:
            return False
        sleep(poll_s)
