#!/usr/bin/env python3
"""Verify browser-driven PO update and restoration on a disposable warm Manual."""
import argparse
import json
from pathlib import Path
import re
import signal
import subprocess
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

from manual_warm_benchmark import (Benchmark, Conflict, ORIGINAL, SUFFIX, VELOCITY, file_version,
                                   stop_on_signal, translation_sample)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checkout', type=Path)
    parser.add_argument('diagnostics', type=Path)
    parser.add_argument('--build-root', default='author-preview')
    parser.add_argument('--langs', default='en,vi,fr')
    parser.add_argument('--language', default='vi')
    args = parser.parse_args()
    languages = tuple(dict.fromkeys(args.langs.split(',')))
    if (args.language == 'en' or args.language not in languages
            or not all(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', code) for code in languages)):
        parser.error('Select a configured translated language')

    repo = args.checkout.resolve()
    root = repo/args.build_root
    if root.parent != repo or root.is_symlink() or not (repo/'.manual-browser-fixture').is_file():
        parser.error('Use a disposable checkout marked .manual-browser-fixture and an owned build root')
    diagnostics = args.diagnostics.resolve()
    diagnostics.mkdir()
    job = Benchmark(repo, root, diagnostics, SimpleNamespace(
        languages=languages, fixture=False, timeout=150, audit=False))
    status = 1
    from playwright.sync_api import Error, sync_playwright

    signal.signal(signal.SIGTERM, stop_on_signal)
    with job.exclusive(), sync_playwright() as playwright:
        try:
            job.preflight()
            job.warm_start()
            browser = playwright.chromium.launch(headless=True, channel='chrome')
            page = browser.new_page()
            page.set_default_timeout(1500)
            navigations = []
            page.on('framenavigated', lambda frame: navigations.append(frame.url)
                    if frame == page.main_frame else None)
            code = args.language
            path = f'/{code}/{VELOCITY}.html'
            page.goto(job.base+path, wait_until='domcontentloaded')
            po = job.source(repo/'locale'/code/'LC_MESSAGES/blender_manual.po')
            original, data = translation_sample(po.original, ORIGINAL if code == 'vi' else None)
            changed = original + SUFFIX

            def check_browser(expected, minimum_navigations):
                try:
                    text = ' '.join(page.locator('article').text_content(timeout=1000).split())
                except Error:
                    return False  # A reload may briefly replace the JavaScript context.
                return (len(navigations) > minimum_navigations and original in text
                        and (changed in text) == expected)

            if not check_browser(False, 0):
                raise Conflict('Chrome did not show the starting translation')
            index = root/code/'searchindex.pkl.gz'
            indexed = file_version(index.stat())
            offset = job.logfile.stat().st_size

            def search_during_render():
                log = job.read_log(offset)
                started = 'Running Sphinx v' in log or '+ Prewarmed Sphinx ' in log
                if not started or 'build succeeded' in log:
                    return False
                try:
                    hits = page.evaluate('''async ([lang, term, target]) => {
                        const url = '/api/search?' + new URLSearchParams({lang, q: term, regex: 0, limit: 100});
                        const response = await fetch(url, {cache: 'no-store'});
                        return response.ok && (await response.text()).split('\\n').some(line =>
                            line.startsWith('data: ') && (JSON.parse(line.slice(6)).hits || [])
                                .some(hit => hit.html_page === target));
                    }''', [code, original, path])
                except Error:
                    return False  # The browser may be navigating if rendering just finished.
                return (hits and file_version(index.stat()) == indexed
                        and 'build succeeded' not in job.read_log(offset))

            start = len(navigations)
            job.measure('Chrome translation reload', 1, po, data, {
                code: lambda: job.contains(path, changed, True),
                f'Chrome {code}': lambda: check_browser(True, start),
                'Search while rendering': search_during_render,
            }, reload_paths={code: path}, grace=8)
            start = len(navigations)
            job.measure('Chrome translation restoration reload', 1, po, po.original, {
                code: lambda: job.contains(path, original, True) and job.contains(path, changed, False),
                f'Chrome {code}': lambda: check_browser(False, start),
            }, reload_paths={code: path})
            port = urlsplit(job.base).port
            listener = root/f'.serve_docs_reload.{port}'
            pid = listener.read_text()
            served = file_version(listener.stat())
            start = time.monotonic()
            subprocess.run([*job.command, 'restart-server', *job.options, '--port', str(port)],
                           cwd=repo, env=job.env, check=True, timeout=job.args.timeout)
            job.wait(lambda: file_version(listener.stat()) != served and listener.read_text() == pid
                     and job.contains(path, original, True)
                     and job.search_contains(code, VELOCITY, original))
            job.add({'case': 'HTTP-only restart restores search and page service', 'trial': 1,
                     'http_s': {code: time.monotonic()-start}, 'status': 'PASS'})
            job.stop()
            job.logfile = diagnostics/'restart-watcher.log'
            po.write(data)
            start = job.start_watcher()
            job.wait(lambda: job.contains(path, changed, True))
            available = time.monotonic() - start
            page.goto(job.base+path, wait_until='domcontentloaded')
            assert changed in ' '.join(page.locator('article').text_content().split())
            job.wait(lambda: job.search_contains(code, VELOCITY, changed))
            job.add({'case': 'Restart reconciles an offline translation edit', 'trial': 1,
                     'http_s': {code: available}, 'search_http_s': {code: time.monotonic()-start},
                     'status': 'PASS'})
            job.measure('Offline translation fixture restoration', 1, po, po.original, {
                code: lambda: job.contains(path, original, True) and job.contains(path, changed, False),
            })
            browser.close()
            job.stop()
            clean_shutdown = all('leaked semaphore' not in log.read_text()
                                 for log in (diagnostics/'watcher.log', job.logfile))
            job.add({'case': 'Search workers stop cleanly', 'trial': 1,
                     'status': 'PASS' if clean_shutdown else 'FAIL'})
            status = int(not all(row['status'] == 'PASS' for row in job.records))
        finally:
            try:
                job.cleanup()
            finally:
                job.stop()
            (diagnostics/'browser.json').write_text(json.dumps(job.records, indent=2))
    return status


if __name__ == '__main__':
    raise SystemExit(main())
