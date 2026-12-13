// Player trail and player dot drawn over the map; runs in the map page (bitjita and bitcraftmap). Position
// sources, best first: the relay mirror (relay.js, about every 0.2 s, with the point the player walks to);
// on bitcraftmap the site's live player marker; on bitjita with follow on - the map camera, which the site
// keeps on the player; otherwise positions polled by the app. Nothing here acts on the game or site data.
(function () {
  const mm = window.__mm,
    core = window.mmCore;
  if (!mm || !core || window.__mmTrailOn) return;
  window.__mmTrailOn = true;
  const T = window.mmI18n.t;
  const SVGNS = 'http://www.w3.org/2000/svg';
  // Distances are in game units, times in ms. LIVE_NEAR: a camera point farther than this from the polled
  // position means the camera still flies to the player. LIVE_STALE_MS: the bitjita camera has not followed
  // the player for this long - its live stream is silent, fallback follow takes over. OWN_MOVE_MS: how long
  // the camera flies after our own move, which must not be taken for the site's live stream.
  const STALE = 30;
  const PAUSE_MS = 900;
  const POLL_MS = 1000;
  const FADE_REDRAW_MS = 5000;
  const HASH_WATCH_MS = 250;
  const CHECK_AFTER_MS = 1500;
  const HEAD_R = 4;
  const DRAG_PX = 6;
  const LIVE_MS = 500;
  const LIVE_NEAR = 100;
  const LIVE_GAP_MS = 15000;
  const LIVE_MAX = 600;
  const LIVE_STALE_MS = 6000;
  const LIVE_AT_PLAYER = 6;
  const FALLBACK_SKIP = 3;
  const OWN_MOVE_MS = 3000;
  const STEP_R0 = 1.6;
  const ARROW_MS = 8000,
    ARROW_GAP = 8,
    ARROW_LEN = 5,
    ARROW_W = 5;
  const BCM = !!mm.bcm,
    S = window.__MM_SEL || {};
  const lf = () => (mm.lf && mm.lf()) || null;
  const RELAY_JUMP = 900;
  // Mirror position, only in the open world (dim 1): inside a building coordinates are local, from zero.
  const relPt = () => {
    const R = window.mmRelay,
      r = R && R.last();
    return r && r.dim === 1 ? r : null;
  };
  let relGen = -1,
    drawQueued = false;

  let trail = { points: [], active: false },
    here = { points: [] },
    paused = false,
    pauseTimer = null,
    drawnHash = '';
  let lastOnline = null,
    lastErr = '',
    glBad = false,
    glOkLogged = false,
    down = null;
  let live = [],
    liveAt = 0;
  let liveSeenAt = 0,
    fallbackKey = '',
    fbActive = false,
    ownMoveUntil = 0,
    lastCam = null;
  let headKey = null,
    movedAt = 0;
  const liveOk = () => (BCM || follow()) && Date.now() - liveSeenAt < LIVE_STALE_MS;
  const ageNow = (d) => (d.age == null ? null : d.age + (Date.now() - (d.got || Date.now())) / 1000);
  const follow = () => !!(mm.state && mm.state.follow);
  const glRaw = () => (!glBad && typeof window.mmGlCam === 'function' && window.mmGlCam()) || null;
  const camera = (W) => core.camFromGl(glRaw(), W) || core.camFromHash(location.hash);

  function layer() {
    if (BCM) {
      const m = lf(),
        box = m && m.getContainer();
      if (!box) return null;
      let svg = document.getElementById('mm-trail');
      if (!svg || svg.parentElement !== box) {
        if (svg) svg.remove();
        svg = document.createElementNS(SVGNS, 'svg');
        svg.id = 'mm-trail';
        box.append(svg);
      }
      Object.assign(svg.style, {
        left: '0px',
        top: '0px',
        width: box.clientWidth + 'px',
        height: box.clientHeight + 'px',
      });
      return { svg, W: box.clientWidth, H: box.clientHeight };
    }
    const c = document.querySelector('canvas');
    if (!c || !c.parentElement) return null;
    let svg = document.getElementById('mm-trail');
    if (!svg || svg.parentElement !== c.parentElement) {
      if (svg) svg.remove();
      svg = document.createElementNS(SVGNS, 'svg');
      svg.id = 'mm-trail';
      c.after(svg);
    }
    Object.assign(svg.style, {
      left: c.offsetLeft + 'px',
      top: c.offsetTop + 'px',
      width: c.offsetWidth + 'px',
      height: c.offsetHeight + 'px',
    });
    return { svg, W: c.clientWidth, H: c.clientHeight };
  }
  const el = (tag, attrs) => {
    const e = document.createElementNS(SVGNS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  };

  function draw() {
    drawnHash = location.hash;
    const L = layer();
    if (!L) return;
    const { svg, W, H } = L;
    svg.replaceChildren();
    const polled = (trail.points || []).length ? trail : here;
    const rp = relPt();
    const src =
      (rp || liveOk()) && live.length
        ? { points: live, age: rp ? 0 : polled.age, got: rp ? Date.now() : polled.got }
        : polled;
    const k = BCM ? null : camera(W),
      pts = src.points || [];
    if (paused || (!BCM && !k) || !pts.length) return;
    const proj = (q) => (BCM ? bcmProject(q) : core.project(q, k, W, H));
    const xy = proj(pts);
    if (!xy) return;
    for (const [x, y, pos] of core.stepDots(xy)) {
      svg.append(
        el('circle', {
          cx: x.toFixed(1),
          cy: y.toFixed(1),
          r: (STEP_R0 + pos).toFixed(2),
          class: 'mm-step',
          'fill-opacity': (0.2 + 0.7 * pos).toFixed(2),
        }),
      );
    }
    const lp = pts[pts.length - 1],
      key = lp[0] + ',' + lp[1];
    if (headKey !== null && key !== headKey) movedAt = Date.now();
    headKey = key;
    let ang = null;
    if (rp && src.points === live && Math.hypot(rp.dx - rp.x, rp.dz - rp.z) > 0.3) {
      const d = proj([
        [rp.x, rp.z],
        [rp.dx, rp.dz],
      ]);
      if (d && Math.hypot(d[1][0] - d[0][0], d[1][1] - d[0][1]) > 0.5)
        ang = Math.atan2(d[1][1] - d[0][1], d[1][0] - d[0][0]);
    }
    if (ang === null && Date.now() - movedAt < ARROW_MS) ang = core.heading(xy);
    if (ang !== null) {
      const [ax, ay] = xy[xy.length - 1];
      svg.append(
        el('polygon', {
          class: 'mm-arrow',
          points: core
            .arrowPoints(ax, ay, ang, ARROW_GAP, ARROW_LEN, ARROW_W)
            .map(([x, y]) => x.toFixed(1) + ',' + y.toFixed(1))
            .join(' '),
        }),
      );
    }
    if (liveOk()) return;
    const [hx, hy] = xy[xy.length - 1];
    const age = ageNow(src),
      stale = age == null || age > STALE ? ' mm-stale' : '';
    svg.append(el('circle', { cx: hx.toFixed(1), cy: hy.toFixed(1), r: HEAD_R, class: 'mm-head' + stale }));
  }

  function bcmProject(pts) {
    const m = lf();
    if (!m) return null;
    try {
      return pts.map(([gx, gz]) => {
        const p = m.latLngToContainerPoint([gz, gx]);
        return [p.x, p.y];
      });
    } catch (e) {
      return null;
    }
  }
  const lastRef = () => {
    const rp = relPt();
    if (rp) return [rp.x, rp.z];
    const r = (trail.points || []).length ? trail.points : here.points || [];
    return r.length ? r[r.length - 1] : null;
  };
  function bcmMarker(ref) {
    const m = lf();
    if (!m || !S.bcmPlayerClass) return null;
    let best = null;
    m.eachLayer((l) => {
      try {
        const e = l.getElement && l.getElement();
        if (!e || !e.classList.contains(S.bcmPlayerClass)) return;
        const ll = l.getLatLng(),
          d = Math.hypot(ll.lng - ref[0], ll.lat - ref[1]);
        if (!best || d < best.d) best = { gx: ll.lng, gz: ll.lat, d };
      } catch (err) {}
    });
    return best;
  }
  function sampleMarker() {
    const ref = lastRef();
    if (!ref) return;
    const b = bcmMarker(ref);
    if (!b || b.d > LIVE_NEAR) return;
    liveSeenAt = Date.now();
    if (relPt()) return;
    pushLive(b.gx, b.gz);
  }
  function pushLive(gx, gz, gap = LIVE_GAP_MS) {
    const now = Date.now(),
      last = live[live.length - 1];
    if (last && Math.hypot(gx - last[0], gz - last[1]) <= 0.5) {
      liveAt = now;
      return;
    }
    if (live.length && now - liveAt > gap) live = [];
    liveAt = now;
    live.push([gx, gz]);
    if (live.length > LIVE_MAX) live.splice(0, live.length - LIVE_MAX);
    draw();
  }
  if (window.mmRelay)
    window.mmRelay.on((r) => {
      if (r.dim !== 1) return;
      const R = window.mmRelay,
        last = live[live.length - 1];
      if (R.gen() !== relGen || (last && Math.hypot(r.x - last[0], r.z - last[1]) > RELAY_JUMP)) {
        relGen = R.gen();
        live = [];
      }
      const before = live.length;
      pushLive(r.x, r.z, Infinity);
      if (live.length === before && !drawQueued) {
        drawQueued = true;
        requestAnimationFrame(() => {
          drawQueued = false;
          draw();
        });
      }
    });
  function bindMap() {
    const m = lf();
    if (!m || m.__mmBound) return;
    m.__mmBound = true;
    try {
      m.on('move zoom resize viewreset', draw);
      m.on('dragstart', () => stopFollow());
      draw();
    } catch (e) {}
  }

  function sampleLive() {
    if (BCM) {
      bindMap();
      sampleMarker();
      return;
    }
    if (!follow() || down || !glRaw()) return;
    const c = document.querySelector('canvas'),
      cam = c && core.camFromGl(glRaw(), c.clientWidth);
    if (!cam) return;
    const gx = cam.x,
      gz = cam.y / (Math.sqrt(3) / 2),
      now = Date.now();
    const moved = !!lastCam && Math.hypot(gx - lastCam[0], gz - lastCam[1]) > 0.5;
    lastCam = [gx, gz];
    if (now < ownMoveUntil) return;
    const ref = (trail.points || []).length ? trail.points : here.points || [];
    if (!ref.length) return;
    const [rx, rz] = ref[ref.length - 1],
      dist = Math.hypot(gx - rx, gz - rz);
    if (!moved && dist < LIVE_AT_PLAYER && !fbActive) liveSeenAt = now;
    if (!moved || dist > LIVE_NEAR) return;
    liveSeenAt = now;
    fbActive = false;
    if (!relPt()) pushLive(gx, gz);
  }

  async function stopFollow() {
    const st = mm.state;
    if (!st || !st.follow) return;
    st.follow = false;
    mm.$('follow').classList.remove('on');
    mm.msg(T('Follow off — map was dragged. Re-enable: 👁'), 4000);
    let r = null;
    try {
      r = await mm.api().set_follow(false);
    } catch (e) {}
    if (r && mm.applyFollow) mm.applyFollow(r, false);
    else if (r && mm.setUrl) mm.setUrl(r, true);
  }
  // Without the WebGL camera the trail is placed by the address, which the map rewrites with a delay: while
  // the map is dragged or zoomed the trail is hidden and comes back PAUSE_MS after the last movement.
  function pause() {
    if (BCM || glRaw()) return;
    paused = true;
    clearTimeout(pauseTimer);
    const L = document.getElementById('mm-trail');
    if (L) L.replaceChildren();
    pauseTimer = setTimeout(() => {
      paused = false;
      draw();
    }, PAUSE_MS);
  }
  const onCanvas = (e) => e.target && e.target.tagName === 'CANVAS';
  document.addEventListener(
    'pointerdown',
    (e) => {
      if (onCanvas(e)) {
        down = [e.clientX, e.clientY];
        pause();
      }
    },
    true,
  );
  document.addEventListener(
    'pointerup',
    () => {
      down = null;
    },
    true,
  );
  document.addEventListener(
    'pointermove',
    (e) => {
      if (!e.buttons || !onCanvas(e)) return;
      pause();
      if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) > DRAG_PX) {
        down = null;
        stopFollow();
      }
    },
    true,
  );
  document.addEventListener(
    'wheel',
    (e) => {
      if (onCanvas(e)) pause();
    },
    true,
  );

  async function poll() {
    let r = null;
    try {
      r = await mm.api().trail();
    } catch (e) {
      r = null;
    }
    if (!r) return;
    trail = r;
    trail.got = Date.now();
    const sw = r.region_switch;
    if (sw && sw.url) {
      const st = mm.state,
        sel = mm.$('region');
      if (st) st.region = sw.region;
      if (sel) sel.value = sw.region;
      if (mm.setUrl) mm.setUrl({ url: sw.url }, true);
    }
    mm.$('follow').title = r.error
      ? T('Follow the character — {error}', { error: r.error })
      : r.online === false
        ? T('Follow the character — offline now')
        : T('Follow the character');
    if (r.active && follow()) {
      if (r.error && r.error !== lastErr) mm.msg(T('Follow: {error}', { error: r.error }), 7000);
      else if (!r.error && r.online === false && lastOnline !== false)
        mm.msg(T('Player is offline — the trail will appear when they log in'), 7000);
      lastErr = r.error || '';
      lastOnline = r.online;
    }
    draw();
    fallbackFollow();
  }

  function fallbackFollow() {
    if (BCM || !follow() || liveOk() || down || location.pathname !== '/map') return;
    const rp = relPt(),
      pts = rp ? [[rp.x, rp.z]] : trail.points || [];
    if (!pts.length) return;
    const [gx, gz] = pts[pts.length - 1],
      key = gx + ',' + gz;
    if (key === fallbackKey) return;
    fallbackKey = key;
    const c = document.querySelector('canvas'),
      cam = camera(c ? c.clientWidth : 0);
    if (!cam) return;
    if (Math.abs(cam.x - gx) <= FALLBACK_SKIP && Math.abs(cam.y - (gz * Math.sqrt(3)) / 2) <= FALLBACK_SKIP) return;
    fbActive = true;
    ownMoveUntil = Date.now() + OWN_MOVE_MS;
    location.replace('#' + core.followHash(gx, gz, core.zoomOf(cam), location.hash));
  }
  async function loadHere() {
    const st = mm.state;
    if (!st || !st.nick) {
      here = { points: [] };
      draw();
      return;
    }
    let r = null;
    try {
      r = await mm.api().here();
    } catch (e) {
      r = null;
    }
    here = r ? { ...r, got: Date.now() } : { points: [] };
    draw();
  }
  mm.loadHere = loadHere;
  setInterval(poll, POLL_MS);
  setInterval(sampleLive, LIVE_MS);
  let glSent = 0,
    shownAt = 0;
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') shownAt = performance.now();
    try {
      mm.api().log_once('page: ' + document.visibilityState + ' t=' + Math.round(performance.now()));
    } catch (e) {}
  });
  setInterval(() => {
    const ev = window.__mmGlEvents || [];
    for (; glSent < ev.length; glSent++) {
      try {
        mm.api().log_once('WebGL: ' + ev[glSent].join(' '));
      } catch (e) {}
    }
  }, 1000);
  setInterval(draw, FADE_REDRAW_MS);
  setInterval(() => {
    if (location.hash !== drawnHash) draw();
  }, HASH_WATCH_MS);
  window.__mmOnCam = () => {
    if (!paused) draw();
  };
  setInterval(() => {
    // Safety check: a resting WebGL camera must agree with the address (written soon after the map stops).
    // If not, the address is used until the page reloads. Not checked on a hidden page: there a mismatch was
    // observed right after hiding; its cause is not established.
    if (document.visibilityState !== 'visible' || performance.now() - shownAt < CHECK_AFTER_MS) return;
    const g = glRaw(),
      L = document.querySelector('canvas');
    if (!g || !L || performance.now() - g.at < CHECK_AFTER_MS) return;
    const a = core.camFromGl(g, L.clientWidth),
      b = core.camFromHash(location.hash);
    if (!a || !b) return;
    if (core.camsAgree(a, b)) {
      if (!glOkLogged) {
        glOkLogged = true;
        try {
          mm.api().log_once('bitjita map: WebGL camera matches the address — trail is drawn by it');
        } catch (e) {}
      }
      return;
    }
    glBad = true;
    try {
      mm.api().log_once(
        'bitjita map: WebGL camera does not match the address — trail is drawn by the address ' +
          JSON.stringify({ gl: [a.x, a.y, a.scale].map((v) => +v.toFixed(2)), hash: location.hash.split('&')[0] }),
      );
    } catch (e) {}
    draw();
  }, HASH_WATCH_MS * 4);
  window.mmTrail = () => ({
    trail,
    here,
    glBad,
    relay: window.mmRelay ? window.mmRelay.state() : null,
    live: live.length,
    gl: glRaw(),
    cam: camera((document.querySelector('canvas') || {}).clientWidth),
  });
})();
