"""Small shared utility helpers for build/serve tooling."""

from __future__ import annotations

from collections.abc import Callable, Iterable
import json
from enum import StrEnum
from functools import wraps
from pathlib import Path
from time import perf_counter
from typing import Any, ParamSpec, TypeVar

from common.constants import COMPACT_JSON_SEPARATORS, MS_PER_SECOND

P = ParamSpec("P")
R = TypeVar("R")

SECONDS_PER_MINUTE = 60.0


class LogMethod(StrEnum):
    """Logger method names :func:`timing` calls."""

    INFO = "info"
    WARNING = "warning"


def format_duration(seconds: float) -> str:
    """Format elapsed seconds for compact human-facing logs."""
    if seconds < 1.0:
        return f"{seconds * MS_PER_SECOND:.1f}ms"
    if seconds < SECONDS_PER_MINUTE:
        return f"{seconds:.3f}s"
    minutes, remaining = divmod(seconds, SECONDS_PER_MINUTE)
    return f"{int(minutes)}m{remaining:05.2f}s"


def touches_any(path: Path, roots: Iterable[Path]) -> bool:
    """Return whether file-system event *path* concerns one of *roots*.

    It does when *path* lies below a root, or when it has no suffix and is an ancestor of a root:
    a directory event (rename or removal) that may cover the root.

    :param path: the event path.
    :param roots: the watched directories.
    :returns: True when the event concerns at least one root.
    """
    return any(path.is_relative_to(root) or (not path.suffix and root.is_relative_to(path))
               for root in roots)


def canonical_json(value: object) -> bytes:
    """Deterministic JSON bytes (sorted keys, ASCII, no spaces) for hashing, manifests and records."""
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=COMPACT_JSON_SEPARATORS).encode()


def _log(
    logger: object | None,
    level: str,
    message: str,
    *args: object,
) -> None:
    """Call *logger*'s *level* method with *message* and *args*; nothing when *logger* is ``None``."""
    if logger is None:
        return
    log_method = getattr(logger, level)
    log_method(message, *args)


def timing(
    label: str | None = None,
    *,
    logger: object | None = None,
    level: str = LogMethod.INFO,
    log_start: bool = True,
    result_formatter: Callable[[Any], str] | None = None,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorate a routine and log how long it takes.

    ``logger`` may be a stdlib logger, Sphinx logger adapter, or any object with
    an ``info``-style method. ``result_formatter`` can append count/debug details
    derived from the wrapped function's return value.
    """

    def decorate(func: Callable[P, R]) -> Callable[P, R]:
        """Wrap *func* so each call is timed and logged under *label* (default: its qualified name).

        Returns the wrapper (:func:`functools.wraps` keeps *func*'s name and
        docstring); the decorator's options are shared by every call.
        """
        timing_label = label or func.__qualname__

        @wraps(func)
        def wrapped(*args: P.args, **kwargs: P.kwargs) -> R:
            """Call the wrapped function and log its start (when *log_start*), its end and its elapsed time.

            The end line carries the formatted result when *result_formatter*
            returns text. An exception from the function is logged at warning level
            with the elapsed time and re-raised unchanged. Logging is skipped
            entirely when no logger was given.
            """
            if log_start:
                _log(logger, level, "@timing start: %s", timing_label)
            started_at = perf_counter()
            try:
                result = func(*args, **kwargs)
            except Exception:
                elapsed = format_duration(perf_counter() - started_at)
                _log(logger, LogMethod.WARNING, "@timing failed: %s elapsed=%s", timing_label, elapsed)
                raise
            elapsed = format_duration(perf_counter() - started_at)
            details = ""
            if result_formatter is not None:
                formatted = result_formatter(result)
                if formatted:
                    details = f" {formatted}"
            _log(logger, level, "@timing done: %s elapsed=%s%s", timing_label, elapsed, details)
            return result

        return wrapped

    return decorate


__all__ = ["canonical_json", "format_duration", "timing"]
