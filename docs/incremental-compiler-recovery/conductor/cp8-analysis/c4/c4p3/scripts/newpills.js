window.__c4p2 = (() => {
  const idx = (() => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); const m = new Map(); let o = 0;
    for (let n = w.nextNode(); n; n = w.nextNode()) { m.set(n, o); o += n.length; } return m; })();
  function path(el) { const parts = [];
    for (let e = el; e && e !== document.body; e = e.parentElement) {
      if (e.id) { parts.unshift("#" + e.id); return parts.join(">"); }
      let i = 1; for (let s = e.previousElementSibling; s; s = s.previousElementSibling) if (s.tagName === e.tagName) i++;
      parts.unshift(e.tagName.toLowerCase() + ":" + i); }
    return "body>" + parts.join(">"); }
  function firstText(el) { const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); const n = w.nextNode(); return n ? idx.get(n) : -1; }
  function pills() {
    const ds = [...document.querySelectorAll(".reading-hint-delimiter")]; const out = [];
    for (let i = 0; i + 1 < ds.length; i += 2) {
      const l = ds[i], r = ds[i + 1]; const range = document.createRange(); range.setStartBefore(l); range.setEndAfter(r);
      const pill = range.cloneContents().querySelector(".i18n-en-hint, .i18n-native-hint");
      let host = range.commonAncestorContainer; if (host.nodeType !== 1) host = host.parentElement;
      while (host.matches("[data-reading-hint], [data-reading-hint-styled]")) host = host.parentElement;
      out.push({start: firstText(l), group: range.toString(), side: pill && pill.classList.contains("i18n-native-hint") ? "native" : "english",
        hostTag: host.tagName.toLowerCase(), hostPath: path(host), hostClass: host.className || "",
        region: host.closest("article[role=main]") ? "main" : "chrome", hostText: host.textContent});
    }
    return out; }
  return {pills};
})();
