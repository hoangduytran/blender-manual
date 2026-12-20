"""Compare the snapshots the native workers read with the session's own snapshot (run with the copy's tools)."""
import json, sys
from pathlib import Path
from common.build_config import MultiLanguageBuildConfig
from resources.sphinx_static_assets import BUILD_LOCAL
copy, out = Path(sys.argv[1]), Path(sys.argv[2])
session_file = next((copy / 'build/tests').glob('.build_config.*.json'))
session = MultiLanguageBuildConfig.from_json(session_file)
events = [json.loads(l) for l in open(out / 'probe.jsonl')]
received = next(e for e in events if e['event'] == 'prepare_actual:start')['config']
result = dict(session_snapshot=session_file.name, session_fingerprint=session.invocation_fingerprint(),
              prepare_actual_received=received['invocation_fingerprint'],
              received_is_session=received['invocation_fingerprint'] == session.invocation_fingerprint(), workers={})
for e in events:
    if e['event'] != 'worker:reads':
        continue
    raw = json.loads(Path(e['copy']).read_text())
    scratch = Path(e['bf_build_config']).parent
    expected = session.derive(build_root=scratch, languages=list(session.language_codes), **BUILD_LOCAL).snapshot()
    worker = MultiLanguageBuildConfig.from_json(Path(e['copy']))   # paths in the record are relative to the project
    s_in, w_in = session._inputs(), worker._inputs()
    result['workers'][e['language']] = dict(
        read=Path(e['bf_build_config']).name, scratch=scratch.name,
        equals_session_derivation=raw == json.loads(json.dumps(expected, default=str)) or raw == expected,
        inputs_differing_from_session=sorted(k for k in set(s_in) | set(w_in) if s_in.get(k) != w_in.get(k)),
        sphinx_values_differing_from_session={c: {str(k): [session.sphinx_values(c).get(k), worker.sphinx_values(c).get(k)]
                                                 for k in set(session.sphinx_values(c)) | set(worker.sphinx_values(c))
                                                 if session.sphinx_values(c).get(k) != worker.sphinx_values(c).get(k)}
                                              for c in session.language_codes},
        po_stats_equal_session=s_in.get('po_stats') == w_in.get('po_stats'),
    )
print(json.dumps(result, indent=1, default=str))
