/* Update a served Manual page from its verified native HTML generation. */
(() => {
    "use strict";

    const {generation, language, route} = document.currentScript.dataset;
    const root = document.documentElement;
    if (!generation || !language || !route) return;
    root.dataset.manualGeneration = generation;

    let applied = generation;
    let wanted = generation;
    let stream;
    let worker;
    let workerStartup;
    let directOnly = false;
    let request;
    let suspended = false;
    let reloading = false;

    function closeWorker() {
        window.clearTimeout(workerStartup);
        if (!worker) return;
        worker.port.postMessage({unsubscribe: true});
        worker.port.close();
        worker = null;
    }

    function disconnect() {
        closeWorker();
        stream?.close();
        stream = null;
        request?.abort();
    }

    function reload() {
        if (reloading) return;
        reloading = true;
        disconnect();

        const current = new URL(location.href);
        if (current.searchParams.has("generation")) {
            for (const parameter of ["generation", "find-query", "find-options"]) {
                current.searchParams.delete(parameter);
            }
            location.replace(current.href);
        } else {
            location.reload();
        }
    }

    function replacements(payload, from, to) {
        if (payload?.from !== from || payload.to !== to || payload.route !== route ||
            decodeURIComponent(location.pathname) !== route || !Array.isArray(payload.patches)) {
            throw new Error("Unmatched Manual fragment");
        }
        if (payload.count === null && !payload.patches.length) return [];

        const articles = document.querySelectorAll('article[role="main"]');
        const paragraphs = articles.length === 1 && articles[0].querySelectorAll("p");
        if (!paragraphs || payload.count !== paragraphs.length) {
            throw new Error("Unmatched Manual article");
        }

        const seen = new Set();
        const template = document.createElement("template");
        return payload.patches.map(({ordinal, before, html}) => {
            const old = paragraphs[ordinal];
            if (!Number.isSafeInteger(ordinal) || !old || seen.has(ordinal) ||
                old.attributes.length || typeof before !== "string" || old.textContent !== before ||
                old.contains(document.activeElement) || typeof html !== "string" ||
                !/^<p>[^<>]*<\/p>\n?$/.test(html)) {
                throw new Error("Unmatched Manual paragraph");
            }
            template.innerHTML = html.endsWith("\n") ? html.slice(0, -1) : html;
            const node = template.content.firstChild;
            if (template.content.childNodes.length !== 1 || node?.localName !== "p" ||
                node.attributes.length || [...node.childNodes].some(child => child.nodeType !== Node.TEXT_NODE)) {
                throw new Error("Unsupported Manual fragment markup");
            }
            seen.add(ordinal);
            return {old, node};
        });
    }

    function selectionEndpoint(changes, node, offset) {
        const change = changes.find(({old}) => old.contains(node));
        if (!change) return () => [node, offset];

        const range = document.createRange();
        range.selectNodeContents(change.old);
        range.setEnd(node, offset);
        const length = range.toString().length;
        return () => textEndpoint(change.node, length);
    }

    function textEndpoint(node, offset) {
        const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
        let last = [node, 0];
        for (let leaf = walker.nextNode(); leaf; leaf = walker.nextNode()) {
            if (offset <= leaf.length) return [leaf, offset];
            offset -= leaf.length;
            last = [leaf, leaf.length];
        }
        return last;
    }

    function mutate(changes) {
        if (!changes.length) return;

        const active = document.activeElement;
        const selection = window.getSelection();
        const selected = selection?.rangeCount === 1 && changes.some(({old}) =>
            old.contains(selection.anchorNode) || old.contains(selection.focusNode));
        const anchor = selected && selectionEndpoint(changes, selection.anchorNode, selection.anchorOffset);
        const focus = selected && selectionEndpoint(changes, selection.focusNode, selection.focusOffset);
        const x = window.scrollX;
        const y = window.scrollY;
        const scroll = new Map();
        for (const {old} of changes) {
            for (let parent = old.parentElement; parent; parent = parent.parentElement) {
                if (parent.scrollLeft || parent.scrollTop) scroll.set(parent, [parent.scrollLeft, parent.scrollTop]);
            }
        }

        for (const {old, node} of changes) old.replaceWith(node);
        for (const {node} of changes) window.ManualReadingHints?.apply(node);

        if (active?.isConnected && document.activeElement !== active) active.focus({preventScroll: true});
        if (selected) selection.setBaseAndExtent(...anchor(), ...focus());
        for (const [element, [left, top]] of scroll) element.scrollTo({left, top, behavior: "instant"});
        window.scrollTo({left: x, top: y, behavior: "instant"});
    }

    function compareGenerations(left, right) {
        const form = /^([0-9a-f]{32})-([0-9]+)$/;
        const a = form.exec(left);
        const b = form.exec(right);
        if (!a || !b || a[1] !== b[1]) return null;
        const delta = BigInt(a[2]) - BigInt(b[2]);
        return delta === 0n ? 0 : delta > 0n ? 1 : -1;
    }

    function receive(next) {
        if (typeof next !== "string" || !next) throw new Error("Invalid Manual event");
        if (next === applied || next === wanted) return;
        const order = compareGenerations(next, wanted);
        if (order !== null && order <= 0) return;
        wanted = next;
        void advance();
    }

    async function advance() {
        if (request || suspended || reloading || wanted === applied) return;
        const controller = new AbortController();
        request = controller;
        let superseded = 0;
        let failures = 0;
        try {
            while (!controller.signal.aborted && wanted !== applied) {
                const from = applied;
                const to = wanted;
                const query = new URLSearchParams({lang: language, route, from, to});
                let response;
                try {
                    response = await fetch(`/__manual_dom_fragment?${query}`, {
                        cache: "no-store", signal: controller.signal,
                    });
                    if (response.status >= 500) throw new Error("Manual fragment unavailable");
                } catch (error) {
                    if (controller.signal.aborted) return;
                    if (++failures > 2) throw error;
                    await new Promise(resolve => window.setTimeout(resolve, failures * 125));
                    continue;
                }

                if (response.status !== 200 && response.status !== 409) throw new Error("Manual fragment unavailable");
                const payload = await response.json();
                if (controller.signal.aborted) return;
                if (response.status === 409) {
                    // A server restart (the only way the client configuration changes) mints a
                    // new generation prefix, so this answers 409 and the page reloads; the
                    // reloaded page reads get_config again. DOM-mode events therefore carry no
                    // configuration fingerprint (poll pages get it as X-Manual-Config).
                    if (payload?.reload || ++superseded > 2) throw new Error("Manual generation expired");
                    const current = payload?.generation;
                    if (typeof current !== "string" || !current) throw new Error("Manual generation unavailable");
                    // A new page may see a cached worker event from before a restart.
                    // Only the server can establish which epoch is now current.
                    if (current === applied) {
                        if (wanted === to) wanted = applied;
                        continue;
                    }
                    const order = compareGenerations(current, wanted);
                    if (order > 0) wanted = current;
                    else if (wanted === to) {
                        if (order !== null || current === to) throw new Error("Manual generation unavailable");
                        wanted = current;
                    }
                    continue;
                }

                if (wanted !== to) continue;
                if (response.headers.get("X-Manual-Generation") !== to) throw new Error("Unverified Manual fragment");
                const changes = replacements(payload, from, to);
                mutate(changes);
                applied = to;
                root.dataset.manualGeneration = to;
                const current = new URL(location.href);
                if (current.searchParams.has("generation")) {
                    current.searchParams.set("generation", to);
                    history.replaceState(history.state, "", current.href);
                }
                document.dispatchEvent(new CustomEvent("manual-generation", {
                    bubbles: true, detail: {generation: to, changed: changes.length > 0},
                }));
                superseded = 0;
                failures = 0;
            }
        } catch (error) {
            if (!controller.signal.aborted) reload();
        } finally {
            request = null;
            void advance();
        }
    }

    function connectDirect() {
        if (typeof EventSource !== "function") return;
        const query = new URLSearchParams({lang: language, generation: applied});
        const source = new EventSource(`/__manual_dom_events?${query}`);
        stream = source;
        source.addEventListener("generation", event => {
            if (stream !== source) return;
            try {
                const next = JSON.parse(event.data)?.generation;
                if (event.lastEventId !== next) throw new Error("Invalid Manual event ID");
                receive(next);
            } catch (error) {
                reload();
            }
        });
        source.addEventListener("reset", () => {
            if (stream === source) reload();
        });
        source.addEventListener("error", () => {
            // A recoverable connection retains its Last-Event-ID in EventSource.
            if (stream === source && source.readyState === EventSource.CLOSED) reload();
        });
    }

    function connect() {
        if (reloading || suspended || stream || worker) return;
        if (directOnly || typeof SharedWorker !== "function") {
            connectDirect();
            return;
        }

        let candidate;
        try {
            candidate = new SharedWorker("/__manual_dom_worker.js", {name: "manual-live-dom"});
        } catch (error) {
            directOnly = true;
            connectDirect();
            return;
        }
        worker = candidate;
        const fallback = () => {
            if (worker !== candidate) return;
            closeWorker();
            directOnly = true;
            connect();
        };
        candidate.addEventListener("error", event => {
            event.preventDefault();
            fallback();
        });
        candidate.port.onmessageerror = fallback;
        candidate.port.onmessage = ({data}) => {
            if (worker !== candidate) return;
            if (data?.unavailable) {
                fallback();
            } else if (data?.ready) {
                window.clearTimeout(workerStartup);
            } else {
                try {
                    receive(data?.generation);
                } catch (error) {
                    reload();
                }
            }
        };
        workerStartup = window.setTimeout(fallback, 2000);
        candidate.port.postMessage({language});
    }

    window.addEventListener("pagehide", () => {
        suspended = true;
        disconnect();
    });
    window.addEventListener("pageshow", () => {
        suspended = false;
        connect();
        void advance();
    });
    connect();
})();
