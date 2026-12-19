import json, sys
from types import SimpleNamespace as NS
sys.path[:0] = [sys.argv[1] + '/build_files/extensions', sys.argv[1] + '/tools']
from repeatable_json import _hint_row
cases = [
    ("Camera", "𝐀 Máy [Camera]"),                 # astral in lead
    ("Camera", "Ma\u0301y Quay [Camera]"),          # combining acute (NFD) in lead
    ("Cam𝐀", "Máy [Cam𝐀]"),                        # astral inside bracket
    ("Cafe\u0301", "Quán [Cafe\u0301]"),            # combining inside bracket
    ("Mask", "😀😀 Mặt Nạ   [Mask]"),               # two astral + whitespace runs
    ("Materials", "Materials [Nguyên Vật Liệu 𝔸]"), # native bracket with astral
    ("Flag", "🇻🇳 Cờ [Flag]"),                      # regional-indicator pair (2 astral)
]
rows = []
for msgid, msgstr in cases:
    row = _hint_row(NS(msgid=msgid, msgstr=msgstr))
    rows.append(None if row is None else list(row))
print(json.dumps(rows, ensure_ascii=False))
