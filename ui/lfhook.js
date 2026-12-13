// Captures the Leaflet map object of bitcraftmap.com (for the trail, the saved view and follow); runs in
// the bitcraftmap page as an early script. The site puts Leaflet into window.L but does not expose its map,
// so a setter trap on window.L plus L.Map.addInitHook remembers every map created. Map latitude is the
// game z, longitude is the game x (N = lat / 3, E = lng / 3). On failure mmLeaflet() returns null.
(function () {
  if (typeof window === 'undefined' || window.top !== window || window.__mmLfHook) return;
  if (!/(^|\.)bitcraftmap\.com$/.test(location.hostname)) return;
  window.__mmLfHook = true;
  window.__mmPageErrs = [];
  const noteErr = (t) => {
    if (window.__mmPageErrs.length < 10) window.__mmPageErrs.push(String(t).slice(0, 200));
  };
  try {
    window.addEventListener('error', (e) =>
      noteErr((e.message || e) + ' @' + (e.filename || '').slice(-40) + ':' + e.lineno),
    );
    window.addEventListener('unhandledrejection', (e) =>
      noteErr('rejection: ' + ((e.reason && (e.reason.stack || e.reason.message)) || e.reason)),
    );
  } catch (e) {}
  // The site keeps enabled layers and the base map in localStorage, but the app window starts without saved
  // browser data: on the first open per run values saved by the app are put there; then the site owns them.
  try {
    const p = window.__MM_BCM_PREFS,
      ls = window.localStorage;
    if (p && ls && ls.getItem('activeLayers') === null && Array.isArray(p.layers)) {
      ls.setItem('activeLayers', JSON.stringify(p.layers));
      if (p.base) ls.setItem('activeBaseLayer', p.base);
    }
  } catch (e) {}
  // Empire territories: the app setting wins over the site's layer panel, so at every load the layer
  // "Territories" in activeLayers is brought in line with it. The setting is the startup snapshot (bcm_prefs
  // lists "Territories" only when the box is ticked) unless the header (overlay.js) has put the current value
  // into this tab's sessionStorage "mm-empires" ("1" / "0"). The value applied is left in window.__mmEmpires.
  // The list edit is mmCore.bcmEmpireLayers; the copy below is its fallback (reference and tests: core.js).
  try {
    const p = window.__MM_BCM_PREFS,
      ls = window.localStorage;
    let show = p && Array.isArray(p.layers) ? p.layers.includes('Territories') : null;
    try {
      const v = window.sessionStorage && window.sessionStorage.getItem('mm-empires');
      if (v === '1' || v === '0') show = v === '1';
    } catch (e) {}
    const raw = show !== null && ls ? ls.getItem('activeLayers') : null;
    if (raw !== null) {
      const core = window.mmCore;
      const edit =
        core && core.bcmEmpireLayers
          ? core.bcmEmpireLayers
          : (list, on) => {
              if (!Array.isArray(list)) return null;
              if (on) return list.includes('Territories') ? list.slice() : [...list, 'Territories'];
              return list.filter((x) => x !== 'Territories');
            };
      let list = null;
      try {
        list = JSON.parse(raw);
      } catch (e) {}
      const next = edit(list, show);
      if (next) {
        if (JSON.stringify(next) !== raw) ls.setItem('activeLayers', JSON.stringify(next));
        window.__mmEmpires = show;
      }
    }
  } catch (e) {}
  const maps = [],
    seen = new WeakSet();
  function capture(m) {
    if (!m || seen.has(m)) return;
    seen.add(m);
    maps.push(m);
    if (maps.length > 10) maps.shift();
    try {
      if (typeof window.__mmLfOnMap === 'function') window.__mmLfOnMap(m);
    } catch (e) {}
  }
  // A map created before this script arrived is caught when it first calls one of these prototype methods.
  const TOUCH = ['getSize', 'getCenter', 'getZoom', 'fire'];
  function hook(L) {
    try {
      if (!L || !L.Map || typeof L.Map.addInitHook !== 'function' || L.__mmHooked) return;
      L.__mmHooked = true;
      L.Map.addInitHook(function () {
        capture(this);
      });
      const P = L.Map.prototype;
      for (const name of TOUCH) {
        const orig = P && P[name];
        if (typeof orig !== 'function') continue;
        P[name] = function () {
          capture(this);
          return orig.apply(this, arguments);
        };
      }
    } catch (e) {}
  }
  // The early script may run after the page code (its injection in WebView2 is asynchronous, observed):
  // then L already exists. Leaflet answers a window resize by asking the map size, which captures that map.
  let lib = window.L;
  const late = !!lib;
  try {
    Object.defineProperty(window, 'L', {
      configurable: true,
      enumerable: false,
      get() {
        return lib;
      },
      set(v) {
        lib = v;
        hook(v);
      },
    });
  } catch (e) {}
  if (late) {
    hook(lib);
    window.__mmLfLate = true;
    try {
      window.dispatchEvent(new Event('resize'));
    } catch (e) {}
  }
  window.mmLeaflet = () => {
    for (let i = maps.length - 1; i >= 0; i--) {
      const c = maps[i] && maps[i].getContainer && maps[i].getContainer();
      if (c && c.isConnected) return maps[i];
    }
    return null;
  };
})();
