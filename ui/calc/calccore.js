// Pure logic of the crafting calculator (no DOM, no app bridge): recipes of an item, tree walk, totals,
// "Craft" blocks by station, "requirement not met" checks, texts. Runs in the calculator window as
// window.calcCore and in node as module.exports.
(function (root) {
  const LANG = typeof window !== 'undefined' ? root.mmI18n : require('../i18n.js');
  const T = (s, p) => LANG.t(s, p);
  const locale = () => (LANG.lang() === 'jp' ? 'ja' : LANG.lang());
  // SPARE: recipes with a random output get 10% more repeats than the average yield suggests (a margin).
  // KEEP: max number of saved calculations. QTY_MAX: max quantity, NAME_MAX: max name length,
  // FOUND_MAX: max search hits shown.
  const SPARE = 1.1;
  const KEEP = 5;
  const QTY_MAX = 1e6,
    NAME_MAX = 60,
    FOUND_MAX = 40;
  // Storage ceilings (the app enforces the same numbers): LIST_MAX - expanded items in one calculation,
  // TEXT_MAX - length of the whole serialized page state. syncView must not exceed them.
  const LIST_MAX = 2000,
    TEXT_MAX = 5e6;
  const NOTE_PLACES = 3;
  const MENU_PLACES = 6;

  const fmt = (n) => String(n).replace(/\B(?=(\d{3})+$)/g, LANG.lang() === 'ru' ? ' ' : ',');
  // Repeats with the margin, rounded up. The 1e-9 correction removes floating-point error: 100 * 1.1 gives
  // 110.00000000000001, which rounds up to 111. It holds up to about t = 2e7 (measured); "|| 0" avoids -0.
  const spared = (t) => Math.ceil(t * SPARE - 1e-9) || 0;
  const crafts = (n, r) => (r.avg ? spared(n / r.q) : Math.ceil(n / r.q));
  const clampQty = (v) => Math.max(1, Math.min(QTY_MAX, parseInt(v, 10) || 1));

  // A calculation record: {id, v: 2, name, item, qty, open: [items expanded on screen - view only],
  //  rec: {tree place "a>b>c": way - a recipe index, or -1 for "gather / take as is"},
  //  plus: [tree places marked for the totals], done: [crossed-out items], ts}.
  // Page state: {work: the calculation on screen | null, saved: [saved calculations, at most KEEP]}.
  const snap = (c) =>
    JSON.stringify([
      c.qty,
      Object.keys(c.rec)
        .filter((k) => Number.isInteger(c.rec[k]) && c.rec[k] >= -1)
        .sort()
        .map((k) => [k, c.rec[k]]),
      [...c.done].sort(),
      [...c.plus].sort(),
    ]);
  const copy = (c) => JSON.parse(JSON.stringify(c));
  const cutName = (s) => {
    const t = s.slice(0, NAME_MAX);
    const last = t.charCodeAt(t.length - 1);
    return last >= 0xd800 && last <= 0xdbff ? t.slice(0, -1) : t;
  };
  const newCalc = (item, qty, name, now) => ({
    id: now.toString(36),
    v: 2,
    name: cutName(qty + ' × ' + name),
    item,
    qty,
    open: [],
    rec: {},
    done: [],
    plus: [],
    ts: now,
  });
  function setQty(c, qty, name) {
    if (c.qty === qty) return false;
    if (c.name === cutName(c.qty + ' × ' + name)) c.name = cutName(qty + ' × ' + name);
    c.qty = qty;
    return true;
  }
  function setWork(st, c) {
    while (st.saved.some((x) => x.id === c.id)) c.id += 'x';
    st.work = c;
    return c;
  }
  const entry = (st) => (st.work && st.saved.find((x) => x.id === st.work.id)) || null;
  const dirty = (st) => {
    const e = entry(st);
    return !!st.work && (!e || snap(e) !== snap(st.work));
  };
  const blank = (c) => !c.plus.length && !c.done.length && !Object.keys(c.rec).length;
  function saveWork(st, now) {
    if (!st.work) return false;
    const e = entry(st);
    if (!e && st.saved.length >= KEEP) return 'full';
    const c = Object.assign(copy(st.work), { ts: now });
    if (e) st.saved[st.saved.indexOf(e)] = c;
    else st.saved.push(c);
    return true;
  }
  function syncView(st) {
    const e = entry(st),
      w = st.work;
    if (!e || dirty(st)) return false;
    const next = JSON.stringify(w.open),
      grow = next.length - JSON.stringify(e.open).length;
    if (next === JSON.stringify(e.open) || w.open.length > LIST_MAX) return false;
    if (grow > 0 && JSON.stringify({ work: st.work, saved: st.saved }).length + grow > TEXT_MAX) return false;
    e.open = JSON.parse(next);
    return true;
  }
  function loadSaved(st, id) {
    const e = st.saved.find((x) => x.id === id);
    if (!e) return false;
    st.work = copy(e);
    return true;
  }
  function dropSaved(st, id) {
    const n = st.saved.length;
    st.saved = st.saved.filter((x) => x.id !== id);
    return st.saved.length < n;
  }
  const rename = (c, v) => {
    const t = cutName(String(v == null ? '' : v).trim());
    if (!t) return false;
    c.name = t;
    return true;
  };
  function renameSaved(st, id, v) {
    const e = st.saved.find((x) => x.id === id);
    if (!e || !rename(e, v)) return false;
    if (st.work && st.work.id === id) st.work.name = e.name;
    return true;
  }

  const rowId = (x) => x.k + '#' + (x.ri || 0);
  function totals(nodes, eff, deep) {
    const raw = {},
      cm = new Map();
    for (const [p, nd] of nodes) {
      if (!eff.has(p)) continue;
      if (!deep.has(p)) {
        raw[nd.k] = (raw[nd.k] || 0) + nd.n;
        continue;
      }
      const id = rowId(nd),
        x = cm.get(id) || { k: nd.k, n: 0, times: 0, r: nd.r, free: 0, ri: nd.ri, kids: new Set() };
      x.n += nd.n;
      x.times += nd.times;
      cm.set(id, x);
      const up = p.lastIndexOf('>'),
        par = up > 0 && nodes.get(p.slice(0, up)),
        px = par && cm.get(rowId(par));
      if (px) px.kids.add(id);
    }
    return { raw, craft: [...cm.values()] };
  }

  // Splits "Craft" rows into blocks by station. A block takes every row of its station that can already be
  // made (inputs are done or made in the same block). The next station is the one leaving the fewest of its
  // rows for later (fewer returns to it): in score = taken - 1000 * left, 1000 is only a weight that makes
  // "left" the main key and "taken" the tie-breaker; equal scores - the station whose first row is earlier.
  const stKey = (x) => (x.r.st ? x.r.st + (x.r.tier ? ' T' + x.r.tier : '') : T('No station'));
  function blocks(made) {
    const left = new Map(made.map((x) => [rowId(x), x])),
      out = [],
      rows = new Map();
    for (const [id, x] of left) rows.set(x.k, (rows.get(x.k) || []).concat(id));
    const need = (x, a) => {
      const ids = rows.get(a) || [];
      return ids.length > 1 && x.kids ? ids.filter((id) => x.kids.has(id)) : ids;
    };
    const groups = new Map();
    let i = 0;
    for (const [id, x] of left) {
      const s = stKey(x),
        it = { id, x, i: i++, deps: x.r.in.flatMap((a) => (a[0] !== x.k ? need(x, a[0]) : [])) };
      const g = groups.get(s);
      if (g) g.push(it);
      else groups.set(s, [it]);
    }
    while (left.size) {
      let best = null,
        at = -1;
      for (const [s, mine] of groups) {
        const got = [],
          have = new Set();
        for (let more = true; more; ) {
          more = false;
          for (const it of mine)
            if (!have.has(it.id) && it.deps.every((a) => have.has(a) || !left.has(a))) {
              got.push(it.x);
              have.add(it.id);
              more = true;
            }
        }
        const score = got.length - 1000 * (mine.length - got.length);
        if (got.length && (!best || score > best.score || (score === best.score && mine[0].i < at))) {
          best = { st: s, got, score };
          at = mine[0].i;
        }
      }
      if (!best) {
        const x = left.values().next().value;
        best = { st: stKey(x), got: [x] };
      }
      out.push(best);
      for (const x of best.got) left.delete(rowId(x));
      const rest = groups.get(best.st).filter((it) => left.has(it.id));
      if (rest.length) groups.set(best.st, rest);
      else groups.delete(best.st);
    }
    return out;
  }

  // Tool requirement r.tool = [type, level] and the belt me.tools = {type: level} are compared in tool
  // levels; the "T<n>" label shows the tier of the tool item instead (for most tools level = tier + 1).
  // That the game itself compares by level is an assumption, not established.
  const tierKnown = (t) => Number.isInteger(t) && t >= 1;
  const lvMark = (lv) => T('lv. {n}', { n: lv });
  const toolMark = (t, lv) => (tierKnown(t) ? 'T' + t : lvMark(lv));
  const toolText = (r) => r.tool[0] + ' ' + toolMark(r.toolT, r.tool[1]);
  const named = (s) => (typeof s === 'string' && s.trim() ? s.trim() : '');
  const quoted = (s) => T('“{name}”', { name: s });
  function toolNeed(r, me) {
    const kind = r.tool[0],
      have = me.tools[kind];
    if (!have) return T('{tool} (not on belt)', { tool: toolText(r) });
    const mineT = (me.tool_tiers || {})[kind];
    let need = toolMark(r.toolT, r.tool[1]),
      mine = toolMark(mineT, have);
    if (tierKnown(r.toolT) !== tierKnown(mineT)) {
      need = lvMark(r.tool[1]);
      mine = lvMark(have);
    } else if (need === mine) {
      const a = named(r.toolN),
        b = named((me.tool_names || {})[kind]);
      if (a && b && a !== b) {
        need += ' ' + quoted(a);
        mine += ' ' + quoted(b);
      } else {
        need = lvMark(r.tool[1]);
        mine = lvMark(have);
      }
    }
    return T('{kind} {need} (you have {mine})', { kind, need, mine });
  }
  function lack(r, me) {
    const out = [];
    if (!me || !r) return out;
    const lv = me.levels,
      tl = me.tools;
    if (lv && r.skill && r.lvl > (lv[r.skill] || 1))
      out.push(
        T('need level: {skill} {lvl} (you have {have})', { skill: r.skill, lvl: r.lvl, have: lv[r.skill] || 1 }),
      );
    if (tl && r.tool && r.tool[1] > (tl[r.tool[0]] || 0)) out.push(T('need tool: {tool}', { tool: toolNeed(r, me) }));
    return out;
  }

  function pct(chance) {
    if (!(chance > 0) || chance >= 1) return '';
    const v = Math.min(99.9, Math.round(chance * 1000) / 10);
    return v < 0.1 ? '<0.1%' : '≈' + v + '%';
  }

  function approx(v) {
    if (v > 0 && v < 0.05) return '<0.1';
    const near = Math.round(v);
    if (Math.abs(v - near) <= 1e-9) return fmt(near);
    const t = Math.round(v * 10),
      d = t % 10;
    return '≈' + fmt((t - d) / 10) + (d ? '.' + d : '');
  }

  const bypText = (byp, k) =>
    byp[k] && byp[k].n >= 0.5
      ? T('may have dropped already: ≈{n} while crafting {from}', {
          n: fmt(Math.round(byp[k].n)),
          from: byp[k].from.map(quoted).join(', '),
        })
      : '';

  const ancestors = (p) => {
    const out = [];
    for (let i = p.indexOf('>'); i >= 0; i = p.indexOf('>', i + 1)) out.push(p.slice(0, i));
    return out;
  };

  const norm = (v) =>
    String(v == null ? '' : v)
      .trim()
      .toLowerCase();

  // D is the reference data sent by the app. An item key is "kind:id" (kind 0 - item, 1 - cargo).
  //   names: key -> display name; en: key -> English name (set when the display name is translated)
  //   rec: [{id, st (station), tier (of station), skill, lvl, tool: [type, level] | null, in: [[key, qty]],
  //          out: {key: [expected qty per craft, is random (0/1), share of crafts that give the item]}}]
  //   by: key -> indexes in rec of the recipes that have the item among their outputs
  //   gather: key -> [{resource, skill, lvl, tool, chance}] - where the item is gathered and what it needs
  //   tier: key -> item tier; tool_tier / tool_name: type -> {level: tier / name of the tool item} (labels)
  // Short: N = names, EN = en, BY = by, REC = rec, G = gather, TR = tier, TT = tool_tier, TN = tool_name.
  function make(D, opt) {
    const N = D.names || {},
      EN = D.en || {},
      BY = D.by || {},
      REC = D.rec || [],
      G = D.gather || {};
    const hideUnpack = !(opt && opt.hideUnpack === false);
    const name = (k) => N[k] || k;
    const TR = D.tier || {};
    const tier = (k) => (Number.isInteger(TR[k]) && TR[k] >= 1 ? TR[k] : null);
    const TT = D.tool_tier || {};
    const toolTier = (t) => {
      const v = t ? (TT[t[0]] || {})[t[1]] : null;
      return Number.isInteger(v) && v >= 1 ? v : null;
    };
    const TN = D.tool_name || {};
    const toolName = (t) => {
      const v = t ? (TN[t[0]] || {})[t[1]] : null;
      return typeof v === 'string' && v ? v : null;
    };

    // RC caches recipes(k) per item. Recipe fields: q - expected output per craft, avg - the output is
    // random, side - the item does not drop on every craft (a byproduct of this recipe), by - other outputs
    // [[item, average per craft]], main - names of the main outputs, un - a reverse recipe.
    const RC = {};
    // A "reverse recipe" (unpacking, dismantling) has a single input that is crafted from this item, so
    // it is not a way to obtain the item. In a pair of mutually reverse single-input recipes the one that
    // consumes more units than it yields ("pack": 100 planks -> 1 package) is not reverse: always offered.
    function unpack(r, k) {
      if (r.in.length !== 1) return false;
      const [a, n] = r.in[0],
        made = (BY[a] || []).map((j) => REC[j]).filter((x) => x && x.in);
      if (!made.some((x) => x.in.some((y) => y[0] === k))) return false;
      return !(n > r.out[k][0] && made.some((x) => x.in.length === 1 && x.in[0][0] === k));
    }
    function recipes(k) {
      if (RC[k]) return RC[k];
      const out = [];
      for (const i of BY[k] || []) {
        const r = REC[i];
        if (!r || !r.out || !r.out[k]) continue;
        const un = unpack(r, k);
        if (un && hideUnpack) continue;
        out.push({
          id: r.id,
          q: r.out[k][0],
          avg: !!r.out[k][1],
          side: r.out[k][2] < 0.99,
          skill: r.skill,
          lvl: r.lvl,
          st: r.st,
          tier: r.tier,
          tool: r.tool,
          toolT: toolTier(r.tool),
          toolN: toolName(r.tool),
          in: r.in,
          un,
          main: Object.keys(r.out)
            .filter((x) => x !== k && r.out[x][2] >= 0.99)
            .map(name),
          by: Object.keys(r.out)
            .filter((x) => x !== k)
            .map((x) => [x, r.out[x][0]]),
        });
      }
      out.sort((x, y) => x.un - y.un || x.side - y.side);
      return (RC[k] = out);
    }
    // ME - the player snapshot (skill levels, belt tools) or null; DEF - cache of the default recipe index
    // per item, dropped when the snapshot changes. With a snapshot, recipes the player can make come first,
    // then lower station tier; reverse and byproduct recipes always come after ordinary ones.
    let ME = null,
      DEF = {};
    const known = (me) => (me && (me.levels || me.tools) ? me : null);
    function setMe(me) {
      ME = known(me);
      DEF = {};
    }
    const less = (x, y) => {
      for (let j = 0; j < x.length; j++) if (x[j] !== y[j]) return x[j] < y[j];
      return false;
    };
    function defIdx(k) {
      if (k in DEF) return DEF[k];
      const rs = recipes(k);
      let best = 0,
        key = null;
      rs.forEach((r, i) => {
        const x = [+r.un, +r.side, +r.in.some((y) => y[0] === k)].concat(
          ME ? [+(lack(r, ME).length > 0), r.st && r.tier > 0 ? r.tier : 0] : [],
        );
        if (!key || less(x, key)) {
          best = i;
          key = x;
        }
      });
      return (DEF[k] = best);
    }
    setMe(opt && opt.me);
    const lastOf = (here) => here.slice(here.lastIndexOf('>') + 1);
    const recIdx = (c, here) => {
      const w = way(c, here);
      return w >= 0 ? w : defIdx(lastOf(here));
    };
    const recOf = (c, here) => recipes(lastOf(here))[recIdx(c, here)];
    const gathers = (k) => !!(G[k] && G[k].length);
    const fromCargo = (r) => r.in.length === 1 && r.in[0][0].startsWith('1:');
    function defWayOf(k, root) {
      const rs = recipes(k);
      if (!rs.length) return -1;
      const i = defIdx(k),
        r = rs[i];
      return !root && (r.un || (gathers(k) && !fromCargo(r))) ? -1 : i;
    }
    const split = (here) => {
      const path = here.split('>');
      return [path.pop(), path];
    };
    const fits = (k, v) => v === -1 || (Number.isInteger(v) && v >= 0 && v < recipes(k).length);
    function itemWays(c) {
      const out = new Map(),
        pre = c.item + '>';
      for (const key of Object.keys(c.rec).sort()) {
        if (!key.startsWith(pre)) continue;
        const [k, path] = split(key);
        if (!out.has(k) && !path.includes(k) && fits(k, c.rec[key])) out.set(k, c.rec[key]);
      }
      return out;
    }
    function wayAt(c, k, here, path, ways) {
      const rs = recipes(k);
      if (!rs.length || path.includes(k)) return -1;
      const v = c.rec[here];
      if (Number.isInteger(v) && v >= 0 && v < rs.length) return v;
      if (!path.length) return defWayOf(k, true);
      return v === -1 ? -1 : ways.has(k) ? ways.get(k) : defWayOf(k, false);
    }
    const way = (c, here) => {
      const [k, path] = split(here);
      return wayAt(c, k, here, path, itemWays(c));
    };
    const defWay = (c, here) => {
      const [k, path] = split(here);
      return path.includes(k) ? -1 : defWayOf(k, !path.length);
    };
    function pickWay(c, here, w) {
      const [k, path] = split(here),
        rs = recipes(k);
      if (!rs.length || path.includes(k) || (w === -1 && !path.length)) return false;
      const was = wayAt(c, k, here, path, itemWays(c));
      const next = fits(k, w) ? w : defWayOf(k, !path.length);
      if (next === was) return false;
      delete c.rec[here];
      if (wayAt(c, k, here, path, itemWays(c)) !== next) c.rec[here] = next;
      c.plus = c.plus.filter((p) => !p.startsWith(here + '>'));
      return true;
    }
    const pickRec = (c, here, i) => pickWay(c, here, i === -1 ? NaN : i);
    function pickItemWay(c, here, w) {
      const k = lastOf(here);
      if (k === c.item) return pickWay(c, k, w);
      if (!recipes(k).length) return false;
      const def = defWayOf(k, false),
        next = fits(k, w) ? w : def,
        end = '>' + k;
      const recs = Object.keys(c.rec).filter((p) => p.endsWith(end));
      let same = recs.every((p) => next !== def && c.rec[p] === next);
      const places = [],
        drop = [];
      for (const [p, nd] of walk(c, null)) {
        if (nd.k !== k || split(p)[1].includes(k)) continue;
        const v = nd.made ? nd.ri : -1;
        same = same && v === next;
        places.push(p);
        if (v !== next) drop.push(p + '>');
      }
      if (same) return false;
      for (const p of recs) delete c.rec[p];
      if (next !== def) c.rec[places.length ? places.sort()[0] : here] = next;
      c.plus = c.plus.filter((p) => !drop.some((d) => p.startsWith(d)));
      return true;
    }
    const pickGather = (c, here) => pickItemWay(c, here, -1);
    function pickCraft(c, here, i) {
      const k = lastOf(here),
        shut = k !== c.item && !c.open.includes(k);
      if (shut) c.open.push(k);
      return pickItemWay(c, here, i === -1 ? NaN : i) || shut;
    }

    // Walks the full tree. A place is a path "a>b>c" of item keys from the root, with its own quantity n.
    // made - place is crafted by recipe r (index ri), its inputs sit below it; otherwise it is gathered or
    // taken as is. frac: {item: share of the needed amount that drops by itself as a byproduct}; null on the
    // first pass, where a recipe that gives the item only as a byproduct (side) gets zero repeats.
    function walk(c, frac) {
      const nodes = new Map(),
        ways = itemWays(c);
      (function go(k, n, path, here) {
        const w = wayAt(c, k, here, path, ways),
          made = w >= 0,
          r = made ? recipes(k)[w] : null;
        const times = !made ? 0 : r.side ? (frac ? spared((n * (1 - (frac[k] || 0))) / r.q) : 0) : crafts(n, r);
        nodes.set(here, { k, n, made, r, times, ri: made ? w : 0 });
        if (made) {
          const down = path.concat(k);
          for (const [a, q] of r.in) go(a, times * q, down, here + '>' + a);
        }
      })(c.item, c.qty, [], c.item);
      return nodes;
    }
    // Two passes: the first (frac = null) finds what is crafted and what drops as a byproduct; the second
    // recomputes the quantities with those drops taken into account. Returns the places and the totals.
    function compute(c) {
      const first = walk(c, null);
      // eff - marked places: the user's marks (c.plus) plus all their ancestors. deep - places that have a
      // mark below them: those are crafted; marked places outside deep must be in hand (raw or ready-made).
      const eff = new Set(),
        deep = new Set(),
        fresh = [];
      for (const p of c.plus) {
        if (!first.has(p)) continue;
        fresh.length = 0;
        for (let i = p.lastIndexOf('>'); i >= 0; i = i > 0 ? p.lastIndexOf('>', i - 1) : -1) {
          const up = p.slice(0, i);
          if (deep.has(up)) break;
          fresh.push(up);
        }
        for (let j = fresh.length - 1; j >= 0; j--) {
          eff.add(fresh[j]);
          deep.add(fresh[j]);
        }
        eff.add(p);
      }
      // Byproducts. byp[item] = {n: how many drop by themselves from the marked crafts, from: source names};
      // fell(k) is that n; need[k] - amount wanted via side recipes; frac[k] = min(1, fell / need).
      // The second pass re-walks the tree with frac, so a side recipe is repeated only for the shortfall.
      const t1 = totals(first, eff, deep),
        byp = {},
        frac = {},
        src = {},
        need = {},
        rows = {};
      for (const x of t1.craft)
        for (const [b, e] of x.r.by) {
          if (!x.times) continue;
          const o = byp[b] || (byp[b] = { n: 0, from: [] }),
            seen = src[b] || (src[b] = new Set());
          o.n += x.times * e;
          if (!seen.has(x.k)) {
            seen.add(x.k);
            o.from.push(name(x.k));
          }
        }
      const fell = (k) => (byp[k] || {}).n || 0;
      for (const x of t1.craft) if (x.r.side) need[x.k] = (need[x.k] || 0) + x.n;
      for (const k of Object.keys(need)) frac[k] = Math.min(1, fell(k) / need[k]);
      const nodes = walk(c, frac),
        t2 = totals(nodes, eff, deep);
      for (const x of t2.craft) if (x.r.side) rows[x.k] = (rows[x.k] || 0) + 1;
      for (const x of t2.craft) {
        if (!x.r.side) continue;
        // Row of a side recipe: free - whole units covered by the drops; fell - the same share as a
        // fraction; rest - the remainder repeats are computed for (fell + rest = wanted amount; labels).
        x.free = rows[x.k] > 1 ? Math.floor(x.n * (frac[x.k] || 0) + 1e-9) : Math.min(x.n, Math.floor(fell(x.k)));
        x.rest = x.n * (1 - (frac[x.k] || 0));
        x.fell = x.n * (frac[x.k] || 0);
      }
      return { nodes, eff, deep, byp, raw: t2.raw, craft: t2.craft };
    }
    function usedFor(R) {
      const acc = {};
      for (const [p, nd] of R.nodes) {
        const up = p.lastIndexOf('>');
        if (up < 0 || !R.eff.has(p) || R.deep.has(p)) continue;
        const par = R.nodes.get(p.slice(0, up)).k,
          m = acc[nd.k] || (acc[nd.k] = new Map());
        m.set(par, (m.get(par) || 0) + nd.n);
      }
      const out = {};
      for (const k of Object.keys(acc))
        out[k] = [...acc[k]].sort((a, b) => b[1] - a[1] || name(a[0]).localeCompare(name(b[0]), locale()));
      return out;
    }
    function openAll(c, nodes) {
      const seen = new Set();
      for (const [p, nd] of nodes || walk(c, null)) if (nd.made && p !== c.item) seen.add(nd.k);
      return [...seen];
    }

    function recParts(r) {
      const p = [];
      if (r.un) p.push(T('reverse recipe'));
      if (r.st) p.push(r.st + (r.tier ? ' T' + r.tier : ''));
      if (r.skill) p.push(r.skill + (r.lvl ? ' ' + r.lvl : ''));
      if (r.tool) p.push(toolText(r));
      if (r.avg) p.push(T('avg ×{q} per craft, 10% extra', { q: Math.round(r.q * 100) / 100 }));
      else if (r.q > 1) p.push(T('yields ×{q}', { q: r.q }));
      if (r.by.length) p.push(T('also gives: {list}', { list: r.by.map(([x, e]) => name(x) + ' ≈' + e).join(', ') }));
      return p;
    }
    const recNote = (r) => recParts(r).join(' · ');
    const recLine = (r) => r.in.map(([a, q]) => (q > 1 ? q + ' × ' : '') + name(a)).join(' + ');
    function places(k, me) {
      return (G[k] || [])
        .map((g) => {
          const x = Object.assign({}, g, { toolT: toolTier(g.tool), toolN: toolName(g.tool) });
          x.lack = lack(x, me);
          return x;
        })
        .sort((a, b) => (a.lack.length > 0) - (b.lack.length > 0) || (a.lvl || 0) - (b.lvl || 0));
    }
    const placeLine = (g) =>
      [g.resource, g.skill ? g.skill + (g.lvl ? ' ' + g.lvl : '') : '', g.tool ? toolText(g) : '']
        .filter(Boolean)
        .join(' · ');
    function gatherLines(k, me) {
      const ps = places(k, me),
        out = ps.slice(0, MENU_PLACES).map(placeLine);
      if (ps.length > MENU_PLACES) out.push(T('… {n} more', { n: ps.length - MENU_PLACES }));
      return out;
    }
    function gatherLack(k, me) {
      const ps = places(k, me);
      return ps.length && ps[0].lack.length ? ps[0].lack : [];
    }
    function gatherNote(k, me) {
      const u = [...new Set(places(k, me).map((x) => x.resource))];
      return u.length
        ? T('gather: {list}', { list: u.slice(0, NOTE_PLACES).join(', ') + (u.length > NOTE_PLACES ? '…' : '') })
        : '';
    }
    const gatherTip = (k, me) => {
      const l = gatherLines(k, me);
      return l.length ? T('gather: {list}', { list: l.join('; ') }) : '';
    };

    const ALL = Object.keys(N)
      .filter((k) => (BY[k] || []).length)
      .map((k) => ({ k, s: (N[k] + ' ' + (EN[k] || '')).toLowerCase() }));
    function search(text) {
      const q = String(text || '')
        .trim()
        .toLowerCase();
      if (q.length < 2) return { hits: [], picked: null };
      const words = q.split(/\s+/);
      const hits = ALL.filter((x) => words.every((w) => x.s.includes(w)))
        .sort((a, b) => a.s.length - b.s.length)
        .slice(0, FOUND_MAX)
        .map((x) => x.k);
      const picked = hits.length === 1 || (hits[0] && name(hits[0]).toLowerCase() === q) ? hits[0] : null;
      return { hits, picked };
    }
    const has = (k) => Object.prototype.hasOwnProperty.call(N, k) || (BY[k] || []).length > 0 || !!G[k];

    const hit = (k, q) => (name(k) + ' ' + (EN[k] || '')).toLowerCase().includes(q);
    function shown(nodes, q) {
      const out = new Set();
      for (const [p, nd] of nodes) {
        if (!hit(nd.k, q)) continue;
        for (const up of ancestors(p)) out.add(up);
        out.add(p);
      }
      return out;
    }
    // A click on the box of a place: no own mark - add it; otherwise remove it together with every mark below.
    function toggleMark(c, here) {
      if (!c.plus.includes(here)) {
        c.plus.push(here);
        return;
      }
      c.plus = c.plus.filter((p) => p !== here && !p.startsWith(here + '>'));
    }
    const found = (c, nodes, q) =>
      new Set([...nodes].filter(([p, nd]) => p !== c.item && hit(nd.k, q)).map(([p]) => p));
    function plusAll(c, nodes, q) {
      if (!q) {
        c.plus = [...nodes.keys()].filter((p) => p !== c.item);
        return;
      }
      for (const p of found(c, nodes, q)) if (!c.plus.includes(p)) c.plus.push(p);
    }
    function minusAll(c, nodes, q) {
      if (!q) {
        c.plus = [];
        return;
      }
      const f = found(c, nodes, q);
      c.plus = c.plus.filter((p) => !f.has(p));
    }
    function sameMarks(c, nodes) {
      const by = new Map();
      for (const [p, nd] of nodes) {
        if (p === c.item) continue;
        const x = by.get(nd.k) || { paths: [], n: 0, all: false, tails: new Set() };
        x.paths.push(p);
        x.n += nd.n;
        by.set(nd.k, x);
      }
      for (const [k, x] of by) if (x.paths.length < 2) by.delete(k);
      const own = new Set(c.plus);
      for (const q of own) {
        if (!nodes.has(q)) continue;
        for (let i = q.indexOf('>'), j; i >= 0; i = j) {
          j = q.indexOf('>', i + 1);
          if (j < 0) break;
          const x = by.get(q.slice(i + 1, j));
          if (x) x.tails.add(q.slice(j));
        }
      }
      for (const x of by.values()) {
        const tails = [...x.tails];
        x.all = x.paths.every((p) => own.has(p) && tails.every((t) => own.has(p + t) || !nodes.has(p + t)));
      }
      return by;
    }
    function repeats(c, nodes) {
      const by = sameMarks(c, nodes);
      for (const x of by.values()) delete x.tails;
      return by;
    }
    function markSame(c, nodes, k) {
      const x = sameMarks(c, nodes).get(k);
      if (!x) return false;
      if (x.all) {
        const drop = new Set(x.paths);
        c.plus = c.plus.filter((p) => !drop.has(p));
        return true;
      }
      const own = new Set(c.plus);
      for (const p of x.paths)
        for (const q of [p].concat([...x.tails].map((t) => p + t)))
          if (!own.has(q) && nodes.has(q)) {
            own.add(q);
            c.plus.push(q);
          }
      return true;
    }

    return {
      name,
      en: (k) => EN[k] || '',
      tier,
      has,
      recipes,
      setMe,
      defIdx,
      recIdx,
      recOf,
      way,
      defWay,
      pickWay,
      pickRec,
      pickGather,
      pickCraft,
      gathers,
      walk,
      compute,
      usedFor,
      openAll,
      recParts,
      recNote,
      recLine,
      places,
      placeLine,
      gatherLines,
      gatherLack,
      gatherNote,
      gatherTip,
      search,
      hit,
      shown,
      toggleMark,
      plusAll,
      minusAll,
      repeats,
      markSame,
    };
  }

  // Stock icon of the "Select" tree. needAll: item -> amount summed over all places of the tree (nodes from
  // K.compute, the current ways; collapsed branches count, marks do not). The icon compares the stock with
  // that total, so an item has the same icon in every place.
  function needAll(nodes) {
    const out = {};
    for (const nd of nodes.values()) out[nd.k] = (out[nd.k] || 0) + nd.n;
    return out;
  }
  // "Gather" / "Craft" tabs: item -> amount summed over the rows of the tab (one item may have several rows:
  // different recipes, byproducts); the stock icon of each such row compares with this sum.
  function rowsNeed(rows) {
    const out = {};
    for (const x of rows || []) out[x.k] = (out[x.k] || 0) + x.n;
    return out;
  }
  // Sum of a stock list [[storage label, quantity], ...] from the app; anything malformed counts as zero.
  const stockHave = (list) =>
    Array.isArray(list)
      ? list.reduce((s, x) => s + (Array.isArray(x) && Number.isFinite(x[1]) && x[1] > 0 ? x[1] : 0), 0)
      : 0;
  // Level of the icon: 'g' (green) - the stock covers the whole need; 'w' (yellow) - at least half of it;
  // 'd' (white) - less than half but more than zero; 'z' (grey) - nothing in storage. Exactly half is yellow.
  // The icon is always drawn (user decision 12.12): a missing icon shifted the numbers.
  function stockLevel(have, need) {
    if (!(have > 0)) return 'z';
    if (!(need > 0) || have >= need) return 'g';
    return have * 2 >= need ? 'w' : 'd';
  }

  const api = {
    SPARE,
    KEEP,
    QTY_MAX,
    NAME_MAX,
    fmt,
    crafts,
    clampQty,
    snap,
    newCalc,
    setQty,
    setWork,
    entry,
    dirty,
    blank,
    saveWork,
    syncView,
    loadSaved,
    dropSaved,
    rename,
    renameSaved,
    totals,
    rowId,
    stKey,
    blocks,
    lack,
    pct,
    approx,
    bypText,
    norm,
    needAll,
    rowsNeed,
    stockHave,
    stockLevel,
    make,
  };
  if (typeof module === 'object' && module && module.exports && typeof window === 'undefined') module.exports = api;
  else root.calcCore = api;
})(typeof window !== 'undefined' ? window : globalThis);
