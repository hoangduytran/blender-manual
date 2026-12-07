/*
 * Rendering acceptance probe: paste into a page's console (or run through a browser automation
 * tool's "evaluate"); it resolves to one JSON-able object. Procedure and pass criteria:
 * tests/acceptance/20261207_rendering-acceptance-procedure.md
 *
 * It measures what the reader actually gets, not only what the HTML contains:
 *  - every <img>: decoded size (naturalWidth/Height > 0) and on-screen box;
 *  - same-origin resources: any Resource Timing responseStatus other than 200;
 *  - stylesheets: same-origin sheets whose rules cannot be read;
 *  - DOCUMENTATION_OPTIONS.LANGUAGE;
 *  - dark-mode syntax highlighting: computed colour of a highlighted token, light vs dark theme;
 *  - REPEAT pills (.i18n-en-hint, Manual-server tier only): count, how many are visible, and the
 *    computed style of the first visible one (display, border radius, font size vs its parent);
 *  - image viewer: zoom triggers added by image_viewer.js.
 */
(async () => {
  const images = [...document.images];
  for (const image of images) image.loading = "eager";
  await Promise.all(images.map((image) => image.decode().catch(() => null)));
  const sameOrigin = performance.getEntriesByType("resource").filter((e) => e.name.startsWith(location.origin));
  const sheets = [...document.styleSheets].filter((s) => s.href && s.href.startsWith(location.origin));
  let unreadableSheets = 0;
  for (const sheet of sheets) { try { void sheet.cssRules.length; } catch (e) { unreadableSheets++; } }

  let darkHighlight = null;
  const token = document.querySelector(".highlight .k, .highlight .kn, .highlight .nb");
  if (token) {
    const before = document.body.dataset.theme;
    document.body.dataset.theme = "light";
    const light = getComputedStyle(token).color;
    document.body.dataset.theme = "dark";
    const dark = getComputedStyle(token).color;
    if (before === undefined) delete document.body.dataset.theme; else document.body.dataset.theme = before;
    darkHighlight = { light, dark, differs: light !== dark };
  }

  const pills = [...document.querySelectorAll(".i18n-en-hint")];
  const visiblePills = pills.filter((p) => p.getBoundingClientRect().width > 0 && getComputedStyle(p).visibility !== "hidden");
  const first = visiblePills.find((p) => p.closest("article")) || visiblePills[0];
  let pillStyle = null;
  if (first) {
    const s = getComputedStyle(first);
    pillStyle = {
      text: first.textContent, display: s.display, borderRadius: s.borderRadius,
      fontSizePx: parseFloat(s.fontSize), parentFontSizePx: parseFloat(getComputedStyle(first.parentElement).fontSize),
      background: s.backgroundColor,
    };
  }

  return {
    page: location.href,
    // eslint-disable-next-line no-undef  (a top-level const of documentation_options.js, not a window property)
    language: typeof DOCUMENTATION_OPTIONS !== "undefined" ? DOCUMENTATION_OPTIONS.LANGUAGE : null,
    images: images.length,
    imagesNotDecoded: images.filter((i) => !(i.naturalWidth > 0 && i.naturalHeight > 0)).map((i) => i.getAttribute("src")),
    imagesWithoutBox: images.filter((i) => !(i.getBoundingClientRect().width > 0)).map((i) => i.getAttribute("src")),
    sameOriginResources: sameOrigin.length,
    non200: sameOrigin.filter((e) => e.responseStatus && e.responseStatus !== 200)
      .map((e) => `${e.name.replace(location.origin, "").split("?")[0]} ${e.responseStatus}`),
    stylesheets: sheets.length, unreadableSheets,
    darkHighlight,
    pillPayload: !!document.getElementById("repeatable-pills-data"),
    pills: pills.length, visiblePills: visiblePills.length, pillStyle,
    imageViewerTriggers: document.querySelectorAll(".manual-image-viewer-trigger").length,
  };
})();
