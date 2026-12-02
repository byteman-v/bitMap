// Reads the bitjita map camera on every frame, for the player trail (trail.js). Runs in the bitjita map page
// as an early script, before the site's scripts. Nothing is sent to the site or changed in its requests:
// the hooks only copy values the page already passes to WebGL. The one thing written is local - the map
// dot colors in the page's own localStorage (see below).
(function () {
  if (typeof window === 'undefined' || window.top !== window || window.__mmCamHook) return;
  if (!/(^|\.)bitjita\.com$/.test(location.hostname)) return;
  window.__mmCamHook = true;
  // The map passes two uniforms to WebGL every frame: uOriginRel = world/2 - camera center and
  // uToClip = 2 * scale / width. The page address is rewritten with a delay, so a trail drawn by it lagged.
  // The grid layer sets uOriginRel without the world/2 term; its shader program is recognized by the
  // uWorldSize uniform and skipped.
  const names = new WeakMap(),
    skip = new WeakSet();
  let ox = NaN,
    oy = NaN,
    cam = null,
    queued = false;

  function note(name, a, b) {
    if (name === 'uOriginRel') {
      ox = a;
      oy = b;
      return;
    }
    if (!Number.isFinite(ox)) return;
    if (cam && cam.ox === ox && cam.oy === oy && cam.kx === a) return;
    cam = { ox, oy, kx: a, at: performance.now() };
    if (!queued && typeof window.__mmOnCam === 'function') {
      queued = true;
      requestAnimationFrame(() => {
        queued = false;
        try {
          window.__mmOnCam();
        } catch (e) {}
      });
    }
  }

  for (const C of [window.WebGL2RenderingContext, window.WebGLRenderingContext]) {
    if (!C || !C.prototype) continue;
    const P = C.prototype,
      gul = P.getUniformLocation,
      u2 = P.uniform2f;
    if (typeof gul !== 'function' || typeof u2 !== 'function') continue;
    P.getUniformLocation = function (prog, name) {
      const loc = gul.apply(this, arguments);
      try {
        if (name === 'uWorldSize' && prog) skip.add(prog);
        if (loc && (name === 'uOriginRel' || name === 'uToClip')) names.set(loc, { name, prog });
      } catch (e) {}
      return loc;
    };
    P.uniform2f = function (loc, a, b) {
      try {
        const t = loc && names.get(loc);
        if (t && !skip.has(t.prog)) note(t.name, a, b);
      } catch (e) {}
      return u2.apply(this, arguments);
    };
  }
  // Map dot colors: colors kept in the app settings are put into the map's own localStorage entry before the
  // map reads it at startup. A color already stored there wins; any error leaves the map untouched.
  try {
    const p = window.__MM_BJ_PREFS,
      ls = window.localStorage,
      KEY = 'bitjita-map:v1';
    if (p && p.colors && typeof p.colors === 'object' && ls) {
      let obj = {};
      try {
        const o = JSON.parse(ls.getItem(KEY));
        if (o && typeof o === 'object' && !Array.isArray(o)) obj = o;
      } catch (e) {}
      const core = window.mmCore;
      const merge =
        core && core.mergePlotColors
          ? core.mergePlotColors
          : (stored, defaults, user) => {
              const good = {};
              const pick = (o) => {
                if (!o || typeof o !== 'object' || Array.isArray(o)) return;
                for (const k of Object.keys(o)) {
                  if (
                    /^(res-node|mob-spawn)\/\d{1,12}$/.test(k) &&
                    typeof o[k] === 'string' &&
                    /^#[0-9a-f]{6}$/.test(o[k].toLowerCase())
                  )
                    good[k] = o[k].toLowerCase();
                }
              };
              pick(defaults);
              pick(stored);
              pick(user);
              return good;
            };
      obj.plotColors = merge(obj.plotColors, p.colors, {});
      ls.setItem(KEY, JSON.stringify(obj));
    }
  } catch (e) {}
  window.mmGlCam = () => cam && { ...cam };

  // Diagnostics only: counts the messages of the map's live WebSocket and when the last one came, to tell
  // whether live data still arrives. The socket is created as usual; messages are not read, changed or sent.
  window.__mmWs = [];
  const WS = window.WebSocket;
  if (typeof WS === 'function') {
    const Hooked = function (url, protocols) {
      const ws = protocols === undefined ? new WS(url) : new WS(url, protocols);
      const rec = {
        url: String(url)
          .replace(/^wss?:\/\//, '')
          .slice(0, 80),
        opened: Math.round(performance.now()),
        msgs: 0,
        last: 0,
        closed: 0,
        code: 0,
      };
      if (window.__mmWs.length < 20) window.__mmWs.push(rec);
      ws.addEventListener('message', () => {
        rec.msgs++;
        rec.last = Math.round(performance.now());
      });
      ws.addEventListener('close', (e) => {
        rec.closed = Math.round(performance.now());
        rec.code = e.code;
      });
      return ws;
    };
    Hooked.prototype = WS.prototype;
    for (const k of ['CONNECTING', 'OPEN', 'CLOSING', 'CLOSED']) Hooked[k] = WS[k];
    window.WebSocket = Hooked;
  }

  window.__mmGlEvents = [];
  for (const type of ['webglcontextlost', 'webglcontextrestored']) {
    document.addEventListener(
      type,
      () => {
        if (window.__mmGlEvents.length < 50)
          window.__mmGlEvents.push([type, Math.round(performance.now()), document.visibilityState]);
      },
      true,
    );
  }
})();
