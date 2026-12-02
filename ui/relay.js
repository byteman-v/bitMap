// Player position from the public game-data mirror relay.bitcraftsync.app; runs in the map page. The app
// itself connects to the mirror (the embedded browser does not let the page reach that domain, observed);
// this file polls the app every 0.2 s while the page is visible and hands new positions to trail.js.
(function () {
  const mm = window.__mm;
  if (!mm || window.mmRelay) return;
  const POLL_MS = 200;
  let snap = { ok: false, gen: 0, pos: null, age: null },
    lastKey = '',
    busy = false;
  const listeners = [];

  async function poll() {
    if (busy || document.visibilityState !== 'visible') return;
    busy = true;
    try {
      const r = await mm.api().relay();
      if (r && typeof r === 'object') {
        snap = r;
        const p = r.ok && r.pos,
          key = p ? r.gen + ':' + p.t + ':' + p.x + ':' + p.z + ':' + p.dx + ':' + p.dz : '';
        if (p && key !== lastKey)
          for (const fn of listeners) {
            try {
              fn(p);
            } catch (e) {}
          }
        lastKey = key;
      }
    } catch (e) {
    } finally {
      busy = false;
    }
  }
  setInterval(poll, POLL_MS);
  // gen is the connection number: a new one means the trail starts over. Without a connection (ok = false)
  // trail.js falls back to its other position sources.
  window.mmRelay = {
    ok: () => !!snap.ok,
    gen: () => snap.gen,
    last: () => (snap.ok ? snap.pos : null),
    on: (fn) => listeners.push(fn),
    state: () => ({ ...snap }),
  };
})();
