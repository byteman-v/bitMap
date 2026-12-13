// Recipe tree of the Info tab (0.3.0): pure layout, no DOM and no bridge. The item is in the middle; to the left
// every way to get it is a frame (recipes, then drops with a chance below 100 %, the "gathered from" frame last), to the right
// every recipe that consumes it is a frame with the other inputs and the product after it. An arrow on a tile
// unfolds the next level in its own direction. Up to SIDE_LIMIT frames per side are shown at once (BRANCH_LIMIT in an
// unfolded branch); the rest sits behind a "more" row and can be added one by one. Runs in the calculator window as
// window.calcTree and in node as module.exports (tests/js/recipetree.test.js). Texts are made by info.js.
(function (root) {
  const SIDE_LIMIT = 8,
    BRANCH_LIMIT = 4,
    GATHER_SHOWN = 4;
  // At most PER_ROW tiles in a row inside a frame; the rest wrap to the next rows of the same frame (less sideways
  // scrolling, user's decision 12.12).
  const PER_ROW = 3;
  // Geometry, px. A tile is a picture with the name under it; a frame holds tiles in a row with its caption on top.
  const G = {
    tileW: 78,
    picW: 52,
    picH: 68,
    nameH: 48,
    gap: 3,
    bigW: 84,
    bigPicW: 72,
    bigPicH: 94,
    step: 84,
    tileGapY: 6,
    pad: 8,
    capH: 12,
    plusW: 16,
    charW: 9,
    gapX: 40,
    outGap: 30,
    rowGap: 14,
    moreH: 22,
    moreW: 170,
    noteH: 22,
    top: 22,
    margin: 12,
    minW: 150,
    loneH: 30,
  };
  G.tileH = G.picH + G.gap + G.nameH;
  G.frameH = G.capH + G.tileH + 6;
  G.picMid = G.capH + G.picH / 2;

  const num = (v) => (typeof v === 'number' && isFinite(v) ? v : null);
  const kindOf = (k) => (k === 1 || k === 'cargo' ? 1 : 0);
  const chanceOf = (c) => (typeof c === 'number' && c < 1 ? c : null);
  const SUM_EPS = 1e-9;

  // Card fields -> tile. Only what the page needs; "src" - there are ways to get it, "use" - it is consumed somewhere.
  function tileOf(t) {
    return {
      kind: t.kind === 0 || t.kind === 1 ? t.kind : null,
      id: Number.isInteger(t.id) ? t.id : null,
      name: t.name || null,
      qty: num(t.qty),
      tier: Number.isInteger(t.tier) ? t.tier : null,
      rarity: Number.isInteger(t.rarity) ? t.rarity : 0,
      icon: t.icon === true,
      src: t.src === true,
      use: t.use === true,
    };
  }

  // One recipe - one frame. A recipe that yields a container is listed by the app once per outcome (the same
  // recipe number); such entries are grouped here by that number, in the order of their first appearance. Entries
  // without a number are never merged (no guessing by equal text).
  function byRecipe(list) {
    const groups = [],
      at = new Map();
    list.forEach((e) => {
      const r = e && Number.isInteger(e.recipe) ? e.recipe : null;
      if (r != null && at.has(r)) {
        at.get(r).push(e);
        return;
      }
      const g = [e];
      groups.push(g);
      if (r != null) at.set(r, g);
    });
    return groups;
  }
  // Outcomes of one recipe for one product -> quantity range and chance. The outcomes of a container list are
  // exclusive, so the chance to get the product at all is their sum; an outcome without a chance is certain.
  function amount(parts) {
    const qs = parts.map((p) => p.qty).filter((q) => q != null);
    const sure = parts.some((p) => p.chance == null);
    // Outcomes that add up to 100 % may give 0.9999999999999999 in floating point: a sum within SUM_EPS of 1 is 1.
    const sum = parts.reduce((a, p) => a + p.chance, 0);
    return {
      min: qs.length ? Math.min(...qs) : null,
      max: qs.length ? Math.max(...qs) : null,
      chance: sure ? null : sum > 1 - SUM_EPS ? 1 : sum,
      parts,
    };
  }
  // Ways to get an item, in order: recipes, then recipes that give it with a chance (container outcomes), then one
  // "gathered from" frame (resources: text tiles with a picture where there is one, never unfolded; one tile per
  // resource, the best level first).
  // Container outcomes that add up to 100 % (within SUM_EPS) are an ordinary recipe: the frame stays among the
  // recipes, in the app's order (user's decision 12.12); only a sum below 100 % is a drop.
  function leftWays(card) {
    const needs = Array.isArray(card && card.needs) ? card.needs : [];
    const way = (g) => {
      const n = g[0],
        a = amount(g.map((e) => ({ qty: num(e.out_qty), chance: chanceOf(e.chance) })));
      return {
        kind: a.chance != null && a.chance < 1 ? 'drop' : 'recipe',
        recipe: Number.isInteger(n.recipe) ? n.recipe : null,
        cap: {
          skill: n.skill || null,
          level: num(n.level),
          station: n.station || null,
          tier: num(n.tier),
          out: a.min,
          outMax: a.max,
          chance: a.chance,
          parts: a.parts,
        },
        tiles: (Array.isArray(n.inputs) ? n.inputs : []).map(tileOf),
      };
    };
    const all = byRecipe(needs).map(way);
    const out = all.filter((w) => w.kind === 'recipe').concat(all.filter((w) => w.kind === 'drop'));
    const ext = Array.isArray(card && card.extract) ? card.extract : [],
      seen = new Set(),
      places = [];
    // A place tile is kind 'resource' with the place's id (res_id) and its picture flag: the page asks for its icon
    // (info_icon), but the tile stays text - never a link, never unfolded (text: true).
    ext.forEach((x) => {
      const r = x && x.resource ? String(x.resource) : '';
      if (!r || seen.has(r)) return;
      seen.add(r);
      const id = Number.isInteger(x.res_id) && x.res_id > 0 ? x.res_id : null;
      places.push({
        kind: 'resource',
        id,
        name: r,
        qty: null,
        tier: null,
        rarity: 0,
        icon: id != null && x.icon === true,
        src: false,
        use: false,
        text: true,
        skill: x.skill || null,
        level: num(x.level),
        chance: chanceOf(x.chance),
      });
    });
    if (places.length) out.push({ kind: 'gather', cap: {}, tiles: places });
    return out;
  }

  // Recipes that consume the item: one frame per recipe with the other inputs (the item itself left out) and its
  // products after it, one tile per product. Outcomes with the same product make one tile: quantity min..max,
  // chance summed, the breakdown in parts.
  function rightWays(card) {
    const uses = Array.isArray(card && card.uses) ? card.uses : [];
    const ck = kindOf(card && card.kind),
      cid = card && card.id;
    return byRecipe(uses).map((g) => {
      const u = g[0],
        prods = [],
        at = new Map();
      g.forEach((e) => {
        const k = e.out_kind + ':' + e.out_id;
        if (!at.has(k)) {
          const p = { e, parts: [] };
          at.set(k, p);
          prods.push(p);
        }
        at.get(k).parts.push({ qty: num(e.out_qty), chance: chanceOf(e.chance) });
      });
      return {
        kind: 'use',
        recipe: Number.isInteger(u.recipe) ? u.recipe : null,
        cap: {
          skill: u.skill || null,
          level: num(u.level),
          station: u.station || null,
          tier: num(u.tier),
          need: num(u.need_qty),
          chance: null,
        },
        tiles: (Array.isArray(u.inputs) ? u.inputs : []).filter((i) => !(i.kind === ck && i.id === cid)).map(tileOf),
        outs: prods.map(({ e, parts }) => {
          const a = amount(parts);
          return Object.assign(
            tileOf({
              kind: e.out_kind,
              id: e.out_id,
              name: e.out,
              qty: a.min,
              tier: e.out_tier,
              rarity: e.out_rarity,
              icon: e.out_icon,
              src: e.out_src,
              use: e.out_use,
            }),
            { qtyMax: a.max, chance: a.chance, parts, sell: num(e.out_sell) || 0, buy: num(e.out_buy) || 0 },
          );
        }),
      };
    });
  }

  // Which of n ways are shown: the first `limit` and every picked one, in their own order; the rest are hidden.
  function visible(n, limit, picked) {
    const idx = [],
      hidden = [];
    for (let i = 0; i < n; i++) (i < limit || (picked && picked.has(i)) ? idx : hidden).push(i);
    return { idx, hidden, rest: hidden.length };
  }

  const linkable = (t) => (t.kind === 0 || t.kind === 1) && Number.isInteger(t.id) && t.id > 0;

  // Order of the "used to make" side (0.3.0, user's decision 12.12): "orders" - most market orders first (a frame
  // with several products counts its best one), "name" - by the first product's name, "level" - by skill level (as
  // the app sends them). mineFirst with known levels: recipes the player's level allows go first, in any order.
  // Ties keep the app's order (sort is stable). The left side is never re-sorted.
  const ordersOf = (w) => Math.max(0, ...(w.outs || []).map((o) => (o.sell || 0) + (o.buy || 0)));
  const nameOf = (w) => String((w.outs && w.outs[0] && w.outs[0].name) || '');
  const byLevel = (a, b) => (a.cap.level == null) - (b.cap.level == null) || (a.cap.level || 0) - (b.cap.level || 0);
  function sortUses(ways, order, opts) {
    const lv = opts && opts.levels && typeof opts.levels === 'object' ? opts.levels : null;
    const mine = !!(opts && opts.mineFirst !== false && lv);
    const ok = (w) => !w.cap.skill || w.cap.level == null || w.cap.level <= (lv[w.cap.skill] || 1);
    const byName = (a, b) => nameOf(a).localeCompare(nameOf(b));
    const cmp =
      order === 'orders'
        ? (a, b) => ordersOf(b) - ordersOf(a) || byLevel(a, b) || byName(a, b)
        : order === 'name'
          ? (a, b) => byName(a, b) || byLevel(a, b)
          : order === 'level'
            ? byLevel
            : () => 0;
    return ways.slice().sort((a, b) => (mine ? ok(b) - ok(a) : 0) || cmp(a, b));
  }

  // Paths and picked ways must survive a re-sort of the right side (market orders came, the player's levels came):
  // a right frame is known by its recipe number ("r" + number), an entry without one by its place in the app's
  // order, taken before sorting. The left side is never re-sorted: its frames keep their place in the list as the key.
  function branch(side, path, card, depth, st, cards) {
    const opts = st.opts,
      keys = new Map();
    const raw = side === 'L' ? leftWays(card) : rightWays(card);
    if (side !== 'L') raw.forEach((w, i) => keys.set(w, w.recipe != null ? 'r' + w.recipe : i));
    const ways =
      side === 'L'
        ? raw
        : sortUses(raw, card && card.uses_order, { levels: opts.levels, mineFirst: card && card.mine_first !== false });
    const main = ways.filter((w) => w.kind !== 'gather'),
      gather = ways.find((w) => w.kind === 'gather');
    const keyAt = (i) => (keys.has(main[i]) ? keys.get(main[i]) : i);
    const got = st.picked && st.picked.get(path);
    const v = visible(
      main.length,
      depth ? BRANCH_LIMIT : SIDE_LIMIT,
      got && new Set(main.map((w, i) => (got.has(keyAt(i)) ? i : -1))),
    );
    const frames = v.idx.map((i) => frame(side, path + '.' + keyAt(i), main[i], keyAt(i), depth, st, cards));
    if (gather) frames.push(frame(side, path + '.g', gather, 'g', depth, st, cards));
    return {
      side,
      path,
      frames,
      rest: v.rest,
      hidden: v.hidden.map((i) => ({ i: keyAt(i), way: main[i] })),
      state: 'ok',
    };
  }
  function kidBranch(side, t, depth, st, cards) {
    const c = cards ? cards(t.kind, t.id) : undefined;
    if (c === undefined) return { side, path: t.path, frames: [], rest: 0, hidden: [], state: 'loading' };
    if (!c) return { side, path: t.path, frames: [], rest: 0, hidden: [], state: 'failed' };
    const b = branch(side, t.path, Object.assign({}, c, { kind: t.kind, id: t.id }), depth + 1, st, cards);
    if (!b.frames.length) b.state = 'empty';
    return b;
  }
  function frame(side, path, way, i, depth, st, cards) {
    const open = (p) => !!(st.open && st.open.has(p));
    const f = { side, path, i, kind: way.kind, cap: way.cap, tiles: [], kids: [], outs: [], extra: [] };
    const tiles = way.kind === 'gather' ? way.tiles.slice(0, GATHER_SHOWN) : way.tiles;
    if (way.kind === 'gather') f.extra = way.tiles.slice(GATHER_SHOWN);
    f.tiles = tiles.map((t, j) => {
      const p = path + '.' + j;
      const can = side === 'L' && !t.text && t.src && linkable(t);
      return Object.assign({}, t, { path: p, can, open: can && open(p), link: !t.text && linkable(t) });
    });
    if (side === 'L') f.kids = f.tiles.filter((t) => t.open).map((t) => kidBranch('L', t, depth, st, cards));
    if (way.outs) {
      f.outs = way.outs.map((o, j) => {
        // The product's path holds its kind and id, not its place in the frame (a product that cannot be a link - its place).
        const p = path + '.o' + (linkable(o) ? o.kind + ':' + o.id : j),
          can = o.use && linkable(o);
        const t = Object.assign({}, o, { path: p, can, open: can && open(p), link: linkable(o) });
        t.kid = t.open ? kidBranch('R', t, depth, st, cards) : null;
        return t;
      });
      f.kids = f.outs.filter((o) => o.kid).map((o) => o.kid);
    }
    return f;
  }

  // The whole tree for a card and a state: {center, left, right}; center is the card's own tile.
  // opts = {levels: {skill name: level} | null} - the player's levels from the calculator (for "mine first").
  function build(card, st, cards, opts) {
    st = Object.assign({}, st || {}, { opts: opts || {} });
    const t = card && card.tile ? card.tile : {};
    const center = Object.assign(
      tileOf(Object.assign({}, t, { kind: kindOf(card && card.kind), id: card && card.id, name: card && card.name })),
      { path: 'C', can: false, open: false, link: false },
    );
    return { center, left: branch('L', 'L', card, 0, st, cards), right: branch('R', 'R', card, 0, st, cards) };
  }

  // Grid of a frame: cells (tiles and the "+N" tile), rows of at most PER_ROW, the frame height, and where lines meet
  // it - the middle of the picture row for one row, the middle of the frame for more.
  // A right frame without tiles (the item is the only input) is a low box holding just "xN", level with the
  // picture of its product: boxY/boxH - where the box is drawn inside the frame's slot (review of 12.12).
  function grid(f) {
    const n = f.tiles.length + (f.extra.length ? 1 : 0);
    if (f.side === 'R' && !n) {
      return {
        n,
        rows: 1,
        cols: 0,
        h: G.picMid + G.loneH / 2,
        mid: G.picMid,
        boxY: G.picMid - G.loneH / 2,
        boxH: G.loneH,
      };
    }
    const rows = Math.max(1, Math.ceil(n / PER_ROW)),
      cols = Math.min(n, PER_ROW);
    const h = G.capH + rows * G.tileH + (rows - 1) * G.tileGapY + 6;
    return { n, rows, cols, h, mid: rows === 1 ? G.picMid : h / 2, boxY: 0, boxH: h };
  }
  const cellX = (j) => (j % PER_ROW) * G.step;
  const cellY = (j) => G.capH + Math.floor(j / PER_ROW) * (G.tileH + G.tileGapY);
  // natW - the width the content needs; a frame is never narrower than G.minW (so that its caption shows the
  // station), the content is then centred in it.
  const natW = (f) => {
    const c = grid(f).cols;
    if (f.side === 'L') return G.pad * 2 + Math.max(1, c) * G.step - (G.step - G.tileW);
    return G.pad * 2 + leadW(f) + (c ? c * G.step - (G.step - G.tileW) : 0);
  };
  const frameW = (f) => Math.max(G.minW, natW(f));
  const outsTop = (f) => Math.max(G.capH, grid(f).mid - G.picH / 2 - ((f.outs.length - 1) * (G.tileH + G.rowGap)) / 2);
  // Right frame lead: "×N" - how much of the item the frame grows from goes into the recipe - then "+" when other
  // inputs follow (change of 12.12: the number is here, not in the frame caption).
  const needText = (f) => (f.cap && f.cap.need != null ? '×' + f.cap.need : '');
  const leadW = (f) => needText(f).length * G.charW + (needText(f) ? 4 : 0) + (f.tiles.length ? G.plusW : 0);
  function branchH(b) {
    let h = b.frames.reduce((s, f, k) => s + (k ? G.rowGap : 0) + blockH(f), 0);
    if (b.rest) h += (h ? G.rowGap : 0) + G.moreH;
    if (b.state !== 'ok') h += (h ? G.rowGap : 0) + G.noteH;
    return h;
  }
  const outSlot = (o) => Math.max(G.tileH, o.kid ? branchH(o.kid) - G.capH : 0);
  function blockH(f) {
    const fh = grid(f).h;
    if (f.side === 'R') {
      const outs = f.outs.reduce((h, o, k) => h + (k ? G.rowGap : 0) + outSlot(o), 0);
      return Math.max(fh, f.outs.length ? outsTop(f) + outs + 6 : 0);
    }
    return Math.max(
      fh,
      f.kids.reduce((h, b, k) => h + (k ? G.rowGap : 0) + branchH(b), 0),
    );
  }
  const plainFrameH = (f) =>
    f.side === 'R' && f.outs.length
      ? Math.max(grid(f).h, outsTop(f) + f.outs.length * G.tileH + (f.outs.length - 1) * G.rowGap + 6)
      : grid(f).h;
  function plainH(b) {
    const n = b.frames.length;
    return n
      ? b.frames.reduce((h, f) => h + plainFrameH(f), 0) + (n - 1) * G.rowGap + (b.rest ? G.rowGap + G.moreH : 0)
      : 0;
  }

  // Geometry for the page: every frame, tile, "+", line, "more" row and note with its place, the size of the
  // whole drawing and the centre. Left frames are aligned by their right edge, right frames by their left edge; an
  // unfolded branch starts at the top of its frame and pushes only what is below it. Both first-level stacks are
  // centred on the centre tile (measured without unfolded branches, so unfolding never moves the centre).
  function layout(tree) {
    const out = {
      frames: [],
      tiles: [],
      pluses: [],
      lines: [],
      mores: [],
      notes: [],
      labels: [],
      center: null,
      w: 0,
      h: 0,
    };
    const half = G.bigPicW / 2;
    const cy = G.top + Math.max(G.frameH, plainH(tree.left), plainH(tree.right)) / 2;
    const ct = { x: -G.bigW / 2, y: cy - G.bigPicH / 2, tile: tree.center, side: 'C', big: true };
    out.tiles.push(ct);
    out.center = ct;
    function place(b, edge, y, hook) {
      let cur = y;
      b.frames.forEach((f, k) => {
        if (k) cur += G.rowGap;
        const g = grid(f),
          w = frameW(f),
          x = b.side === 'L' ? edge - w : edge;
        const fr = {
          x,
          y: cur + g.boxY,
          w,
          h: g.boxH,
          side: b.side,
          kind: f.kind,
          cap: f.cap,
          path: f.path,
          extra: f.extra,
          rows: g.rows,
        };
        out.frames.push(fr);
        const mid = cur + g.mid;
        if (b.side === 'L') out.lines.push({ x1: x + w, y1: mid, x2: hook.x, y2: hook.y, hot: hook.hot });
        else out.lines.push({ x1: hook.x, y1: hook.y, x2: x, y2: mid, hot: hook.hot });
        const off = Math.floor((w - natW(f)) / 2);
        const tx0 = x + G.pad + off + (b.side === 'R' ? leadW(f) : 0);
        if (b.side === 'R')
          out.pluses.push({ x: x + G.pad + off, y: cur + G.picMid, need: f.cap.need, plus: f.tiles.length > 0 });
        const kidsAt = [];
        f.tiles.forEach((t, j) => {
          const tile = { x: tx0 + cellX(j), y: cur + cellY(j), tile: t, side: b.side };
          out.tiles.push(tile);
          if (t.open) kidsAt.push({ x, y: tile.y + G.picH / 2 });
        });
        if (f.extra.length) {
          const j = f.tiles.length;
          out.tiles.push({ x: tx0 + cellX(j), y: cur + cellY(j), side: b.side, more: f.extra });
        }
        let ky = cur;
        if (b.side === 'L') {
          f.kids.forEach((kb, k) => {
            if (k) ky += G.rowGap;
            place(kb, x - G.gapX, ky, { x: kidsAt[k].x, y: kidsAt[k].y, hot: true });
            ky += branchH(kb);
          });
        } else {
          const ox = x + w + G.outGap;
          let oy = cur + outsTop(f);
          f.outs.forEach((o, k) => {
            if (k) oy += G.rowGap;
            const pm = oy + G.picH / 2;
            out.lines.push({ x1: x + w, y1: mid, x2: ox + (G.tileW - G.picW) / 2, y2: pm, hot: false });
            out.tiles.push({ x: ox, y: oy, tile: o, side: 'R', product: true });
            if (o.kid)
              place(o.kid, ox + G.tileW + G.gapX, oy - G.capH, { x: ox + (G.tileW + G.picW) / 2, y: pm, hot: true });
            oy += outSlot(o);
          });
        }
        cur += blockH(f);
      });
      if (b.rest) {
        if (b.frames.length) cur += G.rowGap;
        out.mores.push({
          x: b.side === 'L' ? edge - G.moreW : edge,
          y: cur,
          w: G.moreW,
          side: b.side,
          path: b.path,
          rest: b.rest,
          hidden: b.hidden,
        });
        cur += G.moreH;
      }
      if (b.state !== 'ok') {
        if (cur > y) cur += G.rowGap;
        out.notes.push({
          x: b.side === 'L' ? edge - G.moreW : edge,
          y: cur,
          w: G.moreW,
          side: b.side,
          state: b.state,
          path: b.path,
        });
        cur += G.noteH;
      }
    }
    place(tree.left, -half - G.gapX, cy - plainH(tree.left) / 2, { x: -half, y: cy, hot: false });
    place(tree.right, half + G.gapX, cy - plainH(tree.right) / 2, { x: half, y: cy, hot: false });
    if (tree.left.frames.length) out.labels.push({ side: 'L', x: -half - G.gapX, y: 0 });
    if (tree.right.frames.length) out.labels.push({ side: 'R', x: half + G.gapX, y: 0 });
    let minX = Infinity,
      maxX = -Infinity,
      maxY = 0;
    const box = (x, y, w, h) => {
      minX = Math.min(minX, x);
      maxX = Math.max(maxX, x + w);
      maxY = Math.max(maxY, y + h);
    };
    out.frames.forEach((f) => box(f.x, f.y, f.w, f.h));
    out.tiles.forEach((t) => box(t.x, t.y, t.big ? G.bigW : G.tileW, t.big ? G.bigPicH + G.gap + G.nameH : G.tileH));
    out.mores.forEach((m) => box(m.x, m.y, m.w, G.moreH));
    out.notes.forEach((m) => box(m.x, m.y, m.w, G.noteH));
    out.labels.forEach((l) => box(l.side === 'L' ? l.x - G.moreW : l.x, l.y, G.moreW, 14));
    const dx = G.margin - minX;
    const mv = (o) => {
      o.x += dx;
    };
    [out.frames, out.tiles, out.pluses, out.mores, out.notes, out.labels].forEach((a) => a.forEach(mv));
    out.lines.forEach((l) => {
      l.x1 += dx;
      l.x2 += dx;
    });
    out.w = Math.ceil(maxX - minX + 2 * G.margin);
    out.h = Math.ceil(maxY + G.margin);
    return out;
  }

  // A smooth line from one point to another (cubic, horizontal at both ends) as SVG path data.
  function curve(l) {
    const r = (v) => Math.round(v * 10) / 10,
      m = r((l.x1 + l.x2) / 2);
    return (
      'M' + r(l.x1) + ' ' + r(l.y1) + ' C' + m + ' ' + r(l.y1) + ' ' + m + ' ' + r(l.y2) + ' ' + r(l.x2) + ' ' + r(l.y2)
    );
  }
  // The line layer as markup: numbers only (anything else is dropped), so it is safe for innerHTML.
  function svg(lines, w, h) {
    const ok = (v) => typeof v === 'number' && isFinite(v);
    if (!ok(w) || !ok(h)) return '';
    const paths = lines
      .filter((l) => ok(l.x1) && ok(l.y1) && ok(l.x2) && ok(l.y2))
      .map((l) => '<path class="' + (l.hot ? 'mm-rtlh' : 'mm-rtl0') + '" d="' + curve(l) + '"/>')
      .join('');
    return '<svg width="' + Math.round(w) + '" height="' + Math.round(h) + '" aria-hidden="true">' + paths + '</svg>';
  }

  // One row of the "more" list (user's decision 12.12: just the recipe's name, no quantities). Right side - the
  // product names, comma-separated; left side - the input names joined by " + " (the product is always the item
  // itself) and the chance of a drop. The full recipe with quantities is in `full` (the row's tooltip). Names the
  // reference does not have are "#id"; fmt formats quantities.
  function wayText(way, side, item, fmt) {
    const f = fmt || String;
    const nm = (t) => t.name || '#' + t.id;
    const range = (a, b) =>
      a == null ? '' : b != null && b !== a ? ' ×' + f(a) + '–' + f(b) : a !== 1 ? ' ×' + f(a) : '';
    const withQty = (list) => list.map((t) => nm(t) + ' ×' + f(t.qty == null ? 1 : t.qty)).join(' + ');
    if (side === 'L') {
      return {
        text: way.tiles.map(nm).join(' + '),
        chance: way.cap.chance != null ? way.cap.chance : null,
        full: withQty(way.tiles) + ' → ' + nm(item) + range(way.cap.out, way.cap.outMax),
      };
    }
    const ins = [Object.assign({}, item, { qty: way.cap.need })].concat(way.tiles);
    return {
      text: way.outs.map(nm).join(', '),
      chance: null,
      full: withQty(ins) + ' → ' + way.outs.map((o) => nm(o) + range(o.qty, o.qtyMax)).join(', '),
    };
  }

  // State changes. Folding a tile also forgets what was unfolded and picked under it.
  function toggle(st, path) {
    if (st.open.has(path)) {
      st.open.delete(path);
      for (const p of [...st.open]) if (p.startsWith(path + '.')) st.open.delete(p);
      for (const p of [...st.picked.keys()]) if (p === path || p.startsWith(path + '.')) st.picked.delete(p);
      return false;
    }
    st.open.add(path);
    return true;
  }
  // i - the key of a way as the "more" list gives it (hidden[].i): a place in the list or "r" + recipe number.
  function pick(st, path, i) {
    if (!(Number.isInteger(i) && i >= 0) && !(typeof i === 'string' && /^r-?\d+$/.test(i))) return;
    if (!st.picked.has(path)) st.picked.set(path, new Set());
    st.picked.get(path).add(i);
  }
  // "Pick all": every hidden way of this branch at once.
  const pickAll = (st, path, hidden) => (hidden || []).forEach((h) => pick(st, path, h.i));

  const api = {
    SIDE_LIMIT,
    BRANCH_LIMIT,
    GATHER_SHOWN,
    PER_ROW,
    G,
    leftWays,
    rightWays,
    visible,
    build,
    layout,
    curve,
    svg,
    wayText,
    toggle,
    pick,
    pickAll,
    sortUses,
    ordersOf,
    newState: () => ({ open: new Set(), picked: new Map() }),
  };
  if (typeof module === 'object' && module && module.exports && typeof window === 'undefined') module.exports = api;
  else root.calcTree = api;
})(typeof window !== 'undefined' ? window : globalThis);
