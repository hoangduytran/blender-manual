#!/usr/bin/env python3
"""Offline edit of the third vi workload message (LiveHTML stopped): appends ' soak OFFZ'."""
import json
w = json.load(open('workloads.json')); e = [g for g in w if g[0]['language'] == 'vi'][0][0]['entries'][2]
import sys; p = sys.argv[1] + '/tests/locale/vi/LC_MESSAGES/blender_manual.po'; d = open(p, encoding='utf-8').read()
old = 'msgstr "' + e['before'] + '"'; assert d.count(old) == 1
open(p, 'w', encoding='utf-8').write(d.replace(old, 'msgstr "' + e['before'].removesuffix('.') + ' soak OFFZ."'))
print('offline edit', e['msgid'][:60])
