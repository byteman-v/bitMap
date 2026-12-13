// The Info tab of the calculator window: item search (field, tier row, up to 15 rows) and the item card - name,
// stats, recipes and prices by region - with navigation by item names, "back" and "forward". Moved here from the map page
// in 0.2.0. The page (calc.js) owns the tab switch and the saved state; this file draws into the box it is given.
(function () {
  const core = window.mmCore,
    LANG = window.mmI18n;
  if (!core || !LANG || window.calcInfo) return;
  const T = LANG.t,
    fmtN = core.fmtNum;
  const ICONS = window.mmIcons || {};
  let env = null,
    box = null,
    el = null;
  const api = () => env.api(),
    safe = (p) => env.safe(p);
  let pricing = false,
    priceReq = 0,
    priceLoading = false,
    loadTimer = null;
  function stopLoad() {
    clearInterval(loadTimer);
    loadTimer = null;
  }
  let searchOpen = false;
  const SEARCH = { kind: 'search', id: 0 };
  const sq = { query: '', tier: 0, items: [], sel: -1, timer: null, req: 0, done: false };
  const HIST_MAX = 30;
  let cardHist = [],
    cardCur = null;
  let cardFwd = [];
  let last = null;
  const kindName = (k) => (k === 1 || k === 'cargo' ? 'cargo' : 'item');
  const canLink = (k, id) => (k === 0 || k === 1 || k === 'item' || k === 'cargo') && Number.isInteger(id) && id > 0;
  // A gathering place tile (kind 'resource', recipetree.js): it may get a picture (info_icon), but it is never a link -
  // canLink stays false for it, so no click, no arrow and no "Calculate".
  const isPlace = (t) => t.kind === 'resource' && Number.isInteger(t.id) && t.id > 0;
  // Kind for info_icon: the icon memory key keeps the kind ('0:9' - item 9, 'resource:9' - place 9), so the two never mix.
  const iconKind = (k) => (k === 'resource' ? k : kindName(Number(k)));
  let told = '';
  const stateJson = () => JSON.stringify(window.calcInfo.state());
  const changed = () => {
    const now = stateJson();
    if (now === told) return;
    told = now;
    if (env && env.changed) env.changed();
  };
  const sec = (text) => el('div', 'mm-sec', text);
  // Recipe tree (0.3.0, item 3 of the release; replaces the text lists "how to get" and "used to make"). The layout
  // is computed by ui/calc/recipetree.js (window.calcTree, pure functions); here it becomes absolutely placed
  // elements in a scrollable box, the lines are one SVG made of numbers only. A click on a tile opens that item's
  // card (openCard, with "back"/"forward"); the yellow arrow unfolds the next level - the unfolded item's card comes
  // from info_card, cached for this card only. Unfolded branches are not remembered: a new card starts with one level.
  const RT = window.calcTree;
  // The attribution the studio's licence asks for when its assets (the icons) are used - kept in English on purpose.
  const ICON_CREDIT = 'Based on BitCraft assets by Clockwork Labs';
  let tree = null;
  const keyOf = (k, id) => k + ':' + id;
  // Frame caption: the station first (review of 12.12 - it was the part cut off), then the skill and the output.
  // What does not fit the frame's width is dropped from the end (the skill first); the tooltip always has it all.
  // -> [shown text, chance, full text].
  const CAP_CHAR = 6.25;
  function treeCaption(f) {
    const cap = f.cap || {};
    if (f.kind === 'gather') return [T('Gathered from'), '', T('Gathered from')];
    const skill = cap.skill ? cap.skill + (cap.level != null ? ' ' + cap.level : '') : T('No skill');
    const station =
      cap.station || cap.tier ? (cap.station || '') + (cap.tier ? (cap.station ? ' T' : 'T') + cap.tier : '') : '';
    const out =
      cap.out != null && (cap.out !== 1 || (cap.outMax != null && cap.outMax !== cap.out))
        ? '→ ×' + qtyRange(cap.out, cap.outMax)
        : '';
    const cp = cap.chance != null && cap.chance < 1 ? core.fmtChance(cap.chance) : '';
    const ch = cp ? ' · ' + T('chance {p}', { p: cp }) : '';
    const join = (a) => a.filter(Boolean).join(' · ');
    const full = join([station, skill, out]);
    const room = typeof f.w === 'number' ? (f.w - 26) / CAP_CHAR - ch.length : Infinity;
    const shown =
      [full, join([station || skill, out]), station || skill].find((s) => s.length <= room) || station || skill;
    return [shown, ch, full];
  }
  const qtyRange = (a, b) => (b != null && b !== a ? fmtN(a) + '–' + fmtN(b) : fmtN(a));
  // Breakdown of merged outcomes for a tooltip: one line per outcome, "×5 — chance 25 %".
  const breakdown = (parts) =>
    Array.isArray(parts) && parts.length > 1
      ? parts
          .map(
            (p) =>
              '×' + fmtN(p.qty) + (p.chance != null ? ' — ' + T('chance {p}', { p: core.fmtChance(p.chance) }) : ''),
          )
          .join('\n')
      : '';
  const shortName = (n) => {
    const w = String(n || '')
      .trim()
      .split(/\s+/);
    return w[w.length - 1] || '?';
  };
  function treeTile(x) {
    const t = x.tile || {};
    const d = el(
      'div',
      'mm-rtt' +
        (x.big ? ' mm-rtbig' : '') +
        ' mm-r' +
        (Number.isInteger(t.rarity) && t.rarity >= 0 && t.rarity <= 6 ? t.rarity : 0),
    );
    d.style.left = x.x + 'px';
    d.style.top = x.y + 'px';
    const pic = el('div', 'mm-rtp');
    if (x.more) {
      pic.append(el('span', 'mm-rtx', '+' + x.more.length));
      d.title = x.more.map((p) => p.name + (p.chance != null ? ' · ' + core.fmtChance(p.chance) : '')).join('\n');
      d.append(pic);
      return d;
    }
    const name = t.name || (t.id != null ? T('#{id}', { id: t.id }) : '?');
    const txt = el('span', 'mm-rtx', shortName(name));
    pic.append(txt);
    if (t.tier) pic.append(el('span', 'mm-rtr', 'T' + t.tier));
    if (t.text && t.chance != null) pic.append(el('span', 'mm-rtq mm-rtch', core.fmtChance(t.chance)));
    else if (t.qty != null && !(x.product && t.qty === 1 && (t.qtyMax == null || t.qtyMax === 1)))
      pic.append(el('span', 'mm-rtq', qtyRange(t.qty, t.qtyMax)));
    // Outcomes that add up to 100 % have no chance text: no badge element at all (user's decision 12.12).
    const pct = x.product && t.chance != null ? core.fmtChance(t.chance) : '';
    if (pct) pic.append(el('span', 'mm-rtc mm-rtch', pct));
    const orders = x.product ? (t.sell || 0) + (t.buy || 0) : 0;
    if (orders > 0) {
      const o = el('span', 'mm-rto', fmtN(orders));
      o.title = T('orders on the market: {n}', { n: fmtN(orders) });
      pic.append(o);
    }
    const nm = el('div', 'mm-rtn', name);
    d.append(pic, nm);
    d.title =
      name +
      (t.tier ? ' · T' + t.tier : '') +
      (t.text && t.skill ? ' · ' + t.skill + (t.level != null ? ' ' + t.level : '') : '');
    const parts = x.product ? breakdown(t.parts) : '';
    if (parts) d.title += '\n' + parts;
    if (t.link && !x.big) {
      d.classList.add('mm-clk');
      pic.onclick = nm.onclick = () => openCard(kindName(t.kind), t.id);
    }
    if (t.can) {
      const a = el(
        'span',
        'mm-rta' + (x.side === 'L' ? ' mm-rtal' : ' mm-rtar') + (t.open ? ' on' : ''),
        x.side === 'L' ? '‹' : '›',
      );
      a.title = t.open ? T('Fold') : x.side === 'L' ? T('Show how to get it') : T('Show what it is used for');
      a.onclick = (e) => {
        if (e && e.stopPropagation) e.stopPropagation();
        return toggleTile(t);
      };
      d.append(a);
    }
    if (t.icon && (canLink(t.kind, t.id) || isPlace(t))) wantIcon(t.kind, t.id, pic, txt);
    return d;
  }
  function treeMenu(m, item) {
    const list = el('div', 'mm-rtlist');
    list.style.left = m.x + 'px';
    list.style.top = m.y + RT.G.moreH + 'px';
    const all = el('button', 'mm-rtall', T('Pick all'));
    all.type = 'button';
    all.title = T('Show all hidden recipes of this side in the tree');
    all.onclick = () => {
      RT.pickAll(tree.st, m.path, m.hidden);
      tree.menu = null;
      drawTree();
    };
    list.append(all);
    m.hidden.forEach((h) => {
      const tx = RT.wayText(h.way, m.side, item, fmtN);
      const r = el('div', 'mm-rtlr');
      r.append(el('span', 'mm-rtll', tx.text));
      // Outcomes that add up to 100 % are not a "chance": no word, as in the frame caption (treeCaption).
      if (tx.chance != null && tx.chance < 1)
        r.append(el('span', 'mm-rtlo mm-rtch', T('chance {p}', { p: core.fmtChance(tx.chance) })));
      r.title = tx.full;
      r.onclick = () => {
        RT.pick(tree.st, m.path, h.i);
        tree.menu = null;
        drawTree();
      };
      list.append(r);
    });
    return list;
  }
  function drawTree() {
    const tr = tree;
    if (!tr || !RT) return;
    const me = env.me ? env.me() : null;
    const t = RT.build(tr.c, tr.st, (k, id) => tr.cards.get(keyOf(k, id)), {
      levels: me && me.levels ? me.levels : null,
    });
    const L = RT.layout(t);
    const rt = tr.rt;
    rt.textContent = '';
    rt.style.width = L.w + 'px';
    rt.style.height = L.h + 'px';
    iconWant = new Map();
    const lines = el('div', 'mm-rtsvg');
    lines.innerHTML = RT.svg(L.lines, L.w, L.h);
    rt.append(lines);
    L.labels.forEach((l) => {
      const e = el('div', 'mm-rtside' + (l.side === 'L' ? ' mm-rtsl' : ''), l.side === 'L' ? T('FROM') : T('MAKES'));
      e.style.left = (l.side === 'L' ? l.x - RT.G.moreW : l.x) + 'px';
      e.style.top = l.y + 'px';
      e.style.width = RT.G.moreW + 'px';
      rt.append(e);
    });
    L.frames.forEach((f) => {
      const [text, chance, full] = treeCaption(f),
        b = el('div', 'mm-rtf'),
        cap = el('div', 'mm-rtcap', text);
      if (chance) cap.append(el('span', 'mm-rtch', chance));
      b.style.left = f.x + 'px';
      b.style.top = f.y + 'px';
      b.style.width = f.w + 'px';
      b.style.height = f.h + 'px';
      cap.title = full + chance + (f.cap && breakdown(f.cap.parts) ? '\n' + breakdown(f.cap.parts) : '');
      if (f.cap && f.cap.skill) b.style.setProperty('--sk', core.skillColor(f.cap.skill));
      b.append(cap);
      rt.append(b);
    });
    L.pluses.forEach((p) => {
      const e = el('span', 'mm-rtplus');
      if (p.need != null) e.append(el('span', 'mm-rtpn', '×' + fmtN(p.need)));
      if (p.plus) e.append((p.need != null ? ' ' : '') + '+');
      e.title = p.need != null ? T('needed for one craft: {n}', { n: fmtN(p.need) }) : '';
      e.style.left = p.x + 'px';
      e.style.top = p.y - 10 + 'px';
      rt.append(e);
    });
    const items = new Map([
      ['L', t.center],
      ['R', t.center],
    ]);
    L.tiles.forEach((x) => {
      if (x.tile && x.tile.path) items.set(x.tile.path, x.tile);
      rt.append(treeTile(x));
    });
    L.notes.forEach((n) => {
      const e = el(
        'div',
        'mm-rtnote' + (n.side === 'L' ? ' mm-rtsl' : ''),
        n.state === 'loading' ? T('Loading…') : n.state === 'failed' ? T('Not loaded') : T('Nothing to unfold'),
      );
      e.style.left = n.x + 'px';
      e.style.top = n.y + 'px';
      e.style.width = n.w + 'px';
      rt.append(e);
    });
    L.mores.forEach((m) => {
      const e = el('div', 'mm-rtm' + (m.side === 'L' ? ' mm-rtsl' : ''));
      const b = el('button', tr.menu === m.path ? 'on' : null, T('more recipes: {n}', { n: fmtN(m.rest) }));
      e.style.left = m.x + 'px';
      e.style.top = m.y + 'px';
      e.style.width = m.w + 'px';
      b.type = 'button';
      b.title = T('Pick a recipe to add it to the tree');
      b.onclick = () => {
        tr.menu = tr.menu === m.path ? null : m.path;
        drawTree();
      };
      e.append(b);
      rt.append(e);
      if (tr.menu === m.path) rt.append(treeMenu(m, items.get(m.path) || t.center));
    });
    if (tr.first) {
      tr.first = false;
      const w = tr.wrap,
        cw = w.clientWidth || 0,
        lw = L.center.x,
        rw = Math.max(0, L.w - L.center.x - RT.G.bigW);
      const at = Math.min(0.75, Math.max(0.25, lw + rw > 0 ? lw / (lw + rw) : 0.5));
      w.scrollLeft = Math.max(0, L.center.x + RT.G.bigW / 2 - cw * at);
      w.scrollTop = Math.max(0, L.center.y + RT.G.bigPicH / 2 - (w.clientHeight || 0) / 2);
    }
    pumpIcons();
  }
  async function toggleTile(t) {
    const tr = tree;
    if (!tr) return;
    const opened = RT.toggle(tr.st, t.path),
      key = keyOf(t.kind, t.id);
    // A card that failed to load is asked again when the tile is unfolded again: one request per unfolding.
    if (opened && tr.cards.get(key) === null) tr.cards.delete(key);
    drawTree();
    if (!opened || tr.cards.has(key)) return;
    tr.cards.set(key, undefined);
    const r = await safe(api().info_card(kindName(t.kind), t.id));
    tr.cards.set(key, r && !r.error ? r : null);
    if (tree === tr) drawTree();
  }
  // The tree is dragged with the left mouse button (review of 12.12: two scroll bars were the only way to move it).
  // A press that moved more than PAN_MIN px is a drag: the click that ends it does not reach the tiles.
  const PAN_MIN = 5;
  function panByDrag(wrap) {
    let from = null,
      moved = false;
    wrap.onmousedown = (e) => {
      if (e.button === 0) {
        from = { x: e.clientX, y: e.clientY, l: wrap.scrollLeft, t: wrap.scrollTop };
        moved = false;
      }
    };
    wrap.onmousemove = (e) => {
      if (!from) return;
      if (!(e.buttons & 1)) {
        from = null;
        wrap.classList.remove('mm-pan');
        return;
      }
      const dx = e.clientX - from.x,
        dy = e.clientY - from.y;
      if (!moved && Math.abs(dx) + Math.abs(dy) < PAN_MIN) return;
      if (!moved) {
        moved = true;
        wrap.classList.add('mm-pan');
      }
      wrap.scrollLeft = from.l - dx;
      wrap.scrollTop = from.t - dy;
      if (e.preventDefault) e.preventDefault();
    };
    wrap.onmouseup = wrap.onmouseleave = () => {
      from = null;
      wrap.classList.remove('mm-pan');
    };
    if (wrap.addEventListener)
      wrap.addEventListener(
        'click',
        (e) => {
          if (moved) {
            moved = false;
            e.stopPropagation();
            e.preventDefault();
          }
        },
        true,
      );
  }
  function renderTree(c) {
    tree = null;
    // The tiles of the previous tree are gone: their queued icons are not asked (pumpIcons skips what nobody wants).
    iconWant = new Map();
    // A card is being opened: icons the app had "not for now" are asked once more (user decision 12.12).
    iconLater = new Set();
    const has = (a) => Array.isArray(a) && a.length > 0;
    if (!RT || (!has(c.needs) && !has(c.extract) && !has(c.uses))) return;
    box.append(sec(T('RECIPES')));
    const wrap = el('div', 'mm-rtw'),
      rt = el('div', 'mm-rt');
    wrap.append(rt);
    box.append(wrap);
    const more = (c.needs_more || 0) + (c.uses_more || 0);
    if (more > 0) box.append(el('div', 'mm-pn', T('… {n} more', { n: more })));
    box.append(el('div', 'mm-rtcred', ICON_CREDIT));
    tree = { c, st: RT.newState(), cards: new Map(), menu: null, wrap, rt, first: true };
    panByDrag(wrap);
    drawTree();
  }
  // Icons: asked from the app one at a time (info_icon; it downloads on first use and answers from disk after),
  // kept for this window as data: URLs. Only a data: URL of a PNG or WebP picture is put into <img>; anything else
  // leaves the text tile. A queued icon that no tile of the current drawing needs any more is not asked.
  // Answer of info_icon (the contract with minimap_lib/icons.py, IconStore.get): a "data:" string - the picture;
  // null - there is no icon at all, remembered for this window; the string 'later' - no icon for now (no network,
  // a failing source, a pause): not remembered, the tile stays text and the icon is asked again the next time a
  // card is opened (renderTree) - not on a timer and not on every redraw of the same card. Anything else counts
  // as null.
  const ICON_KEEP = 600;
  const ICON_LATER = 'later';
  const iconCache = new Map();
  let iconLater = new Set();
  let iconWant = new Map(),
    iconQ = [],
    iconBusy = false;
  const ICON_RX = /^data:image\/(png|webp);base64,[A-Za-z0-9+/]+=*$/;
  function showIcon(pic, txt, src) {
    if (!src) return;
    const img = el('img', 'mm-rti');
    img.alt = '';
    img.src = src;
    img.onerror = () => {
      img.remove();
      txt.hidden = false;
    };
    txt.hidden = true;
    pic.append(img);
  }
  function wantIcon(kind, id, pic, txt) {
    const key = keyOf(kind, id);
    if (iconCache.has(key)) return showIcon(pic, txt, iconCache.get(key));
    if (iconLater.has(key)) return;
    if (!iconWant.has(key)) iconWant.set(key, []);
    iconWant.get(key).push((src) => showIcon(pic, txt, src));
    if (!iconQ.includes(key)) iconQ.push(key);
  }
  async function pumpIcons() {
    if (iconBusy) return;
    iconBusy = true;
    try {
      while (iconQ.length) {
        const key = iconQ.shift();
        if (!iconWant.has(key) || iconCache.has(key) || iconLater.has(key)) continue;
        const [k, id] = key.split(':');
        const r = await safe(api().info_icon(iconKind(k), Number(id)));
        if (r === ICON_LATER) {
          iconLater.add(key);
          continue;
        }
        const src = typeof r === 'string' && ICON_RX.test(r) ? r : null;
        if (iconCache.size >= ICON_KEEP) iconCache.delete(iconCache.keys().next().value);
        iconCache.set(key, src);
        (iconWant.get(key) || []).forEach((f) => f(src));
      }
    } finally {
      iconBusy = false;
    }
  }
  // "CALCULATOR" section at the end of the card: quantity and "Calculate" - a new working calculation with this
  // item on the Calculator tab of the same window. Only for items that have a recipe (c.needs).
  const CALC_QTY_MAX = 1000000;
  function renderCalc(c) {
    if (!(c.needs || []).length || !Number.isInteger(c.id)) return;
    box.append(sec(T('CALCULATOR')));
    const row = el('div', 'mm-calc'),
      inp = el('input'),
      b = el('button', null, T('Calculate'));
    inp.type = 'number';
    inp.min = '1';
    inp.max = String(CALC_QTY_MAX);
    inp.value = '1';
    inp.title = T('Quantity');
    b.type = 'button';
    b.title = T('Open the Calculator tab with this item');
    const go = () => {
      const qty = Math.max(1, Math.min(CALC_QTY_MAX, parseInt(inp.value, 10) || 1));
      inp.value = String(qty);
      env.calc(kindName(c.kind) === 'cargo' ? 1 : 0, c.id, qty);
    };
    b.onclick = go;
    inp.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.repeat) go();
    });
    row.append(inp, b);
    box.append(row);
  }
  function cardButtons(btns, lupa) {
    const back = el('button', null, '←');
    back.type = 'button';
    back.title = T('Back');
    back.onclick = goBack;
    back.disabled = !cardHist.length;
    const f = el('button', null, '→');
    f.type = 'button';
    f.title = T('Forward');
    f.onclick = goForward;
    f.disabled = !cardFwd.length;
    btns.append(back, f);
    if (lupa) {
      const x = el('button');
      x.type = 'button';
      x.title = T('Find an item');
      x.onclick = () => {
        cardFwd = [];
        return showSearch();
      };
      if (ICONS.search) x.innerHTML = ICONS.search;
      else x.textContent = '⌕';
      btns.append(x);
    }
  }
  // Item search: field, tier row, up to 15 rows from the app (info_search). A pick opens the item's card with
  // "←" back to the search. The query and the tier are part of the saved state of the window.
  let listBox = null,
    tierBox = null,
    queryInput = null;
  function renderSearch() {
    box.textContent = '';
    box.scrollTop = 0;
    tree = null;
    // No tree tiles on the screen: the icon queue stops here (what is already downloaded stays in iconCache).
    iconWant = new Map();
    const head = el('div', 'mm-ph'),
      btns = el('span', 'mm-pbtns');
    cardButtons(btns, false);
    head.append(el('span', 'mm-pt', T('Item search')), btns);
    const inp = el('input', 'mm-isq');
    inp.type = 'text';
    inp.value = sq.query;
    inp.placeholder = T('Search items…');
    inp.autocomplete = 'off';
    inp.addEventListener('input', () => {
      sq.query = inp.value;
      clearTimeout(sq.timer);
      sq.timer = setTimeout(runItemSearch, ITEM_SEARCH_DEBOUNCE);
      changed();
    });
    inp.addEventListener('keydown', async (e) => {
      const arrow = e.key === 'ArrowDown' || e.key === 'ArrowUp';
      if (arrow) e.preventDefault();
      if ((arrow || e.key === 'Enter') && sq.timer) {
        await runItemSearch();
        if (!searchOpen) return;
      }
      const n = sq.items.length;
      if (e.key === 'ArrowDown' && n) {
        sq.sel = (sq.sel + 1) % n;
        renderRows(true);
      } else if (e.key === 'ArrowUp' && n) {
        sq.sel = (sq.sel - 1 + n) % n;
        renderRows(true);
      } else if (e.key === 'Enter' && n) {
        const it = sq.items[sq.sel < 0 ? 0 : sq.sel];
        return openCard(it.kind, it.id);
      }
    });
    tierBox = el('div', 'mm-itiers');
    const marks = [];
    for (let n = 0; n <= 10; n++) {
      const t = el('span', n === sq.tier ? 'on' : '', n ? String(n) : T('All@@tiers'));
      t.onmousedown = (e) => {
        e.preventDefault();
        sq.tier = n;
        changed();
        marks.forEach((c, i) => {
          c.className = i === n ? 'on' : '';
        });
        return runItemSearch();
      };
      marks.push(t);
      tierBox.append(t);
    }
    listBox = el('div', 'mm-ilist');
    queryInput = inp;
    box.append(head, inp, tierBox, listBox);
    renderRows();
    return inp;
  }
  function renderRows(reveal = false) {
    if (!listBox || !searchOpen) return;
    listBox.textContent = '';
    sq.items.forEach((it, i) => {
      const r = el('div', 'mm-irow' + (i === sq.sel ? ' sel' : ''));
      r.append(el('span', 'mm-txt', it.label));
      r.title = it.label;
      r.onclick = () => openCard(it.kind, it.id);
      r.onmouseenter = () => {
        rowHover = i;
        roll(r, true);
      };
      r.onmouseleave = () => {
        if (rowHover === i) rowHover = -1;
        roll(r, i === sq.sel);
      };
      listBox.append(r);
      if (reveal && i === sq.sel && r.scrollIntoView) r.scrollIntoView({ block: 'nearest' });
      if (i === sq.sel || i === rowHover) roll(r, true);
    });
    if (!sq.items.length && sq.query.trim())
      listBox.append(
        el(
          'div',
          'mm-empty',
          sq.done ? (sq.tier ? T('No T{tier} results', { tier: sq.tier }) : T('Nothing found')) : '',
        ),
      );
  }
  let rowHover = -1;
  function roll(r, on) {
    if (on && r.classList.contains('mm-run')) return;
    const m = on ? core.marquee(r.scrollWidth - r.clientWidth) : null;
    if (m) for (const k in m.vars) r.style.setProperty(k, m.vars[k]);
    if (m) r.classList.add('mm-run');
    else r.classList.remove('mm-run');
  }
  const ITEM_SEARCH_DEBOUNCE = 150;
  async function runItemSearch() {
    clearTimeout(sq.timer);
    sq.timer = null;
    const q = sq.query.trim(),
      t = sq.tier,
      req = ++sq.req;
    sq.done = false;
    const a = q ? await safe(api().info_search(q, t || null)) : [];
    if (req !== sq.req || !searchOpen) return;
    sq.items = Array.isArray(a) ? a : [];
    sq.sel = -1;
    sq.done = true;
    renderRows();
  }
  function showSearch() {
    stopLoad();
    priceReq++;
    priceLoading = false;
    freeHeight();
    if (cardCur && cardCur !== SEARCH) cardHist = core.pushHistory(cardHist, cardCur, HIST_MAX);
    searchOpen = true;
    cardCur = SEARCH;
    last = null;
    const inp = renderSearch();
    if (inp.focus) inp.focus();
    changed();
    if (sq.query.trim()) return runItemSearch();
  }
  function renderCard(c) {
    box.textContent = '';
    listBox = tierBox = queryInput = null;
    box.scrollTop = 0;
    const head = el('div', 'mm-ph'),
      title = el('span', 'mm-pt', c.name || '?');
    if (c.name_en) title.title = c.name_en;
    const btns = el('span', 'mm-pbtns');
    cardButtons(btns, true);
    head.append(title, btns);
    const body = el('div', 'mm-pb');
    box.append(head);
    const inf = c.info || {};
    (Array.isArray(inf.facts) ? inf.facts : []).forEach((f, i) => {
      if (!f) return;
      if (i === 0) {
        const row = el('div', 'mm-facts');
        String(f)
          .split(' · ')
          .forEach((t) => {
            if (t.trim()) row.append(el('span', 'mm-chip', t.trim()));
          });
        box.append(row);
        return;
      }
      const d = el('div', 'mm-pi', String(f));
      d.title = String(f);
      box.append(d);
    });
    if (inf.desc) {
      const d = el('div', 'mm-pd', String(inf.desc));
      d.title = String(inf.desc);
      box.append(d);
    }
    renderTree(c);
    box.append(sec(T('PRICES')), body);
    renderCalc(c);
    return body;
  }
  function fillPrice(body, c, loc) {
    body.textContent = '';
    const rows = c.rows || [];
    const sells = rows.map((r) => r.sell).filter((v) => v != null);
    const low = sells.length ? Math.min(...sells) : null;
    const tbl = el('table', 'mm-pg'),
      tb = el('tbody');
    const hr = el('tr');
    ['', T('sell@@column'), T('qty@@column'), T('buy@@column')].forEach((h) => hr.append(el('th', null, h)));
    tb.append(hr);
    rows.forEach((r) => {
      const tr = el('tr', (r.mine === true ? 'mm-mine ' : '') + (low != null && r.sell === low ? 'mm-best' : ''));
      const cell = (v) => el('td', v == null ? 'mm-no' : null, fmtN(v));
      tr.append(
        el('td', 'mm-reg', r.region),
        cell(r.sell),
        r.sell == null ? el('td', 'mm-no', '—') : el('td', null, fmtN(r.sell_qty)),
        cell(r.buy),
      );
      tb.append(tr);
    });
    tbl.append(tb);
    body.append(tbl);
    const foot = el('div', 'mm-pn mm-pf');
    const when = el('span', null, c.at || '');
    if (loc && !priceLoading) {
      const rf = el('button', null, '⟳');
      rf.type = 'button';
      rf.title = T('Refresh prices now');
      // Only the price block is asked and drawn again: the card is not redrawn, so the unfolded branches, the
      // picked frames and the scroll position of the card and of the tree stay (user's decision 12.12).
      rf.onclick = () => {
        stopLoad();
        return loadPrice(body, loc, ++priceReq, true, 0);
      };
      when.append(' ', rf);
    }
    foot.append(
      el(
        'span',
        null,
        c.vol7d == null
          ? ''
          : c.avg7d != null
            ? T('7d: {vol} pcs · avg {avg}', { vol: fmtN(c.vol7d), avg: fmtN(c.avg7d) })
            : T('7d: {vol} pcs', { vol: fmtN(c.vol7d) }),
      ),
      when,
    );
    body.append(foot);
  }
  // The card is filled in two steps: local data at once, then prices from bitjita. Navigation waits
  // PRICE_NAV_DELAY_MS before the price request so that quick clicking does not flood bitjita; priceReq is a
  // request counter - a late answer for a card that was replaced is dropped.
  const PRICE_NAV_DELAY_MS = 400;
  async function showCard(loc, fresh = false, delayMs = 0) {
    stopLoad();
    freeHeight();
    const req = ++priceReq;
    searchOpen = false;
    clearTimeout(sq.timer);
    sq.timer = null;
    cardCur = { kind: loc.kind, id: loc.id };
    last = null;
    changed();
    const body = renderCard(loc);
    await loadPrice(body, loc, req, fresh, delayMs);
  }
  // Prices into the price block `body` of the open card; req - the value of priceReq this request belongs to.
  // While a refresh is loading the block keeps its height (the table is replaced by one line; a shorter card
  // would make the browser move the scroll position).
  // The height is held for one price request (heldReq) and is released on every way that request ends or stops
  // being the current one: its answer (prices or an error), its answer dropped as late, another card opened or
  // asked for by the minimap, the search. A late answer of an older request does not release a newer hold.
  let heldBody = null,
    heldReq = 0;
  // priceJob - the last price request of the open card: {body, loc, fresh, req} plus how it ended while it was
  // not the current one (unsent - stopped during the pause, done/late - its answer came and was dropped).
  let priceJob = null;
  function freeHeight(req) {
    if (!heldBody || (req != null && req !== heldReq)) return;
    heldBody.style.minHeight = '';
    heldBody = null;
  }
  async function loadPrice(body, loc, req, fresh, delayMs) {
    const h = typeof body.offsetHeight === 'number' ? body.offsetHeight : 0;
    freeHeight();
    if (h > 0) {
      body.style.minHeight = h + 'px';
      heldBody = body;
      heldReq = req;
    }
    body.textContent = '';
    priceLoading = true;
    const t0 = Date.now(),
      line = el('div', 'mm-pn mm-pl');
    const tick = () => {
      const n = Math.floor((Date.now() - t0) / 1000);
      line.textContent =
        n >= 10 ? T('bitjita is responding slowly… {n} s', { n }) : T('Loading prices from bitjita… {n} s', { n });
    };
    tick();
    body.append(line);
    loadTimer = setInterval(tick, 1000);
    const job = (priceJob = { body, loc, fresh, req });
    if (delayMs > 0) {
      await new Promise((r) => setTimeout(r, delayMs));
      if (job.req !== priceReq) {
        job.unsent = true;
        return freeHeight(req);
      }
    }
    const c = await safe(api().info_price(loc.kind, loc.id, fresh === true));
    freeHeight(req);
    if (job.req !== priceReq) {
      job.done = true;
      job.late = c;
      return;
    }
    drawPrice(body, loc, c);
  }
  function drawPrice(body, loc, c) {
    stopLoad();
    priceLoading = false;
    if (c && !c.error) fillPrice(body, c, loc);
    else {
      body.textContent = '';
      body.append(el('div', 'mm-pn mm-pe', (c && c.error) || T('No response')));
    }
  }
  // The item asked for by the minimap did not open, so the previous card stays - and its price request was
  // cancelled when the minimap's request arrived. Without this the price block would show "loading" forever.
  // No extra request: the running one becomes current again, the dropped answer is drawn, and only a request
  // that was stopped during the pause (never sent) is sent now.
  function keepPrice() {
    const j = priceJob;
    if (!j || !priceLoading || !cardCur || cardCur.kind !== j.loc.kind || cardCur.id !== j.loc.id) return;
    if (j.done) return drawPrice(j.body, j.loc, j.late);
    if (j.unsent) {
      stopLoad();
      return loadPrice(j.body, j.loc, ++priceReq, j.fresh, 0);
    }
    j.req = priceReq;
  }
  let cardSeq = 0;
  async function localCard(kind, id, force) {
    if (pricing && !force) return null;
    pricing = true;
    const mine = ++cardSeq;
    let loc;
    try {
      loc = await safe(api().info_card(kind, id));
    } finally {
      if (mine === cardSeq) pricing = false;
    }
    if (!loc) return null;
    if (loc.error) {
      env.note(loc.error);
      return null;
    }
    return loc;
  }
  async function openCard(kind, id, force) {
    if (cardCur && cardCur.kind === kind && cardCur.id === id) return;
    if (force) {
      priceReq++;
      freeHeight();
    }
    const req = priceReq;
    const loc = await localCard(kind, id, force);
    if (!loc && force && req === priceReq) keepPrice();
    if (!loc || req !== priceReq) return false;
    if (cardCur) cardHist = core.pushHistory(cardHist, cardCur, HIST_MAX);
    else cardHist = [SEARCH];
    cardFwd = [];
    await showCard(loc, false, force ? 0 : PRICE_NAV_DELAY_MS);
    return true;
  }
  async function goBack() {
    if (!cardHist.length) return;
    const prev = cardHist[cardHist.length - 1],
      req = priceReq;
    if (prev.kind === SEARCH.kind) {
      cardHist = cardHist.slice(0, -1);
      if (cardCur) cardFwd = core.pushHistory(cardFwd, cardCur, HIST_MAX);
      cardCur = null;
      return showSearch();
    }
    const loc = await localCard(prev.kind, prev.id);
    if (!loc || req !== priceReq) return;
    cardHist = cardHist.slice(0, -1);
    if (cardCur) cardFwd = core.pushHistory(cardFwd, cardCur, HIST_MAX);
    await showCard(loc, false, PRICE_NAV_DELAY_MS);
  }
  // "Forward": the reverse of goBack - the next card from cardFwd, the current one goes back to cardHist. Same guards
  // as goBack: priceReq and localCard; a failed load changes neither stack.
  async function goForward() {
    if (!cardFwd.length) return;
    const next = cardFwd[cardFwd.length - 1],
      req = priceReq;
    if (next.kind === SEARCH.kind) {
      cardFwd = cardFwd.slice(0, -1);
      return showSearch();
    }
    const loc = await localCard(next.kind, next.id);
    if (!loc || req !== priceReq || cardFwd[cardFwd.length - 1] !== next) return;
    cardFwd = cardFwd.slice(0, -1);
    if (cardCur) cardHist = core.pushHistory(cardHist, cardCur, HIST_MAX);
    await showCard(loc, false, PRICE_NAV_DELAY_MS);
  }
  // The tab was shown. First time: the item it showed last (from the saved state), "←" from it leads to the
  // search with the saved query and tier; no such item, or its card did not load - the search.
  async function show() {
    if (!env) return;
    if (cardCur) {
      if (searchOpen && queryInput && queryInput.focus) queryInput.focus();
      return;
    }
    const item = last;
    if (!item) return showSearch();
    const req = priceReq;
    const loc = await localCard(item.kind, item.id);
    if (req !== priceReq || cardCur) return;
    if (!loc) return showSearch();
    cardHist = [SEARCH];
    await showCard(loc);
  }
  window.calcInfo = {
    init(e, saved) {
      env = e;
      box = e.box;
      el = e.el;
      const s = saved || {};
      sq.query = typeof s.info_q === 'string' ? s.info_q : '';
      sq.tier = Number.isInteger(s.info_tier) && s.info_tier >= 0 && s.info_tier <= 10 ? s.info_tier : 0;
      const it = s.info;
      last =
        it && (it.kind === 0 || it.kind === 1) && Number.isInteger(it.id) && it.id > 0
          ? { kind: kindName(it.kind), id: it.id }
          : null;
      told = stateJson();
    },
    show,
    open(kind, id) {
      return env ? openCard(kindName(kind), id, true) : false;
    },
    // The app says the tree of the open card is stale (its order was changed in the minimap menu, or market orders
    // came): the card's recipes are asked again and the tree is redrawn in place - prices and unfolded branches stay.
    async refreshTree() {
      const tr = tree;
      if (!env || !tr || !tr.c || !canLink(tr.c.kind, tr.c.id)) return false;
      const c = await safe(api().info_card(tr.c.kind, tr.c.id));
      if (tree !== tr || !c || c.error) return false;
      tr.c = c;
      tr.menu = null;
      drawTree();
      return true;
    },
    state() {
      const it = cardCur && cardCur !== SEARCH ? cardCur : cardCur ? null : last;
      return {
        info: it ? { kind: it.kind === 'cargo' ? 1 : 0, id: it.id } : null,
        info_q: sq.query,
        info_tier: sq.tier,
      };
    },
  };
})();
