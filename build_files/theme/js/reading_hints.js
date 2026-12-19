/*
 * Reading-hint pills, applied in the browser from recorded REPEAT occurrences.
 *
 * Sequence (owner 15:42/15:51): read the configuration (window.ManualConfig);
 * when pilling is off, do nothing. When it is on, fetch reading_hints.json
 * (repeatable_json.encode_reading_hints) once, validate all of it, and build
 * an in-memory lookup. On the page, look only at elements of the recorded node
 * types inside the recorded section, pair them with the recorded occurrences
 * by order when the counts agree (isRepeat), and wrap exactly the exported
 * UTF-16 range. The script never classifies text: invalid, stale or ambiguous
 * data leaves the HTML unchanged.
 */
(() => {
    "use strict";

    const RESOURCE = "reading_hints.json";
    const SCHEMA = 1;                                   // READING_HINTS_SCHEMA_VERSION
    const OCCURRENCE_ID = /^[0-9a-f]{16}$/;             // repeatable_json.OCCURRENCE_ID_HEX_LENGTH
    const MIN_GROUP_LENGTH = 2;                         // the two delimiters of a hint group
    // Python's str.isspace() set, so normalized() equals repeatable_extract.normalized
    // (" ".join(text.split())); JavaScript's \s differs (U+001C-U+001F, U+0085, U+FEFF).
    const WHITESPACE = /[\t\n\v\f\r\x1c-\x20\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]/;
    const WHITESPACE_RUNS = new RegExp(`${WHITESPACE.source}+`);
    const protectedTags = "abbr, code, kbd, pre, samp, script, style, textarea";
    // Text that is not part of a node's recorded text (heading anchors, field-list colons).
    const excludedText = "a.headerlink, span.colon";
    const STYLED = "data-reading-hint-styled";
    const styledSelector = `[${STYLED}]`;
    // Server-side markers (retired in C4p-3) are ignored: never a host, never read.
    const legacyMarker = "[data-reading-hint]";
    // HintSide value -> pill class.
    const PILL_CLASS = Object.freeze({
        english_bracket: "i18n-en-hint",
        english_lead: "i18n-native-hint",
    });
    const TITLE = "title";
    // REPEAT tag (RepeatableTag) of a body occurrence -> the HTML elements that
    // can render it. A locating map only: provenance comes from the records.
    // Toctree occurrences are listed under "toc" and located through links.
    const HOSTS = Object.freeze({
        title: "h1, h2, h3, h4, h5, h6, p.admonition-title, p.topic-title, p.sidebar-title, caption",
        rubric: "p.rubric",
        term: "dl:not(.field-list) > dt",
        field_name: "dl.field-list > dt",
        caption: ".caption-text",
        emphasis: "em",
        strong: "strong",
        inline: "span",
        reference: "a",
    });
    const MAIN = "article[role=main]";
    const SECTION = "section[id]";
    const INDEX_PAGE = "index.html";
    const internalLinks = "a.reference.internal[href]";
    const relatedLinks = ".related-pages a[href]";
    const relatedTitle = ".title";
    const sidebarTree = ".sidebar-tree";
    const toctreeWrapper = ".toctree-wrapper";
    const captions = `${sidebarTree} p.caption .caption-text, ${toctreeWrapper} p.caption .caption-text`;
    const PARSE_MEASURE = "reading-hints:parse";
    const LOOKUP_MEASURE = "reading-hints:lookup";
    const APPLY_MEASURE = "reading-hints:apply";

    let enabled = false;        // the configuration enables pills
    let loading = null;         // Promise of {raw, lookup} for this page, fetched once
    let lookup = null;          // the validated lookup, once loaded
    let version = null;         // the validator (ETag, else Last-Modified) of the loaded resource
    const stats = {pilled: 0, ambiguous: 0, rejected: 0};

    // ----- text -----------------------------------------------------------------

    function textParts(host) {
        const walker = host.ownerDocument.createTreeWalker(host, NodeFilter.SHOW_TEXT);
        const parts = [];
        let offset = 0;
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
            const end = offset + node.length;
            if (end > offset) {
                const skip = node.parentElement.closest(excludedText);
                const excluded = skip !== null && skip !== host && host.contains(skip);
                parts.push({node, start: offset, end, excluded});
            }
            offset = end;
        }
        return parts;
    }

    function rangeFor(parts, start, end) {
        const first = parts.find(part => part.end > start);
        const last = parts.find(part => part.end >= end);
        if (!first || !last || start >= end) return null;
        const range = first.node.ownerDocument.createRange();
        range.setStart(first.node, start - first.start);
        range.setEnd(last.node, end - last.start);
        return range;
    }

    function wrapText(host, start, end, createSpan) {
        const parts = textParts(host);
        const range = rangeFor(parts, start, end);
        if (!range) return;
        try {
            range.surroundContents(createSpan());
        } catch (error) {
            if (error.name !== "InvalidStateError") throw error;
            // The group crosses inline elements. Wrap their text in place
            // so anchors and formatting keep their native DOM identity.
            for (const part of parts.filter(part => part.start < end && part.end > start).reverse()) {
                range.setStart(part.node, Math.max(start - part.start, 0));
                range.setEnd(part.node, Math.min(end, part.end) - part.start);
                range.surroundContents(createSpan());
            }
        }
    }

    function normalized(text) {
        return text.split(WHITESPACE_RUNS).filter(Boolean).join(" ");
    }

    /** The whitespace-normalized text of *host* and, per character, its offset in textParts. */
    function shownText(host) {
        let text = "";
        const offsets = [];
        let space = -1;
        for (const part of textParts(host)) {
            if (part.excluded) continue;
            const data = part.node.data;
            for (let index = 0; index < data.length; index++) {
                if (WHITESPACE.test(data[index])) {
                    if (text && space < 0) space = part.start + index;
                    continue;
                }
                if (space >= 0) {
                    text += " ";
                    offsets.push(space);
                    space = -1;
                }
                text += data[index];
                offsets.push(part.start + index);
            }
        }
        return {text, offsets};
    }

    // ----- the lookup -------------------------------------------------------------

    function isPlainObject(value) {
        return value !== null && typeof value === "object" && !Array.isArray(value);
    }

    function hintOf(row) {
        if (!Array.isArray(row) || row.length !== 4) return null;
        const [text, start, end, side] = row;
        const isRange = Number.isSafeInteger(start) && Number.isSafeInteger(end) &&
            start >= 0 && end - start >= MIN_GROUP_LENGTH && typeof text === "string" && end <= text.length;
        if (!isRange || !Object.hasOwn(PILL_CLASS, side) || normalized(text) !== text) return null;
        return Object.freeze({text, start, end, pillClass: PILL_CLASS[side]});
    }

    function rowAt(rows, index) {
        return Number.isSafeInteger(index) && index >= 0 && index < rows.length ? rows[index] : null;
    }

    /**
     * Validate a parsed reading_hints.json completely and index it.
     * Returns null on any structural fault, so a corrupt file changes nothing.
     */
    function buildLookup(body) {
        if (!isPlainObject(body) || body.schema !== SCHEMA || !Array.isArray(body.hints) ||
            !isPlainObject(body.pages) || body.language !== document.documentElement.lang) return null;
        const rows = [];
        for (const row of body.hints) {
            const hint = hintOf(row);
            if (!hint) return null;
            rows.push(hint);
        }
        const pages = new Map();
        for (const [page, value] of Object.entries(body.pages)) {
            const sectionsValue = value?.body ?? {};
            const tocValue = value?.toc ?? [];
            if (!isPlainObject(value) || !isPlainObject(sectionsValue) || !Array.isArray(tocValue)) return null;
            const ids = new Set();
            const sections = new Map();
            const titles = [];
            const toc = [];
            const isNew = id => typeof id === "string" && OCCURRENCE_ID.test(id) && !ids.has(id) && ids.add(id);
            for (const [section, entries] of Object.entries(sectionsValue)) {
                if (!Array.isArray(entries)) return null;
                const occurrences = [];
                for (const entry of entries) {
                    if (!Array.isArray(entry) || entry.length !== 3) return null;
                    const [id, tag, index] = entry;
                    const hint = rowAt(rows, index);
                    if (!hint || !Object.hasOwn(HOSTS, tag) || !isNew(id)) return null;
                    occurrences.push({id, tag, hint});
                    if (tag === TITLE) titles.push({section, hint});
                }
                sections.set(section, occurrences);
            }
            for (const entry of tocValue) {
                if (!Array.isArray(entry) || entry.length !== 2) return null;
                const [id, index] = entry;
                const hint = rowAt(rows, index);
                if (!hint || !isNew(id)) return null;
                toc.push(hint);
            }
            pages.set(page, {sections, titles, toc});
        }
        return {pages};
    }

    function contentRoot() {
        const root = document.documentElement.dataset.content_root;
        return root === undefined ? null : new URL(root, location.href);
    }

    /** The resource's {version, lookup}; *known* when its validator is still *known* (nothing parsed). */
    async function loadData(known = null) {
        const root = contentRoot();
        if (!root) return null;
        try {
            const response = await fetch(new URL(RESOURCE, root), {cache: "no-cache", credentials: "same-origin"});
            if (!response.ok) return null;
            const tag = response.headers.get("ETag") ?? response.headers.get("Last-Modified");
            if (known !== null && tag === known.version) return known;
            const text = await response.text();
            performance.mark(PARSE_MEASURE);
            const body = JSON.parse(text);
            performance.measure(PARSE_MEASURE, PARSE_MEASURE);
            performance.mark(LOOKUP_MEASURE);
            const built = buildLookup(body);
            performance.measure(LOOKUP_MEASURE, LOOKUP_MEASURE);
            return built ? {version: tag, lookup: built} : null;
        } catch {
            return null;
        }
    }

    // ----- locating occurrences -------------------------------------------------------

    /** The page key of *url*: its path under the content root, "index.html" for a directory. */
    function pageKey(url, root) {
        if (url.origin !== root.origin || !url.pathname.startsWith(root.pathname)) return null;
        try {
            const key = decodeURIComponent(url.pathname.slice(root.pathname.length));
            return key === "" || key.endsWith("/") ? key + INDEX_PAGE : key;
        } catch {
            return null;
        }
    }

    function sectionScope(section) {
        if (section === "") return document.querySelector(MAIN);
        const scope = document.getElementById(section);
        return scope?.localName === "section" ? scope : null;
    }

    function touches(scope, subtree) {
        return subtree === document || scope.contains(subtree) || subtree.contains(scope);
    }

    function isEligible(element) {
        return !element.matches(`${legacyMarker}, ${styledSelector}`) && !element.closest(protectedTags) &&
            !element.parentElement?.closest(styledSelector);
    }

    /** Elements of *tag* owned by *scope*, grouped by their shown text, innermost only, in document order. */
    function hostsByText(scope, section, tag) {
        const owned = [...scope.querySelectorAll(HOSTS[tag])].filter(element => isEligible(element) &&
            (section === "" ? !element.closest(SECTION) : element.closest(SECTION) === scope));
        const texts = new Map(owned.map(element => [element, shownText(element).text]));
        const outer = new Set();    // an element with an owned descendant of the same text
        for (const element of owned) {
            for (let up = element.parentElement?.closest(HOSTS[tag]); up && scope.contains(up);
                up = up.parentElement?.closest(HOSTS[tag])) {
                if (texts.get(up) === texts.get(element)) outer.add(up);
            }
        }
        const byText = new Map();
        for (const element of owned) {
            const text = texts.get(element);
            if (!text || outer.has(element)) continue;
            if (!byText.has(text)) byText.set(text, []);
            byText.get(text).push(element);
        }
        return byText;
    }

    /**
     * Whether *host* shows *hint* and its exported range can be isolated: the
     * shown text equals the recorded text, and the range maps to unprotected
     * text holding exactly the recorded characters. Returns the raw range or null.
     */
    function isRepeat(host, hint) {
        const {text, offsets} = shownText(host);
        if (text !== hint.text) return null;
        const start = offsets[hint.start];
        const end = offsets[hint.end - 1] + 1;
        const parts = textParts(host);
        const range = rangeFor(parts, start, end);
        if (!range || normalized(range.toString()) !== hint.text.slice(hint.start, hint.end)) return null;
        const crossesProtected = parts.some(part => part.start < end && part.end > start &&
            (part.excluded || part.node.parentElement.closest(protectedTags)));
        return crossesProtected ? null : {start, end};
    }

    function pill(host, hint, tally) {
        if (host.querySelector(styledSelector) || host.closest(styledSelector)) {
            tally.pilled++;
            return;
        }
        const range = isRepeat(host, hint);
        if (!range) {
            tally.rejected++;
            return;
        }
        const span = className => () => {
            const element = host.ownerDocument.createElement("span");
            element.className = className;
            element.setAttribute(STYLED, "");
            return element;
        };
        const delimiter = span("reading-hint-delimiter");
        wrapText(host, range.start, range.start + 1, delimiter);
        wrapText(host, range.end - 1, range.end, delimiter);
        wrapText(host, range.start + 1, range.end - 1, span(hint.pillClass));
        tally.pilled++;
    }

    /** Recorded body occurrences of the current page: count-equal ordinal pairing per (section, tag, text). */
    function applyBody(entry, subtree, tally, claimed) {
        for (const [section, occurrences] of entry.sections) {
            const scope = sectionScope(section);
            if (!scope) {
                tally.rejected += occurrences.length;
                continue;
            }
            if (!touches(scope, subtree)) continue;
            const groups = new Map();
            for (const occurrence of occurrences) {
                const key = `${occurrence.tag}\u0000${occurrence.hint.text}`;
                if (!groups.has(key)) groups.set(key, []);
                groups.get(key).push(occurrence);
            }
            const hosts = new Map();
            for (const group of groups.values()) {
                const {tag, hint} = group[0];
                if (!hosts.has(tag)) hosts.set(tag, hostsByText(scope, section, tag));
                const candidates = hosts.get(tag).get(hint.text) ?? [];
                // An element located for a recorded body occurrence is never also bound as a link.
                for (const host of candidates) claimed.add(host);
                if (candidates.length !== group.length) {
                    tally.ambiguous += group.length;
                    continue;
                }
                candidates.forEach((host, index) => pill(host, group[index].hint, tally));
            }
        }
    }

    /** The page whose toctree lists *link*: the current page in the body, the parent entry's page in the sidebar. */
    function owningPage(link, page, root) {
        if (link.closest(toctreeWrapper)) return page;
        if (!link.closest(sidebarTree)) return null;
        const parent = link.closest("li")?.parentElement?.closest("li")?.querySelector(":scope > a[href]");
        return parent ? pageKey(new URL(parent.href), root) : INDEX_PAGE;
    }

    function pillUnique(host, accepted, tally) {
        const text = shownText(host).text;
        const matches = new Set(accepted.filter(hint => hint.text === text));
        if (matches.size > 1) tally.ambiguous++;
        if (matches.size === 1) pill(host, [...matches][0], tally);
    }

    /** Links bound by target (plan v2 §5.7, option (a)): the target's recorded titles and the owner's toctree entries. */
    function applyNavigation(page, subtree, root, tally, claimed) {
        const within = selector => {
            const found = subtree === document ? [] : [subtree.closest?.(selector)].filter(Boolean);
            return [...found, ...subtree.querySelectorAll(selector)];
        };
        const links = [...within(internalLinks).map(link => [link, link]),
            ...within(relatedLinks).map(link => [link, link.querySelector(relatedTitle)])];
        for (const [link, host] of links) {
            if (!host || claimed.has(link) || claimed.has(host) || !isEligible(host)) continue;
            const url = new URL(link.href);
            const target = pageKey(url, root);
            if (target === null) continue;
            let fragment = "";
            try {
                fragment = decodeURIComponent(url.hash.slice(1));
            } catch {
                continue;
            }
            let section = fragment;
            if (fragment && target === page) section = document.getElementById(fragment)?.closest("section")?.id ?? null;
            const titles = (lookup.pages.get(target)?.titles ?? [])
                .filter(title => !fragment || title.section === section).map(title => title.hint);
            const owner = owningPage(link, page, root);
            pillUnique(host, [...titles, ...(lookup.pages.get(owner)?.toc ?? [])], tally);
        }
        for (const caption of within(captions)) {
            if (!isEligible(caption)) continue;
            const owner = caption.closest(sidebarTree) ? INDEX_PAGE : page;
            pillUnique(caption, lookup.pages.get(owner)?.toc ?? [], tally);
        }
    }

    /**
     * Pill the recorded reading-hint occurrences in *subtree* (the live_dom hook).
     * Idempotent; does nothing while pilling is off or before the data is loaded.
     * @param {Document|Element} [subtree=document] the document or a replaced element.
     */
    function apply(subtree = document) {
        if (!enabled || !lookup) return;
        if (subtree.nodeType !== Node.ELEMENT_NODE && subtree !== document) subtree = subtree.parentElement;
        if (!subtree) return;
        const root = contentRoot();
        if (!root) return;
        performance.mark(APPLY_MEASURE);
        const tally = {pilled: 0, ambiguous: 0, rejected: 0};
        const page = pageKey(new URL(location.href), root);
        const entry = lookup.pages.get(page);
        const claimed = new Set();
        if (entry) applyBody(entry, subtree, tally, claimed);
        applyNavigation(page, subtree, root, tally, claimed);
        Object.assign(stats, tally);
        performance.measure(APPLY_MEASURE, APPLY_MEASURE);
    }

    /**
     * Remove every pill in *subtree*, restoring the original text nodes.
     * @param {Document|Element} [subtree=document]
     */
    function remove(subtree = document) {
        const joinText = (before, after) => {
            if (before?.nodeType !== Node.TEXT_NODE || after?.nodeType !== Node.TEXT_NODE) return;
            before.appendData(after.data);
            after.remove();
        };
        for (const span of [...subtree.querySelectorAll(styledSelector)].reverse()) {
            const {previousSibling: before, nextSibling: after, firstChild: first, lastChild: last} = span;
            span.replaceWith(...span.childNodes);
            // Rejoin only the text this script split; other text nodes keep their identity.
            joinText(last ?? before, after);
            joinText(before, first);
        }
        Object.assign(stats, {pilled: 0, ambiguous: 0, rejected: 0});
    }

    async function enable() {
        enabled = true;
        loading ??= loadData();
        const loaded = await loading;
        if (!loaded) return;
        ({version, lookup} = loaded);
        if (enabled) apply();
    }

    function configure(config) {
        if (config?.pilling_repeatable === true) {
            if (!enabled) enable();
        } else if (enabled) {
            enabled = false;
            remove();
        }
    }

    async function revalidate() {
        if (!enabled || !lookup || version === null) return;
        const known = {version, lookup};
        loading = loadData(known);
        const loaded = await loading;
        if (loaded === known) return;
        remove();
        ({version, lookup} = loaded ?? {version: null, lookup: null});
        apply();
    }

    async function start() {
        const config = window.ManualConfig;
        if (!config) return;
        config.subscribe(next => configure(next));
        configure(await config.ready());
    }

    window.ManualReadingHints = Object.freeze({
        apply,
        remove,
        /** Counts of the last apply(): pilled, ambiguous and rejected occurrences. */
        get stats() {
            return Object.freeze({...stats});
        },
    });
    // A page restored from the back-forward cache revalidates its data once (304 when unchanged).
    window.addEventListener("pageshow", event => {
        if (event.persisted) revalidate();
    });
    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", start, {once: true});
    } else {
        start();
    }
})();
