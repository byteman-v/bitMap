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
  let told = '';
  const stateJson = () => JSON.stringify(window.calcInfo.state());
  const changed = () => {
    const now = stateJson();
    if (now === told) return;
    told = now;
    if (env && env.changed) env.changed();
  };
  function link(text, kind, id) {
    const a = el('span', 'mm-lnk', text);
    a.onclick = () => openCard(kind, id);
    return a;
  }
  const PILLS_SHOWN = 10;
  const sec = (text) => el('div', 'mm-sec', text);
  function pill(name, note, chance) {
    const p = el('span', 'mm-pill');
    p.append(el('span', 'mm-pn1', name));
    if (note) p.append(el('small', null, note));
    if (chance) p.append(el('b', null, chance));
    return p;
  }
  function renderGroups(groups, mkPill) {
    groups.forEach((g) => {
      const grp = el('div', 'mm-pgrp');
      grp.style.setProperty('--sk', core.skillColor(g.skill));
      const gh = el('div', 'mm-pgh');
      gh.append(el('span', g.skill ? 'mm-sk' : 'mm-sk mm-nosk', g.skill || T('No skill')));
      if (g.skill && g.level != null) gh.append(el('span', 'mm-lv', String(g.level)));
      const st = g.station ? g.station + (g.tier ? ' · T' + g.tier : '') : g.tier ? 'T' + g.tier : '';
      if (st) {
        const e = el('span', 'mm-st', st);
        e.title = st;
        gh.append(e);
      }
      grp.append(gh);
      const pills = el('div', 'mm-pills'),
        made = [];
      g.rows.forEach((r, i) => {
        const p = mkPill(r);
        if (i >= PILLS_SHOWN) p.hidden = true;
        made.push(p);
        pills.append(p);
      });
      grp.append(pills);
      if (g.rows.length > PILLS_SHOWN) {
        const more = el('div', 'mm-more', T('… {n} more', { n: g.rows.length - PILLS_SHOWN }));
        more.onclick = () => {
          made.forEach((p) => {
            p.hidden = false;
          });
          more.remove();
        };
        grp.append(more);
      }
      box.append(grp);
    });
  }
  function renderNeeds(c) {
    const needs = c.needs || [],
      extract = c.extract || [];
    if (!needs.length && !extract.length) return;
    box.append(sec(T('HOW TO GET')));
    renderGroups(
      core.groupUses(
        needs.map((n, i) => ({
          out: String(i),
          out_qty: 1,
          need_qty: 1,
          skill: n.skill,
          level: n.level,
          station: n.station,
          tier: n.tier,
          ref: i,
        })),
      ),
      (r) => {
        const n = needs[r.ref],
          p = el('span', 'mm-pill mm-wrap'),
          ins = el('span', 'mm-pn1 mm-wrap');
        let clk = false;
        (n.inputs || []).forEach((inp, j) => {
          if (j) ins.append(' · ');
          const q = ' ×' + fmtN(inp.qty);
          if (inp.name && canLink(inp.kind, inp.id)) {
            clk = true;
            ins.append(link(inp.name, kindName(inp.kind), inp.id), el('small', null, q));
          } else ins.append(String(inp.name || T('#{id}', { id: inp.id })), el('small', null, q));
        });
        p.append(ins);
        if (clk) p.classList.add('mm-clk');
        if (n.out_qty != null && n.out_qty !== 1) p.append(el('small', null, '→ ×' + fmtN(n.out_qty)));
        if (typeof n.chance === 'number' && n.chance < 1) {
          const ch = core.fmtChance(n.chance);
          if (ch) p.append(el('b', null, ch));
        }
        p.title = p.textContent;
        return p;
      },
    );
    if (c.needs_more > 0) box.append(el('div', 'mm-pn', T('… {n} more', { n: c.needs_more })));
    if (extract.length) {
      box.append(el('div', 'mm-pn', T('Gathered from:')));
      renderGroups(
        core.groupUses(
          extract.map((x, i) => ({
            out: x.resource || '?',
            out_qty: 1,
            need_qty: 1,
            skill: x.skill,
            level: x.level,
            chance: x.chance,
            ref: i,
          })),
        ),
        (r) => {
          const x = extract[r.ref] || {};
          const p = pill(r.out, '', core.fmtChance(x.chance));
          p.title = p.textContent;
          return p;
        },
      );
    }
  }
  function renderUses(c) {
    const uses = c.uses || [];
    const groups = core.groupUses(uses.map((u, i) => Object.assign({}, u, { ref: i })));
    if (!groups.length) return;
    box.append(sec(T('USED TO MAKE')));
    renderGroups(groups, (r) => {
      const u = uses[r.ref] || {};
      const parts = r.note ? r.note.split(' · ') : [];
      const ch = parts.length && /%$/.test(parts[parts.length - 1]) ? parts.pop() : '';
      const p = pill(r.out, parts.join(' · '), ch);
      p.title = p.textContent;
      if (canLink(u.out_kind, u.out_id)) {
        p.classList.add('mm-clk');
        p.onclick = () => openCard(kindName(u.out_kind), u.out_id);
      }
      return p;
    });
    if (c.uses_more) box.append(el('div', 'mm-pn', T('… {n} more', { n: c.uses_more })));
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
    box.append(sec(T('PRICES')), body);
    renderNeeds(c);
    renderUses(c);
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
      rf.onclick = () => showCard(loc, true);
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
    const req = ++priceReq;
    searchOpen = false;
    clearTimeout(sq.timer);
    sq.timer = null;
    cardCur = { kind: loc.kind, id: loc.id };
    last = null;
    changed();
    const body = renderCard(loc);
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
    if (delayMs > 0) {
      await new Promise((r) => setTimeout(r, delayMs));
      if (req !== priceReq) return;
    }
    const c = await safe(api().info_price(loc.kind, loc.id, fresh === true));
    if (req !== priceReq) return;
    stopLoad();
    priceLoading = false;
    if (c && !c.error) fillPrice(body, c, loc);
    else {
      body.textContent = '';
      body.append(el('div', 'mm-pn mm-pe', (c && c.error) || T('No response')));
    }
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
    if (force) priceReq++;
    const req = priceReq;
    const loc = await localCard(kind, id, force);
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
