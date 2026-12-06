"""serve_docs.py options: in-place reload (--live) is separate from HTML rebuild.

Run: python3 -m pytest tests/build_config/test_server_options.py -q
"""

from __future__ import annotations

import pytest

import serve_docs  # noqa: E402


@pytest.mark.parametrize("argv, live, html_rebuild, find", [
    ([], False, True, True),                                             # make serve
    (["--no-search-html-rebuild"], True, False, True),                   # old liveall / current serve commands
    (["--no-search-html-rebuild", "--no-live"], False, False, True),     # index refresh only, no reload
    (["--live"], True, True, True),
    (["--no-live"], False, True, True),
    (["--live", "--no-search-html-rebuild"], True, False, True),         # liveall now
    (["--live", "--no-search-html-rebuild", "--no-find"], True, False, False),  # liveall --no-find
])
def test_option_combinations(argv: list[str], live: bool, html_rebuild: bool, find: bool) -> None:
    args = serve_docs.build_parser().parse_args(argv)
    assert serve_docs.live_mode(args.live, args.no_search_html_rebuild) is live
    assert (not args.no_search_html_rebuild) is html_rebuild
    assert (not args.no_find) is find


def test_live_and_no_live_are_exclusive_last_wins() -> None:
    assert serve_docs.build_parser().parse_args(["--live", "--no-live"]).live is False
