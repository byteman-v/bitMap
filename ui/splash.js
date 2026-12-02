// Window frame and the loading screen of the minimap; runs in the map page (bitjita, bitcraftmap) and on the
// browser's error page. Installed as early as possible: WebView2 runs it when each document is created; if
// that did not happen, the app injects it after load together with the header (it never installs twice).
(function () {
  if (window.top !== window || window.mmSplash) return;
  if (location.protocol !== 'chrome-error:' && !/(^|\.)(bitjita|bitcraftmap)\.com$/.test(location.hostname)) return;
  const BCM = /(^|\.)bitcraftmap\.com$/.test(location.hostname);

  // Styles are added through CSSOM (adoptedStyleSheets): the page's security policy does not block that.
  if (!window.__mmCssDone && window.__MM_CSS) {
    window.__mmCssDone = true;
    try {
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(window.__MM_CSS);
      document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
    } catch (e) {
      window.__mmCssDone = false;
    }
  }

  const FROM = document.readyState,
    AT = Math.round(performance.now());
  // Stages: 0 page loading, 1 map starting, 2 terrain loading, 3 done. The screen hides when stage 3 holds
  // for READY_TICKS checks. TILES_GRACE_MS: if the terrain tile address ever changes and tiles are no longer
  // recognized, terrain counts as ready 3 s after the canvas appeared. After TIMEOUT an error with buttons.
  const TIMEOUT = 30000;
  const TICK_MS = 100;
  const SLOW_TICK_MS = 1000;
  const READY_TICKS = 2;
  const TILES_GRACE_MS = 3000;
  const FADE_MS = 250;
  const RETRY_WAIT_MS = 3000;
  const T = window.mmI18n.t,
    TH = window.mmI18n.th;
  const STAGES_EN = ['Loading page…', 'Starting map…', 'Loading terrain…', 'Done'];
  const STAGES = STAGES_EN.map((s) => T(s));
  const stageName = (list, n) => list[n].replace('…', '').toLowerCase();
  const MAP = (window.__MM_SEL && window.__MM_SEL.map) || ':root';
  const isMapUrl = (u) => /^https:\/\/(bitjita\.com\/map[?#]|bitcraftmap\.com\/(\?|$))/.test(String(u || ''));
  const onMapPage = () => (BCM ? location.pathname === '/' : location.pathname === '/map');

  let frame = null,
    splash = null,
    fill = null,
    label = null,
    err = null,
    stage = 0;
  let canvasAt = 0,
    okTicks = 0,
    done = false,
    failed = false,
    timer = 0;

  function build() {
    if (window.mmFrame) frame = window.mmFrame.build();
    else {
      frame = document.createElement('div');
      frame.id = 'mm-frame';
    }
    splash = document.createElement('div');
    splash.id = 'mm-splash';
    splash.innerHTML =
      '<div class="mm-sp-box">' +
      '<div class="mm-sp-badge"><svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">' +
      '<path class="mm-sp-b1" d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2z" stroke-width="1.6" stroke-linejoin="round"/>' +
      '<path class="mm-sp-b2" d="M9 4v14M15 6v14" stroke-width="1.3"/><circle class="mm-sp-b3" cx="12" cy="11" r="1.8"/></svg></div>' +
      '<div class="mm-sp-title">' +
      TH('Minimap') +
      '</div>' +
      '<div class="mm-sp-bar"><div class="mm-sp-track"><div class="mm-sp-fill"></div></div></div>' +
      '<div class="mm-sp-label"></div>' +
      '<div class="mm-sp-err" hidden><div class="mm-sp-errtext"></div>' +
      '<button type="button" class="mm-sp-retry">' +
      TH('Reload') +
      '</button><button type="button" class="mm-sp-hide">' +
      TH('Show as is') +
      '</button></div>' +
      '</div>';
    fill = splash.querySelector('.mm-sp-fill');
    label = splash.querySelector('.mm-sp-label');
    err = splash.querySelector('.mm-sp-err');
    splash.querySelector('.mm-sp-retry').onclick = retry;
    splash.querySelector('.mm-sp-hide').onclick = () => hide(true);
    // Appended outside <body>: the bitjita page hydrates its own content, and foreign nodes in body would
    // get in its way.
    document.documentElement.append(frame, splash);
    show();
  }

  function set(n) {
    stage = n;
    fill.style.width = (n / 3) * 100 + '%';
    if (!failed) label.textContent = STAGES[n];
  }
  function show() {
    done = false;
    failed = false;
    okTicks = 0;
    canvasAt = 0;
    splash.hidden = false;
    splash.classList.remove('mm-gone');
    err.hidden = true;
    fill.parentElement.parentElement.hidden = false;
    set(0);
    clearInterval(timer);
    timer = setInterval(tick, TICK_MS);
    tick();
  }
  function hide(byUser) {
    done = true;
    clearInterval(timer);
    splash.classList.add('mm-gone');
    setTimeout(() => {
      if (done) splash.hidden = true;
    }, FADE_MS);
    if (byUser) window.mmSplashHiddenByUser = true;
  }
  function fail(text, logText) {
    failed = true;
    clearInterval(timer);
    timer = location.protocol === 'chrome-error:' ? 0 : setInterval(tick, SLOW_TICK_MS);
    err.hidden = false;
    splash.querySelector('.mm-sp-errtext').textContent = text;
    label.textContent = '';
    fill.parentElement.parentElement.hidden = true;
    const api = window.pywebview && window.pywebview.api;
    if (api && api.log_once) api.log_once('loading screen: ' + (logText || text)).catch(() => {});
  }
  function say(key, stage, stageEn) {
    fail(T(key, { stage }), key.replace('{stage}', stageEn));
  }
  async function retry() {
    const api = window.pywebview && window.pywebview.api;
    if ((location.protocol === 'chrome-error:' || !onMapPage()) && api && api.state) {
      const late = new Promise((r) => setTimeout(() => r(null), RETRY_WAIT_MS));
      try {
        const s = await Promise.race([api.state(), late]);
        if (s && isMapUrl(s.url)) {
          location.href = s.url;
          return;
        }
      } catch (e) {}
    }
    location.reload();
  }

  // bitjita readiness signs: the map's own "Loading terrain..." caption is gone and terrain tiles from
  // mapdata.bitjita.com have been fetched.
  function terrainLoading(root) {
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) if (/^\s*Loading terrain/i.test(n.data)) return true;
    return false;
  }
  const tilesFetched = () =>
    performance.getEntriesByType('resource').some((r) => /\/\/mapdata\.bitjita\.com\/v\d+\/l\d+\//.test(r.name));

  function tick() {
    if (done) return;
    if (location.protocol === 'chrome-error:') {
      if (!failed) say('No connection to the map site — the page did not open.');
      return;
    }
    let n = document.readyState === 'complete' ? 1 : 0;
    if (BCM) n = Math.max(n, bcmStage());
    else {
      const root = document.querySelector(MAP) || document.body,
        c = root && root.querySelector('canvas');
      if (c && c.width > 0 && c.height > 0) {
        n = 2;
        if (!canvasAt) canvasAt = performance.now();
        if (!terrainLoading(root) && (tilesFetched() || performance.now() - canvasAt > TILES_GRACE_MS)) n = 3;
      }
    }
    okTicks = n === 3 ? okTicks + 1 : 0;
    if (n !== stage) set(n);
    if (okTicks >= READY_TICKS) {
      hide(false);
      return;
    }
    if (!failed && performance.now() > TIMEOUT) {
      if (!onMapPage()) say('The page that opened is not the map.');
      else say('The map did not load in 30 s (stage: {stage}).', stageName(STAGES, n), stageName(STAGES_EN, n));
    }
  }

  function bcmStage() {
    const m = typeof window.mmLeaflet === 'function' && window.mmLeaflet();
    if (!m) return 0;
    if (!canvasAt) canvasAt = performance.now();
    const S = window.__MM_SEL || {};
    return (S.bcmTileLoaded && document.querySelector(S.bcmTileLoaded)) || performance.now() - canvasAt > TILES_GRACE_MS
      ? 3
      : 2;
  }

  window.mmSplash = {
    get stage() {
      return stage;
    },
    get visible() {
      return !!splash && !splash.hidden && !done;
    },
    get failed() {
      return failed;
    },
    show,
    hide,
    fail,
    from: FROM,
    at: AT,
  };
  if (document.documentElement) build();
  else
    new MutationObserver((m, o) => {
      if (document.documentElement) {
        o.disconnect();
        build();
      }
    }).observe(document, { childList: true });
})();
