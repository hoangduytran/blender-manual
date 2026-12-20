"""Supplement to qual.py: row L's served check matched an earlier marker (' L4-L' is inside ' L4-LB'), so it is
repeated here with a unique marker and a planted legacy copy (Git-off LiveHTML, L4 tools, root l4b).
argv: as qual.py; writes OUT/qual-l2.json."""
import json, sys
from pathlib import Path
source = Path(__file__).with_name('qual.py').read_text()
exec(compile(source[:source.index('original_po = PO.read_bytes()')], 'qual.py', 'exec'))
original_po = PO.read_bytes()
row = {}
try:
    copy = cache_dir('l4b') / 'vi.po.snapshot'
    copy.write_bytes(original_po)
    row['planted'] = legacy_copy('l4b')
    row.update(live_row('l2-live-git-off-unique-marker', 'l4b', LIVE_OFF, ' Q7L2Z'))
finally:
    PO.write_bytes(original_po)
    (OUT / 'qual-l2.json').write_text(json.dumps(row, indent=2))
print(json.dumps(row, indent=2))
