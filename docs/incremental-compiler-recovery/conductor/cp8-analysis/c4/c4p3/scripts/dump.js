// Injected measurement helpers (scratch only).
window.__c4p = (() => {
  const PROT = "abbr, code, kbd, pre, samp, script, style, textarea";
  function textIndex() {
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const m = new Map(); let off = 0;
    for (let n = w.nextNode(); n; n = w.nextNode()) { m.set(n, off); off += n.length; }
    return m;
  }
  function path(el) {
    const parts = [];
    for (let e = el; e && e !== document.body; e = e.parentElement) {
      if (e.id) { parts.unshift("#" + e.id); return parts.join(">"); }
      let i = 1; for (let s = e.previousElementSibling; s; s = s.previousElementSibling) if (s.tagName === e.tagName) i++;
      parts.unshift(e.tagName.toLowerCase() + ":" + i);
    }
    return "body>" + parts.join(">");
  }
  function region(el) {
    return el.closest("article[role=main]") ? "main" : "chrome";
  }
  function firstText(el, idx) {
    const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const n = w.nextNode(); return n ? idx.get(n) : -1;
  }
  function pills() {
    const idx = textIndex(); const groups = []; const elements = [];
    for (const p of document.querySelectorAll(".i18n-en-hint, .i18n-native-hint, .reading-hint-delimiter")) {
      elements.push({path: path(p), cls: p.className, text: p.textContent, off: firstText(p, idx)});
    }
    for (const m of document.querySelectorAll("[data-reading-hint]")) {
      const styled = !!m.querySelector("[data-reading-hint-styled]");
      const host = m.parentElement;
      groups.push({styled, group: m.dataset.readingHint, side: m.dataset.readingHintSide,
        source: m.dataset.readingHintSource, offset: Number(m.dataset.readingHintOffset),
        start: firstText(m, idx) + Number(m.dataset.readingHintOffset),
        hostTag: host.tagName.toLowerCase(), hostPath: path(host), region: region(m),
        hostClass: host.className || "", markerText: m.textContent});
    }
    return {groups, elements};
  }
  function elements(maxLen, skip) {
    const idx = textIndex(); const out = [];
    for (const el of document.body.querySelectorAll("*")) {
      if (el.matches("[data-reading-hint]") || el.closest(PROT) || el.matches(skip)) continue;
      const segs = []; let raw = "";
      const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      for (let n = w.nextNode(); n; n = w.nextNode()) {
        if (n.parentElement.closest(skip)) continue;
        segs.push([raw.length, idx.get(n), n.length, !!n.parentElement.closest(PROT)]); raw += n.data;
        if (raw.length > maxLen * 3 + 200) break;
      }
      const norm = raw.split(/\s+/).filter(Boolean).join(" ");
      if (!norm || norm.length > maxLen) continue;
      if (!/[\[(]/.test(norm)) continue;
      out.push({path: path(el), tag: el.tagName.toLowerCase(), cls: el.className && typeof el.className === "string" ? el.className : "",
        raw, segs, region: region(el), depth: (() => { let d = 0; for (let e = el; e; e = e.parentElement) d++; return d; })()});
    }
    return out;
  }
  return {pills, elements};
})();
