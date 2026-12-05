(() => {
    const data = document.getElementById("repeatable-pills-data");
    const hints = JSON.parse(data.textContent);
    const scope = "h1, h2, h3, h4, h5, h6, article p, " +
        ".toc-tree a, .sidebar-tree a, .toctree-wrapper a";
    for (const element of document.querySelectorAll(scope)) {
        for (const node of Array.from(element.childNodes)) {
            if (node.nodeType !== Node.TEXT_NODE) continue;
            const text = node.textContent;
            const ranges = new Map();
            for (const [phrase, bracket, source] of hints) {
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
})();
