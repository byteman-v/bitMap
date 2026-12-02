// Item info card of the minimap header: name, stats, recipes and prices by region for the item copied in the
// game (or picked by name inside the card), with navigation by item names and "back". Runs in the map page.
(function () {
  const mm = window.__mm,
    core = window.mmCore;
  if (!mm || !core || mm.closePrice) return;
  const { api, safe, msg, $, el, closeMenu, placeNotes, price } = mm,
    fmtN = core.fmtNum;
  const T = window.mmI18n.t;
  if (!price) return;
  // The card closes itself after PRICE_TTL; the countdown stops while the mouse is over the card and is
  // postponed while the quantity field has focus (typing), so a typed number is not wiped with the card.
  const PRICE_TTL = 20000;
  let priceTimer = null,
    pricing = false,
    priceReq = 0,
    priceLoading = false,
    loadTimer = null;
  function stopLoad() {
    clearInterval(loadTimer);
    loadTimer = null;
  }
  let typing = false;
  function closePrice() {
    priceReq++;
    cardHist = [];
    cardCur = null;
    priceLoading = false;
    typing = false;
    stopLoad();
    clearTimeout(priceTimer);
    priceTimer = null;
    price.hidden = true;
    price.textContent = '';
    placeNotes();
  }
  const armPrice = () => {
    clearTimeout(priceTimer);
    priceTimer = setTimeout(() => {
      if (typing) armPrice();
      else closePrice();
    }, PRICE_TTL);
  };
  price.addEventListener('mouseenter', () => {
    clearTimeout(priceTimer);
    priceTimer = null;
  });
  price.addEventListener('mouseleave', () => {
    if (!price.hidden && !priceLoading) armPrice();
  });
  // Everything that comes from the reference data or the network enters the card through textContent only,
  // never innerHTML.
  const HIST_MAX = 30;
  let cardHist = [],
    cardCur = null;
  const kindName = (k) => (k === 1 || k === 'cargo' ? 'cargo' : 'item');
  function link(text, kind, id) {
    const a = el('span', 'mm-lnk', text);
    a.onclick = () => openCard(kind, id);
    return a;
  }
  const canLink = (k, id) => (k === 0 || k === 1 || k === 'item' || k === 'cargo') && Number.isInteger(id) && id > 0;
  const PILLS_SHOWN = 10;
  const sec = (text) => el('div', 'mm-sec', text);
  function pill(name, note, chance) {
    const p = el('span', 'mm-pill');
    p.append(el('span', 'mm-pn1', name));
    if (note) p.append(el('small', null, note));
    if (chance) p.append(el('b', null, chance));
    return p;
  }
  function renderGroups(groups, mkPill, parent) {
    groups.forEach((g) => {
      const box = el('div', 'mm-pgrp');
      box.style.setProperty('--sk', core.skillColor(g.skill));
      const gh = el('div', 'mm-pgh');
      gh.append(el('span', g.skill ? 'mm-sk' : 'mm-sk mm-nosk', g.skill || T('No skill')));
      if (g.skill && g.level != null) gh.append(el('span', 'mm-lv', String(g.level)));
      const st = g.station ? g.station + (g.tier ? ' · T' + g.tier : '') : g.tier ? 'T' + g.tier : '';
      if (st) {
        const e = el('span', 'mm-st', st);
        e.title = st;
        gh.append(e);
      }
      box.append(gh);
      const pills = el('div', 'mm-pills');
      g.rows.forEach((r, i) => {
        const p = mkPill(r);
        if (i >= PILLS_SHOWN) p.hidden = true;
        pills.append(p);
      });
      box.append(pills);
      if (g.rows.length > PILLS_SHOWN) {
        const more = el('div', 'mm-more', T('… {n} more', { n: g.rows.length - PILLS_SHOWN }));
        more.onclick = () => {
          Array.from(pills.children).forEach((p) => {
            p.hidden = false;
          });
          more.remove();
        };
        box.append(more);
      }
      (parent || price).append(box);
    });
  }
  function renderNeeds(c) {
    const needs = c.needs || [],
      extract = c.extract || [];
    if (!needs.length && !extract.length) return;
    price.append(sec(T('HOW TO GET')));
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
          if (j) ins.append(document.createTextNode(' · '));
          const q = ' ×' + fmtN(inp.qty);
          if (inp.name && canLink(inp.kind, inp.id)) {
            clk = true;
            ins.append(link(inp.name, kindName(inp.kind), inp.id), el('small', null, q));
          } else ins.append(document.createTextNode(inp.name || T('#{id}', { id: inp.id })), el('small', null, q));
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
    if (c.needs_more > 0) price.append(el('div', 'mm-pn', T('… {n} more', { n: c.needs_more })));
    if (extract.length) {
      price.append(el('div', 'mm-pn', T('Gathered from:')));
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
    price.append(sec(T('USED TO MAKE')));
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
    if (c.uses_more) price.append(el('div', 'mm-pn', T('… {n} more', { n: c.uses_more })));
  }
  const CALC_QTY_MAX = 1000000;
  function renderCalc(c) {
    if (!(c.needs || []).length || !Number.isInteger(c.id)) return;
    price.append(sec(T('CALCULATOR')));
    const row = el('div', 'mm-calc'),
      inp = el('input'),
      b = el('button', null, T('Calculate'));
    inp.type = 'number';
    inp.min = '1';
    inp.max = String(CALC_QTY_MAX);
    inp.value = '1';
    inp.title = T('Quantity');
    b.type = 'button';
    b.title = T('Open the crafting calculator with this item');
    let busy = false;
    const go = async () => {
      if (busy) return;
      const qty = Math.max(1, Math.min(CALC_QTY_MAX, parseInt(inp.value, 10) || 1));
      inp.value = String(qty);
      busy = true;
      b.disabled = true;
      try {
        const r = await safe(api().open_calc(kindName(c.kind) === 'cargo' ? 1 : 0, c.id, qty));
        if (r && r.error) msg(r.error, 5000);
      } finally {
        busy = false;
        b.disabled = false;
      }
    };
    b.onclick = go;
    inp.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'Enter' && !e.repeat) return go();
    });
    inp.addEventListener('keyup', (e) => e.stopPropagation());
    inp.addEventListener('keypress', (e) => e.stopPropagation());
    inp.addEventListener('focus', () => {
      typing = true;
    });
    inp.addEventListener('blur', () => {
      typing = false;
      if (priceTimer) armPrice();
    });
    row.append(inp, b);
    price.append(row);
  }
  function renderPrice(c) {
    price.textContent = '';
    typing = false;
    price.scrollTop = 0;
    const head = el('div', 'mm-ph'),
      title = el('span', 'mm-pt', c.name || '?');
    if (c.name_en) title.title = c.name_en;
    const btns = el('span', 'mm-pbtns');
    if (cardHist.length) {
      const back = el('button', null, '←');
      back.type = 'button';
      back.title = T('Back');
      back.onclick = goBack;
      btns.append(back);
    }
    const x = el('button', null, '✕');
    x.type = 'button';
    x.title = T('Close');
    x.onclick = closePrice;
    btns.append(x);
    head.append(title, btns);
    const body = el('div', 'mm-pb');
    price.append(head);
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
        price.append(row);
        return;
      }
      const d = el('div', 'mm-pi', String(f));
      d.title = String(f);
      price.append(d);
    });
    if (inf.desc) {
      const d = el('div', 'mm-pd', String(inf.desc));
      d.title = String(inf.desc);
      price.append(d);
    }
    price.append(sec(T('PRICES')), body);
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
  // request counter - a late answer for a card that was closed or replaced is dropped.
  const PRICE_NAV_DELAY_MS = 400;
  async function showCard(loc, fresh = false, delayMs = 0) {
    stopLoad();
    clearTimeout(priceTimer);
    priceTimer = null;
    const req = ++priceReq;
    cardCur = { kind: loc.kind, id: loc.id };
    closeMenu();
    const body = renderPrice(loc);
    price.hidden = false;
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
    placeNotes();
    if (delayMs > 0) {
      await new Promise((r) => setTimeout(r, delayMs));
      if (req !== priceReq) return;
    }
    const c = await safe(api().price(loc.kind, loc.id, fresh === true));
    if (req !== priceReq) return;
    stopLoad();
    priceLoading = false;
    if (c && !c.error) fillPrice(body, c, loc);
    else {
      body.textContent = '';
      body.append(el('div', 'mm-pn mm-pe', (c && c.error) || T('No response')));
    }
    if (!price.matches(':hover')) armPrice();
    placeNotes();
  }
  async function localCard(kind, id) {
    if (pricing) return null;
    pricing = true;
    let loc;
    try {
      loc = await safe(api().price_local(kind, id));
    } finally {
      pricing = false;
    }
    if (!loc) return null;
    if (loc.error) {
      msg(loc.error, 5000);
      return null;
    }
    return loc;
  }
  async function openCard(kind, id) {
    if (cardCur && cardCur.kind === kind && cardCur.id === id) return;
    const req = priceReq;
    const loc = await localCard(kind, id);
    if (!loc || req !== priceReq) return;
    if (cardCur) cardHist = core.pushHistory(cardHist, cardCur, HIST_MAX);
    await showCard(loc, false, PRICE_NAV_DELAY_MS);
  }
  async function goBack() {
    if (!cardHist.length) return;
    const prev = cardHist[cardHist.length - 1],
      req = priceReq;
    const loc = await localCard(prev.kind, prev.id);
    if (!loc || req !== priceReq) return;
    cardHist = cardHist.slice(0, -1);
    await showCard(loc, false, PRICE_NAV_DELAY_MS);
  }
  $('price-btn').onclick = async () => {
    if (pricing) return;
    pricing = true;
    $('price-btn').disabled = true;
    let loc;
    try {
      loc = await safe(api().price_local());
    } finally {
      pricing = false;
      $('price-btn').disabled = false;
    }
    if (!loc) return;
    if (loc.error) {
      msg(loc.error, 5000);
      return;
    }
    cardHist = [];
    await showCard(loc);
  };
  mm.closePrice = closePrice;
})();
