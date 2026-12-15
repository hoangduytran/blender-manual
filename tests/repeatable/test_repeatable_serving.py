"""Parity checks for repeatable title hints in served Manual pages."""

import json
import re
import sys
from pathlib import Path

from babel.messages.catalog import Catalog
from babel.messages.pofile import write_po

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from common.constants import REPEATABLE_NODE_COMMENT_PREFIX
from serve_repeatable import make_repeatable_pills


def test_serving_preserves_catalogue_order_and_exact_overlapping_phrases(tmp_path):
    source = tmp_path / "repeatable.po"
    catalogue = Catalog(locale="vi")
    entries = [
        ("A & B", "Dấu <mở> & [A & B]", "title"),
        ("Angle [Mode]", "Đề mục (Angle [Mode])", "toctree"),
        ("Mode", "Angle [Mode]", "title"),
        ("Hint", "[Hint] Lặp lại [Hint]", "title"),
        ("Mode", "Khác [Mode]", "toctree"),
        ("Missing", "Không có [Missing]", "title"),
        ("Ignored", "Bỏ qua [Ignored]", "paragraph"),
    ]
    for index, (english, translated, tag) in enumerate(entries):
        catalogue.add(english, translated, context=str(index),
                      auto_comments=[f"{REPEATABLE_NODE_COMMENT_PREFIX}{tag}"])
    with source.open("wb") as stream:
        write_po(stream, catalogue)

    page = (
        "[Mode] [Missing] Bỏ qua [Ignored]"
        "<p>[Hint] Lặp lại [Hint]</p>"
        "<h2>Đề mục (Angle [Mode])</h2>"
        "<h1>Dấu &lt;mở&gt; &amp; [A &amp; B]</h1>"
        "<h1>Dấu &lt;mở&gt; &amp; [A &amp; B]</h1>"
    )
    snippet = make_repeatable_pills(source, page)
    payload = re.search(r'id="repeatable-pills-data">(.*?)</script>', snippet).group(1)
    assert r"\u003c" in payload
    assert json.loads(payload) == [
        ["Dấu <mở> & [A & B]", "[A & B]", "A & B"],
        ["Đề mục (Angle [Mode])", "(Angle [Mode])", "Angle [Mode]"],
        ["Angle [Mode]", "[Mode]", "Mode"],
        ["[Hint] Lặp lại [Hint]", "[Hint]", "Hint"],
    ]


def test_serving_requires_complete_phrase_and_ignores_missing_inventory(tmp_path):
    source = tmp_path / "repeatable.po"
    assert make_repeatable_pills(source, "Tiêu đề [Title]") == ""
    catalogue = Catalog(locale="vi")
    catalogue.add("Title", "Tiêu đề [Title]", auto_comments=[f"{REPEATABLE_NODE_COMMENT_PREFIX}title"])
    with source.open("wb") as stream:
        write_po(stream, catalogue)
    assert make_repeatable_pills(source, "[Title] Tiêu đề\n[Title] Tiêu đề <b>[Title]</b>") == ""
