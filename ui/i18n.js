// UI language for the app's pages (minimap overlay and calculator); shared module: window.mmI18n in a page,
// module.exports in node. UI strings in the code are English: English is the default language and the
// translation key. The app sets window.__MM_LANG = {lang, ui: {English: translation}, langs}.
(function (root) {
  if (root && root.mmI18n) return;
  // "@@" separates a key from a context note when one English word needs two translations ('Open@@verb',
  // 'All@@tiers'); the note is part of the key and never shown.
  const MARK = '@@';
  let lang = 'en',
    ui = {},
    langs = [['en', 'English']];
  // set(o) - installs the dictionary: language code, translations and the list of selectable languages.
  function set(o) {
    o = o && typeof o === 'object' ? o : {};
    lang = typeof o.lang === 'string' && o.lang ? o.lang : 'en';
    ui = o.ui && typeof o.ui === 'object' ? o.ui : {};
    if (Array.isArray(o.langs) && o.langs.length)
      langs = o.langs.filter((x) => Array.isArray(x) && typeof x[0] === 'string').map((x) => [x[0], String(x[1])]);
  }
  const own = (k) => (Object.prototype.hasOwnProperty.call(ui, k) && typeof ui[k] === 'string' && ui[k] ? ui[k] : null);
  const fill = (s, p) =>
    p ? s.replace(/\{(\w+)\}/g, (m, k) => (Object.prototype.hasOwnProperty.call(p, k) ? String(p[k]) : m)) : s;
  const plain = (s) => String(s).split(MARK)[0];
  // t(text, params) - translation of an English string, or the string itself (without the "@@" note) when
  // there is none; {name} placeholders are filled from params.
  const t = (text, p) => fill(own(text) || plain(text), p);
  function pluralIndex(n, code) {
    n = Math.abs(Math.trunc(Number(n) || 0));
    if (code === 'ru')
      return n % 10 === 1 && n % 100 !== 11
        ? 0
        : n % 10 >= 2 && n % 10 <= 4 && !(n % 100 >= 12 && n % 100 <= 14)
          ? 1
          : 2;
    if (code === 'pl') return n === 1 ? 0 : n % 10 >= 2 && n % 10 <= 4 && !(n % 100 >= 12 && n % 100 <= 14) ? 1 : 2;
    if (code === 'jp' || code === 'zh-Hans' || code === 'zh-Hant') return 0;
    if (code === 'fr' || code === 'pt-BR') return n <= 1 ? 0 : 1;
    return n === 1 ? 0 : 1;
  }
  // tn(n, 'kind|kinds') - plural: the key is the English forms joined by "|", the translation has the forms
  // of its own language; the form is picked by pluralIndex.
  function tn(n, forms, p) {
    const found = own(forms),
      parts = (found || plain(forms)).split('|');
    const i = pluralIndex(n, found ? lang : 'en');
    return fill(parts[Math.min(i, parts.length - 1)], Object.assign({}, p, { n }));
  }
  // apply(el) - translates markup written in English in HTML: text of leaf elements, title and placeholder.
  function apply(el) {
    if (!el || lang === 'en' || !el.querySelectorAll) return;
    for (const e of [el, ...el.querySelectorAll('*')]) {
      for (const a of ['title', 'placeholder']) {
        const v = e.getAttribute && e.getAttribute(a);
        if (v && own(v)) e.setAttribute(a, own(v));
      }
      if (e.children && !e.children.length && e.textContent) {
        const v = e.textContent.trim();
        if (v && own(v)) e.textContent = own(v);
      }
    }
  }
  set(root && root.__MM_LANG);
  // th - the same as t, but HTML-escaped, for strings concatenated into markup: a dictionary file may come
  // from outside, and a quote or "<" in a translation must not break the page.
  const th = (s, p) => t(s, p).replace(/[&<>"']/g, (c) => '&#' + c.charCodeAt(0) + ';');
  const api = { t, th, tn, apply, set, pluralIndex, lang: () => lang, langs: () => langs.slice() };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (root) root.mmI18n = api;
})(typeof window !== 'undefined' ? window : null);
