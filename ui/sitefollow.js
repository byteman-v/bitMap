// "Follow the character" switched with the map site's own controls, without a page reload; runs in the map
// page. bitcraftmap: the button in the player marker's popup; bitjita: the switch in the layers panel.
// If that fails, the caller falls back to loading the page with the address from the app.
(function () {
  const mm = window.__mm,
    core = window.mmCore;
  if (!mm || !core || mm.applyFollow) return;
  const { api, safe, setUrl, lf } = mm,
    BCM = mm.bcm;
  const QUIET_MS = 300;
  // bitcraftmap: the popup is opened by the map's event (marker.fire('click')), not by a DOM click on the
  // marker: Leaflet suppresses clicks while the map is being dragged, and dragging is exactly when follow is
  // switched off. The popup is hidden meanwhile (class mm-quiet). Several player markers - the nearest.
  function bcmSiteFollow(on) {
    const m = lf(),
      S = window.__MM_SEL || {},
      root = document.documentElement;
    const fail = (why) => {
      safe(api().log_once('bitcraftmap: 👁 via the site button failed — ' + why + ' (loading the page)'));
      return false;
    };
    if (!m || !S.bcmPlayerClass || !S.bcmFollowBtn) return fail('no map');
    const marks = [];
    m.eachLayer((l) => {
      try {
        const e = l.getElement && l.getElement();
        if (e && e.classList.contains(S.bcmPlayerClass)) marks.push(l);
      } catch (err) {}
    });
    if (!marks.length) return fail('no player marker');
    let mk = marks[0];
    if (marks.length > 1) {
      const t = window.mmTrail && window.mmTrail(),
        pts = t && ((t.trail.points || []).length ? t.trail.points : t.here.points || []);
      if (!pts || !pts.length) return fail('player markers: ' + marks.length);
      const [gx, gz] = pts[pts.length - 1],
        d = (l) => {
          const p = l.getLatLng();
          return Math.hypot(p.lng - gx, p.lat - gz);
        };
      mk = marks.reduce((a, b) => (d(b) < d(a) ? b : a));
    }
    const pop = mk.getPopup && mk.getPopup();
    if (!pop) return fail('the marker has no popup');
    root.classList.add('mm-quiet');
    try {
      mk.fire('click', { latlng: mk.getLatLng() });
      if (!m.hasLayer(pop)) mk.fire('click', { latlng: mk.getLatLng() });
      const el = pop.getElement && pop.getElement(),
        b = el && el.querySelector(S.bcmFollowBtn);
      if (!b) {
        m.closePopup();
        return fail('no follow button in the popup');
      }
      if (/stop/i.test(b.textContent || '') !== on) b.click();
      else m.closePopup();
      return true;
    } catch (e) {
      try {
        m.closePopup();
      } catch (err) {}
      return fail('error ' + ((e && e.message) || e));
    } finally {
      bcmDismissDetail();
      setTimeout(() => {
        bcmDismissDetail();
        root.classList.remove('mm-quiet');
      }, QUIET_MS);
    }
  }
  function bcmDismissDetail() {
    const S = window.__MM_SEL || {},
      b = S.bcmDetailDismiss && document.querySelector(S.bcmDetailDismiss);
    if (b) {
      try {
        b.click();
      } catch (e) {}
    }
  }
  function bcmSyncUrl(url) {
    const m = lf();
    try {
      if (m) {
        const c = m.getCenter();
        url = core.bcmWithView(url, c.lat / 3, c.lng / 3, m.getZoom());
      }
      history.replaceState(history.state, '', url);
    } catch (e) {}
  }
  // bitjita: the "keep the camera on the player" switch is in the DOM only while the layers panel is open
  // and the player is in the tracked list. The panel is opened briefly (hidden by class mm-bjquiet), then
  // closed and the scroll restored, because opening the panel scrolls the map container.
  const sleep = (ms) => new Promise((res) => setTimeout(res, ms));
  async function waitFor(fn, ms) {
    for (let t = 0; ; t += 50) {
      const v = fn();
      if (v) return v;
      if (t >= ms) return null;
      await sleep(50);
    }
  }
  let bjBusy = null;
  async function bjSiteFollowRun(on) {
    const S = window.__MM_SEL || {},
      root = document.documentElement;
    if (!S.bjFollowSwitch || !S.layersButton || !S.closePanel) return false;
    const sw = () => document.querySelector(S.bjFollowSwitch);
    if (core.switchOn(sw()) === on) return true;
    const wasOpen = !!document.querySelector(S.closePanel);
    const scrolls = [];
    for (let e = document.querySelector('canvas'); e; e = e.parentElement) scrolls.push([e, e.scrollTop, e.scrollLeft]);
    root.classList.add('mm-bjquiet');
    try {
      if (!wasOpen) {
        const lb = document.querySelector(S.layersButton);
        if (!lb) return false;
        lb.click();
      }
      const el = await waitFor(sw, 1500);
      if (!el) return false;
      if (core.switchOn(el) !== on) el.click();
      return !!(await waitFor(() => core.switchOn(sw()) === on, 1000));
    } catch (e) {
      return false;
    } finally {
      try {
        const cb = !wasOpen && document.querySelector(S.closePanel);
        if (cb) cb.click();
        for (const [e, t, l] of scrolls) {
          e.scrollTop = t;
          e.scrollLeft = l;
        }
      } catch (e) {}
      root.classList.remove('mm-bjquiet');
    }
  }
  async function bjSiteFollow(on) {
    while (bjBusy) {
      try {
        await bjBusy;
      } catch (e) {}
    }
    const p = bjSiteFollowRun(on).catch(() => false);
    bjBusy = p;
    try {
      return await p;
    } finally {
      if (bjBusy === p) bjBusy = null;
    }
  }
  async function applyFollow(r, on) {
    if (!r || r.error) return;
    if (BCM && bcmSiteFollow(on)) {
      bcmSyncUrl(r.url);
      return;
    }
    if (!BCM && (await bjSiteFollow(on))) return;
    setUrl(r, true);
  }
  mm.applyFollow = applyFollow;
  mm.bcmDismissDetail = bcmDismissDetail;
})();
