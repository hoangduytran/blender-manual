"""Exercise generation-bound Find controls against the real local serving API."""
from hashlib import sha256
import re
from urllib.parse import parse_qs, urlsplit

import pytest

from test_serving_generation import delta, record, server, stage


INITIAL = "Bản dịch cũ"
CURRENT = "Bản dịch mới"
LATEST = "Bản dịch mới nhất"
SOURCE = "A paragraph searched in Vietnamese."

_GATE_FIND_COMPLETION = """
(() => {
    const Native = window.EventSource;
    window.findTest = {holdDone: false, held: [], generations: []};
    window.EventSource = class extends Native {
        constructor(url, options) {
            super(url, options);
            if (!new URL(url, location.href).pathname.endsWith('/api/search')) return;
            let callback;
            Object.defineProperty(this, 'onmessage', {set(value) { callback = value; }});
            this.addEventListener('message', event => {
                const deliver = () => callback?.call(this, event);
                if (window.findTest.holdDone && JSON.parse(event.data).done) {
                    this.close();
                    window.findTest.held.push(deliver);
                } else {
                    deliver();
                }
            });
        }
    };
    document.addEventListener('manual-generation', ({detail}) => queueMicrotask(() => {
        const links = [...document.querySelectorAll('.ls-hit a')];
        window.findTest.generations.push({
            token: detail.generation,
            links: links.map(link => new URL(link.href).searchParams.get('generation')),
        });
    }));
})();
"""


def _body(value):
    return (
        '<!doctype html><html><head><meta charset="utf-8"></head><body>'
        '<article role="main" id="furo-main-content">'
        f'<section id="primitive"><p>{value}</p></section>'
        '</article></body></html>'
    ).encode("utf-8")


def test_find_panel_replays_only_queries_bound_to_the_applied_page(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    fixture = {"vi": [record(SOURCE, INITIAL, "vi")]}
    with server(tmp_path, fixture, dom=True) as (state, _, port), playwright.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch(channel="chrome", headless=True)
        except playwright.Error as exc:
            if "Executable doesn't exist" not in str(exc) and "not found" not in str(exc):
                raise
            pytest.skip("Chrome is required for this browser regression")

        path = tmp_path / "vi/shapes.html"
        path.write_bytes(_body(INITIAL))
        initial = state.search_view("vi").revision

        def publish(number, before, after):
            key = ("browser-find", number)
            body = _body(after)
            fragment = f"<p>{after}</p>"
            state.prepare("vi", key, delta(SOURCE, before, after, "shapes"))
            token = state.commit(
                "vi", key, {"shapes": stage(tmp_path, "vi", "shapes", body)},
                {"shapes": sha256(body).hexdigest()},
                {"shapes": {"count": 1, "patches": [{
                    "ordinal": 0, "before": before, "html": fragment,
                    "offset": body.index(fragment.encode()),
                }]}},
            )
            path.write_bytes(body)
            state.settle("vi", key)
            return token

        page = browser.new_page()
        page.add_init_script(_GATE_FIND_COMPLETION)
        page.goto(f"http://127.0.0.1:{port}/vi/shapes.html")
        status = page.locator("#ls-status")
        results = page.locator("#ls-results")
        link = results.locator(".ls-hit a")
        find = page.locator("#ls-input")

        def open_find(query=None):
            if query is None:
                page.evaluate("window._lsOpen()")
            else:
                page.evaluate("query => window._lsOpen(query)", query)

        def current_hits(token, text):
            playwright.expect(status).to_have_text("1 result")
            playwright.expect(results.locator("mark")).to_have_text(text)
            assert parse_qs(urlsplit(link.get_attribute("href")).query)["generation"] == [token]

        try:
            page.wait_for_function("token => document.documentElement.dataset.manualGeneration === token", arg=initial)
            open_find("^Bản dịch (cũ|mới)$")
            current_hits(initial, INITIAL)
            page.locator("#ls-close").click()

            current = publish(1, INITIAL, CURRENT)
            page.wait_for_function("token => document.documentElement.dataset.manualGeneration === token", arg=current)
            playwright.expect(link).to_have_count(0)
            open_find()
            current_hits(current, CURRENT)
            playwright.expect(results).not_to_contain_text(INITIAL)

            # Stop a completed hit from receiving its terminal SSE message.
            # A reopen must not mistake that partial result for a completed query.
            page.evaluate("window.findTest.holdDone = true")
            open_find(f"^{CURRENT}$")
            page.wait_for_function("window.findTest.held.length === 1")
            playwright.expect(link).to_have_count(1)
            page.locator("#ls-close").click()
            playwright.expect(link).to_have_count(0)
            page.evaluate("window.findTest.holdDone = false")
            open_find()
            current_hits(current, CURRENT)
            page.evaluate("window.findTest.held.shift()()")
            current_hits(current, CURRENT)

            # Invalidate partial results immediately on a different input,
            # even while the debounce and next request are still pending.
            page.evaluate("window.findTest.holdDone = true")
            open_find("^Bản dịch (mới|mới nhất)$")
            page.wait_for_function("window.findTest.held.length === 1")
            find.fill("^nothing matches$")
            playwright.expect(link).to_have_count(0)
            page.evaluate("window.findTest.holdDone = false")
            playwright.expect(status).to_contain_text("No results")
            page.evaluate("window.findTest.held.shift()()")
            playwright.expect(link).to_have_count(0)
            find.fill("")
            playwright.expect(status).to_be_empty()
            playwright.expect(link).to_have_count(0)

            open_find("^bản dịch mới$")
            current_hits(current, CURRENT)
            page.locator("#ls-cs").check()
            playwright.expect(link).to_have_count(0)
            playwright.expect(status).to_contain_text("No results")
            page.locator("#ls-cs").uncheck()
            current_hits(current, CURRENT)

            # Keep the DOM on the old token while the server commits another
            # generation. Its pinned query gets a real HTTP 409.
            page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide', {persisted:true}))")
            latest = publish(2, CURRENT, LATEST)
            open_find("^Bản dịch mới( nhất)?$")
            playwright.expect(status).to_have_text(re.compile("Waiting for Find"))
            playwright.expect(link).to_have_count(0)
            assert page.evaluate("document.documentElement.dataset.manualGeneration") == current
            page.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}))")
            current_hits(latest, LATEST)
            events = page.evaluate("window.findTest.generations")
            assert {entry["token"] for entry in events} == {current, latest}
            assert all(set(entry["links"]) <= {entry["token"]} for entry in events)
        finally:
            browser.close()


def test_find_retries_a_transport_failure_without_a_new_generation(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    fixture = {"vi": [record(SOURCE, INITIAL, "vi")]}
    with server(tmp_path, fixture, dom=True) as (state, _, port), playwright.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch(channel="chrome", headless=True)
        except playwright.Error as exc:
            if "Executable doesn't exist" not in str(exc) and "not found" not in str(exc):
                raise
            pytest.skip("Chrome is required for this browser regression")

        (tmp_path / "vi/shapes.html").write_bytes(_body(INITIAL))
        token = state.search_view("vi").revision
        requests = []
        failures = {
            "^Bản dịch cũ$": 1,
            "^(Bản dịch cũ)$": 3,
            "^Bản dịch (cũ)$": 3,
            "^bản dịch cũ$": 3,
        }

        def intercept(route):
            params = parse_qs(urlsplit(route.request.url).query)
            requests.append(params)
            query = params["q"][0]
            if failures.get(query):
                failures[query] -= 1
                route.abort("connectionreset")
            else:
                route.continue_()

        page = browser.new_page()
        page.route("**/api/search?*", intercept)
        page.goto(f"http://127.0.0.1:{port}/vi/shapes.html")
        page.wait_for_function("token => document.documentElement.dataset.manualGeneration === token", arg=token)
        page.locator("article").evaluate("node => window.findRetryArticle = node")
        status = page.locator("#ls-status")
        results = page.locator("#ls-results")
        link = results.locator(".ls-hit a")

        def open_find(query):
            page.evaluate("query => window._lsOpen(query)", query)

        def attempts(query):
            return [entry for entry in requests if entry["q"] == [query]]

        try:
            recovered = "^Bản dịch cũ$"
            open_find(recovered)
            playwright.expect(status).to_have_text("1 result", timeout=2500)
            playwright.expect(results.locator("mark")).to_have_text(INITIAL)
            assert len(attempts(recovered)) == 2
            assert parse_qs(urlsplit(link.get_attribute("href")).query)["generation"] == [token]

            unavailable = "^(Bản dịch cũ)$"
            open_find(unavailable)
            playwright.expect(status).to_contain_text("Reopen Find to retry", timeout=3500)
            playwright.expect(link).to_have_count(0)
            assert len(attempts(unavailable)) == 3

            closed = "^Bản dịch (cũ)$"
            open_find(closed)
            playwright.expect(status).to_contain_text("Retrying")
            page.locator("#ls-close").click()
            page.evaluate("() => new Promise(resolve => setTimeout(resolve, 700))")
            assert len(attempts(closed)) == 1

            superseded = "^bản dịch cũ$"
            open_find(superseded)
            playwright.expect(status).to_contain_text("Retrying")
            page.locator("#ls-cs").check()
            playwright.expect(status).to_contain_text("Retrying")
            page.locator("#ls-input").fill("^nothing matches$")
            playwright.expect(status).to_have_text("No results")
            assert [(item["cs"], item["generation"]) for item in attempts(superseded)] == [
                (["0"], [token]), (["1"], [token]),
            ]
            assert all(item["generation"] == [token] for item in requests)
            assert page.locator("article").evaluate("node => node === window.findRetryArticle")
        finally:
            browser.close()
