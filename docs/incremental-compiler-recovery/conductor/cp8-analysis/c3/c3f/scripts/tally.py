#!/usr/bin/env python3
"""Tally the C3 qualification matrix: verdict and MIHR outcome counts per run (read-only).

Counts come from every watcher-*.log of a run (all phases: warm-up, rounds,
restart, Git-disabled saves), using the outcome lines prewarmed_sphinx prints
(the same strings tests/manual_warm_benchmark.py counts). "native" counts the
translated-language native renders that held the served view
("MIHR synchronized native snapshot vi|fr"). Writes runs/<id>/tally.json and
prints one table row per run.
"""
import json
import re
import sys
from pathlib import Path

Q = Path(__file__).resolve().parent
OUTCOMES = dict(
    publications='MIHR multi-document state published ',
    partial='MIHR multi-document eligible pages published ',
    declines='MIHR multi-document generation declined ',
    reconciliation_errors='MIHR multi-document reconciliation requires native recovery',
)
# Soak checks that failed identically on the pre-C3 control (64cba6342; C3 report F2). C3f: re-checked below.
PRE_EXISTING = {'pins_kept', 'rollback_verified'}
NATIVE = re.compile(r'^MIHR synchronized native snapshot (vi|fr)', re.M)


def counts(run: Path) -> dict:
    logs = ''.join(p.read_text(errors='replace') for p in sorted(run.glob('watcher-*.log')))
    result = {key: logs.count(text) for key, text in OUTCOMES.items()}
    result['native'] = len(NATIVE.findall(logs))
    result['errors'] = len(re.findall(r'^(?:Traceback|.*\bERROR\b)', logs, re.M))
    return result


def pins_verdict(run: Path) -> tuple[bool, list[str]]:
    """A hand-run maintenance_interrupt on a soak's store (pins-<row>): its JSON is the verdict."""
    report = json.loads((run / 'maintenance-interrupt.json').read_text())
    notes, ok = [], True
    for lang, store in report.items():
        kills = store['interrupted']
        good = (store['reference']['after']['receipt_pin_exact']
                and all(k['fsck_ok'] and k['recovered_identical'] and k['recovered_identical_after_completion']
                        for k in kills))
        ok = ok and good
        notes.append(f"{lang}: pins {store['before']['pins']}->{store['reference']['after']['pins']}, "
                     f"{len(kills)} kills, {'ok' if good else 'FAILED'}")
    return ok, notes


def verdict(run: Path) -> tuple[bool, list[str]]:
    if not (run / 'command.txt').is_file() and (run / 'maintenance-interrupt.json').is_file():
        return pins_verdict(run)
    notes = []
    done = (run / 'DONE').read_text() if (run / 'DONE').is_file() else 'missing'
    rc = re.search(r'rc=(\d+)', done)
    ok = bool(rc) and rc[1] == '0'
    if not ok:
        notes.append(f'harness {done.strip()}')
    for name in ('po-final.log', 'restore.log'):
        text = (run / name).read_text() if (run / name).is_file() else ''
        if name == 'po-final.log' and ('FAILED' in text or not text):
            ok = False
            notes.append(f'{name} not OK')
        if name == 'restore.log' and text.strip():
            notes.append('restore: ' + text.strip().replace(chr(10), ' / ')[:120])
    summary = run / 'summary.json'
    if summary.is_file():
        s = json.loads(summary.read_text())
        restart, rollback, disabled = s['restart'], s['native_rollback'], s['git_disabled_livehtml']
        # pins_checked 0 (non-authoritative Git, or no receipt pin): there is nothing to keep.
        pins_checked = restart.get('pins_checked', len(restart['pins_kept']))
        if not pins_checked:
            notes.append('pins n/a (none checked)')
        checks = dict(pins_kept=not pins_checked or all(restart['pins_kept'].values()),
                      pages_identical=all(restart['pages_identical_except_process_ids'].values()),
                      rollback_status=rollback['status'] == 0,
                      rollback_verified=rollback['managed_build_verified'],
                      rollback_pins_cleared=all(rollback['pins_cleared'].values()),
                      rollback_not_pending=not any(rollback['pending'].values()),
                      git_disabled_store_unchanged=disabled['private_store_unchanged'],
                      git_disabled_no_git=not disabled['git_mentioned'])
        for key, good in checks.items():
            if good:
                continue
            if key in PRE_EXISTING:
                notes.append(f'{key}=false (pre-existing: same in the 64cba6342 control)')
                continue
            ok = False
            notes.append(key)
    report = run / 'partition-interrupt.json'
    if report.is_file():
        r = json.loads(report.read_text())
        if not r['ok']:
            ok = False
            notes.append('interrupt ok=false')
        missed = [k for k, v in r['reached'].items() if not v]
        if missed:
            notes.append(f'points not reached: {missed}')
    report = run / 'oracle-report.json'
    if report.is_file():
        r = json.loads(report.read_text())
        if not r['ok']:
            ok = False
            notes.append('oracle ok=false')
        if not all(v['identical'] for v in r.get('served_find', {}).values()):
            ok = False
            notes.append('served Find differs')
        notes.append(f"oracle mihr_saves={r.get('mihr_saves')} partition_saves={r.get('partition_saves')}")
    english = run / 'english-edit.json'
    if english.is_file():
        rows = json.loads(english.read_text())
        bad = [row['round'] for row in rows if len(row['visible_ms']) < 3]
        if bad:
            ok = False
            notes.append(f'english rounds not visible in all languages: {bad}')
    elif (run / 'command.txt').is_file() and 'english_edit' in (run / 'command.txt').read_text():
        ok = False
        notes.append('english-edit.json missing')
    maintenance = run / 'maintenance.out'
    pins = run / 'last-pins.txt'
    if maintenance.is_file() and 'maintenance rc=0' not in maintenance.read_text():
        if pins.is_file() and not pins.read_text().strip():
            # No receipt pin to test: only direct publications under authoritative Git leave one.
            notes.append('maintenance_interrupt n/a (no receipt pins)')
        else:
            ok = False
            notes.append('maintenance_interrupt failed')
    elif maintenance.is_file():
        notes.append('maintenance_interrupt ok')
    return ok, notes


def main():
    selected = sys.argv[1:] or sorted(p.name for p in (Q / 'runs').iterdir()
                                      if (p / 'command.txt').is_file() or (p / 'maintenance-interrupt.json').is_file())
    for name in selected:
        run = Q / 'runs' / name
        ok, notes = verdict(run)
        c = counts(run)
        (run / 'tally.json').write_text(json.dumps(dict(ok=ok, notes=notes, counts=c), indent=2))
        print(f"{name:34} {'PASS' if ok else 'FAIL'} pub={c['publications']} partial={c['partial']} "
              f"decl={c['declines']} native={c['native']} recon_err={c['reconciliation_errors']} "
              f"err={c['errors']} {'; '.join(notes)}".rstrip())


if __name__ == '__main__':
    main()
