// Pure minimap functions (no DOM): map addresses of both sites (bitjita, bitcraftmap), game coordinates to
// pixels, trail dots, formatting. Shared module: window.mmCore in the map page, module.exports in node.
(function (root) {
  // The bitjita map reads live/pid/follow from the address only once, at page load: when they change, the
  // page has to be reloaded (a view or selection change does not need that).
  const LIVE_KEYS = ['live', 'pid', 'follow'];
  const SQ = Math.sqrt(3) / 2;
  const STEP_PX = 7;
  const HEAD_SKIP_PX = 8;
  const MAP_URL = /^https:\/\/bitjita\.com\/map[?#]/;
  const BCM_URL = /^https:\/\/bitcraftmap\.com\/(\?|$)/;
  const BJ_HOST = /(^|\.)bitjita\.com$/,
    BCM_HOST = /(^|\.)bitcraftmap\.com$/;
  const VIEW = /^-?[\d.]+\/-?[\d.]+\/-?[\d.]+$/;

  const parts = (h) =>
    String(h || '')
      .replace(/^#/, '')
      .split('&')
      .filter(Boolean);

  const liveKey = (h) =>
    parts(h)
      .filter((p) => LIVE_KEYS.includes(p.split('=')[0]))
      .sort()
      .join('&');

  const hashSelection = (h) => parts(h).find((p) => /^(res|mob)=/.test(p)) || '';

  const isMapUrl = (u) => MAP_URL.test(String(u || '')) || BCM_URL.test(String(u || ''));

  const siteOf = (host) =>
    BCM_HOST.test(String(host || '')) ? 'bitcraftmap' : BJ_HOST.test(String(host || '')) ? 'bitjita' : '';
  function siteOfUrl(u) {
    try {
      const x = new URL(String(u));
      return x.protocol === 'https:' ? siteOf(x.hostname) : '';
    } catch (e) {
      return '';
    }
  }
  function isMapPage(loc) {
    const s = siteOf(loc && loc.hostname);
    return s === 'bitcraftmap' ? loc.pathname === '/' : s === 'bitjita' && loc.pathname === '/map';
  }

  // bitcraftmap is a Leaflet map: latitude = game z, longitude = game x; map coordinates N = lat / 3,
  // E = lng / 3. Its scale is 2^zoom px per game unit, bitjita's is 0.03 * 2^zoom, so the same scale is
  // bitjita zoom + log2(0.03). The app stores a view in bitjita units ("zoom/N/E").
  const BCM_ZOOM_SHIFT = Math.log2(0.03);
  const BCM_VIEW_KEYS = ['center', 'zoom'];
  const bcmParams = (search) => [...new URLSearchParams(String(search || ''))];
  const bcmView = (lat, lng, zoom) =>
    `${(zoom - BCM_ZOOM_SHIFT).toFixed(1)}/${Math.round(lat / 3)}/${Math.round(lng / 3)}`;
  function bcmSelection(search) {
    const p = bcmParams(search).find(([k, v]) => (k === 'resourceId' || k === 'enemyId') && v);
    return p ? p[0] + '=' + p[1] : '';
  }
  const BCM_SITE_KEYS = ['regionId', 'resourceId', 'enemyId'];
  function bcmPlan(cur, want) {
    const rest = (s) =>
      bcmParams(s)
        .filter(([k]) => !BCM_SITE_KEYS.includes(k) && !BCM_VIEW_KEYS.includes(k))
        .map(([k, v]) => k + '=' + v)
        .sort()
        .join('&');
    if (rest(cur) !== rest(want)) return null;
    const ids = (s, key) => {
      const v = new URLSearchParams(String(s || '')).get(key);
      if (!v) return [];
      const a = v.split(',');
      return a.every((x) => /^\d+$/.test(x)) ? [...new Set(a.map(Number))] : null;
    };
    const diff = (key) => {
      const c = ids(cur, key),
        w = ids(want, key);
      if (!c || !w) return null;
      return { add: w.filter((x) => !c.includes(x)), remove: c.filter((x) => !w.includes(x)) };
    };
    const res = diff('resourceId'),
      mob = diff('enemyId'),
      reg = diff('regionId');
    if (!res || !mob || !reg) return null;
    const wantAll = ids(want, 'regionId').length === 0,
      curAll = ids(cur, 'regionId').length === 0;
    const regions = wantAll
      ? { add: [], remove: [], all: !curAll }
      : { add: reg.add, remove: curAll ? [] : reg.remove, all: false };
    const same =
      !regions.all &&
      !regions.add.length &&
      !regions.remove.length &&
      !res.add.length &&
      !res.remove.length &&
      !mob.add.length &&
      !mob.remove.length;
    return { regions, res, mob, same };
  }
  function bcmViewOf(url) {
    try {
      const q = new URL(String(url)).searchParams,
        c = (q.get('center') || '').split(',').map(Number),
        z = q.get('zoom');
      return c.length === 2 && c.every(Number.isFinite) && z !== null && Number.isFinite(+z)
        ? { n: c[0], e: c[1], zoom: +z }
        : null;
    } catch (e) {
      return null;
    }
  }
  function bcmWithView(url, n, e, zoom) {
    const u = new URL(String(url));
    u.searchParams.set('center', Math.round(n) + ',' + Math.round(e));
    u.searchParams.set('zoom', (+zoom).toFixed(1));
    return u.href.replace(/%2C/g, ',');
  }

  function withCurrentView(newHash, curHash) {
    const cur = parts(curHash)[0] || '';
    if (!VIEW.test(cur)) return String(newHash || '').replace(/^#/, '');
    const rest = parts(newHash)
      .filter((p) => p.includes('='))
      .join('&');
    return cur + (rest ? '&' + rest : '');
  }

  function followHash(gx, gz, zoom, curHash) {
    const rest = parts(curHash).filter((p) => p.includes('='));
    return [`${+(+zoom).toFixed(1)}/${Math.round(gz / 3)}/${Math.round(gx / 3)}`, ...rest].join('&');
  }

  const zoomOf = (cam) => Math.log2(cam.scale / 0.03);

  // Camera from the address "#zoom/N/E": scale = 0.03 * 2^zoom; world x = E * 3, y = N * 3 * sqrt(3)/2.
  // The map rounds N/E down, hence +0.5 and an error of up to half a cell.
  function camFromHash(h) {
    const m = /^#?(-?[\d.]+)\/(-?\d+)\/(-?\d+)/.exec(String(h || ''));
    return m ? { scale: 0.03 * Math.pow(2, +m[1]), x: (+m[3] + 0.5) * 3, y: (+m[2] + 0.5) * 3 * SQ } : null;
  }

  // Camera from the WebGL uniforms captured by camhook.js: uOriginRel = world/2 - center, uToClip =
  // 2 * scale / width. World size is 400 * 32 * 3 along x and that times sqrt(3)/2 along y. W is the canvas
  // width in CSS px, so the scale comes out in CSS px like the trail layer.
  const WORLD = 400 * 32 * 3;
  function camFromGl(g, W) {
    if (!g || !(g.kx > 0) || !(W > 0) || ![g.ox, g.oy, g.kx].every(Number.isFinite)) return null;
    return { scale: (g.kx * W) / 2, x: WORLD / 2 - g.ox, y: (WORLD * SQ) / 2 - g.oy };
  }

  const CAM_TOL = 6,
    CAM_SCALE_TOL = 0.06;
  const camsAgree = (a, b) =>
    !!a &&
    !!b &&
    Math.abs(a.x - b.x) <= CAM_TOL &&
    Math.abs(a.y - b.y) <= CAM_TOL &&
    Math.abs(a.scale / b.scale - 1) <= CAM_SCALE_TOL;

  const project = (points, cam, W, H) =>
    points.map(([gx, gz]) => [(gx - cam.x) * cam.scale + W / 2, (cam.y - gz * SQ) * cam.scale + H / 2]);

  function stepDots(xy, spacing = STEP_PX, skip = HEAD_SKIP_PX) {
    const out = [];
    if (xy.length < 2) return out;
    let total = 0;
    for (let i = 1; i < xy.length; i++) total += Math.hypot(xy[i][0] - xy[i - 1][0], xy[i][1] - xy[i - 1][1]);
    let walked = 0;
    for (let i = 1; i < xy.length; i++) {
      const [ax, ay] = xy[i - 1],
        [bx, by] = xy[i],
        len = Math.hypot(bx - ax, by - ay);
      for (let d = (spacing - (walked % spacing)) % spacing; d < len; d += spacing) {
        const f = d / len;
        out.push([ax + (bx - ax) * f, ay + (by - ay) * f, (walked + d) / (total || 1)]);
      }
      walked += len;
    }
    const [hx, hy] = xy[xy.length - 1];
    return out.filter(([x, y]) => Math.hypot(hx - x, hy - y) >= skip);
  }

  function heading(xy, minPx = 4) {
    if (!xy || xy.length < 2) return null;
    const [hx, hy] = xy[xy.length - 1];
    for (let i = xy.length - 2; i >= 0; i--) {
      const dx = hx - xy[i][0],
        dy = hy - xy[i][1];
      if (Math.hypot(dx, dy) >= minPx) return Math.atan2(dy, dx);
    }
    return null;
  }
  function arrowPoints(x, y, angle, gap, len, w) {
    const c = Math.cos(angle),
      s = Math.sin(angle),
      bx = x + c * gap,
      by = y + s * gap;
    return [
      [bx + c * len, by + s * len],
      [bx + (s * w) / 2, by - (c * w) / 2],
      [bx - (s * w) / 2, by + (c * w) / 2],
    ];
  }

  const T = (s, p) =>
    root.mmI18n
      ? root.mmI18n.t(s, p)
      : s.split('@@')[0].replace(/\{(\w+)\}/g, (m, k) => (p && k in p ? String(p[k]) : m));

  const numSep = () => (root.mmI18n && root.mmI18n.lang() === 'ru' ? ' ' : ',');
  const fmtNum = (n) =>
    n == null || !isFinite(n) ? '—' : String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, numSep());

  const SKILL_KEYS = {
    'Учёный': 'scholar',
    'Scholar': 'scholar',
    'Земледелие': 'farming',
    'Farming': 'farming',
    'Кулинария': 'cooking',
    'Cooking': 'cooking',
    'Кожевничество': 'leatherworking',
    'Leatherworking': 'leatherworking',
    'Лесное дело': 'forestry',
    'Forestry': 'forestry',
    'Строительство': 'construction',
    'Construction': 'construction',
    'Собирательство': 'foraging',
    'Foraging': 'foraging',
    'Рыболовство': 'fishing',
    'Fishing': 'fishing',
    'Горное дело': 'mining',
    'Mining': 'mining',
    'Каменное дело': 'masonry',
    'Masonry': 'masonry',
    'Кузнечное дело': 'smithing',
    'Smithing': 'smithing',
    'Плотничество': 'carpentry',
    'Carpentry': 'carpentry',
    'Портняжное дело': 'tailoring',
    'Tailoring': 'tailoring',
    'Охота': 'hunting',
    'Hunting': 'hunting',
    'Приручение': 'taming',
    'Taming': 'taming',
    'Мореходство': 'sailing',
    'Sailing': 'sailing',
    'Торговля': 'merchanting',
    'Merchanting': 'merchanting',
    'Истребитель': 'slayer',
    'Slayer': 'slayer',
    'Сбор Hexite': 'hexite',
    'Hexite Gathering': 'hexite',
    'ЛЮБОЙ': 'any',
    'ANY': 'any',
  };
  const SKILL_FALLBACKS = 8;
  const skillVar = (key) => 'var(--mm-skill-' + key + ')';
  function skillColor(name) {
    if (!name) return skillVar('any');
    const n = String(name);
    if (Object.prototype.hasOwnProperty.call(SKILL_KEYS, n)) return skillVar(SKILL_KEYS[n]);
    let h = 0;
    for (let i = 0; i < n.length; i++) h = (h * 31 + n.charCodeAt(i)) >>> 0;
    return skillVar('x' + ((h % SKILL_FALLBACKS) + 1));
  }

  function fmtChance(p) {
    if (typeof p !== 'number' || !isFinite(p) || p >= 1) return '';
    const pct = p * 100;
    const v = pct >= 1 ? Math.min(Math.round(pct * 10) / 10, 99.9) : Number(pct.toPrecision(2));
    return T('{v}%', { v: String(v).replace('.', T('.@@decimal')) });
  }

  function pushHistory(list, entry, max = 30) {
    return [...(list || []), entry].slice(-max);
  }

  const PLOT_KEY = /^(res-node|mob-spawn)\/\d{1,12}$/,
    PLOT_COLOR = /^#[0-9a-f]{6}$/;
  function plotColors(obj) {
    const out = {};
    if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return out;
    for (const k of Object.keys(obj)) {
      const v = obj[k];
      if (PLOT_KEY.test(k) && typeof v === 'string' && PLOT_COLOR.test(v.toLowerCase())) out[k] = v.toLowerCase();
    }
    return out;
  }
  const mergePlotColors = (stored, defaults, user) => ({
    ...plotColors(defaults),
    ...plotColors(stored),
    ...plotColors(user),
  });

  // Empire territories (setting show_empires, docs/superpowers/specs/2026-12-12-minimap-empires-design.md). The
  // bitjita map keeps its layers as one string, the same in the address (l=) and in localStorage
  // "bitjita-map:v1" -> layers: only differences from the defaults, comma separated, sorted; "-cat" hides a
  // category shown by default, "+cat" shows a hidden one (knowledge/bitjita-api.md, "Слои карты"). The empire
  // layer is the category "territory", shown by default. The setting wins over the site's layer panel: every
  // territory token is dropped, then "-territory" is added when the box is unticked. Empty result -> null.
  const EMPIRE_CAT = 'territory';
  // a layer token as the site writes it; anything else coming from the page address is not put back into it
  const LAYER_TOKEN = /^[+-]?[a-z0-9][a-z0-9-]{0,39}$/i;
  function empireLayers(layers, show) {
    const toks = (typeof layers === 'string' ? layers.split(',') : []).filter(
      (t) => t && t.replace(/^[+-]/, '') !== EMPIRE_CAT,
    );
    if (!show) toks.push('-' + EMPIRE_CAT);
    return toks.length ? toks.sort().join(',') : null;
  }
  // New map address (hash, without "#") with the l= of the current address, the territory rule applied. The
  // l= of the new address is ignored: the program never sets layers, the page (the user) does. l= goes right
  // after the view, as the site writes it; an empty result means no l= at all. Changing the hash without l=
  // resets the site's layers to its defaults (observed 12.12), so whoever changes the hash carries l= over.
  function withEmpireLayers(newHash, curHash, show) {
    const lPart = parts(curHash).find((p) => p.startsWith('l=')),
      cur = lPart ? lPart.slice(2) : '';
    let raw = cur;
    try {
      raw = decodeURIComponent(cur);
    } catch (e) {}
    const kept = raw
      .split(',')
      .filter((t) => LAYER_TOKEN.test(t))
      .join(',');
    const l = empireLayers(kept, show);
    const np = parts(newHash).filter((p) => !p.startsWith('l='));
    const head = np.length && VIEW.test(np[0]) ? [np.shift()] : [];
    return [...head, ...(l ? ['l=' + l] : []), ...np].join('&');
  }
  // bitcraftmap keeps enabled layers as a JSON list of names (localStorage activeLayers); its empire layer is
  // "Territories", off by default. Returns a new list, or null when the input is not a list.
  const BCM_EMPIRES = 'Territories';
  function bcmEmpireLayers(list, show) {
    if (!Array.isArray(list)) return null;
    if (show) return list.includes(BCM_EMPIRES) ? list.slice() : [...list, BCM_EMPIRES];
    return list.filter((x) => x !== BCM_EMPIRES);
  }

  function switchOn(el) {
    if (!el || typeof el.getAttribute !== 'function') return null;
    const a = el.getAttribute('aria-checked'),
      d = el.getAttribute('data-state');
    if (a === 'true') return true;
    if (a === 'false') return false;
    if (d === 'checked') return true;
    if (d === 'unchecked') return false;
    return null;
  }

  // One loop is a single CSS animation: hold at the start, move at a constant speed, hold at the end; the holds
  // are encoded in a linear() easing curve because keyframe percentages cannot use variables.
  const MARQUEE_SPEED = 45;
  const MARQUEE_MIN_MOVE = 1;
  const MARQUEE_HOLD_START = 0.5;
  const MARQUEE_HOLD_END = 0.8;
  const pct = (v) => +(v * 100).toFixed(2) + '%';
  function marquee(dist) {
    if (typeof dist !== 'number' || !(dist >= 1)) return null;
    const move = Math.max(MARQUEE_MIN_MOVE, dist / MARQUEE_SPEED);
    const cycle = +(MARQUEE_HOLD_START + move + MARQUEE_HOLD_END).toFixed(3);
    const ease = `linear(0, 0 ${pct(MARQUEE_HOLD_START / cycle)}, 1 ${pct((MARQUEE_HOLD_START + move) / cycle)}, 1)`;
    return {
      x: dist,
      move,
      cycle,
      ease,
      vars: { '--mmrun-x': -dist + 'px', '--mmrun-t': cycle + 's', '--mmrun-ease': ease },
    };
  }

  // "Not in this region" and "Search everywhere" (docs/superpowers/specs/2026-12-12-minimap-search-everywhere-design.md).
  // A row turns red only on a positively established zero: the number was read, loading is over, and the zero
  // held on two checks in a row at least ZERO_GAP_MS apart. Anything that could not be read is not a zero.
  // bitjita pill (map code 12.12, chunks/DeDYU9Xw.js): div[role=status] with "<name> — N node(s)", while loading
  // a .animate-spin icon and "Reading live data…" / "N so far…", on failure "Could not reach the live data for
  // this" or "Live data unreachable — showing our last copy…". The text is page data: it is only parsed here.
  const ZERO_GAP_MS = 1500;
  const PILL_MAX = 300; // longer text is not a pill as the site writes it
  const PILL_ERRORS = ['Could not reach the live data', 'Live data unreachable'];
  const PILL_TAIL =
    /\s*(Reading live data(…|\.\.\.)?|\d[\d,]* so far(…|\.\.\.)?|Could not reach the live data for this|Live data unreachable\b.*)$/;
  const PILL_COUNT = /^(.*\S)\s+[—–]\s+(\d{1,3}(?:,\d{3})+|\d+)\s+nodes?$/;
  function parsePill(text, spin) {
    const t = typeof text === 'string' ? text.replace(/\s+/g, ' ').trim() : '';
    if (!t || t.length > PILL_MAX) return { name: '', state: 'unknown', n: null };
    const head = t.replace(PILL_TAIL, '').trim(),
      m = PILL_COUNT.exec(head);
    const name = m ? m[1].trim() : head;
    if (spin) return { name, state: 'loading', n: null };
    if (PILL_ERRORS.some((e) => t.includes(e))) return { name, state: 'error', n: null };
    if (!m || head !== t) return { name, state: 'unknown', n: null };
    const n = Number(m[2].replace(/,/g, ''));
    return Number.isSafeInteger(n) ? { name, state: 'count', n } : { name, state: 'unknown', n: null };
  }
  // Number of nodes for an English name from the parsed pills; null ("don't know") when there is no pill for it,
  // when two pills carry the name, when two ticked positions share it (allNames), or when it is not a plain count.
  function pillCount(pills, name, allNames) {
    if (!name || !Array.isArray(pills)) return null;
    if ((Array.isArray(allNames) ? allNames : []).filter((x) => x === name).length > 1) return null;
    const same = pills.filter((p) => p && p.name === name);
    if (same.length !== 1 || same[0].state !== 'count') return null;
    const n = same[0].n;
    return Number.isSafeInteger(n) && n >= 0 ? n : null;
  }
  // bitcraftmap has no number on screen. Its resource / creature layers (site code 12.12, class with _pointsByRegion)
  // have getPointCount() and keep the resource or creature id in _id, the name in _name. These are internal names:
  // anything missing or ambiguous gives null. A resource and a creature may share an id - then the name decides.
  function bcmLayerCount(layers, id, name) {
    if (!Array.isArray(layers)) return null;
    let c = layers.filter((l) => l && typeof l === 'object' && typeof l.getPointCount === 'function' && l._id === id);
    if (c.length > 1) c = c.filter((l) => l._name === name);
    if (c.length !== 1) return null;
    let n;
    try {
      n = c[0].getPointCount();
    } catch (e) {
      return null;
    }
    return Number.isSafeInteger(n) && n >= 0 ? n : null;
  }
  function zeroVerdict(counts) {
    if (!Array.isArray(counts) || !counts.length) return 'unknown';
    const ok = (n) => Number.isSafeInteger(n) && n >= 0;
    if (counts.some((n) => ok(n) && n > 0)) return 'nonzero';
    return counts.every((n) => n === 0) ? 'zero' : 'unknown';
  }
  // Confirmation of a zero: rec is the previous record ({first, zero} or null). The first zero remembers its time,
  // a zero at least gap ms later confirms it; any other verdict in between starts over.
  function confirmZero(rec, verdict, now, gap = ZERO_GAP_MS) {
    if (verdict !== 'zero') return { first: null, zero: false };
    if (!rec || rec.first == null) return { first: now, zero: false };
    return { first: rec.first, zero: !!rec.zero || now - rec.first >= gap };
  }
  // Which regions the map address asks for: bitjita "r=…" in the hash, bitcraftmap "regionId=…" ('' - none/all).
  function regionKey(url) {
    try {
      const u = new URL(String(url)),
        site = siteOf(u.hostname);
      if (site === 'bitcraftmap') {
        const v = u.searchParams.get('regionId');
        return v ? 'regionId=' + v : '';
      }
      return parts(u.hash).find((p) => p.startsWith('r=')) || '';
    } catch (e) {
      return '';
    }
  }

  const api = {
    parsePill,
    pillCount,
    bcmLayerCount,
    zeroVerdict,
    confirmZero,
    regionKey,
    switchOn,
    mergePlotColors,
    empireLayers,
    withEmpireLayers,
    bcmEmpireLayers,
    liveKey,
    hashSelection,
    isMapUrl,
    siteOf,
    siteOfUrl,
    isMapPage,
    bcmView,
    bcmPlan,
    bcmSelection,
    bcmViewOf,
    bcmWithView,
    withCurrentView,
    camFromHash,
    camFromGl,
    camsAgree,
    fmtNum,
    skillColor,
    fmtChance,
    pushHistory,
    followHash,
    zoomOf,
    project,
    stepDots,
    heading,
    arrowPoints,
    marquee,
  };
  if (typeof module === 'object' && module && module.exports && typeof window === 'undefined') module.exports = api;
  else root.mmCore = api;
})(typeof window !== 'undefined' ? window : globalThis);
