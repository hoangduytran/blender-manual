/*
 * The browser's one configuration interface: window.ManualConfig.
 *
 * Reads the client configuration document of the one configuration owner
 * (tools/common/build_config.py, MultiLanguageBuildConfig.client_document):
 * {"config": {...}, "fingerprint": <sha256 hex>, "schema": 1}. LiveHTML
 * injects <link rel="manual-config" href="/api/get_config">; a static or
 * offline build has manual_config.json beside its pages. Any failure (no
 * document, an HTTP error, a network error, invalid JSON, another schema, a
 * value of the wrong type) gives the frozen defaults: pills off.
 */
(() => {
    "use strict";

    const SCHEMA = 1;
    const LINK_SELECTOR = 'link[rel="manual-config"]';
    const STATIC_DOCUMENT = "manual_config.json";
    const FINGERPRINT = /^[0-9a-f]{64}$/;
    const LANGUAGE_CODE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,15}$/;
    const Source = Object.freeze({SERVER: "server", STATIC: "static", DEFAULT: "default"});
    const DEFAULTS = Object.freeze({
        pilling_repeatable: false,
        languages: Object.freeze([]),
        available_languages: Object.freeze([]),
        fingerprint: null,
        source: Source.DEFAULT,
    });

    let config = null;          // the frozen current configuration, once read
    let pending = null;         // the one request in flight
    let observed = null;        // the last fingerprint passed to observe()
    const listeners = new Set();

    function documentReady() {
        if (document.readyState !== "loading") return Promise.resolve();
        return new Promise(resolve => document.addEventListener("DOMContentLoaded", resolve, {once: true}));
    }

    function documentTarget() {
        const link = document.querySelector(LINK_SELECTOR);
        if (link) return {url: link.href, source: Source.SERVER};
        const root = document.documentElement.dataset.content_root;
        if (root === undefined) return null;
        return {url: new URL(STATIC_DOCUMENT, new URL(root, location.href)).href, source: Source.STATIC};
    }

    function isPlainObject(value) {
        return value !== null && typeof value === "object" && !Array.isArray(value);
    }

    function isCodeList(value) {
        return Array.isArray(value) && value.every(code => typeof code === "string" && LANGUAGE_CODE.test(code));
    }

    function validated(body, source) {
        if (!isPlainObject(body) || body.schema !== SCHEMA) return null;
        const {config: values, fingerprint} = body;
        if (typeof fingerprint !== "string" || !FINGERPRINT.test(fingerprint) || !isPlainObject(values) ||
            typeof values.pilling_repeatable !== "boolean" || !isCodeList(values.languages) ||
            !isCodeList(values.available_languages)) return null;
        return Object.freeze({
            pilling_repeatable: values.pilling_repeatable,
            languages: Object.freeze([...values.languages]),
            available_languages: Object.freeze([...values.available_languages]),
            fingerprint,
            source,
        });
    }

    async function load() {
        await documentReady();
        const target = documentTarget();
        if (!target) return DEFAULTS;
        try {
            const response = await fetch(target.url, {cache: "no-cache", credentials: "same-origin"});
            if (!response.ok) return DEFAULTS;
            return validated(await response.json(), target.source) ?? DEFAULTS;
        } catch {
            return DEFAULTS;
        }
    }

    function settle(next) {
        const previous = config;
        config = next;
        if (previous && previous.fingerprint !== next.fingerprint) {
            for (const listener of [...listeners]) {
                try {
                    listener(next, previous);
                } catch (error) {
                    console.error(error);
                }
            }
        }
        return next;
    }

    function request() {
        pending = load().then(settle).finally(() => { pending = null; });
        return pending;
    }

    /**
     * The configuration, read once per page.
     * @returns {Promise<Readonly<object>>} the frozen configuration; never rejects
     *     (any failure resolves to the frozen defaults, pills off).
     */
    function ready() {
        if (config) return Promise.resolve(config);
        return pending ?? request();
    }

    /**
     * The configuration already read.
     * @returns {Readonly<object>|null} the frozen configuration, or null before ready() settles.
     */
    function current() {
        return config;
    }

    /**
     * Call a listener when the configuration changes (another fingerprint).
     * @param {function(object, object): void} listener called with (next, previous).
     * @returns {function(): boolean} removes the listener.
     */
    function subscribe(listener) {
        listeners.add(listener);
        return () => listeners.delete(listener);
    }

    /**
     * Read the configuration again when the server announces another fingerprint.
     * Called by the LiveHTML livereload poll with its X-Manual-Config header
     * (no request of its own). At most one request is in flight, and each
     * announced fingerprint is followed at most once.
     * @param {string|null} fingerprint the announced client fingerprint.
     */
    function observe(fingerprint) {
        if (typeof fingerprint !== "string" || !FINGERPRINT.test(fingerprint)) return;
        if (!config || pending || fingerprint === config.fingerprint || fingerprint === observed) return;
        observed = fingerprint;
        request();
    }

    window.ManualConfig = Object.freeze({ready, current, subscribe, observe});
})();
