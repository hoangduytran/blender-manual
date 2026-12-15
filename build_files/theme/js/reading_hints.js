(() => {
    "use strict";

    const markerSelector = "[data-reading-hint]";
    const protectedTags = "abbr, code, kbd, pre, samp, script, style, textarea";

    function textParts(marker) {
        const walker = marker.ownerDocument.createTreeWalker(marker, NodeFilter.SHOW_TEXT);
        const parts = [];
        let offset = 0;
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
            const end = offset + node.length;
            if (end > offset) parts.push({node, start: offset, end});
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

    function wrapText(marker, start, end, createSpan) {
        const parts = textParts(marker);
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

    function applyMarker(marker) {
        const leaf = marker.firstChild;
        const plain = leaf?.nodeType === Node.TEXT_NODE && !leaf.nextSibling;
        if ((!plain && marker.querySelector("[data-reading-hint-styled]")) ||
            marker.closest(protectedTags)) return;
        const group = marker.dataset.readingHint;
        const start = Number(marker.dataset.readingHintOffset);
        const side = marker.dataset.readingHintSide;
        if (!group || !Number.isSafeInteger(start) || start < 0 ||
            !((group.startsWith("[") && group.endsWith("]")) ||
              (group.startsWith("(") && group.endsWith(")"))) ||
            (side !== "english" && side !== "native") || !group.slice(1, -1).trim()) return;
        if (side === "native" && !/\p{L}/u.test(group)) return;

        const end = start + group.length;
        const text = plain ? leaf.data : marker.textContent;
        if (text.slice(start, end) !== group) return;

        const span = (className) => {
            const element = marker.ownerDocument.createElement("span");
            element.className = className;
            element.dataset.readingHintStyled = "";
            return element;
        };
        const delimiter = () => span("reading-hint-delimiter");
        const reading = () => {
            const pill = span(side === "english" ? "i18n-en-hint" : "i18n-native-hint");
            pill.dataset.msgid = marker.dataset.readingHintSource || "";
            pill.dataset.repeatable = "true";
            return pill;
        };
        if (plain) {
            // Long navigation lists mostly contain a single text leaf per label.
            const left = delimiter();
            const right = delimiter();
            const pill = reading();
            left.textContent = group[0];
            pill.textContent = group.slice(1, -1);
            right.textContent = group.at(-1);
            leaf.replaceWith(text.slice(0, start), left, pill, right, text.slice(end));
            return;
        }

        const parts = textParts(marker);
        if (parts.some(part => part.start < end && part.end > start &&
            part.node.parentElement.closest(protectedTags))) return;
        wrapText(marker, start, start + 1, delimiter);
        wrapText(marker, end - 1, end, delimiter);
        wrapText(marker, start + 1, end - 1, reading);
    }

    function apply(subtree = document) {
        const enclosing = subtree.closest?.(markerSelector);
        if (enclosing) applyMarker(enclosing);
        for (const marker of subtree.querySelectorAll(markerSelector)) applyMarker(marker);
    }

    function setEnabled(enabled) {
        document.documentElement.toggleAttribute("data-reading-hints-off", !enabled);
    }

    window.ManualReadingHints = Object.freeze({apply, setEnabled});
    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", () => apply(), {once: true});
    } else {
        apply();
    }
})();
