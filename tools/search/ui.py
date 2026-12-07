"""The Find overlay (HTML, CSS and JS) that the docs server injects into every page.

Press "/" to open it and Esc to close it. Its Regex, Case Sensitive and Whole Word
options are sent to the search endpoint, whose hits stream in as Server-Sent Events
and deep-link to the page section with a Text Fragment.
"""

import json
from functools import lru_cache
from pathlib import Path

from common.constants import SEARCH_API_PATH, SEARCH_OVERLAY_FILENAME, SEARCH_OVERLAY_PARAM


@lru_cache(maxsize=1)
def _template() -> str:
    """The overlay template with the server's endpoint and query parameter filled in."""
    text = Path(__file__).with_name(SEARCH_OVERLAY_FILENAME).read_text(encoding="utf-8")
    return text.replace("__SEARCH_API__", SEARCH_API_PATH).replace("__SEARCH_PARAM__", SEARCH_OVERLAY_PARAM)


def overlay_snippet(lang: str) -> str:
    """The overlay for a page in *lang*, to insert before ``</body>``."""
    return _template().replace("__SEARCH_LANG__", json.dumps(lang))
