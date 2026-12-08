(() => {
    const data = document.getElementById("repeatable-pills-data");
    const { hints, links } = JSON.parse(data.textContent);
    const normalized = text => text.split(/\s+/).filter(Boolean).join(" ").toLowerCase();
    const scope = "h1, h2, h3, h4, h5, h6, article p, article dt, th.field-name, " +
        ".caption-text, " +
        ".toc-tree a, .sidebar-tree a, .toctree-wrapper a, article .menuselection, " +
        "article a.reference.internal .std-ref, .related-pages .title";
    for (const element of document.querySelectorAll(scope)) {
        for (const node of Array.from(element.childNodes)) {
            if (node.nodeType !== Node.TEXT_NODE) continue;
            const text = node.textContent;
            const ranges = new Map();
            for (const [phrase, bracket, source, selector] of hints) {
                if (selector && !element.matches(selector)) continue;
                if (selector && !element.matches(".menuselection") &&
                    (!node.nextSibling?.matches?.("kbd") || text.trim() !== phrase)) continue;
                if (element.matches(".std-ref, .related-pages .title") &&
                    text.trim() !== phrase) continue;
                for (let start = text.indexOf(phrase); start !== -1;
                    start = text.indexOf(phrase, start + phrase.length)) {
                    const offset = start + phrase.indexOf(bracket);
                    ranges.set(offset, { bracket, source });
                }
            }
            if (!ranges.size) continue;
            const fragment = document.createDocumentFragment();
            let cursor = 0;
            for (const [offset, { bracket, source }] of [...ranges].sort((a, b) => a[0] - b[0])) {
                if (offset < cursor) continue;
                fragment.append(text.slice(cursor, offset));
                const pill = document.createElement("span");
                pill.className = "i18n-en-hint";
                pill.dataset.msgid = source;
                pill.dataset.repeatable = "true";
                pill.textContent = bracket.slice(1, -1);
                fragment.append(pill);
                cursor = offset + bracket.length;
            }
            fragment.append(text.slice(cursor));
            node.replaceWith(fragment);
        }
    }
    // Link labels "vi [en]" / "vi (en)": pill the trailing English only when the server
    // proved, from the link's target, that it is a REPEAT occurrence (repeatable_links.py).
    const label = /^(.*\S)\s*(?:\[([^\[\]]+)\]|\(([^()]+)\))\s*$/s;
    for (const link of document.querySelectorAll("a.reference.internal")) {
        const targetSources = links[link.getAttribute("href")];
        if (!targetSources || link.querySelector(".i18n-en-hint")) continue;
        const walker = document.createTreeWalker(link, NodeFilter.SHOW_TEXT);
        const nodes = [];
        while (walker.nextNode()) nodes.push(walker.currentNode);
        for (const node of nodes) {
            const match = label.exec(node.textContent);
            if (!match) continue;
            const english = (match[2] || match[3]).trim();
            if (!targetSources.includes(normalized(english))) continue;
            if (normalized(match[1]) === normalized(english)) continue;
            const pill = document.createElement("span");
            pill.className = "i18n-en-hint";
            pill.dataset.msgid = english;
            pill.dataset.repeatable = "true";
            pill.textContent = english;
            node.replaceWith(match[1] + " ", pill);
        }
    }
})();
