// Minimap header drawn over the map page (bitjita.com/map or bitcraftmap.com): resource search, buttons, the
// settings menu, the experience line. Injected after every load of the map page; talks to the app through
// window.pywebview.api and shares window.__mm with the other map-page scripts.
(function () {
  if (document.getElementById('mm-bar')) return;
  const core = window.mmCore;
  if (!core || window.top !== window || (location.protocol !== 'chrome-error:' && !core.siteOf(location.hostname)))
    return;
  const I18N = window.mmI18n,
    T = I18N.t,
    TH = I18N.th;
  const BCM = core.siteOf(location.hostname) === 'bitcraftmap';
  const lf = () => (BCM && typeof window.mmLeaflet === 'function' && window.mmLeaflet()) || null;
  const $ = (id) => document.getElementById('mm-' + id);
  const api = () => window.pywebview.api;
  const MSG_SHORT = 4000,
    MSG_LONG = 7000;
  const FLASH_TTL = 20000;
  const SEARCH_DEBOUNCE = 150;
  const VIEW_REPORT_MS = 1000;
  const GRIP_MS = 50;
  const LAYERS_WATCH_MS = 2000;
  const ZOOM_FIX_TICK_MS = 250,
    ZOOM_FIX_MAX_MS = 8000;
  // The hide button starts disabled and is enabled only after the app confirms that the global hotkey
  // Ctrl+Shift+M is registered (setHotkeyState): it is the only way to bring a hidden window back, so
  // with the key taken by another app the window would be gone for good.
  const HK_TITLE = T('Hide (bring back: Ctrl+Shift+M)');
  const HK_TAKEN = T(
    'Ctrl+Shift+M is taken by another app — the “—” button is disabled: there would be no way to bring the hidden window back',
  );

  if (!window.__mmCssDone) {
    window.__mmCssDone = true;
    try {
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(window.__MM_CSS || '');
      document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
    } catch (e) {
      const st = document.createElement('style');
      st.textContent = window.__MM_CSS || '';
      document.head.appendChild(st);
    }
  }

  // Button icons come from ui/theme/icons.js (static SVG markup, drawn with the button's text color); without
  // that file the old text glyph is used.
  const ICON = (name, glyph) => (window.mmIcons && window.mmIcons[name]) || glyph;
  const bar = document.createElement('div');
  bar.id = 'mm-bar';
  bar.className = 'pywebview-drag-region';
  bar.innerHTML =
    '<div id="mm-searchBox"><span id="mm-qi">' +
    ICON('search', '') +
    '</span><input id="mm-q" placeholder="' +
    TH('Search resources, creatures') +
    '" title="' +
    TH('Search: resource or creature (empty + Enter clears the selection)') +
    '" autocomplete="off">' +
    '<button id="mm-qx" type="button" title="' +
    TH('Clear selection') +
    '" hidden>' +
    ICON('close', '✕') +
    '</button><span id="mm-qn" title="' +
    TH('Selected on the map') +
    '" hidden></span><div id="mm-list" hidden></div></div>' +
    '<button id="mm-follow" title="' +
    TH('Follow the character') +
    '">' +
    ICON('eye', '👁') +
    '</button>' +
    '<button id="mm-reset" title="' +
    TH('Reset: window size, close map cards and panels, default zoom around the character (or the home point)') +
    '">' +
    ICON('reset', '⟲') +
    '</button>' +
    '<button id="mm-price-btn" title="' +
    TH(
      'Item info in the calculator window: stats, recipes, prices. A freshly copied item link (in-game Compendium → 🔗 at the top right) opens its card, otherwise the last item or the item search',
    ) +
    '">' +
    ICON('info', 'ℹ️') +
    '</button>' +
    '<button id="mm-calc" title="' +
    TH('Crafting calculator') +
    '">' +
    ICON('calc', '🧮') +
    '</button>' +
    '<button id="mm-gear" title="' +
    TH('Settings: nickname, region, map, opacity') +
    '">' +
    ICON('settings', '⚙') +
    '</button>' +
    '<button id="mm-min" title="' +
    TH('Ctrl+Shift+M is still being checked') +
    '" disabled>' +
    ICON('minimize', '—') +
    '</button>' +
    '<button id="mm-close" title="' +
    TH('Close') +
    '">' +
    ICON('close', '✕') +
    '</button>';
  const menu = document.createElement('div');
  menu.id = 'mm-menu';
  menu.hidden = true;
  // The menu is split into four collapsible groups (player, map, window, calculator); under each setting there is a
  // one-line hint, the same text as its tooltip where it has one. Collapsed groups are kept by the app (menu_closed).
  const hint = (html) => '<div class="mm-hint">' + html + '</div>';
  const group = (name, title, body) =>
    '<div class="mm-grp" data-grp="' +
    name +
    '"><button type="button" class="mm-gh" id="mm-grp-' +
    name +
    '" aria-expanded="true">▾ ' +
    title +
    '</button><div class="mm-gb" id="mm-gb-' +
    name +
    '">' +
    body +
    '</div></div>';
  const FIND_TIP = TH('Find the player and show them on the map'),
    REGION_TIP = TH('Region whose resource nodes are shown');
  const HOME_TIP = TH('Remember the map center as the home point: ⟲ goes there when the character is offline');
  const MARKETS_TIP = TH('My markets: these regions are always in the ℹ️ price card and are highlighted');
  const UNPACK_TIP = TH(
    'The crafting calculator does not offer “package → item” recipes; the “pack” recipe is always there',
  );
  const ORDER_TIP = TH('Order of the “used to make” side of the recipe tree in the calculator’s Info tab');
  const MINE_TIP = TH('Recipes your skill level allows go first, whatever the order');
  const CALC_REGION_TIP = TH(
    'The calculator’s storage icon counts your storages in this region; set once to where your character was first seen, change it here when you move',
  );
  const LANG_TIP = TH('Interface and game names language; the app restarts to apply it');
  menu.innerHTML =
    '<div class="mm-ph"><span>' +
    TH('Settings') +
    '</span><button id="mm-menu-x" type="button" title="' +
    TH('Close settings') +
    '">' +
    ICON('close', '✕') +
    '</button></div>' +
    group(
      'player',
      TH('Player'),
      '<div class="mm-row"><span>' +
        TH('Nickname') +
        '</span><div id="mm-nickBox"><input id="mm-nick" placeholder="' +
        TH('Nickname') +
        '" autocomplete="off">' +
        '<button id="mm-find" title="' +
        FIND_TIP +
        '">🔍</button><div id="mm-players" hidden></div></div></div>' +
        hint(FIND_TIP) +
        '<div class="mm-row"><span>' +
        TH('My region') +
        '</span><select id="mm-calc-region" title="' +
        CALC_REGION_TIP +
        '"></select></div>' +
        hint(CALC_REGION_TIP) +
        '<div class="mm-row"><span>' +
        TH('Home') +
        '</span><div class="mm-btns"><button id="mm-home-set" type="button" title="' +
        HOME_TIP +
        '">' +
        TH('Set current view as home') +
        '</button></div></div>' +
        hint(HOME_TIP),
    ) +
    group(
      'map',
      TH('Map'),
      '<div class="mm-row"><span>' +
        TH('Map site') +
        '</span><div class="mm-btns"><button id="mm-site-bcm" type="button" data-site="bitcraftmap">bitcraftmap</button>' +
        '<button id="mm-site-bj" type="button" data-site="bitjita">bitjita</button></div></div>' +
        hint(TH('Which site shows the map: bitcraftmap or bitjita')) +
        '<div class="mm-row"><span>' +
        TH('Region') +
        '</span><select id="mm-region" title="' +
        REGION_TIP +
        '"></select></div>' +
        hint(REGION_TIP) +
        '<label class="mm-row mm-check"><input id="mm-empires" type="checkbox"><span>' +
        TH('Show empire territories') +
        '</span></label>' +
        hint(TH('Empire borders on the map; applies to both sites')),
    ) +
    group(
      'window',
      TH('Window'),
      '<div class="mm-row"><span>' +
        TH('Opacity') +
        '</span><div class="mm-btns" id="mm-alphas"></div></div>' +
        hint(TH('How transparent the minimap window is over the game')) +
        '<label class="mm-row mm-check"><input id="mm-auto" type="checkbox"><span>' +
        TH('Hide when the game is not the active window') +
        '</span></label>' +
        hint(TH('The minimap window disappears when you switch from the game to another program')) +
        '<div class="mm-row"><span>' +
        TH('Language') +
        '</span><select id="mm-lang" title="' +
        LANG_TIP +
        '"></select>' +
        '<button id="mm-names" type="button" hidden>' +
        ICON('reset', '⟳') +
        '</button></div>' +
        hint(LANG_TIP) +
        // what the names download is doing right now, inside the menu itself (a message outside can be missed)
        '<div class="mm-row" id="mm-names-note" hidden></div>',
    ) +
    group(
      'calc',
      TH('Calculator'),
      '<div class="mm-row"><span>' +
        TH('My markets') +
        '</span><div class="mm-btns" id="mm-markets" title="' +
        MARKETS_TIP +
        '"></div></div>' +
        hint(MARKETS_TIP) +
        '<div class="mm-row"><span></span><label class="mm-check"><input id="mm-unpack" type="checkbox" title="' +
        UNPACK_TIP +
        '">' +
        '<span>' +
        TH('Hide reverse recipes (unpacking, dismantling)') +
        '</span></label></div>' +
        hint(UNPACK_TIP) +
        '<div class="mm-row"><span>' +
        TH('Recipe tree') +
        '</span><select id="mm-uses-order" title="' +
        ORDER_TIP +
        '">' +
        '<option value="orders">' +
        TH('by market orders') +
        '</option><option value="name">' +
        TH('by name') +
        '</option>' +
        '<option value="level">' +
        TH('by skill level') +
        '</option></select></div>' +
        hint(ORDER_TIP) +
        '<div class="mm-row"><span></span><label class="mm-check"><input id="mm-mine-first" type="checkbox" title="' +
        MINE_TIP +
        '">' +
        '<span>' +
        TH('Mine first (by skill level)') +
        '</span></label></div>' +
        hint(MINE_TIP),
    ) +
    '<div class="mm-row mm-resetrow" id="mm-resetrow"><button id="mm-reset-all" type="button">' +
    TH('Reset everything to defaults') +
    '</button></div>';
  const mk = (id, cls) => {
    const d = document.createElement('div');
    d.id = 'mm-' + id;
    d.className = cls;
    d.hidden = true;
    return d;
  };
  const grip = document.createElement('div');
  grip.id = 'mm-grip';
  grip.title = T('Resize');
  grip.textContent = '◢';
  const notes = document.createElement('div');
  notes.id = 'mm-notes';
  const xpLine = mk('xp', 'mm-xp');
  notes.append(xpLine, mk('fatal', 'mm-note'), mk('hk', 'mm-note'), mk('msg', 'mm-note'));
  document.body.append(bar, menu, notes, grip);
  ['keydown', 'keyup', 'keypress'].forEach((t) => {
    bar.addEventListener(t, (e) => e.stopPropagation());
    menu.addEventListener(t, (e) => e.stopPropagation());
  });

  let items = [],
    sel = -1,
    timer = null,
    state = null,
    searched = '',
    quickOpen = false,
    searching = null,
    tier = 0,
    grp = null;
  let hover = -1;
  let lastReported = '',
    lastSent = 0,
    lastSel = selection();
  let msgTimer = null,
    lastMsg = null;
  const safe = async (p) => {
    try {
      return await p;
    } catch (e) {
      msg(T('Error: {error}', { error: (e && e.message) || e }));
      return null;
    }
  };
  function msg(t, ttl) {
    clearTimeout(msgTimer);
    $('msg').textContent = t || '';
    $('msg').hidden = !t;
    lastMsg = t ? { t, until: ttl ? Date.now() + ttl : 0, at: Date.now() } : null;
    if (t && ttl) msgTimer = setTimeout(() => msg(''), ttl);
  }
  function keepMsg() {
    try {
      if (lastMsg) sessionStorage.setItem('mm-flash', JSON.stringify(lastMsg));
    } catch (e) {}
  }
  function restoreMsg() {
    try {
      const f = JSON.parse(sessionStorage.getItem('mm-flash') || 'null');
      sessionStorage.removeItem('mm-flash');
      if (!f || !f.t || Date.now() - f.at > FLASH_TTL) return;
      if (!f.until) msg(f.t);
      else if (f.until > Date.now()) msg(f.t, f.until - Date.now());
    } catch (e) {}
  }
  const done = () => safe(api().done_typing());

  function selection() {
    return BCM ? core.bcmSelection(location.search) : core.hashSelection(location.hash);
  }
  // The view is kept in bitjita units "zoom/N/E". For bitcraftmap it is converted from the Leaflet map:
  // N = lat / 3, E = lng / 3 (hence * 3 and / 3 around getCenter / setView below), and the zoom is shifted
  // by log2(0.03), because bitjita's scale is 0.03 * 2^zoom px per game unit and bitcraftmap's is 2^zoom.
  function currentView() {
    if (!BCM) return location.hash;
    const m = lf();
    if (!m) return '';
    try {
      const c = m.getCenter();
      return core.bcmView(c.lat, c.lng, m.getZoom());
    } catch (e) {
      return '';
    }
  }

  const bcmNames = new Map();
  function rememberTrack(list) {
    (Array.isArray(list) ? list : []).forEach((x) => {
      if (x && x.name) bcmNames.set(x.kind + ':' + x.id, { name: String(x.name), tier: x.tier });
    });
  }
  // bitcraftmap reads its address only at load. Selection and regions are changed through the page's
  // own controls (bcmtrack.js); a view-only change moves the map; anything else, or a failure, reloads.
  async function setUrlBcm(url, keepView) {
    const m = lf();
    if (keepView && m) {
      const c = m.getCenter();
      url = core.bcmWithView(url, c.lat / 3, c.lng / 3, m.getZoom());
    }
    const v = core.bcmViewOf(url),
      want = new URL(url).search;
    const plan = core.bcmPlan(location.search, want);
    if (plan && !plan.same && m && window.mmBcmTrack) {
      const r = await window.mmBcmTrack.apply(bcmNames, want);
      if (!r.ok) safe(api().log_once('bitcraftmap: selection via the site failed — ' + r.why + ' (loading the page)'));
      else {
        if (!keepView && v) {
          try {
            m.setView([v.n * 3, v.e * 3], v.zoom);
          } catch (e) {}
        }
        return;
      }
    } else if (plan && plan.same) {
      if (m && v) {
        try {
          m.setView([v.n * 3, v.e * 3], v.zoom);
        } catch (e) {}
        return;
      }
      if (!v) return;
    }
    keepMsg();
    location.replace(url);
  }

  function setUrl(r, keepView) {
    if (!r) return;
    if (r.track) {
      rememberTrack(r.track);
      if (state && Array.isArray(r.track)) state.track = r.track;
    }
    if (r.error) {
      msg(r.error, MSG_LONG);
      return;
    }
    if (!core.isMapUrl(r.url)) return;
    if (core.siteOfUrl(r.url) !== core.siteOf(location.hostname) || !core.isMapPage(location)) {
      keepMsg();
      location.href = r.url;
      return;
    }
    noteRegions(r.url);
    if (BCM) return setUrlBcm(r.url, keepView);
    let h = r.url.split('#')[1] || '';
    if (keepView) h = core.withCurrentView(h, location.hash);
    h = core.withEmpireLayers(h, layerSrc(), empiresOn());
    if (location.pathname !== '/map') {
      location.href = r.url;
      return;
    }
    const reload = core.liveKey(h) !== core.liveKey(location.hash);
    location.replace('#' + h);
    if (reload) {
      keepMsg();
      location.reload();
    }
  }
  window.mmGo = (url) => setUrl({ url }, false);

  // Multi-selection: a click on a row ticks or unticks it and the list stays open; ticked rows are on top
  // then the other matches. Under the tier row there is one row of actions: "Select all" (ticks every found
  // row that is not ticked yet; the group is ticked only by its own icon), "selected N", "Clear all", "Done".
  // The field keeps the typed query (saved in the app), the badge next to it shows how many are ticked.
  // state.chosen comes from the app.
  const chosenList = () => (state && Array.isArray(state.chosen) ? state.chosen : []);
  const isChosen = (it) => chosenList().some((c) => c.kind === it.kind && c.id === it.id);
  let rows = [];
  function setTier(n) {
    tier = n;
    safe(api().set_search_tier(n));
    if (quickText()) {
      if (quickOpen) renderList();
    } else runSearch();
  }
  function showCount() {
    const n = chosenList().length;
    $('qn').textContent = n ? String(n) : '';
    $('qn').hidden = !n;
    $('qx').hidden = !$('q').value && !n;
  }
  // "Not in this region" / "Search everywhere". A ticked row turns muted red only on a positively established zero
  // (mmCore.parsePill / pillCount / bcmLayerCount / zeroVerdict / confirmZero): bitjita - the site's pill "<name> —
  // N nodes" (selector "pill", hidden by the minimap but still in the markup) matched by the English name from
  // Api.track; bitcraftmap - the point count of the map's Leaflet layer with the resource id, read no earlier than
  // BCM_ZERO_WAIT_MS after a selection or region change. Page text and objects are data only: nothing from them
  // goes into the markup or to the app. The button turns "everywhere" on for its position (Api.set_everywhere):
  // the map then shows all regions for everything ticked. bitjita: the button is on red rows and on rows with
  // "everywhere" on; bitcraftmap: on every ticked row, because a zero there may stay unknown.
  const ZERO_TICK_MS = 1000,
    BCM_ZERO_WAIT_MS = 3000;
  const zeroRecs = new Map();
  let zeroRegions = null,
    zeroSince = Date.now();
  const keyOf = (it) => it.kind + ':' + it.id;
  const chosenOf = (it) => chosenList().find((c) => c.kind === it.kind && c.id === it.id) || null;
  const isZero = (it) => {
    const r = zeroRecs.get(keyOf(it));
    return !!(r && r.zero);
  };
  const zeroKeys = () =>
    [...zeroRecs]
      .filter(([, r]) => r.zero)
      .map(([k]) => k)
      .sort()
      .join('|');
  function noteRegions(url) {
    const k = core.regionKey(url);
    if (BCM) zeroSince = Date.now();
    if (k === zeroRegions) return;
    const had = zeroKeys();
    zeroRegions = k;
    zeroRecs.clear();
    if (had && !$('list').hidden) renderList();
  }
  function readPills() {
    const S = window.__MM_SEL || {};
    let els = [];
    if (!S.pill || !S.pillSpin || !S.pillBody) return [];
    try {
      els = Array.from(document.querySelectorAll(S.pill));
    } catch (e) {
      return [];
    }
    return els.map((el) => {
      let spin = false,
        text = '';
      try {
        spin = !!el.querySelector(S.pillSpin);
        const body = el.querySelector(S.pillBody);
        text = body ? body.textContent : '';
      } catch (e) {}
      return core.parsePill(text, spin);
    });
  }
  function bcmLayers() {
    const m = lf(),
      out = [];
    if (!m || typeof m.eachLayer !== 'function') return out;
    try {
      m.eachLayer((l) => {
        out.push(l);
      });
    } catch (e) {
      return [];
    }
    return out;
  }
  function zeroCounts(c, countOf, track) {
    const ids = c.kind === 'grp' ? (Array.isArray(c.ids) ? c.ids.map((id) => ['res', id]) : []) : [[c.kind, c.id]];
    return ids.map(([k, id]) => {
      const t = track.find((x) => x && x.kind === k && x.id === id);
      return t && typeof t.name === 'string' ? countOf(id, t.name) : null;
    });
  }
  function zeroTick(now = Date.now()) {
    if (!state || selecting) return;
    if (
      BCM &&
      (now - zeroSince < BCM_ZERO_WAIT_MS ||
        !window.mmSplash ||
        window.mmSplash.visible ||
        (window.mmBcmTrack && window.mmBcmTrack.busy))
    )
      return;
    const track = Array.isArray(state.track) ? state.track : [];
    let countOf;
    if (BCM) {
      const layers = bcmLayers();
      countOf = (id, name) => core.bcmLayerCount(layers, id, name);
    } else {
      const pills = readPills(),
        names = track.map((t) => t && t.name);
      countOf = (id, name) => core.pillCount(pills, name, names);
    }
    const was = zeroKeys(),
      live = new Set();
    for (const c of chosenList()) {
      const k = keyOf(c);
      live.add(k);
      zeroRecs.set(k, core.confirmZero(zeroRecs.get(k), core.zeroVerdict(zeroCounts(c, countOf, track)), now));
    }
    for (const k of [...zeroRecs.keys()]) if (!live.has(k)) zeroRecs.delete(k);
    if (zeroKeys() !== was && !$('list').hidden) renderList();
  }
  setInterval(zeroTick, ZERO_TICK_MS);
  function everywhere(it, on) {
    const p = pickChain.then(() => everywhereNow(it, on));
    pickChain = p.catch(() => {});
    return p;
  }
  async function everywhereNow(it, on) {
    if (!it || !state) return;
    msg('');
    await withSelecting(async () => {
      const r = await safe(api().set_everywhere(it.kind, it.id, on));
      if (!r) return;
      if (r.error) {
        msg(r.error, MSG_LONG);
        return;
      }
      if (Array.isArray(r.chosen)) state.chosen = r.chosen;
      await setUrl(r, true);
    });
    renderList();
  }
  function pickRow(it, i) {
    const d = document.createElement('div'),
      on = isChosen(it);
    const c = on ? chosenOf(it) : null,
      ev = !!(c && c.everywhere === true),
      zero = on && isZero(it);
    d.className =
      'mm-pick' +
      (on ? ' on' : '') +
      (i === sel ? ' sel' : '') +
      (it.kind === 'grp' ? ' mm-grp' : '') +
      (zero ? ' mm-zero' : '');
    if (zero) d.title = ev ? T('No nodes anywhere on the map') : T('No nodes in this region of the map');
    const box = document.createElement('span');
    box.className = 'mm-box';
    if (on) box.innerHTML = ICON('check', '✓');
    const nm = document.createElement('span');
    nm.className = 'mm-nm';
    const txt = document.createElement('span');
    txt.className = 'mm-txt';
    txt.textContent = (it.kind === 'grp' ? '⚓ ' : '') + it.label;
    nm.append(txt);
    d.append(box, nm);
    if (on && (zero || ev || BCM)) {
      const b = document.createElement('span');
      b.className = 'mm-ev' + (ev ? ' on' : '');
      b.textContent = ev ? T('Here only') : T('Search everywhere');
      b.title = ev
        ? T('Back to the region from the settings')
        : T('Show it in all regions of the world (applies to everything ticked, may be slow)');
      b.onmousedown = (e) => {
        e.preventDefault();
        e.stopPropagation();
        everywhere(it, !ev);
      };
      d.append(b);
    }
    d.onmousedown = (e) => {
      e.preventDefault();
      pick(it);
    };
    d.onmouseenter = () => {
      hover = i;
      roll(d, true);
    };
    d.onmouseleave = () => {
      if (hover === i) hover = -1;
      roll(d, i === sel);
    };
    return d;
  }
  function roll(d, on) {
    if (on && d.classList.contains('mm-run')) return;
    const nm = d.children[1],
      m = on && nm ? core.marquee(nm.scrollWidth - nm.clientWidth) : null;
    if (m) for (const k in m.vars) d.style.setProperty(k, m.vars[k]);
    d.classList.toggle('mm-run', !!m);
  }
  // In translation keys such as 'All@@tiers' the part after "@@" is a note for translators (one English
  // word, several meanings); it is part of the key and is never shown (see i18n.js).
  function renderList() {
    const l = $('list'),
      top = l.scrollTop;
    l.innerHTML = '';
    const open = items.length || searched || quickOpen;
    if (open) {
      const row = document.createElement('div');
      row.className = 'mm-tiers';
      for (let n = 0; n <= 10; n++) {
        const b = document.createElement('span');
        b.textContent = n ? String(n) : T('All@@tiers');
        if (n === tier) b.className = 'on';
        b.onmousedown = (e) => {
          e.preventDefault();
          setTier(n);
        };
        row.appendChild(b);
      }
      if (grp && quickOpen) {
        const g = document.createElement('span');
        g.innerHTML = ICON('anchor', '⚓');
        g.title = grp.label;
        if (isChosen(grp)) g.className = 'on';
        g.onmousedown = (e) => {
          e.preventDefault();
          pick(grp);
        };
        row.appendChild(g);
      }
      l.appendChild(row);
      const chosen = chosenList(),
        more = items.filter((it) => !isChosen(it));
      rows = chosen.concat(more);
      const fresh = searched ? more.filter((it) => it.kind !== 'grp') : [];
      const acts = document.createElement('div');
      acts.className = 'mm-acts';
      const act = (cls, text, hidden, fn) => {
        const s = document.createElement('span');
        s.className = cls;
        s.textContent = text;
        s.hidden = hidden;
        if (fn)
          s.onmousedown = (e) => {
            e.preventDefault();
            fn();
          };
        acts.appendChild(s);
      };
      act('mm-all', T('Select all'), !fresh.length, () => pickAll(fresh));
      act('mm-cnt', T('selected {n}', { n: chosen.length }), !chosen.length);
      act('mm-clear', T('Clear all'), !chosen.length, () => clearSelection(false));
      act('mm-done', T('Done') + ' ↵', false, finish);
      l.appendChild(acts);
      rows.forEach((it, i) => l.appendChild(pickRow(it, i)));
      if (!items.length && searched) {
        const d = document.createElement('div');
        d.className = 'mm-empty';
        d.textContent = tier ? T('No T{tier} results', { tier }) : T('Nothing found');
        l.appendChild(d);
      }
    } else rows = [];
    l.hidden = !open;
    l.scrollTop = top;
    if (open)
      Array.from(l.children)
        .filter((c) => c.classList.contains('mm-pick'))
        .forEach((d, i) => {
          if (i === hover || i === sel) roll(d, true);
        });
    showCount();
  }
  function reveal() {
    const s = Array.from($('list').children).find((c) => c.classList.contains('sel'));
    if (s) s.scrollIntoView({ block: 'nearest' });
  }
  function closeList() {
    clearTimeout(timer);
    timer = null;
    items = [];
    grp = null;
    searched = '';
    quickOpen = false;
    sel = -1;
    hover = -1;
    renderList();
  }
  let savedQuery = null;
  function saveQuery() {
    const v = $('q').value.trim();
    if (state && v !== savedQuery) {
      savedQuery = v;
      state.query = v;
      safe(api().set_query(v));
    }
  }
  function finish() {
    saveQuery();
    closeList();
    done();
  }
  function quickText() {
    return !$('q').value.trim();
  }
  async function showQuick() {
    clearTimeout(timer);
    timer = null;
    const a = state ? await safe(api().quick()) : null,
      r = Array.isArray(a) ? a : [];
    if (!quickText() || document.activeElement !== $('q')) return;
    grp = r.find((it) => it && it.kind === 'grp') || null;
    items = r.filter((it) => it !== grp);
    sel = -1;
    searched = '';
    quickOpen = true;
    renderList();
    $('list').scrollTop = 0;
  }
  function runSearch() {
    clearTimeout(timer);
    timer = null;
    const q = $('q').value.trim(),
      t = tier;
    const p = (async () => {
      const a = q && state ? await safe(api().search(q, t || null)) : null,
        r = Array.isArray(a) ? a : [];
      if ($('q').value.trim() !== q || t !== tier || document.activeElement !== $('q')) return;
      items = r;
      grp = null;
      sel = -1;
      searched = q;
      quickOpen = false;
      renderList();
      $('list').scrollTop = 0;
    })();
    searching = p;
    p.finally(() => {
      if (searching === p) searching = null;
    });
    return p;
  }
  let selecting = 0;
  async function withSelecting(fn) {
    selecting++;
    try {
      await fn();
    } finally {
      selecting--;
      lastSel = selection();
    }
  }
  let pickChain = Promise.resolve();
  function pick(it) {
    const p = pickChain.then(() => pickNow(it));
    pickChain = p.catch(() => {});
    return p;
  }
  async function pickNow(it) {
    if (!it || !state) return;
    msg('');
    await withSelecting(async () => {
      const r = await safe(api().pick(it.kind, it.id));
      if (!r) return;
      if (r.error) {
        msg(r.error, MSG_LONG);
        return;
      }
      state.chosen = Array.isArray(r.chosen) ? r.chosen : [];
      state.selected = state.chosen.length > 0;
      state.selected_kind = state.selected ? state.chosen[state.chosen.length - 1].kind : '';
      await setUrl(r, true);
    });
    renderList();
    if (sel >= 0) {
      sel = rows.findIndex((r) => r.kind === it.kind && r.id === it.id);
      renderList();
    }
  }
  function pickAll(list) {
    const p = pickChain.then(() => pickAllNow(list));
    pickChain = p.catch(() => {});
    return p;
  }
  async function pickAllNow(list) {
    if (!state || !list.length) return;
    msg('');
    await withSelecting(async () => {
      const r = await safe(api().pick_all(list.map((it) => [it.kind, it.id])));
      if (!r) return;
      if (r.error) {
        msg(r.error, MSG_LONG);
        return;
      }
      state.chosen = Array.isArray(r.chosen) ? r.chosen : [];
      state.selected = state.chosen.length > 0;
      state.selected_kind = state.selected ? state.chosen[state.chosen.length - 1].kind : '';
      if (r.skipped > 0) msg(T('No more than 20 at once — not ticked: {n}', { n: r.skipped }), MSG_LONG);
      await setUrl(r, true);
    });
    sel = -1;
    renderList();
  }
  async function clearSelection(clearText = true) {
    if (clearText) {
      $('q').value = '';
      closeList();
      saveQuery();
    }
    if (state) {
      state.chosen = [];
      state.selected = false;
      state.selected_kind = '';
      state.label = '';
    }
    renderList();
    await withSelecting(async () => {
      const r = await safe(api().select(null, null));
      if (r && !r.error) msg(T('Selection cleared'), MSG_SHORT);
      await setUrl(r, true);
    });
    if (clearText) done();
  }
  $('q').addEventListener('input', () => {
    clearTimeout(timer);
    if (!$('q').value.trim()) {
      items = [];
      sel = -1;
      searched = '';
      quickOpen = true;
      renderList();
      showQuick();
      return;
    }
    sel = -1;
    timer = setTimeout(runSearch, SEARCH_DEBOUNCE);
  });
  $('q').addEventListener('keydown', async (e) => {
    const arrow = e.key === 'ArrowDown' || e.key === 'ArrowUp';
    if (arrow) e.preventDefault();
    if (e.key === 'Enter' && e.repeat) return;
    if ((arrow || e.key === 'Enter') && timer) await runSearch();
    if (e.key === 'ArrowDown' && rows.length) {
      sel = (sel + 1) % rows.length;
      renderList();
      reveal();
    } else if (e.key === 'ArrowUp' && rows.length) {
      sel = (sel - 1 + rows.length) % rows.length;
      renderList();
      reveal();
    } else if (e.key === 'Enter') {
      if (sel >= 0 && rows[sel]) {
        pick(rows[sel]);
        return;
      }
      if (quickText() && chosenList().length) {
        clearSelection();
        return;
      }
      finish();
    } else if (e.key === 'Escape') finish();
  });
  $('q').addEventListener('focus', () => {
    if (quickText()) showQuick();
    else runSearch();
  });
  $('q').addEventListener('blur', () => {
    saveQuery();
    closeList();
  });
  $('list').addEventListener('mousedown', (e) => e.preventDefault());
  $('qx').addEventListener('mousedown', (e) => {
    e.preventDefault();
    clearSelection();
  });

  $('region').addEventListener('change', async () => {
    if (!state) return;
    const r = +$('region').value;
    state.region = r;
    setUrl(await safe(api().set_region(r)), true);
    done();
  });

  function afterFound(r) {
    $('nick').value = r.name;
    if (state) {
      state.nick = r.name;
      state.region = r.region;
    }
    if (r.region) $('region').value = r.region;
    const name = r.name;
    if (r.player === 'ok')
      msg(
        r.region_changed
          ? T('Found: {name} — in {region}, switching region', { name, region: r.region_name })
          : T('Found: {name}', { name }),
        r.region_changed ? MSG_LONG : MSG_SHORT,
      );
    else if (r.player === 'error')
      msg(T('Found: {name}, map not moved — {message}', { name, message: r.message }), MSG_LONG);
    else if (r.player === 'inside')
      msg(T('Found: {name} — inside a building or dungeon, map not moved', { name }), MSG_LONG);
    else msg(T('Found: {name} — offline now, map not moved', { name }), MSG_LONG);
    setUrl(r, !r.moved);
    if (window.__mm.loadHere) window.__mm.loadHere();
    closeMenu();
    done();
  }
  let finding = false;
  async function withFinding(fn) {
    if (finding || !state) return;
    finding = true;
    $('find').disabled = true;
    try {
      await fn();
    } finally {
      finding = false;
      $('find').disabled = false;
    }
  }
  function showPlayers(opts) {
    const p = $('players');
    p.innerHTML = '';
    opts.forEach((o) => {
      const d = document.createElement('div');
      d.textContent = o.name;
      d.onmousedown = (e) => {
        e.preventDefault();
        p.hidden = true;
        $('nick').value = o.name;
        withFinding(async () => {
          msg(T('Searching for {name}…', { name: o.name }));
          const r = await safe(api().choose_player(o.id, o.name));
          if (r && r.status === 'ok') afterFound(r);
          else if (r && r.error) msg(r.error, MSG_LONG);
          else if (r) msg('');
        });
      };
      p.appendChild(d);
    });
    p.hidden = !opts.length;
  }
  const findNick = () =>
    withFinding(async () => {
      showPlayers([]);
      const n = $('nick').value.trim();
      if (!n) {
        msg(T('Enter a nickname'));
        return;
      }
      msg(T('Searching…'));
      const r = await safe(api().find_player(n));
      if (!r) return;
      if (r.status === 'ok') afterFound(r);
      else if (r.status === 'many') {
        msg(T('Several found — pick a nickname from the list'));
        showPlayers(r.options);
      } else if (r.status === 'none') msg(T('Player “{name}” not found', { name: n }), MSG_LONG);
      else if (r.status === 'busy') msg('');
      else msg(r.message || T('Search failed'), MSG_LONG);
    });
  $('find').onclick = findNick;
  $('nick').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.repeat) findNick();
    else if (e.key === 'Escape') {
      $('players').hidden = true;
      done();
    }
  });
  $('nick').addEventListener('blur', () => {
    $('players').hidden = true;
  });

  $('follow').onclick = async () => {
    if (!state) return;
    const on = !state.follow;
    const r = await safe(api().set_follow(on));
    if (!r) return;
    if (r.error) {
      msg(r.error);
      return;
    }
    state.follow = on;
    $('follow').classList.toggle('on', on);
    msg('');
    const f = window.__mm.applyFollow;
    if (f) f(r, on);
    else setUrl(r, true);
  };
  const regionName = (id) => (((state && state.regions) || []).find((x) => x[0] === id) || [0, '?'])[1];
  let resetting = false;
  // Reset also closes what the map opened inside the small window: the layers panel by its own button, the
  // selected point's card by an Escape keydown sent to the page (the map listens for it; this is a page
  // event, not system input). bitcraftmap: Leaflet closes the popup, the panel has its own close button.
  function closeInner() {
    const S = window.__MM_SEL || {};
    if (BCM) {
      const m = lf();
      if (m) {
        try {
          m.closePopup();
        } catch (e) {}
      }
      const b = S.bcmClosePanel && document.querySelector(S.bcmClosePanel);
      if (b) b.click();
      if (window.__mm.bcmDismissDetail) window.__mm.bcmDismissDetail();
      return;
    }
    const close = S.closePanel && document.querySelector(S.closePanel);
    if (close) close.click();
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', bubbles: true }));
  }
  $('reset').onclick = async () => {
    if (!state || resetting) return;
    closeInner();
    resetting = true;
    $('reset').disabled = true;
    try {
      msg(state.nick ? T('Searching for {name}…', { name: state.nick }) : '');
      const r = await safe(api().reset_view());
      if (!r) return;
      if (r.player === 'offline') msg(T('Player is offline — showing the home point'), MSG_LONG);
      else if (r.player === 'error') msg(T('Showing the home point — {message}', { message: r.message }), MSG_LONG);
      else if (r.player === 'inside')
        msg(T('Character is inside a building or dungeon — showing the home point'), MSG_LONG);
      else if (r.player === 'ok' && r.player_region && r.player_region !== r.region)
        msg(
          T('Player is in {region} — resource nodes are shown for {shown}', {
            region: r.player_region_name,
            shown: regionName(r.region),
          }),
          MSG_LONG,
        );
      else msg('');
      setUrl(r, false);
    } finally {
      resetting = false;
      $('reset').disabled = false;
    }
  };
  let switching = false;
  const curSite = BCM ? 'bitcraftmap' : 'bitjita';
  async function switchSite(next) {
    if (!state || switching || next === curSite) return;
    switching = true;
    menu.querySelectorAll('[data-site]').forEach((b) => {
      b.disabled = true;
    });
    try {
      const v = currentView();
      if (v) await safe(api().report_view(v));
      const r = await safe(api().set_site(next));
      if (r) setUrl(r, false);
    } finally {
      switching = false;
      menu.querySelectorAll('[data-site]').forEach((b) => {
        b.disabled = false;
      });
    }
  }
  menu.querySelectorAll('[data-site]').forEach((b) => {
    b.classList.toggle('on', b.dataset.site === curSite);
    b.onclick = () => switchSite(b.dataset.site);
  });
  function showAuto(on) {
    $('auto').checked = !!on;
    $('auto').title = on
      ? T('Only with the game: the minimap hides when the game is not the active window')
      : T('Always shown');
  }
  $('auto').onchange = async () => {
    if (!state) return;
    const on = await safe(api().set_auto_hide($('auto').checked));
    if (on == null) {
      showAuto(state.auto_hide);
      return;
    }
    state.auto_hide = on;
    showAuto(on);
    msg(
      on ? T('The minimap will hide when the game is not the active window') : T('The minimap is always shown'),
      4000,
    );
  };

  // Empire territories: one app setting for both sites; it wins over the site's own layer panel. bitjita: the
  // early script camhook.js puts the rule into localStorage "bitjita-map:v1" -> layers before the map starts;
  // setUrl carries l= over with the same rule; a toggle rebuilds l= in the current hash (the map applies
  // layers on hashchange, no reload). bitcraftmap: lfhook.js keeps "Territories" in activeLayers in line with
  // the setting at every load; a toggle edits activeLayers and reloads (the site has no live switch).
  // The early scripts only know the value from the program start, so the current one goes to this tab's
  // sessionStorage "mm-empires" for the next load, and a load that applied another value is corrected here.
  const EMP_SS = 'mm-empires',
    BJ_KEY = 'bitjita-map:v1';
  function empiresOn() {
    if (state && typeof state.show_empires === 'boolean') return state.show_empires;
    const p = window.__MM_BJ_PREFS,
      b = window.__MM_BCM_PREFS;
    return BCM
      ? !!(b && Array.isArray(b.layers) && b.layers.includes('Territories'))
      : !!(p && p.show_empires === true);
  }
  function rememberEmpires(on) {
    try {
      sessionStorage.setItem(EMP_SS, on ? '1' : '0');
      return sessionStorage.getItem(EMP_SS) === (on ? '1' : '0');
    } catch (e) {
      return false;
    }
  }
  function hashLayers(h) {
    const p = String(h || '')
      .replace(/^#/, '')
      .split('&')
      .find((x) => x.startsWith('l='));
    if (!p) return '';
    try {
      return decodeURIComponent(p.slice(2));
    } catch (e) {
      return p.slice(2);
    }
  }
  // Where setUrl takes l= from: the current address; while the address has no l= yet (the site adds it a
  // moment after load), the layers the site keeps in its storage, so that they are not lost. Read only.
  function layerSrc() {
    if (/(^|[#&])l=/.test(location.hash)) return location.hash;
    let stored = null;
    try {
      const o = JSON.parse(localStorage.getItem(BJ_KEY));
      if (o && typeof o.layers === 'string') stored = o.layers;
    } catch (e) {}
    return stored ? 'l=' + stored : '';
  }
  // bitcraftmap: cap on the corrective reload. Before initEmpires reloads the page it leaves the mark
  // "mm-empires-fix" ("1" / "0", the value being applied) in this tab's sessionStorage. A load that still
  // differs with the mark in place is not reloaded again (measured: after the corrective reload the layer state
  // may still differ from the checkbox; the cause is not established): one journal
  // line instead. The mark is dropped when the page agrees with the setting, when the site's list cannot be
  // read (nothing to compare with) or when the user flips the box.
  const EMP_FIX = 'mm-empires-fix';
  function fixMark() {
    try {
      return sessionStorage.getItem(EMP_FIX);
    } catch (e) {
      return null;
    }
  }
  function dropFix() {
    try {
      sessionStorage.removeItem(EMP_FIX);
    } catch (e) {}
  }
  function markFix(on) {
    const v = on ? '1' : '0';
    try {
      sessionStorage.setItem(EMP_FIX, v);
      return sessionStorage.getItem(EMP_FIX) === v;
    } catch (e) {
      return false;
    }
  }
  // fix - the call is the corrective one from initEmpires (leaves the mark before the reload).
  function applyEmpires(on, fix) {
    const saved = rememberEmpires(on);
    if (BCM) {
      let raw = null,
        list = null;
      try {
        raw = localStorage.getItem('activeLayers');
      } catch (e) {
        return false;
      }
      if (raw === null) {
        const b = window.__MM_BCM_PREFS;
        list = b && Array.isArray(b.layers) ? b.layers : [];
      } else {
        try {
          list = JSON.parse(raw);
        } catch (e) {
          return false;
        }
      }
      const next = core.bcmEmpireLayers(list, on);
      if (!next || JSON.stringify(next) === raw) return false;
      try {
        localStorage.setItem('activeLayers', JSON.stringify(next));
      } catch (e) {
        return false;
      }
      // No reload without a working sessionStorage (the value or the mark was not stored): say so in the journal.
      if (!saved || (fix && !markFix(on))) {
        safe(
          api().log_once(
            'bitcraftmap: sessionStorage is not writable — empire layer switch waits for a restart (no reload)',
          ),
        );
        return false;
      }
      keepMsg();
      location.reload();
      return true;
    }
    let stored = null;
    try {
      let obj = {};
      try {
        const o = JSON.parse(localStorage.getItem(BJ_KEY));
        if (o && typeof o === 'object' && !Array.isArray(o)) obj = o;
      } catch (e) {}
      obj.layers = core.empireLayers(obj.layers, on);
      stored = obj.layers;
      localStorage.setItem(BJ_KEY, JSON.stringify(obj));
    } catch (e) {}
    if (!core.isMapPage(location)) return false;
    const src = /(^|[#&])l=/.test(location.hash) ? location.hash : stored ? 'l=' + stored : '';
    const h = core.withEmpireLayers(location.hash, src, on);
    if ('#' + h !== location.hash) location.replace('#' + h);
    return false;
  }
  function showEmpires(on) {
    $('empires').checked = !!on;
  }
  $('empires').onchange = async () => {
    if (!state) return;
    const r = await safe(api().set_show_empires($('empires').checked));
    if (r !== true && r !== false) {
      showEmpires(state.show_empires);
      if (r && r.error) msg(r.error, MSG_LONG);
      return;
    }
    state.show_empires = r;
    showEmpires(r);
    dropFix();
    applyEmpires(r);
  };
  // Check after load (bitjita): about 2 s after load, with the box unticked, the address must carry l= with
  // "-territory", as the site writes it from its storage. Verified on a good case only (browser, 12.12): a miss
  // is a sign that the site changed its scheme, not proof that the layer is visible.
  const EMP_CHECK_MS = 2000,
    EMP_CHECK_TRIES = 5;
  function checkEmpires(tries) {
    if (BCM || empiresOn() || !core.isMapPage(location)) return;
    if (window.mmSplash && window.mmSplash.visible && tries > 0) {
      setTimeout(() => checkEmpires(tries - 1), EMP_CHECK_MS);
      return;
    }
    if (!hashLayers(location.hash).split(',').includes('-territory'))
      safe(api().log_once('bitjita: empire layer switch did not apply'));
  }
  function initEmpires() {
    const on = empiresOn();
    showEmpires(on);
    if (typeof state.show_empires !== 'boolean') return;
    let applied = window.__mmEmpires;
    if (BCM) {
      try {
        const l = JSON.parse(localStorage.getItem('activeLayers'));
        applied = Array.isArray(l) ? l.includes('Territories') : undefined;
      } catch (e) {
        applied = undefined;
      }
    }
    if (applied === on || (BCM && applied === undefined)) {
      rememberEmpires(on);
      dropFix();
    } else if (BCM && fixMark() === (on ? '1' : '0')) {
      rememberEmpires(on);
      safe(
        api().log_once(
          'bitcraftmap: empire layer switch did not hold after a reload (the layer state still differs from the checkbox; no more reloads)',
        ),
      );
    } else if (applyEmpires(on, true)) return;
    setTimeout(() => checkEmpires(EMP_CHECK_TRIES), EMP_CHECK_MS);
  }
  function showUnpack(on) {
    $('unpack').checked = on !== false;
  }
  $('unpack').onchange = async () => {
    if (!state) return;
    const r = await safe(api().set_calc_hide_unpack($('unpack').checked));
    if (r !== true && r !== false) {
      showUnpack(state.calc_hide_unpack);
      if (r && r.error) msg(r.error, MSG_LONG);
      return;
    }
    state.calc_hide_unpack = r;
    showUnpack(r);
  };
  // Recipe tree settings of the calculator: the app accepts only the three order names / a boolean and answers with
  // the written value; the open calculator picks it up by itself. A missing field (older app) - the defaults.
  const USES_ORDERS = ['orders', 'name', 'level'];
  function showTreePrefs(order, mine) {
    $('uses-order').value = USES_ORDERS.includes(order) ? order : 'orders';
    $('mine-first').checked = mine !== false;
  }
  $('uses-order').onchange = async () => {
    if (!state) return;
    const r = await safe(api().set_calc_uses_order($('uses-order').value));
    if (!USES_ORDERS.includes(r)) {
      showTreePrefs(state.calc_uses_order, state.calc_mine_first);
      if (r && r.error) msg(r.error, MSG_LONG);
      return;
    }
    state.calc_uses_order = r;
    showTreePrefs(r, state.calc_mine_first);
  };
  // "My region" of the calculator: 0 means not set yet, shown as a dash option.
  function showCalcRegion(region) {
    const sel = $('calc-region'),
      ids = (state.regions || []).map((x) => x[0]);
    sel.textContent = '';
    if (!ids.includes(region)) {
      const o = document.createElement('option');
      o.value = 0;
      o.textContent = '—';
      sel.appendChild(o);
      region = 0;
    }
    (state.regions || []).forEach(([id, name]) => {
      const o = document.createElement('option');
      o.value = id;
      o.textContent = name;
      sel.appendChild(o);
    });
    sel.value = region;
  }
  $('calc-region').onchange = async () => {
    const want = +$('calc-region').value;
    if (!want) return;
    const r = await safe(api().set_calc_region(want));
    if (typeof r !== 'number') {
      showCalcRegion(state.calc_region);
      if (r && r.error) msg(r.error, MSG_LONG);
      return;
    }
    state.calc_region = r;
    showCalcRegion(r);
  };
  $('mine-first').onchange = async () => {
    if (!state) return;
    const r = await safe(api().set_calc_mine_first($('mine-first').checked));
    if (r !== true && r !== false) {
      showTreePrefs(state.calc_uses_order, state.calc_mine_first);
      if (r && r.error) msg(r.error, MSG_LONG);
      return;
    }
    state.calc_mine_first = r;
    showTreePrefs(state.calc_uses_order, r);
  };
  for (const [code, name] of I18N.langs()) {
    const o = document.createElement('option');
    o.value = code;
    o.textContent = name;
    $('lang').append(o);
  }
  $('lang').value = I18N.lang();
  $('lang').onchange = async () => {
    const r = await safe(api().set_lang($('lang').value));
    if (!(r && r.restart)) {
      $('lang').value = (r && r.lang) || I18N.lang();
      if (r && r.error) msg(r.error, MSG_LONG);
    }
  };
  // "Update names": in-game names of the selected language are downloaded from the studio's repository
  // (names.py). The program answers {result: 'same'|'updated', date}, {own: true, date} when the file in
  // the reference is the user's own (a second click within ASK_MS replaces it), or {error}.
  const ASK_MS = 10000;
  const dateText = (d) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(d || '');
    return !m ? '' : I18N.lang() === 'ru' ? `${m[3]}.${m[2]}.${m[1]}` : d;
  };
  let namesAsk = false,
    namesAskTimer = null,
    namesBusy = false;
  function namesTitle(date) {
    $('names').title = date
      ? T('Update game names (downloaded version: {date})', { date: dateText(date) })
      : T('Download game names for this language');
  }
  function namesAsking(on) {
    namesAsk = on;
    clearTimeout(namesAskTimer);
    namesAskTimer = null;
    $('names').classList[on ? 'add' : 'remove']('mm-ask');
  }
  function showNames(n) {
    $('names').hidden = !n;
    if (n) namesTitle(n.date);
  }
  // Progress of the names download: the button's icon spins while a request is running and the line
  // under the language list says what is going on; the same text goes to the message line.
  let noteTimer = null;
  function namesNote(t, ttl) {
    clearTimeout(noteTimer);
    noteTimer = null;
    $('names-note').textContent = t || '';
    $('names-note').hidden = !t;
    if (t && ttl) noteTimer = setTimeout(() => namesNote(''), ttl);
  }
  const namesSpin = (on) => $('names').classList[on ? 'add' : 'remove']('mm-busy');
  const namesSay = (t, ttl) => {
    msg(t, ttl);
    namesNote(t, ttl);
  };
  // the download the program starts by itself when the language has no names file: 'loading', then the outcome
  window.namesAuto = (a) => {
    if (a === 'loading') {
      namesSpin(true);
      namesSay(T('Downloading game names…'));
      return;
    }
    namesSpin(false);
    if (!a) return;
    if (a.error) {
      namesSay(String(a.error), MSG_LONG);
      return;
    }
    namesTitle(a.date);
    namesSay(T('Game names downloaded, version of {date}', { date: dateText(a.date) }), MSG_LONG);
  };
  $('names').hidden = I18N.lang() === 'en';
  $('names').onclick = async () => {
    if (namesBusy) return;
    const replace = namesAsk;
    namesAsking(false);
    namesBusy = true;
    $('names').disabled = true;
    let r;
    namesSpin(true);
    namesNote(T('Checking game names…'));
    try {
      r = await safe(api().update_names(replace));
    } finally {
      namesBusy = false;
      $('names').disabled = false;
      namesSpin(false);
    }
    if (!r) {
      namesNote('');
      return;
    }
    if (r.error) {
      namesSay(r.error, MSG_LONG);
      return;
    }
    const date = dateText(r.date);
    if (r.own) {
      namesAsking(true);
      namesAskTimer = setTimeout(() => namesAsking(false), ASK_MS);
      namesSay(
        T(
          "Your own names file is in the reference. Press again to replace it with the studio's file (version of {date})",
          { date },
        ),
        ASK_MS,
      );
      return;
    }
    if (r.result === 'updated') namesTitle(r.date);
    namesSay(
      r.result === 'updated'
        ? T('Names updated, version of {date}', { date })
        : T('Your names are up to date, version of {date}', { date }),
      MSG_LONG,
    );
  };
  const ALPHAS = [100, 85, 70, 55];
  function showAlpha(a) {
    menu.querySelectorAll('[data-alpha]').forEach((b) => b.classList.toggle('on', +b.dataset.alpha === a));
  }
  ALPHAS.forEach((a) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.dataset.alpha = a;
    b.textContent = a;
    b.title = T('Window opacity: {a}%', { a });
    b.onclick = async () => {
      const r = await safe(api().set_alpha(a));
      if (r == null) return;
      if (r.error) {
        msg(r.error, MSG_LONG);
        return;
      }
      if (state) state.alpha = r;
      showAlpha(r);
    };
    $('alphas').appendChild(b);
  });

  $('home-set').onclick = async () => {
    if (!state) return;
    const v = currentView();
    if (!v) {
      msg(T('The map is not ready yet — view unknown'), MSG_SHORT);
      return;
    }
    const r = await safe(api().set_home(v));
    if (!r) return;
    if (r.error || !Array.isArray(r.home)) {
      msg(r.error || T('Home point not saved'), MSG_LONG);
      return;
    }
    state.home = r.home;
    msg(T('Home point: N {n}, E {e}', { n: r.home[0], e: r.home[1] }), MSG_SHORT);
  };
  const myMarkets = () => (state && Array.isArray(state.my_markets) ? state.my_markets : []);
  function showMarkets() {
    menu
      .querySelectorAll('[data-market]')
      .forEach((b) => b.classList.toggle('on', myMarkets().includes(+b.dataset.market)));
  }
  let marketsBusy = false;
  async function toggleMarket(id) {
    if (!state || marketsBusy) return;
    marketsBusy = true;
    try {
      const cur = myMarkets();
      const r = await safe(api().set_my_markets(cur.includes(id) ? cur.filter((x) => x !== id) : cur.concat(id)));
      if (!r) return;
      if (r.error || !Array.isArray(r.my_markets)) {
        msg(r.error || T('My markets not saved'), MSG_LONG);
        return;
      }
      state.my_markets = r.my_markets;
      showMarkets();
    } finally {
      marketsBusy = false;
    }
  }

  function placeNotes() {
    const open = !menu.hidden ? menu : null;
    notes.style.top = open ? Math.ceil(open.getBoundingClientRect().bottom + 2) + 'px' : '';
  }
  window.addEventListener('resize', placeNotes);
  function resetRow(ask) {
    const row = menu.querySelector('#mm-resetrow');
    if (!row) return;
    row.textContent = '';
    if (!ask) {
      const b = el('button', null, T('Reset everything to defaults'));
      b.id = 'mm-reset-all';
      b.type = 'button';
      b.onclick = () => resetRow(true);
      row.append(b);
      return;
    }
    const t = el(
      'span',
      'mm-ask',
      T(
        'Are you sure? Nickname, window position, home, markets and all settings will be reset, and the app will restart.',
      ),
    );
    const yes = el('button', null, T('Yes')),
      no = el('button', null, T('No'));
    yes.type = no.type = 'button';
    yes.onclick = () => {
      yes.disabled = no.disabled = true;
      showGroups([]);
      Promise.resolve(safe(api().reset_all())).then(
        () => resetRow(false),
        () => resetRow(false),
      );
    };
    no.onclick = () => resetRow(false);
    row.append(t, yes, no);
  }
  // Collapsible groups: a click on a group header collapses or expands it at once and sends the whole list of
  // collapsed groups to the app; a refusal or a bridge failure puts the groups back as they were. One call at a time.
  const GROUPS = [
    ['player', 'Player'],
    ['map', 'Map'],
    ['window', 'Window'],
    ['calc', 'Calculator'],
  ];
  const closedOf = (v) => (Array.isArray(v) ? GROUPS.map((g) => g[0]).filter((n) => v.includes(n)) : []);
  let menuClosed = [],
    groupsBusy = false,
    groupsTouched = false;
  function showGroups(closed) {
    menuClosed = closedOf(closed);
    for (const [name, title] of GROUPS) {
      const open = !menuClosed.includes(name),
        h = $('grp-' + name);
      h.textContent = (open ? '▾ ' : '▸ ') + T(title);
      h.ariaExpanded = String(open);
      $('gb-' + name).hidden = !open;
    }
  }
  async function toggleGroup(name) {
    if (groupsBusy) return;
    groupsBusy = true;
    groupsTouched = true;
    const prev = menuClosed.slice();
    try {
      showGroups(prev.includes(name) ? prev.filter((n) => n !== name) : prev.concat(name));
      const r = await safe(api().set_menu_closed(menuClosed));
      if (!Array.isArray(r)) {
        showGroups(prev);
        if (r && r.error) msg(r.error, MSG_LONG);
        return;
      }
      showGroups(r);
      if (state) state.menu_closed = menuClosed.slice();
    } finally {
      groupsBusy = false;
    }
  }
  for (const [name] of GROUPS) $('grp-' + name).onclick = () => toggleGroup(name);
  showGroups([]);
  function closeMenu() {
    resetRow(false);
    menu.hidden = true;
    $('gear').classList.remove('on');
    $('players').hidden = true;
    placeNotes();
  }
  $('menu-x').onclick = closeMenu;
  $('gear').onclick = () => {
    if (!menu.hidden) {
      closeMenu();
      return;
    }
    menu.hidden = false;
    $('gear').classList.add('on');
    placeNotes();
    if (state && !state.calc_region)
      safe(api().state()).then((s) => {
        if (s && s.calc_region) {
          state.calc_region = s.calc_region;
          showCalcRegion(s.calc_region);
        }
      });
  };
  document.addEventListener(
    'pointerdown',
    (e) => {
      if (menu.hidden || menu.contains(e.target) || $('gear').contains(e.target)) return;
      closeMenu();
    },
    true,
  );
  window.addEventListener(
    'keydown',
    (e) => {
      if (e.key !== 'Escape') return;
      if (!menu.hidden) closeMenu();
    },
    true,
  );

  const fmtN = core.fmtNum;
  const el = (tag, cls, text) => {
    const d = document.createElement(tag);
    if (cls) d.className = cls;
    if (text != null) d.textContent = text;
    return d;
  };
  resetRow(false);

  // The xp call is local (no network), so it is polled every second.
  const XP_POLL_MS = 1000;
  // Under 10 minutes the time left shows seconds too ("7 min 40 s", under a minute "40 s"); from 10 minutes on,
  // whole minutes or hours and minutes as before.
  const fmtEta = (sec) => {
    if (sec < 600) {
      const s = Math.max(0, Math.round(sec));
      return s < 60 ? T('{s} s', { s }) : T('{m} min {s} s', { m: Math.floor(s / 60), s: s % 60 });
    }
    const m = Math.max(1, Math.round(sec / 60));
    return m < 60 ? T('{m} min', { m }) : T('{h} h {m} min', { h: Math.floor(m / 60), m: m % 60 });
  };
  function showXp(x) {
    if (!x) {
      xpLine.hidden = true;
      return;
    }
    const p = { name: x.name, gain: fmtN(x.gain), rate: fmtN(x.per_hour), level: x.level + 1 };
    let t;
    if (x.to_next == null) t = T('{name} +{gain} · {rate}/h', p);
    else if (x.eta_s == null) t = T('{name} +{gain} · {rate}/h · to lvl {level}', p);
    else t = T('{name} +{gain} · {rate}/h · to lvl {level} ≈ {eta}', Object.assign(p, { eta: fmtEta(x.eta_s) }));
    xpLine.textContent = t;
    xpLine.hidden = false;
  }
  let xpBusy = false;
  async function pollXp() {
    if (xpBusy || document.visibilityState !== 'visible') return;
    xpBusy = true;
    try {
      showXp(await api().xp());
    } catch (e) {
      showXp(null);
    } finally {
      xpBusy = false;
    }
  }
  $('calc').onclick = async () => {
    const r = await safe(api().open_calc());
    if (r && r.error) msg(r.error, MSG_SHORT);
  };
  let infoBusy = false;
  $('price-btn').onclick = async () => {
    if (infoBusy) return;
    infoBusy = true;
    let r;
    try {
      r = await safe(api().open_info());
    } finally {
      infoBusy = false;
    }
    if (r && r.error) msg(r.error, MSG_SHORT);
  };
  $('min').onclick = async () => {
    if ($('min').disabled) return;
    const r = await safe(api().hide());
    if (r && r.error) msg(r.error, MSG_LONG);
  };
  $('close').onclick = async () => {
    try {
      await Promise.race([watchColors(), new Promise((r) => setTimeout(r, 1500))]);
    } catch (e) {}
    api().close();
  };

  window.setHotkeyState = (ok) => {
    $('hk').textContent = ok ? '' : HK_TAKEN;
    $('hk').hidden = ok;
    $('min').disabled = !ok;
    $('min').title = ok ? HK_TITLE : HK_TAKEN;
  };
  window.showFatal = (text) => {
    $('fatal').textContent = text || '';
    $('fatal').hidden = !text;
  };

  function watchView() {
    const h = currentView(),
      s = selection();
    const loading = BCM && (!window.mmSplash || window.mmSplash.visible);
    if (!selecting && !loading && !(window.mmBcmTrack && window.mmBcmTrack.busy)) {
      if (lastSel && !s && state && state.selected) {
        state.selected = false;
        state.selected_kind = '';
        state.label = '';
        state.chosen = [];
        renderList();
        safe(api().select(null, null));
      }
      lastSel = s;
    }
    if (!h || !zoomFixed) return;
    if (h === lastReported || Date.now() - lastSent < VIEW_REPORT_MS) return;
    lastReported = h;
    lastSent = Date.now();
    safe(api().report_view(h));
  }
  window.addEventListener('hashchange', watchView);
  setInterval(watchView, VIEW_REPORT_MS);

  let sentLayers = null;
  function watchLayers() {
    if (!BCM) return;
    let raw, base;
    try {
      raw = localStorage.getItem('activeLayers');
      base = localStorage.getItem('activeBaseLayer') || '';
    } catch (e) {
      return;
    }
    if (raw === null) return;
    const key = raw + '|' + base;
    if (key === sentLayers) return;
    let layers;
    try {
      layers = JSON.parse(raw);
    } catch (e) {
      return;
    }
    if (!Array.isArray(layers)) return;
    sentLayers = key;
    safe(
      api().save_bcm_layers(
        layers.filter((x) => typeof x === 'string'),
        base === 'game' || base === 'terrain' ? base : '',
      ),
    );
  }
  if (BCM) setInterval(watchLayers, LAYERS_WATCH_MS);

  let sentColors = null;
  async function watchColors() {
    if (BCM) return;
    let colors;
    try {
      colors = (JSON.parse(localStorage.getItem('bitjita-map:v1')) || {}).plotColors;
    } catch (e) {
      return;
    }
    if (!colors || typeof colors !== 'object' || Array.isArray(colors)) return;
    const key = JSON.stringify(colors);
    if (key === sentColors) return;
    sentColors = key;
    await safe(api().save_bj_colors(colors));
  }
  if (!BCM) {
    setInterval(watchColors, 5000);
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'hidden') watchColors();
    });
    window.addEventListener('pagehide', watchColors);
  }

  // bitcraftmap zoom fix after load. The site flies to the address view, but with follow on every player
  // position re-centers the map at the current zoom, so the zoom can get stuck halfway (observed). When the
  // zoom has not changed for two checks in a row, the address zoom is set once; until then the view is not
  // reported to the app. If the user touches the map first, nothing is overridden.
  let zoomFixed = !BCM;
  (function fixZoom() {
    if (!BCM) return;
    const want = core.bcmViewOf(location.href),
      t0 = Date.now();
    if (!want) {
      zoomFixed = true;
      return;
    }
    const touched = () => {
      zoomFixed = true;
    };
    for (const ev of ['wheel', 'pointerdown', 'keydown'])
      window.addEventListener(
        ev,
        (e) => {
          if (e.isTrusted) touched();
        },
        { capture: true, once: true },
      );
    let last = null,
      still = 0;
    const timer = setInterval(() => {
      const m = lf();
      if (zoomFixed || Date.now() - t0 > ZOOM_FIX_MAX_MS) {
        zoomFixed = true;
        clearInterval(timer);
        return;
      }
      if (!m || !window.mmSplash || window.mmSplash.visible) return;
      let z;
      try {
        z = m.getZoom();
      } catch (e) {
        return;
      }
      still = z === last ? still + 1 : 0;
      last = z;
      if (still < 2) return;
      try {
        if (Math.abs(z - want.zoom) > 0.05) m.setZoom(want.zoom, { animate: false });
      } catch (e) {}
      zoomFixed = true;
      clearInterval(timer);
    }, ZOOM_FIX_TICK_MS);
  })();

  (function () {
    let start = null,
      last = 0;
    const stop = () => {
      start = null;
    };
    grip.style.display = 'block';
    grip.addEventListener('pointerdown', async (e) => {
      e.preventDefault();
      grip.setPointerCapture(e.pointerId);
      start = { x: e.screenX, y: e.screenY, size: null };
      const cur = start;
      const size = await safe(api().window_size());
      if (start === cur && size) cur.size = size;
    });
    grip.addEventListener('pointermove', (e) => {
      if (!start) return;
      if (e.buttons === 0) {
        stop();
        return;
      }
      if (!start.size) return;
      const n = Date.now();
      if (n - last < GRIP_MS) return;
      last = n;
      safe(api().resize_to(start.size[0] + e.screenX - start.x, start.size[1] + e.screenY - start.y));
    });
    grip.addEventListener('pointerup', stop);
    grip.addEventListener('pointercancel', stop);
    grip.addEventListener('lostpointercapture', stop);
  })();

  window.__mm = {
    api,
    safe,
    msg,
    $,
    setUrl,
    applyFollow: null,
    bcmDismissDetail: null,
    lf,
    bcm: BCM,
    get state() {
      return state;
    },
    loadHere: null,
    el,
    closeMenu,
    placeNotes,
    zeroTick,
  };

  async function init() {
    state = await safe(api().state());
    if (!state) return;
    rememberTrack(state.track);
    zeroRegions = core.regionKey(state.url);
    state.regions.forEach(([id, name]) => {
      const o = document.createElement('option');
      o.value = id;
      o.textContent = name;
      $('region').appendChild(o);
    });
    $('region').value = state.region;
    $('nick').value = state.nick;
    state.regions.forEach(([id, name]) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.dataset.market = id;
      b.textContent = name;
      b.onclick = () => toggleMarket(id);
      $('markets').appendChild(b);
    });
    showMarkets();
    $('follow').classList.toggle('on', state.follow);
    showAlpha(state.alpha);
    showAuto(!!state.auto_hide);
    initEmpires();
    showUnpack(state.calc_hide_unpack);
    showTreePrefs(state.calc_uses_order, state.calc_mine_first);
    showCalcRegion(state.calc_region);
    // A state snapshot asked before the user's click on a group header must not undo that click.
    if (!groupsTouched) showGroups(state.menu_closed);
    showNames(state.names);
    if (state.names && state.names.auto) window.namesAuto(state.names.auto);
    tier = +state.search_tier || 0;
    $('q').value = state.query || '';
    savedQuery = $('q').value;
    if (state.hotkey_checked) window.setHotkeyState(!!state.hotkey_ok);
    if (state.fatal) window.showFatal(state.fatal);
    renderList();
    restoreMsg();
    pollXp();
    setInterval(pollXp, XP_POLL_MS);
    if (window.__mm.loadHere) window.__mm.loadHere();
  }
  if (window.pywebview && window.pywebview.api && window.pywebview.api.state) init();
  else window.addEventListener('pywebviewready', init, { once: true });
})();
