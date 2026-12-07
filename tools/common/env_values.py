"""Reading typed values from the build's input environment.

Shared by :mod:`common.build_config` (the core record) and
:mod:`common.feature_settings` (each feature's own section), so both interpret
``BF_*`` switches identically.
"""

from __future__ import annotations

from collections.abc import Mapping

_FALSE_WORDS = frozenset({"0", "false", "no", "off"})


class BuildConfigError(ValueError):
    """An input could not be resolved into a valid build configuration."""


def flag(environ: Mapping[str, str], name: str, default: bool) -> bool:
    """Boolean from an environment variable; empty or unset means *default*."""
    raw = environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() not in _FALSE_WORDS


def text(environ: Mapping[str, str], name: str, default: str) -> str:
    raw = environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip()


def integer(environ: Mapping[str, str], name: str, default: int) -> int:
    raw = text(environ, name, "")
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise BuildConfigError(f"{name} must be an integer, got {raw!r}") from exc


def split_words(raw: str, default: tuple[str, ...]) -> tuple[str, ...]:
    words = tuple(raw.split())
    return words or default
