(function() {  // switch: v1.6
'use strict';

var versionsFileUrl = 'https://docs.blender.org/versions.json';

var all_versions;
var all_langs = {
  'en': 'English',
  // 'ar':
  //     '&#1575;&#1614;&#1604;&#1618;&#1593;&#1614;&#1585;&#1614;&#1576;&#1616;&#1610;&#1614;&#1617;&#1577;&#1615;',
  'ca': 'Català',
  'de': 'Deutsch',
  'es': 'Espa&ntilde;ol',
  // 'fi': 'Suomi',
  'fr': 'Fran&ccedil;ais',
  'id': 'Bahasa Indonesia',
  'it': 'Italiano',
  'ja': '&#x65E5;&#x672C;&#x8A9E;',
  'ka': '&#4325;&#4304;&#4320;&#4311;&#4323;&#4314;&#4312;',
  'ko': '&#xD55C;&#xAD6D;&#xC5B4;',
  // 'nb': 'Norsk Bokm&#x00E5;l',
  'nl': 'Nederlands',
  'pt': 'Portugu&ecirc;s',
  'ru': '&#x3A1;&#x443;&#x441;&#x441;&#x43A;&#x438;&#x439;',
  'sk': 'Sloven&#269;ina',
  'sl': 'Sloven&#353;&#269;ina',
  'sr': '&#1089;&#1088;&#1087;&#1089;&#1082;&#1080;',
  'sv': 'Svenska',
  'th': '&#3616;&#3634;&#3625;&#3634;&#3652;&#3607;&#3618;',
  'uk':
      '&#1059;&#1082;&#1088;&#1072;&#1111;&#1085;&#1089;&#1100;&#1082;&#1072;',
  'vi': 'Ti&#x1EBF;ng Vi&#x1EC7;t',
  'zh-hans': '&#x4E2D;&#x6587;(&#x7B80;&#x4F53;)',
  'zh-hant': '&#x4E2D;&#x6587;(&#x7E41;&#x9AD4;)',
};

function normalizeLang(lang) {
  if (!lang || lang === 'None' || lang === '') {
    return '';
  }
  return String(lang).trim().toLowerCase().replace(/_/g, '-');
}

function knownLang(lang) {
  lang = normalizeLang(lang);
  if (!lang) {
    return '';
  }
  if (Object.prototype.hasOwnProperty.call(all_langs, lang)) {
    return lang;
  }
  const base = lang.split('-')[0];
  if (Object.prototype.hasOwnProperty.call(all_langs, base)) {
    return base;
  }
  return '';
}

function decodePathSegment(segment) {
  try {
    return decodeURIComponent(segment);
  } catch (e) {
    return segment;
  }
}

function getPathLang(pathname) {
  const segments = pathname.split('/').filter(Boolean).map(decodePathSegment);
  if (!segments.length) {
    return '';
  }

  const rootLang = knownLang(segments[0]);
  if (rootLang) {
    return rootLang;
  }

  for (let i = 0; i < segments.length - 1; i++) {
    const segment = segments[i].toLowerCase();
    if (segment !== 'manual' && segment !== 'build') {
      continue;
    }
    const lang = knownLang(segments[i + 1]);
    if (lang) {
      return lang;
    }
  }
  return '';
}

function getPageLang() {
  const pathLang = getPathLang(window.location.pathname);
  if (pathLang) {
    return pathLang;
  }

  const htmlLang = knownLang(document.documentElement.getAttribute('lang'));
  if (htmlLang) {
    return htmlLang;
  }

  const btn = document.querySelector('#lang-popover');
  const btnLang = btn ? knownLang(btn.textContent) : '';
  if (btnLang) {
    return btnLang;
  }

  const optionsLang = knownLang(DOCUMENTATION_OPTIONS.LANGUAGE);
  return optionsLang || 'en';
}

function localLanguagePath(pathname, currentLang, targetLang) {
  const segments = pathname.split('/');
  for (let i = 0; i < segments.length - 1; i++) {
    const segment = decodePathSegment(segments[i]).toLowerCase();
    if (segment !== 'manual' && segment !== 'build') {
      continue;
    }
    if (knownLang(segments[i + 1]) === currentLang) {
      segments[i + 1] = targetLang;
      return segments.join('/');
    }
  }

  if (segments.length > 1 && knownLang(segments[1]) === currentLang) {
    segments[1] = targetLang;
    return segments.join('/');
  }

  return '';
}

class Popover {
  constructor(id) {
    this.isOpen = false;
    this.type = (id === 'version-popover');
    this.btn = document.querySelector('#' + id);
    this.dialog = this.btn.nextElementSibling;
    this.list = this.dialog.querySelector('ul');
    this.sel = null;
    const that = this;
    this.btnClickHandler = function(e) {
      that.init();
      e.preventDefault();
      e.stopPropagation();
    };
    this.btnKeyHandler = function(e) {
      if (that.btnKeyFilter(e)) {
        that.init();
        e.preventDefault();
        e.stopPropagation();
      }
    };
    this.btn.addEventListener('click', this.btnClickHandler);
    this.btn.addEventListener('keydown', this.btnKeyHandler);
  }

  init() {
    this.btn.removeEventListener('click', this.btnClickHandler);
    this.btn.removeEventListener('keydown', this.btnKeyHandler);

    new Promise((resolve, reject) => {
      if (all_versions === undefined) {
        this.btn.classList.add('wait');
        fetch(versionsFileUrl)
            .then((response) => response.json())
            .then((data) => {
              all_versions = data;
              resolve();
            })
            .catch(() => {
              console.error(
                  'Version Switch Error: versions.json could not be loaded.');
              this.btn.classList.add('disabled');
              this.btn.setAttribute('aria-disabled', true);
            });
      } else {
        resolve();
      }
    }).then(() => {
      let release = DOCUMENTATION_OPTIONS.VERSION;
      const m = release.match(/\d\.\d+/g);
      if (m) {
        release = m[0];
      }
      let lang = getPageLang();

      this.warnOld(release, all_versions);

      const version = this.getNamed(release);
      this.buildList(version, lang);

      this.list.firstElementChild.remove();
      const that = this;
      this.list.addEventListener('keydown', function(e) {
        that.keyMove(e);
      });

      this.btn.classList.remove('wait');
      this.btnOpenHandler();
      this.btn.addEventListener('mousedown', function(e) {
        that.btnOpenHandler();
        e.preventDefault();
      });
      this.btn.addEventListener('keydown', function(e) {
        if (that.btnKeyFilter(e)) {
          that.btnOpenHandler();
          e.preventDefault();
        }
      });
    });
  }

  warnOld(release, all_versions) {
    // Note this is effectively disabled now, two issues must fixed:
    // * versions.js does not contain a current entry, because that leads to
    //   duplicate version numbers in the menu. These need to be deduplicated.
    // * It only shows the warning after opening the menu to switch version
    //   or language, when versions.js is loaded. This is too late to be useful.
    let current = all_versions.current;
    if (!current) {
      // console.log("Version Switch Error: no 'current' in version.json.");
      return;
    }
    const m = current.match(/\d\.\d+/g);
    if (m) {
      current = parseFloat(m[0]);
    }
    if (release < current) {
      const currentURL = window.location.pathname.replace(release, current);
      const warning = document.querySelector('template#version-warning')
                          .firstElementChild.cloneNode(true);
      const link = warning.querySelector('a');
      link.setAttribute('href', currentURL);
      link.textContent = current;

      let body = document.querySelector('div.body');
      if (!body.length) {
        body = document.querySelector('div.document');
      }
      body.prepend(warning);
    }
  }

  buildList(v, l) {
    const url = new URL(window.location.href);
    let pathSplit = ['', 'manual', l, v];
    if (url.pathname.startsWith('/manual/')) {
      pathSplit.push(url.pathname.split('/').slice(4).join('/'));
    } else {
      pathSplit.push(url.pathname.substring(1));
    }
    let dyn, cur;
    if (this.type) {
      dyn = all_versions;
      cur = v;
    } else {
      dyn = all_langs;
      cur = l;
    }
    const that = this;
    const template = document.querySelector('template#version-entry').content;
    for (let [ix, title] of Object.entries(dyn)) {
      let clone;
      if (ix === cur) {
        clone = template.querySelector('li.selected').cloneNode(true);
        clone.querySelector('span').innerHTML = title;
      } else {
        let href = new URL(url);
        if (!that.type) {
          const localPath = localLanguagePath(url.pathname, cur, ix);
          if (localPath) {
            href.pathname = localPath;
          } else {
            pathSplit[2] = ix;
            href.pathname = pathSplit.join('/');
          }
        } else {
          pathSplit[3] = ix;
          href.pathname = pathSplit.join('/');
        }
        clone = template.firstElementChild.cloneNode(true);
        const link = clone.querySelector('a');
        link.href = href;
        if (that.type) {
          link.innerHTML = title;
        } else {
          const hint = document.createElement('bdi');
          hint.innerHTML = title;
          link.appendChild(hint);
        }
        link.setAttribute('lang', !that.type ? ix : 'en');
      }
      that.list.append(clone);
    }
    return this.list;
  }

  getNamed(v) {
    for (let [ix, title] of Object.entries(all_versions)) {
      if (ix === 'dev' || ix === 'latest') {
        const m = title.match(/\d\.\d[\w\d\.]*/)[0];
        if (parseFloat(m) == v) {
          v = ix;
          break;
        }
      }
    }
    return v;
  }

  dialogToggle(speed) {
    speed = window.matchMedia('(prefers-reduced-motion: reduce)').matches ?
        0 :
        speed;
    const wasClose = !this.isOpen;
    const that = this;
    if (!this.isOpen) {
      this.btn.classList.add('version-btn-open');
      this.btn.setAttribute('aria-pressed', true);
      this.dialog.setAttribute('aria-hidden', false);
      this.dialog.style.display = 'block';
      this.dialog
          .animate({opacity: [0, 1], easing: ['ease-in', 'ease-out']}, speed)
          .finished.then(() => {
            this.focusoutHandlerPrime = function(e) {
              that.focusoutHandler();
              e.stopImmediatePropagation();
            };
            this.mouseoutHandlerPrime = function(e) {
              that.mouseoutHandler();
              e.stopImmediatePropagation();
            };
            this.btn.parentNode.addEventListener(
                'focusout', this.focusoutHandlerPrime);
            this.btn.parentNode.addEventListener(
                'mouseleave', this.mouseoutHandlerPrime);
          });
      this.isOpen = true;
    } else {
      this.btn.classList.remove('version-btn-open');
      this.btn.setAttribute('aria-pressed', false);
      this.dialog.setAttribute('aria-hidden', true);
      this.btn.parentNode.removeEventListener(
          'focusout', this.focusoutHandlerPrime);
      this.btn.parentNode.removeEventListener(
          'mouseleave', this.mouseoutHandlerPrime);
      this.dialog
          .animate({opacity: [1, 0], easing: ['ease-in', 'ease-out']}, speed)
          .finished.then(() => {
            this.dialog.style.display = 'none';
            if (this.sel) {
              this.sel.setAttribute('tabindex', -1);
            }
            this.btn.setAttribute('tabindex', 0);
            if (document.activeElement !== null &&
                document.activeElement !== document &&
                document.activeElement !== document.body) {
              this.btn.focus();
            }
          });
      this.isOpen = false;
    }

    if (wasClose) {
      if (this.sel) {
        this.sel.setAttribute('tabindex', -1);
      }
      if (document.activeElement !== null &&
          document.activeElement !== document &&
          document.activeElement !== document.body) {
        const nw = this.listEnter();
        nw.setAttribute('tabindex', 0);
        nw.focus();
        this.sel = nw;
      }
    }
  }

  btnOpenHandler() {
    this.dialogToggle(300);
  }

  focusoutHandler() {
    const list = this.list;
    const that = this;
    setTimeout(function() {
      if (!list.querySelector(':focus')) {
        that.dialogToggle(200);
      }
    }, 200);
  }

  mouseoutHandler() {
    this.dialogToggle(200);
  }

  btnKeyFilter(e) {
    if (e.ctrlKey || e.shiftKey) {
      return false;
    }
    if (e.key === ' ' || e.key === 'Enter' ||
        (e.key === 'ArrowDown' && e.altKey) || e.key === 'ArrowDown' ||
        e.key === 'ArrowUp') {
      return true;
    }
    return false;
  }

  keyMove(e) {
    if (e.ctrlKey || e.shiftKey) {
      return true;
    }
    let nw = e.target;
    switch (e.key) {
      case 'ArrowUp':
        nw = this.listPrev(nw);
        break;
      case 'ArrowDown':
        nw = this.listNext(nw);
        break;
      case 'Home':
        nw = this.listFirst();
        break;
      case 'End':
        nw = this.listLast();
        break;
      case 'Escape':
      case 'ArrowLeft':
      case 'ArrowRight':
        nw = this.listExit();
        break;
      default:
        return false;
    }
    nw.setAttribute('tabindex', 0);
    nw.focus();
    if (this.sel) {
      this.sel.setAttribute('tabindex', -1);
    }
    this.sel = nw;
    e.preventDefault();
    e.stopPropagation();
  }

  listPrev(nw) {
    if (nw.parentNode.previousElementSibling) {
      return nw.parentNode.previousElementSibling.firstElementChild;
    } else {
      return this.listLast();
    }
  }

  listNext(nw) {
    if (nw.parentNode.nextElementSibling) {
      return nw.parentNode.nextElementSibling.firstElementChild;
    } else {
      return this.listFirst();
    }
  }

  listFirst() {
    return this.list.firstElementChild.firstElementChild;
  }

  listLast() {
    return this.list.lastElementChild.firstElementChild;
  }

  listExit() {
    this.mouseoutHandler();
    return this.btn;
  }

  listEnter() {
    return this.list.firstElementChild.firstElementChild;
  }
}

document.addEventListener('DOMContentLoaded', () => {
  let lang = getPageLang();
  if (Object.prototype.hasOwnProperty.call(all_langs, lang)) {
    document.querySelector('#lang-popover').innerHTML = all_langs[lang];
  }
  new Popover('version-popover');
  new Popover('lang-popover');
});
})();
