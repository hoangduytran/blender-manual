import json,sys
rows=json.load(open(sys.argv[1]))
for r in rows:
    st={l:(str(s['pin'])[:8],s['pin_kind'],str(s['completed'])[:8],s['rendered']) for l,s in r.get('states',{}).items()}
    print(r['action'], r.get('ack_s',r.get('startup_s',r.get('returncode',''))), r.get('native',''), [x[:50] for x in r.get('mihr_lines',[])[:1]], [x[:150] for x in r.get('refusals',[])[:3]], st, r.get('files_left_edited',''))
