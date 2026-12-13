// Page of the crafting calculator window: three tabs - "Select" (the tree of what is made), "Gather" (what
// must be in hand), "Craft" (by station) - plus search, the working calculation and the list of saved ones.
// DOM-free logic is in calccore.js (window.calcCore); the app is reached through window.pywebview.api.
(function () {
  const core = window.calcCore;
  if (!core) return;
  const LANG = window.mmI18n,
    TX = LANG.t;
  // Timings, ms. SAVE_MS: calculations go to the app this long after an edit (at once on close). RETRY_MS:
  // retry after a failed bridge call. POLL_MS: polling for a request from the minimap. ME_MS: re-reading the
  // player's levels and tools.
  const SAVE_MS = 500;
  const RETRY_MS = 5000;
  const POLL_MS = 120;
  const LANG_WAIT_MS = 2000;
  const ME_MS = 60000;
  // STOCK_MS: asking the app for the own storages while the Calculator tab is open (the app reads the mirror at
  // most once per 3 minutes by itself). STOCK_BUSY_MS / STOCK_BUSY_MAX: re-asking while that read is running.
  const STOCK_MS = 30000;
  const STOCK_BUSY_MS = 2000,
    STOCK_BUSY_MAX = 10;
  const GRIP_MS = 50;
  const NOTE_MS = 8000;
  const cssVar = (name) => {
    try {
      return String(getComputedStyle(document.documentElement).getPropertyValue(name) || '').trim();
    } catch (e) {
      return '';
    }
  };
  const PALETTE_MAX = 32;
  const palette = (prefix) => {
    const out = [];
    for (let i = 1; i <= PALETTE_MAX; i++) {
      const v = cssVar(prefix + i);
      if (!v) break;
      out.push(v);
    }
    return out.length ? out : ['currentColor'];
  };
  const COLORS = palette('--mm-branch-');
  const DEPTH = palette('--mm-depth-');
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  const api = () => window.pywebview.api;
  const fmt = core.fmt;
  const ICONS = window.mmIcons || {};
  const icon = (e, name, text) => {
    if (ICONS[name]) e.innerHTML = ICONS[name];
    else e.textContent = text;
    return e;
  };
  const locale = () => (LANG.lang() === 'jp' ? 'ja' : LANG.lang());
  const listText = (n) => TX('List {n}/{max}', { n, max: core.KEEP });
  function applyLang(n) {
    LANG.apply(document.body);
    document.title = TX('Crafting calculator');
    if (document.documentElement) document.documentElement.lang = locale();
    $('listBtn').textContent = listText(n);
  }
  applyLang(0);
  const quoted = (s) => TX('“{name}”', { name: s });

  let K = null;
  let dataError = '';
  let me = null,
    meKnown = false;
  let meFail = null;
  let meLast = null;
  let st = { work: null, saved: [] };
  let pending = null;
  let picked = null;
  let fieldsFor = null;

  let noteTimer = null;
  let noteLead = '';
  function note(text) {
    if (text && noteLead && text !== noteLead) text = noteLead + ' · ' + text;
    clearTimeout(noteTimer);
    const box = $('note');
    box.textContent = '';
    box.hidden = !text;
    if (!text) return;
    box.append(el('span', 'w', text));
    noteTimer = setTimeout(() => note(''), NOTE_MS);
  }
  const safe = async (p) => {
    try {
      return await p;
    } catch (e) {
      note(TX('Error: {text}', { text: (e && e.message) || e }));
      return null;
    }
  };
  const failed = new Set();
  function fail(e) {
    const text = String((e && e.message) || e);
    note(TX('Page error: {text}', { text }));
    if (failed.has(text)) return;
    failed.add(text);
    try {
      const p = api().log('page failure: ' + text);
      if (p && p.catch) p.catch(() => {});
    } catch (x) {}
  }

  const noState = () =>
    TX(
      'Earlier calculations could not be read — new ones are not saved, so as not to overwrite them. Restart the calculator.',
    );
  // stateOk - the earlier calculations were read at startup. Until then nothing is written to the app:
  // otherwise the first new calculation would overwrite earlier ones that merely failed to load.
  let saveTimer = null,
    unsaved = false,
    saving = null,
    stateOk = false;
  const stateText = () => {
    const notes = $('notesText').value.slice(0, NOTES_MAX);
    return JSON.stringify(
      Object.assign(
        { work: st.work, saved: st.saved, tab: wtab },
        infoOn ? info.state() : infoKept,
        notes ? { notes } : {},
      ),
    );
  };
  function save() {
    unsaved = true;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(flush, SAVE_MS);
  }
  async function flush() {
    clearTimeout(saveTimer);
    saveTimer = null;
    if (saving) await saving;
    if (!unsaved) return;
    if (!stateOk) {
      note(noState());
      return;
    }
    unsaved = false;
    const text = stateText();
    saving = (async () => {
      let r = null;
      try {
        r = await api().save_state(text);
      } catch (e) {
        unsaved = true;
        note(TX('Calculations not saved: {text}', { text: (e && e.message) || e }));
        if (!saveTimer) saveTimer = setTimeout(flush, RETRY_MS);
        return;
      }
      if (r && r.error) {
        unsaved = true;
        note(r.error);
      } else if (r && r.cut) note(TX('Part of the calculation was not saved: too many marks or calculations'));
    })();
    try {
      await saving;
    } finally {
      saving = null;
    }
  }
  window.addEventListener('pagehide', () => {
    clearTimeout(saveTimer);
    saveTimer = null;
    if (!unsaved || !stateOk) return;
    unsaved = false;
    try {
      const p = api().save_state(stateText());
      if (p && p.catch) p.catch(() => {});
    } catch (e) {}
  });

  const WHY_MAX = 120;
  function writeNews(w) {
    if (!w || typeof w !== 'object') return '';
    const why = typeof w.why === 'string' ? w.why.trim().slice(0, WHY_MAX) : '';
    if (w.ok === false)
      return why
        ? TX(
            'Calculations were not written to disk: {why}. The write will be retried on the next edit and when the window closes',
            { why },
          )
        : TX(
            'Calculations were not written to disk. The write will be retried on the next edit and when the window closes',
          );
    return w.ok === true ? TX('Calculations are being written to disk again') : '';
  }
  // The app writes the file later, so a disk failure is reported on the poll, not by save_state.
  // The "not written to disk" badge follows the unwritten field the app puts into every poll answer while
  // the last write has failed; an answer without the field clears it, so a lost answer cannot make it stick.
  function showUnwritten(r) {
    const v = r && typeof r === 'object' ? r.unwritten : null,
      bad = v != null && v !== false;
    const why = typeof v === 'string' ? v.trim().slice(0, WHY_MAX) : '';
    const box = $('unwritten');
    box.hidden = !bad;
    box.textContent = bad ? TX('not written to disk') : '';
    box.title = !bad
      ? ''
      : why
        ? TX(
            'The last write of the calculations to disk failed: {why}. The write will be retried on the next edit and when the window closes',
            { why },
          )
        : TX(
            'The last write of the calculations to disk failed. The write will be retried on the next edit and when the window closes',
          );
  }

  let asking = null;
  const mustAsk = () => !!st.work && core.dirty(st) && !core.blank(st.work);
  const showAsk = () => {
    $('ask').hidden = !asking;
  };
  function replaceWork(act) {
    if (mustAsk()) {
      asking = act;
      showAsk();
      return;
    }
    asking = null;
    showAsk();
    act();
  }
  $('askYes').onclick = () => {
    const act = asking;
    asking = null;
    showAsk();
    if (act) act();
  };
  $('askNo').onclick = () => {
    asking = null;
    showAsk();
  };

  // Window tabs: "Calculator" (#body), "Info" (#info, drawn by info.js - window.calcInfo) and "Notes" (#notes).
  // Switching hides two areas and shows the third; the calculation stays in the DOM untouched. The open tab,
  // what Info showed last and the notes text are saved with the calculations.
  const info = window.calcInfo || null;
  let wtab = 0,
    infoOn = false,
    infoKept = {};
  function markWTab() {
    [0, 1, 2].forEach((i) => $('wtab' + i).classList.toggle('on', wtab === i));
    $('body').hidden = wtab !== 0;
    $('info').hidden = wtab !== 1;
    $('notes').hidden = wtab !== 2;
  }
  function setWTab(i, o = {}) {
    const was = wtab;
    wtab = i;
    markWTab();
    showTitle();
    if (i === 1 && infoOn && o.show !== false) info.show();
    if (i === 2 && was !== 2 && o.save !== false) notesFocus();
    // Before the first player snapshot the start-up asks (init), as in raised(): the app learns the player's
    // region from that snapshot (user's decision 12.12).
    if (i === 0 && was !== 0 && meKnown) loadStock(false);
    if (was !== i && o.save !== false) save();
    if (was === 2 && i !== 2 && unsaved) Promise.resolve(flush()).catch(fail);
  }
  $('wtab0').onclick = () => setWTab(0);
  $('wtab1').onclick = () => setWTab(1);
  $('wtab2').onclick = () => setWTab(2);
  markWTab();

  // Notes tab: one plain-text sheet for the whole window, not tied to any calculation (it is not part of st,
  // so "Not saved" and the replace question do not depend on it). Up to NOTES_MAX characters - the same number
  // as calcstore.NOTES_MAX and the maxlength of the field. Saved by the usual delayed write (save -> flush),
  // at once when leaving the tab, and on close / pagehide like the calculations.
  const NOTES_MAX = 3000;
  function notesLeft() {
    const left = Math.max(0, NOTES_MAX - $('notesText').value.length),
      box = $('notesLeft');
    box.textContent = TX('left {n} of {max}', { n: fmt(left), max: fmt(NOTES_MAX) });
    box.classList.toggle('w', left === 0);
  }
  function notesFocus() {
    const t = $('notesText');
    if (t.disabled) return;
    t.focus();
    if (typeof t.setSelectionRange === 'function') {
      const n = t.value.length;
      t.setSelectionRange(n, n);
    }
  }
  $('notesText').oninput = () => {
    notesLeft();
    save();
  };
  $('notesText').disabled = true;
  notesLeft();
  function startNotes(s) {
    const t = $('notesText'),
      box = $('notesNote');
    if (s && typeof s.notes === 'string') t.value = s.notes;
    t.disabled = !s;
    box.hidden = !!s;
    box.textContent = s ? '' : noState();
    notesLeft();
  }
  function startInfo(s) {
    s = s || {};
    infoKept = { info: s.info || null, info_q: s.info_q || '', info_tier: s.info_tier || 0 };
    if (info) {
      info.init(
        {
          box: $('info'),
          api,
          safe,
          el,
          note,
          changed: save,
          me: () => meLast,
          calc: (kind, id, qty) => {
            setWTab(0);
            applyRequest({ kind, id, qty });
          },
        },
        s,
      );
      infoOn = true;
    }
    if (s.tab === 1 || s.tab === 2) setWTab(s.tab, { save: false });
  }
  function applyInfo(r) {
    const item = Number.isInteger(r.kind) && Number.isInteger(r.id);
    setWTab(1, { show: !item });
    if (!item || !infoOn) return;
    Promise.resolve(info.open(r.kind, r.id)).then((ok) => {
      if (ok === false) info.show();
    }, fail);
  }

  const tabs = () => [TX('Select'), TX('Gather'), TX('Craft')],
    none = () => TX('nothing found');
  let tab = 0,
    scrolls = [0, 0, 0];
  function showTab(i) {
    if (i === tab) return;
    scrolls[tab] = $('body').scrollTop;
    tab = i;
    render();
    const body = $('body'),
      top = $('out').offsetTop - $('tabs').offsetHeight - body.offsetTop || 0;
    body.scrollTop = scrolls[tab] > top ? scrolls[tab] : Math.min(body.scrollTop, top);
  }
  [0, 1, 2].forEach((i) => {
    $('tab' + i).onclick = () => showTab(i);
  });
  function resetView() {
    tab = 0;
    scrolls = [0, 0, 0];
    $('find').value = '';
    menuFor = null;
  }
  function clearFind() {
    if ($('find').value) {
      $('find').value = '';
      render();
    }
  }
  function clearable(inp, x, clear) {
    x.onmousedown = (e) => e.preventDefault();
    x.onclick = () => {
      clear();
      inp.focus();
    };
    return (e) => {
      if (e.key === 'Escape') clear();
    };
  }
  $('find').oninput = () => render();
  $('find').onkeydown = clearable($('find'), $('findX'), clearFind);

  let gth = { K: null, me: null, by: new Map() };
  function gather(k) {
    if (gth.K !== K || gth.me !== me) gth = { K, me, by: new Map() };
    let g = gth.by.get(k);
    if (!g) gth.by.set(k, (g = { lines: K.gatherLines(k, me), tip: K.gatherTip(k, me), lack: K.gatherLack(k, me) }));
    return g;
  }
  // memo caches K.compute. The result depends only on the item, quantity, ways and marks (plus the reference
  // data and the player snapshot), not on the view or crossed-out rows; the key is that content itself, so
  // there is nothing to forget to invalidate. Tree repeats and "Craft" blocks derived from it live with it.
  let memo = null;
  function computed(c) {
    const key = JSON.stringify([c.item, c.qty, c.rec, c.plus]);
    if (!memo || memo.K !== K || memo.key !== key) memo = { K, key, R: K.compute(c), same: null, blocks: null };
    return memo.R;
  }
  const repeatsOf = (c) => memo.same || (memo.same = K.repeats(c, memo.R.nodes));
  const blocksOf = () => memo.blocks || (memo.blocks = core.blocks(memo.R.craft.filter((x) => !x.r.side)));
  const needOf = () => memo.need || (memo.need = core.needAll(memo.R.nodes));
  function coreMe(m) {
    K.setMe(m);
    memo = null;
  }

  let menuFor = null;
  function treeNode(c, R, k, path, vis, T) {
    const depth = path.length,
      here = path.concat(k).join('>'),
      nd = R.nodes.get(here),
      rs = K.recipes(k);
    const can = rs.length > 0 && !path.includes(k),
      made = nd.made,
      same = depth ? T.same.get(k) : null;
    const openOwn = !depth || T.open.has(k);
    const open = made && (openOwn || (!!vis && nd.r.in.some(([a]) => vis.has(here + '>' + a))));
    const peek = open && !openOwn;
    let sameBtn = null;
    const node = el('div', 'node' + (open && depth ? ' op' : '')),
      row = el('div', 'row' + (depth ? '' : ' root'));
    const tw = el(
      'span',
      'tw' + (made && depth && !peek ? '' : ' none'),
      !depth ? '' : made ? (open ? '▾' : '▸') : '·',
    );
    if (peek) tw.title = TX('Expanded for the search: there is a match below (the calculation view does not change)');
    else if (made && depth) {
      tw.title = open
        ? TX('Collapse (view only: the calculation does not change)')
        : TX('Expand (view only: the calculation does not change)');
      tw.onclick = () => {
        const i = c.open.indexOf(k);
        if (i >= 0) c.open.splice(i, 1);
        else c.open.push(k);
        viewChanged();
      };
    }
    row.append(tw);
    if (depth) {
      const { pl, own, marked } = markBox(c, R, here, T);
      row.append(pl);
      if (same) sameBtn = sameButton(c, R, k, same);
      row.classList.add(open ? 'made' : rs.length ? 'shut' : 'rawi');
      if (marked) row.classList.add(own ? 'marked' : 'amarked');
    }
    const places = depth && can ? gather(k).lines : [],
      dw = can ? K.defWay(c, here) : -1;
    function menuBtn(state, title) {
      const b = icon(el('button', 'rc ic' + (state ? ' ' + state : '')), 'recipe', '≡');
      b.title = title;
      b.onclick = () => {
        menuFor = menuFor === here ? null : here;
        render();
      };
      row.append(b);
      if (menuFor === here) node.append(wayMenu(c, k, here, nd, rs, places, dw, made, depth));
    }
    const nm = el('span', 'nm', K.name(k));
    let tip = K.en(k) || K.name(k);
    const lackMark = (lk) => {
      if (!lk.length) return;
      tip += ' — ' + lk.join('; ');
      const m = el('span', 'mk b', TX('not met'));
      m.title = lk.join('; ');
      row.append(m);
    };
    if (K.tier(k)) {
      nm.append(' ', el('small', '', 'T' + K.tier(k)));
      tip += ' — T' + K.tier(k);
    }
    row.append(nm);
    node.append(row);
    if (made) {
      tip += ' — ' + K.recNote(nd.r);
      lackMark(core.lack(nd.r, me));
      if (depth && (rs.length > 1 || places.length || dw === -1))
        menuBtn(
          nd.ri === dw ? '' : 'alt',
          places.length
            ? TX(
                'Recipe {n} of {m} · can be gathered — choose another way (changes for this item everywhere in the tree)',
                { n: nd.ri + 1, m: rs.length },
              )
            : TX('Recipe {n} of {m} — choose another way (changes for this item everywhere in the tree)', {
                n: nd.ri + 1,
                m: rs.length,
              }),
        );
      else if (!depth && rs.length > 1)
        menuBtn(
          nd.ri === dw ? '' : 'alt',
          TX('Recipe {n} of {m} — choose another recipe', { n: nd.ri + 1, m: rs.length }),
        );
    } else {
      const g = gather(k).tip;
      if (g) tip += ' — ' + g;
      lackMark(gather(k).lack);
      if (can)
        menuBtn(
          'off',
          places.length
            ? TX('Gathered · recipes: {n} — choose another way (changes for this item everywhere in the tree)', {
                n: rs.length,
              })
            : TX(
                'Taken ready-made · recipes: {n} — choose another way (changes for this item everywhere in the tree)',
                { n: rs.length },
              ),
        );
      else if (g) row.append(el('span', 'mk', TX('gathered')));
      if (rs.length && !can) row.append(el('span', 'mk', TX('loop')));
    }
    const bt = core.bypText(R.byp, k);
    if (bt) {
      tip += ' — ' + bt;
      const m = el('span', 'mk w', TX('byproduct ≈{n}', { n: fmt(Math.round(R.byp[k].n)) }));
      m.title = bt;
      row.append(m);
    }
    nm.title = tip;
    if (sameBtn) row.append(sameBtn);
    if (same) {
      const qs = el('span', 'qs', '(' + fmt(same.n) + ')');
      qs.title = TX('total across the whole tree: {total} in {n} places', { total: fmt(same.n), n: same.paths.length });
      row.append(qs);
    }
    row.append(el('span', 'qty', fmt(nd.n)));
    const sk = stockMark(k, needOf()[k] || 0);
    if (sk) row.append(sk);
    if (open) {
      const kids = el('div', 'kids'),
        dc = DEPTH[depth % DEPTH.length];
      kids.style.setProperty('--d', dc);
      if (depth) tw.style.color = dc;
      const isOp = (a) => K.recipes(a).length > 0;
      nd.r.in
        .slice()
        .sort((x, y) => isOp(x[0]) - isOp(y[0]))
        .forEach(([a], i) => {
          if (vis && !vis.has(here + '>' + a)) return;
          const kid = treeNode(c, R, a, path.concat(k), vis, T);
          if (!depth) kid.style.setProperty('--c', COLORS[i % COLORS.length]);
          kids.append(kid);
        });
      node.append(kids);
    }
    return node;
  }
  function markBox(c, R, here, T) {
    const own = T.own.has(here),
      marked = R.eff.has(here),
      pl = el('span', 'pl' + (own ? ' on' : marked ? ' auto' : ''), marked ? '✓' : '+');
    pl.title = own
      ? TX('Remove from the total, with everything marked below')
      : marked
        ? TX('Marked automatically: something below is marked. Click to pin')
        : TX('Add this place of the tree to the total (everything above gets marked automatically)');
    pl.onclick = () => {
      K.toggleMark(c, here);
      changed();
    };
    return { pl, own, marked };
  }
  // Stock icon of a row: always drawn once the stock is known (grey when the item is not in storage); null while nothing is known.
  function stockMark(k, need) {
    if (!stock) return null;
    const list = Array.isArray(stock.items[k]) ? stock.items[k] : [],
      have = core.stockHave(list),
      lv = core.stockLevel(have, need);
    const m = icon(el('span', 'stk ' + lv), 'stock', '▣');
    const lines = [TX('In storage: {have} of {need}', { have: fmt(have), need: fmt(need) })];
    for (const x of list)
      if (Array.isArray(x) && typeof x[0] === 'string' && x[1] > 0) lines.push(x[0] + ' — ' + fmt(x[1]));
    if (stock.from === 'bitjita')
      lines.push(TX('without house cupboards and transport: no connection to the game mirror'));
    // The age line is worked out when the tooltip is about to show (mouse over the icon), not only when the row is
    // drawn: while the app keeps answering with the same data the rows are not redrawn, and the age would freeze.
    const at = stock.at;
    const tip = () => {
      const age = stockAge(at);
      m.title = (age ? lines.concat(age) : lines).join('\n');
    };
    tip();
    m.onmouseenter = tip;
    return m;
  }
  function stockAge(at) {
    if (!(typeof at === 'number' && at > 0)) return '';
    const min = Math.floor(Math.max(0, Date.now() / 1000 - at) / 60);
    return min < 1 ? TX('Updated just now') : TX('Updated {n} min ago', { n: fmt(min) });
  }
  function sameButton(c, R, k, same) {
    const pa = icon(el('span', 'pa' + (same.all ? ' on' : '')), 'checks', '✓✓✓'),
      cnt = same.paths.length;
    pa.title = same.all
      ? TX('Unmark this item in all {n} places', { n: cnt })
      : TX('Mark this item in all {n} places of the tree (and what is marked under it)', { n: cnt });
    pa.onclick = () => {
      K.markSame(c, R.nodes, k);
      changed();
    };
    return pa;
  }
  function wayMenu(c, k, here, nd, rs, places, dw, made, depth) {
    const opt = (on, pick) => {
      const o = el('div', 'ropt' + (on ? ' on' : ''));
      o.onclick = () => {
        pick();
        menuFor = null;
        changed();
      };
      return o;
    };
    const byDef = () => el('small', '', TX('default'));
    const m = el('div', 'rmenu');
    if (depth && (places.length || dw === -1 || !made)) {
      const o = opt(!made, () => K.pickGather(c, here)),
        lg = gather(k).lack;
      if (places.length) o.append(TX('gather'), ...places.map((t) => el('small', '', t)));
      else o.append(TX('take ready-made'), el('small', '', TX('this place has no ingredients in the calculation')));
      if (dw === -1) o.append(byDef());
      if (lg.length) o.append(el('small', 'b', lg.join('; ')));
      m.append(o);
    }
    rs.forEach((x, i) => {
      const o = opt(made && i === nd.ri, () => K.pickCraft(c, here, i));
      o.append(K.recLine(x), el('small', '', K.recNote(x)));
      if (i === dw) o.append(byDef());
      const lx = core.lack(x, me);
      if (lx.length) o.append(el('small', 'b', lx.join('; ')));
      m.append(o);
    });
    return m;
  }

  const colorOf = {};
  const color = (name) => colorOf[name] || (colorOf[name] = COLORS[Object.keys(colorOf).length % COLORS.length]);
  function blockBox(col, title, sub, n) {
    const box = el('div', 'blk'),
      head = el('div', 'bh');
    box.style.setProperty('--c', col);
    head.append(el('span', 'bn', title), el('span', 'bs', sub), el('span', 'bc', LANG.tn(n, '{n} row|{n} rows')));
    box.append(head);
    return box;
  }
  const openDet = new Set();

  function totRow(c, k, n, o) {
    const done = c.done.includes(k),
      det = o.need && openDet.has(o.id);
    const row = el('div', 'row' + (done ? ' done' : '')),
      nm = el('div', 'nm'),
      t = el('div', 't', K.name(k));
    row.title =
      (K.en(k) || K.name(k)) +
      (o.tier ? ' — T' + o.tier : '') +
      (o.tip || o.text ? ' — ' + (o.tip || o.text) : '') +
      (o.warn ? ' — ' + o.warn : '');
    if (o.tier) t.append(' ', el('small', '', 'T' + o.tier));
    nm.append(t);
    if (o.text) nm.append(el('div', 's' + (o.wrap ? ' wr' : ''), o.text));
    if (o.warn) nm.append(el('div', 's w', o.warn));
    if (o.bad) nm.append(el('div', 's b', o.bad));
    const ck = el('span', 'ck' + (done ? ' on' : ''), done ? '✓' : '');
    const toggle = (e) => {
      e.stopPropagation();
      done ? c.done.splice(c.done.indexOf(k), 1) : c.done.push(k);
      changed();
    };
    row.append(ck);
    if (o.num) row.append(el('span', 'num', o.num + '.'));
    row.append(nm);
    if (o.need) row.append(el('span', 'tw', det ? '▾' : '▸'));
    row.append(el('span', 'qty', fmt(n)));
    if (o.stock) row.append(o.stock);
    if (!o.need) {
      row.onclick = toggle;
      return [row];
    }
    ck.onclick = toggle;
    ck.title = done ? TX('Restore') : TX('Cross out (done)');
    row.onclick = () => {
      det ? openDet.delete(o.id) : openDet.add(o.id);
      render();
    };
    if (!det) return [row];
    const box = el('div', 'det' + (o.head ? ' flat' : ''));
    if (o.head) {
      const r = el('div', 'row');
      r.append(el('span', 'nm', o.head));
      box.append(r);
    }
    for (const [a, q] of o.need) {
      const r = el('div', 'row');
      r.append(el('span', 'nm', K.name(a)), el('span', 'qty', fmt(q)));
      box.append(r);
    }
    return [row, box];
  }

  // Window header: on the Calculator tab - the name of the calculation, on Info and Notes - the tab name.
  function showTitle() {
    $('title').textContent =
      wtab === 1 ? TX('Info') : wtab === 2 ? TX('Notes') : st.work ? st.work.name : TX('Calculator');
  }
  function emptyText(c) {
    if (dataError) return dataError;
    if (!K) return TX('Loading recipes…');
    if (!c) return TX('Pick an item and a quantity, then press “Calculate”.');
    if (!K.recipes(c.item).length)
      return TX('{name} — no recipe. {note}', { name: K.name(c.item), note: K.gatherNote(c.item) });
    return '';
  }
  function showHead(dirty) {
    $('saveBtn').hidden = false;
    $('saveBtn').disabled = !dirty;
    $('dirty').textContent = !stateOk
      ? TX('not being saved: earlier calculations could not be read')
      : dirty
        ? TX('Not saved')
        : TX('Saved');
  }
  function showTabs(c, R, rawKeys) {
    const left = [
      0,
      rawKeys.filter((k) => !c.done.includes(k)).length,
      R.craft.filter((x) => !c.done.includes(x.k)).length,
    ];
    const size = [0, rawKeys.length, R.craft.length];
    $('tabs').hidden = false;
    $('findX').hidden = !$('find').value;
    tabs().forEach((t, i) => {
      const b = $('tab' + i);
      b.textContent = t + (size[i] ? ' ' + left[i] : '');
      b.classList.toggle('on', i === tab);
    });
    return left;
  }
  function render() {
    const c = st.work,
      out = $('out'),
      y = $('body').scrollTop;
    out.textContent = '';
    showTitle();
    renderSaved();
    $('saveBtn').hidden = true;
    $('dirty').textContent = '';
    $('tabs').hidden = true;
    const empty = emptyText(c);
    if (empty) {
      out.append(el('div', 'empty', empty));
      return;
    }
    showFields(c);
    const R = computed(c),
      q = core.norm($('find').value);
    showHead(core.dirty(st));
    const rawKeys = Object.keys(R.raw).sort((a, b) => K.name(a).localeCompare(K.name(b), locale()));
    const left = showTabs(c, R, rawKeys);
    const sideKeys = new Set(R.craft.filter((x) => x.r.side).map((x) => x.k));
    const V = { c, R, q, out, rawKeys, left: left[1], bypNote: (k) => (sideKeys.has(k) ? '' : core.bypText(R.byp, k)) };
    [drawTree, drawRaw, drawCraft][tab](V);
    $('body').scrollTop = y;
  }
  function drawTree({ c, R, q, out }) {
    const h = el('h4', 'acts', ''),
      all = el('span');
    const btn = (t, tip, fn, ic, done = changed) => {
      const b = icon(el('button', 'rc'), ic, t);
      b.title = tip;
      b.onclick = () => {
        fn();
        done();
      };
      all.append(b, ' ');
    };
    btn(
      '⊞',
      TX('Expand the whole tree down to raw materials (view only: the calculation does not change)'),
      () => {
        c.open = K.openAll(c, R.nodes);
      },
      'unfold',
      viewChanged,
    );
    btn(
      '⊟',
      TX('Collapse all (view only: the calculation does not change, collapsed branches still count)'),
      () => {
        c.open = [];
      },
      'fold',
      viewChanged,
    );
    btn(
      '☑',
      q
        ? TX(
            'Mark the places of the tree found by the search (everything above gets marked automatically; other marks stay)',
          )
        : TX('Mark all: every place of the tree goes to the total, including those under collapsed branches'),
      () => K.plusAll(c, R.nodes, q),
      'markAll',
    );
    btn(
      '☐',
      q ? TX('Unmark the places of the tree found by the search (other marks stay)') : TX('Clear the total'),
      () => K.minusAll(c, R.nodes, q),
      'unmarkAll',
    );
    h.append(all);
    out.append(h);
    const vis = q ? K.shown(R.nodes, q) : null;
    if (vis && !vis.size) {
      out.append(el('div', 'empty', none()));
      return;
    }
    const tree = el('div', 'tree'),
      top = treeNode(c, R, c.item, [], vis, { own: new Set(c.plus), open: new Set(c.open), same: repeatsOf(c) });
    tree.append(...top.childNodes);
    out.append(tree);
  }
  function drawRaw({ c, R, q, out, rawKeys, left, bypNote }) {
    const box = el('div', 'tot'),
      h = el('h4', '', TX('TOTAL: NEED TO HAVE'));
    h.append(el('span', '', TX('{left} of {total} left', { left, total: rawKeys.length })));
    const keys = q ? rawKeys.filter((k) => K.hit(k, q)) : rawKeys,
      used = K.usedFor(R);
    for (const k of keys) {
      const made = K.recipes(k).length ? TX('craftable') : '',
        join = (t) => [t, made].filter(Boolean).join(' · ');
      box.append(
        ...totRow(c, k, R.raw[k], {
          id: 'raw|' + k,
          tier: K.tier(k),
          warn: bypNote(k),
          text: join(K.gatherNote(k, me)),
          tip: join(K.gatherTip(k, me)),
          stock: stockMark(k, R.raw[k]),
          bad: K.gatherLack(k, me).join('; '),
          head: TX('used for:'),
          need: used[k] || null,
        }),
      );
    }
    if (!rawKeys.length)
      box.append(el('div', 'empty', TX('Empty. Tick the box of an item in the tree and it will show up here.')));
    else if (!keys.length) box.append(el('div', 'empty', none()));
    out.append(h, box);
  }
  function craftText(x, skills, which) {
    const r = x.r,
      txt = which(x);
    if (x.times !== x.n) txt.push(LANG.tn(x.times, '{x} time|{x} times', { x: fmt(x.times) }));
    if (r.skill && (skills.length > 1 || r.lvl > 1)) txt.push(r.skill + (r.lvl ? ' ' + r.lvl : ''));
    if (r.avg) txt.push(TX('avg ×{q} per craft, 10% extra', { q: Math.round(r.q * 100) / 100 }));
    else if (r.q > 1) txt.push(TX('yields ×{q} per craft', { q: r.q }));
    return txt.join(' · ');
  }
  function sideText(x, which) {
    const what = x.r.main.length ? x.r.main.map(quoted).join(', ') : TX('the recipe');
    return which(x)
      .concat(
        x.fell > 1e-9
          ? TX('{n} will drop on its own while crafting {what}', { n: core.approx(x.fell), what })
          : TX('drops while crafting {what}, avg ×{q} per craft', { what, q: x.r.q }),
        x.times
          ? LANG.tn(
              x.times,
              'for the remaining {rest} — {x} more craft (10% extra)|for the remaining {rest} — {x} more crafts (10% extra)',
              { rest: core.approx(x.rest), x: fmt(x.times) },
            )
          : TX('no separate crafting needed'),
      )
      .join(' · ');
  }
  function drawCraft({ c, R, q, out, bypNote }) {
    const box0 = el('div', 'tot'),
      h = el('h4', '', TX('CRAFT (BY STATION, IN ORDER)'));
    h.append(el('span', '', LANG.tn(R.craft.length, '{n} row|{n} rows')));
    const once = new Set(),
      many = new Set();
    for (const x of R.craft) (once.has(x.k) ? many : once).add(x.k);
    const needs = (x) => x.r.in.map(([a, k]) => [a, x.times * k]);
    const which = (x) => (many.has(x.k) ? [TX('recipe {n}/{m}', { n: x.ri + 1, m: K.recipes(x.k).length })] : []);
    const pass = (title, x) => !q || title.toLowerCase().includes(q) || K.hit(x.k, q);
    const sum = core.rowsNeed(R.craft);
    let num = 0,
      drawn = 0;
    for (const bl of blocksOf()) {
      const rows = bl.got.map((x) => [x, ++num]).filter(([x]) => pass(bl.st, x));
      if (!rows.length) continue;
      const skills = [...new Set(bl.got.map((x) => x.r.skill).filter(Boolean))];
      const box = blockBox(color(skills[0] || bl.st), bl.st, skills.join(', '), bl.got.length);
      for (const [x, n] of rows) {
        const txt = craftText(x, skills, which);
        box.append(
          ...totRow(c, x.k, x.n, {
            id: core.rowId(x),
            num: n,
            warn: bypNote(x.k),
            bad: core.lack(x.r, me).join('; '),
            text: txt,
            need: needs(x),
            stock: stockMark(x.k, sum[x.k]),
          }),
        );
      }
      box0.append(box);
      drawn++;
    }
    const SIDE = TX('Byproducts'),
      side = R.craft.filter((x) => x.r.side),
      rows = side.filter((x) => pass(SIDE, x));
    if (rows.length) {
      const box = blockBox('var(--mm-warn)', SIDE, TX('drops randomly, no separate craft'), side.length);
      for (const x of rows) {
        const txt = sideText(x, which);
        box.append(
          ...totRow(c, x.k, x.n, {
            id: core.rowId(x),
            text: txt,
            wrap: true,
            need: x.times ? needs(x) : null,
            stock: stockMark(x.k, sum[x.k]),
          }),
        );
      }
      box0.append(box);
      drawn++;
    }
    if (!R.craft.length)
      box0.append(el('div', 'empty', TX('Empty. Items with something marked under them in the tree show up here.')));
    else if (!drawn) box0.append(el('div', 'empty', none()));
    out.append(h, box0);
  }
  function changed() {
    core.syncView(st);
    if (st.work) st.work.ts = Date.now();
    save();
    render();
  }
  function viewChanged() {
    changed();
  }
  $('saveBtn').onclick = () => {
    const r = core.saveWork(st, Date.now());
    if (r === 'full') {
      note(TX('{n} calculations are already saved — delete one from the list', { n: core.KEEP }));
      return;
    }
    if (r) {
      save();
      render();
    }
  };

  let edit = null;
  let editNew = null;
  function dropEdit() {
    if (edit) {
      edit.closed = true;
      edit = null;
    }
  }
  const tied = (c) => !!st.work && st.work.id === c.id;
  function savedRow(c) {
    const row = el('div', 'row' + (tied(c) ? ' cur' : ''));
    const ren = icon(el('button', 'rc'), 'edit', '✎'),
      get = el('button', 'rc', TX('Load')),
      del = el('button', 'rc', TX('Delete'));
    ren.title = TX('Rename');
    get.title = TX('Make it the working calculation — as it was saved');
    del.title = TX('Remove from the saved list');
    ren.onmousedown = get.onmousedown = del.onmousedown = (e) => e.preventDefault();
    get.onclick = () => {
      if (edit) edit.finish(true);
      replaceWork(() => {
        if (edit) edit.finish(true);
        if (!core.loadSaved(st, c.id)) {
          note(TX('This calculation is no longer in the list'));
          return;
        }
        resetView();
        $('saved').hidden = true;
        save();
        render();
        $('body').scrollTop = 0;
      });
    };
    del.onclick = () => {
      if (edit && edit.id === c.id) dropEdit();
      core.dropSaved(st, c.id);
      save();
      render();
    };
    if (editNew === c.id) {
      const inp = el('input', 'nm');
      inp.value = c.name;
      inp.maxLength = core.NAME_MAX;
      inp.title = TX('Enter — accept, Esc — cancel');
      const ed = {
        id: c.id,
        row,
        closed: false,
        finish: (keep) => {
          if (ed.closed) return;
          ed.closed = true;
          if (edit === ed) edit = null;
          if (keep && core.renameSaved(st, c.id, inp.value)) save();
          renderSaved();
          showTitle();
        },
      };
      editNew = null;
      edit = ed;
      inp.onkeydown = (e) => {
        if (e.key === 'Enter') ed.finish(true);
        else if (e.key === 'Escape') ed.finish(false);
      };
      inp.onblur = () => ed.finish(true);
      ren.onclick = () => ed.finish(true);
      row.append(inp, ren, get, del);
      setTimeout(() => {
        if (!ed.closed && inp.isConnected) {
          inp.focus();
          inp.select();
        }
      }, 0);
    } else {
      ren.onclick = () => {
        if (edit) edit.finish(true);
        editNew = c.id;
        renderSaved();
      };
      const nm = el('span', 'nm', c.name);
      nm.title = c.name;
      row.append(nm, ren, get, del);
    }
    return row;
  }
  function renderSaved() {
    const box = $('saved');
    $('listBtn').textContent = listText(st.saved.length);
    if (edit && !(edit.row.parentNode === box && st.saved.some((c) => c.id === edit.id))) dropEdit();
    const keep = edit ? edit.row : null,
      before = [],
      after = [];
    if (keep) {
      for (const ch of [...box.childNodes]) if (ch !== keep) ch.remove();
    } else box.textContent = '';
    if (!st.saved.length)
      before.push(
        el('div', 'empty', TX('No saved calculations. The “Save” button puts the calculation from the screen here.')),
      );
    let passed = false;
    for (const c of st.saved.slice().sort((a, b) => b.ts - a.ts)) {
      if (keep && c.id === edit.id) {
        keep.classList.toggle('cur', tied(c));
        passed = true;
        continue;
      }
      (passed ? after : before).push(savedRow(c));
    }
    if (keep) {
      keep.before(...before);
      keep.after(...after);
    } else box.append(...before);
  }
  $('listBtn').onclick = () => {
    if (edit && !$('saved').hidden) edit.finish(true);
    $('saved').hidden = !$('saved').hidden;
  };

  function showQX() {
    $('qX').hidden = !$('q').value;
  }
  function showFields(c) {
    if (fieldsFor === c.id) return;
    fieldsFor = c.id;
    $('q').value = K.name(c.item);
    $('n').value = String(c.qty);
    picked = c.item;
    $('found').hidden = true;
    showQX();
  }
  function search() {
    const box = $('found');
    box.textContent = '';
    picked = null;
    showQX();
    if (!K) {
      box.hidden = true;
      return;
    }
    const r = K.search($('q').value);
    for (const k of r.hits) {
      const d = el('div', '', K.name(k));
      if (K.tier(k)) d.append(' ', el('small', '', 'T' + K.tier(k)));
      if (K.en(k)) d.append(' ', el('small', '', K.en(k)));
      d.onmousedown = (e) => {
        e.preventDefault();
        picked = k;
        $('q').value = K.name(k);
        showQX();
        box.hidden = true;
        $('n').focus();
        $('n').select();
      };
      box.append(d);
    }
    box.hidden = !r.hits.length;
    picked = r.picked;
  }
  function clearQ() {
    $('q').value = '';
    search();
  }
  const qKeys = clearable($('q'), $('qX'), clearQ);
  $('q').oninput = search;
  $('q').onblur = () => {
    $('found').hidden = true;
  };
  function newWork(key, qty) {
    core.setWork(st, core.newCalc(key, qty, K.name(key), Date.now()));
    resetView();
    save();
    render();
    $('body').scrollTop = 0;
  }
  const noRecipe = (k) => TX('{name} — no recipe. {note}', { name: K.name(k), note: K.gatherNote(k) }).trim();
  function go() {
    if (!K) return;
    const qty = core.clampQty($('n').value);
    if (!picked) {
      search();
      if (!picked) return;
    }
    const key = picked;
    $('found').hidden = true;
    if (!K.recipes(key).length) {
      note(noRecipe(key));
      return;
    }
    if (st.work && st.work.item === key) {
      asking = null;
      showAsk();
      $('q').value = K.name(key);
      $('n').value = String(qty);
      showQX();
      if (core.setQty(st.work, qty, K.name(key))) changed();
      return;
    }
    replaceWork(() => newWork(key, qty));
  }
  $('go').onclick = go;
  $('n').onkeydown = (e) => {
    if (e.key === 'Enter') go();
  };
  $('q').onkeydown = (e) => {
    if (e.key === 'Enter') go();
    else qKeys(e);
  };

  function applyRequest(r) {
    if (!K) {
      pending = r;
      return;
    }
    const key = r.kind + ':' + r.id;
    if (!K.has(key)) {
      note(TX('The minimap asked for an item that is not in the recipe reference'));
      return;
    }
    if (!K.recipes(key).length) {
      note(noRecipe(key));
      return;
    }
    replaceWork(() => {
      if (!edit) $('saved').hidden = true;
      newWork(key, core.clampQty(r.qty));
    });
  }
  // A request of the minimap shows the window (it may have been hidden): the Calculator tab, and the storages are
  // asked at once (while a busy re-ask is waiting, that re-ask asks instead) - the same call as the STOCK_MS timer
  // makes, the app keeps its own limits. setWTab asks by itself
  // when the tab changes; before the first player snapshot the start-up asks (init).
  function raised() {
    const was = wtab;
    setWTab(0);
    if (was === 0 && meKnown) loadStock(false);
  }
  let polling = false;
  async function poll() {
    if (polling) return;
    polling = true;
    try {
      let r = null;
      try {
        r = await api().take_request();
      } catch (e) {
        return;
      }
      try {
        const news = r && r.write ? writeNews(r.write) : '';
        if (news) {
          note(news);
          noteLead = news;
        }
        if (!(r && r.close)) showUnwritten(r);
        if (r && r.close) await closeNow();
        else if (r && r.data) await loadData();
        else if (r && r.info === true) applyInfo(r);
        else if (r && r.tree === true) {
          if (info && info.refreshTree) await info.refreshTree();
        } else if (r && Number.isInteger(r.kind) && Number.isInteger(r.id)) {
          raised();
          applyRequest(r);
        } else if (r && r.show === true) raised();
      } catch (e) {
        fail(e);
      } finally {
        noteLead = '';
      }
    } finally {
      polling = false;
    }
  }

  let loading = false;
  let asked = null;
  async function loadData() {
    if (loading) return;
    loading = true;
    try {
      const early = asked;
      asked = null;
      const d = await safe(early || api().data());
      if (!d || d.error || !d.rec) {
        if (!K) {
          dataError = (d && d.error) || TX('Recipes failed to load');
          render();
        }
        return;
      }
      dataError = '';
      K = core.make(d, { hideUnpack: d.hide_unpack !== false, me: me || meLast });
      menuFor = null;
      render();
      if (pending) {
        const r = pending;
        pending = null;
        applyRequest(r);
      }
    } finally {
      loading = false;
    }
  }

  function showMe() {
    const box = $('meInfo');
    box.textContent = '';
    box.title = '';
    box.className = '';
    if (!meKnown) return;
    if (!me) {
      box.textContent = '⚠';
      box.className = 'w';
      box.title =
        meFail === null
          ? TX('No player is selected in the minimap — no level and tool check')
          : meFail
            ? TX('Could not get the player data ({why}) — no level and tool check', { why: meFail })
            : TX('Could not get the player data — no level and tool check');
      return;
    }
    const text = TX('check: levels — {levels} · belt — {belt}', {
      levels: me.levels ? me.levels_from || TX('available') : TX('no data'),
      belt: me.tools ? 'bitjita' + (me.at ? ' ' + me.at : '') : TX('no data'),
    });
    const bad = !!me.error || !me.levels || !me.tools;
    box.textContent = (bad ? '⚠' : '✓') + (me.at ? ' ' + me.at : '');
    box.className = bad ? 'w' : '';
    box.title = text + (me.error ? ' — ' + me.error : '');
  }
  let meBusy = false;
  async function loadMe(refresh) {
    if (meBusy) return;
    meBusy = true;
    $('meBtn').disabled = true;
    try {
      let r = null,
        why = null;
      try {
        r = await api().me(refresh === true);
      } catch (e) {
        why = String((e && e.message) || '');
      }
      const got = !!r && typeof r === 'object' && 'levels' in r;
      if (why === null && r != null && !got) why = typeof r === 'object' && typeof r.error === 'string' ? r.error : '';
      const next = got ? r : null;
      const same = meKnown && JSON.stringify(next) === JSON.stringify(me);
      me = next;
      meKnown = true;
      meFail = next ? null : why;
      if (me) meLast = me;
      if (K && me) coreMe(me);
      showMe();
      if (!same)
        try {
          render();
        } catch (e) {
          fail(e);
        }
    } finally {
      meBusy = false;
      $('meBtn').disabled = false;
    }
  }
  $('meBtn').onclick = () =>
    Promise.resolve(loadMe(true)).then(
      () => loadStock(true),
      () => loadStock(true),
    );

  // The own-storage answer of the app, or null. Re-asked while the app's read is running (busy).
  // One re-ask chain at a time: while its timer waits (stockWait), other calls do not reach the app - the chain
  // asks soon; the refresh button does, but its busy answer neither counts nor starts a second timer.
  let stock = null,
    stockBusy = false,
    stockAgain = 0,
    stockWait = false;
  async function loadStock(refresh) {
    if (stockBusy) return;
    if (stockWait && refresh !== true) return;
    let call = null;
    try {
      call = api().stock;
    } catch (e) {}
    if (typeof call !== 'function') return;
    stockBusy = true;
    let busy = false;
    try {
      let r = null;
      try {
        r = await api().stock(refresh === true);
      } catch (e) {}
      const next =
        r && typeof r === 'object' && r.items && typeof r.items === 'object' && !Array.isArray(r.items)
          ? { items: r.items, at: r.at, from: r.from }
          : null;
      busy = !!(r && r.busy === true);
      const same = JSON.stringify(next) === JSON.stringify(stock);
      stock = next;
      if (!same)
        try {
          render();
        } catch (e) {
          fail(e);
        }
    } finally {
      stockBusy = false;
    }
    if (!busy) {
      stockAgain = 0;
      return;
    }
    if (stockWait) return;
    stockAgain++;
    if (stockAgain > STOCK_BUSY_MAX) return;
    stockWait = true;
    setTimeout(() => {
      stockWait = false;
      loadStock(false);
    }, STOCK_BUSY_MS);
  }

  let closing = false;
  async function closeNow() {
    if (closing) return;
    closing = true;
    try {
      await Promise.race([flush(), new Promise((r) => setTimeout(r, 1500))]);
    } catch (e) {}
    const again = () => {
      closing = false;
    };
    try {
      const p = api().close();
      if (p && p.catch) p.catch(again);
    } catch (e) {
      again();
    }
  }
  let hiding = false;
  async function hideNow() {
    if (hiding || closing) return;
    hiding = true;
    try {
      await Promise.race([flush(), new Promise((r) => setTimeout(r, 1500))]);
    } catch (e) {}
    const done = () => {
      hiding = false;
    };
    try {
      const p = api().hide();
      if (p && p.then) p.then(done, done);
      else done();
    } catch (e) {
      done();
    }
  }
  $('closeBtn').onclick = hideNow;

  const help = () => [
    [
      'p',
      TX(
        'The calculator works out what to gather and craft to get the chosen item. On the “Select” tab, mark in the tree what you will do yourself; the “Gather” and “Craft” tabs show the total for the marked places only.',
      ),
    ],
    [
      'p',
      TX(
        'An item is marked and nothing under it is — it is needed ready-made (“Gather”). Something under it is marked — it is crafted (“Craft”).',
      ),
    ],
    ['h', TX('HEADER AND BUTTONS')],
    ['✓ 15:14', '', TX('Skill levels and the tool belt have been read (time of the belt data); hover for details')],
    ['⚠', 'w', TX('The level and tool check is missing or incomplete; hover for the reason')],
    ['⟳', '', TX('Refresh levels, tools and storage')],
    [
      TX('Save'),
      '',
      TX('Put the calculation into the list (up to {n}); “List” — load, rename, delete', { n: core.KEEP }),
    ],
    [
      TX('Notes'),
      '',
      TX('“Notes” tab: one sheet of plain text on this computer, up to {n} characters; saved by itself', {
        n: fmt(NOTES_MAX),
      }),
    ],
    ['h', TX('“SELECT” TAB — THE TREE')],
    ['▸ ▾', '', TX('Expand or collapse a branch — view only, does not affect the calculation')],
    [
      '+ ✓',
      'g',
      TX(
        'Box: mark this place for the total; a pale check mark — marked automatically because something below is marked',
      ),
    ],
    [['checks'], '', TX('The item occurs in the tree several times: mark (or unmark) it in all places at once')],
    ['(50) 10', '', TX('Needed in this place (total across the whole tree)')],
    [
      ['stock'],
      'g',
      TX(
        'Your storage in “My region” (minimap menu ⚙; backpack, settlement stash, personal cache, transport, house): green — enough (in the tree — for the whole calculation, in “Gather” and “Craft” — for the item’s rows), yellow — at least half, white — less, grey — none; hover to see where. A hint only: the calculation does not change',
      ),
    ],
    [
      ['recipe'],
      '',
      TX('How the item is obtained: choose another recipe or “gather” (changes everywhere in the tree)'),
    ],
    [['recipe'], 'd', TX('Pale — the item is gathered, not crafted')],
    [
      ['recipe'],
      'g',
      TX('Green — a non-default recipe is chosen (the default is one available to you, with the lowest station tier)'),
    ],
    ['T1', 'd', TX('Item tier')],
    [TX('gathered'), 'd', TX('Raw material: can only be gathered')],
    [TX('not met'), 'b', TX('Your skill level or tool is too low; hover to see which')],
    [TX('byproduct'), 'w', TX('The item may have dropped already as a byproduct of another craft')],
    [['unfold', 'fold'], '', TX('Expand the whole tree / collapse all (view only)')],
    [
      ['markAll', 'unmarkAll'],
      '',
      TX('Mark the whole tree / remove all marks; with a search typed in — only the matches'),
    ],
    ['h', TX('“GATHER” AND “CRAFT” TABS')],
    [TX('Gather') + ' 3', '', TX('The number on a tab — how many rows are not crossed out yet')],
    ['☐', '', TX('Box: cross out what you already have or have made')],
    ['▸', '', TX('Click a row: in “Gather” — what it is needed for, in “Craft” — what the craft needs')],
    [TX('search'), 'd', TX('Keeps only the matching rows in the current tab; ✕ or Esc resets')],
  ];
  function drawHelp() {
    const box = $('help');
    box.textContent = '';
    const hh = el('div', 'hh'),
      x = el('button', 'rc', '✕');
    x.title = TX('Close help');
    x.onclick = () => $('helpBtn').onclick();
    hh.append(el('span', '', TX('Help')), x);
    box.append(hh);
    for (const [k, tone, text] of help()) {
      if (k === 'p') {
        box.append(el('p', '', tone));
        continue;
      }
      if (k === 'h') {
        box.append(el('h4', '', tone));
        continue;
      }
      const row = el('div', 'hr'),
        key = el('span', 'hk' + (tone ? ' ' + tone : ''));
      if (Array.isArray(k)) for (const name of k) key.append(icon(el('span'), name, '≡'));
      else key.textContent = k;
      row.append(key, el('span', 'hd', text));
      box.append(row);
    }
  }
  $('helpBtn').onclick = () => {
    const box = $('help');
    if (box.hidden) drawHelp();
    box.hidden = !box.hidden;
    $('helpBtn').classList.toggle('on', !box.hidden);
  };
  (function () {
    const grip = $('grip');
    let start = null,
      last = 0;
    const stop = () => {
      start = null;
    };
    grip.addEventListener('pointerdown', async (e) => {
      e.preventDefault();
      grip.setPointerCapture(e.pointerId);
      start = { x: e.screenX, y: e.screenY, size: null };
      const mine = start;
      const size = await safe(api().window_size());
      if (start === mine && Array.isArray(size)) mine.size = size;
    });
    grip.addEventListener('pointermove', (e) => {
      if (!start) return;
      if (e.buttons === 0) {
        stop();
        return;
      }
      if (!start.size) return;
      const n = Date.now();
      if (n - last < GRIP_MS) return;
      last = n;
      safe(api().resize_to(start.size[0] + e.screenX - start.x, start.size[1] + e.screenY - start.y));
    });
    grip.addEventListener('pointerup', stop);
    grip.addEventListener('pointercancel', stop);
    grip.addEventListener('lostpointercapture', stop);
  })();

  let started = false;
  async function loadState() {
    let s = null;
    try {
      s = await api().state();
    } catch (e) {}
    const ok = !!s && Array.isArray(s.saved);
    if (ok) {
      st = { work: s.work || null, saved: s.saved };
      stateOk = true;
    } else note(noState());
    startNotes(ok ? s : null);
    startInfo(ok ? s : null);
  }
  async function reportReady() {
    let font = false;
    const face = cssVar('--mm-font-name');
    try {
      if (face) {
        await document.fonts.load('12px ' + face);
        font = document.fonts.check('12px ' + face);
      }
    } catch (e) {}
    safe(
      api().log(
        'ready: font ' +
          (font ? 'loaded' : 'not loaded') +
          ', recipes ' +
          (K ? 'present' : 'missing') +
          ', saved calculations ' +
          st.saved.length,
      ),
    );
  }
  async function init() {
    if (started) return;
    started = true;
    if (LANG.lang() === 'en' && !window.__MM_LANG) {
      let l = null,
        timer = null;
      try {
        l = await Promise.race([
          api().lang(),
          new Promise((done) => {
            timer = setTimeout(() => done(null), LANG_WAIT_MS);
          }),
        ]);
      } catch (e) {}
      clearTimeout(timer);
      if (l && typeof l === 'object' && typeof l.lang === 'string' && l.lang !== 'en') {
        LANG.set(l);
        applyLang(0);
      }
    }
    render();
    try {
      asked = api().data();
      if (asked && asked.catch) asked.catch(() => {});
    } catch (e) {
      asked = null;
    }
    const meFirst = loadMe(false);
    await loadState();
    render();
    await poll();
    try {
      await loadData();
    } catch (e) {
      fail(e);
    }
    setInterval(poll, POLL_MS);
    window.mmCalcPoll = poll;
    setInterval(() => loadMe(false), ME_MS);
    Promise.resolve(meFirst).then(
      () => loadStock(false),
      () => loadStock(false),
    );
    setInterval(() => {
      if (wtab === 0) loadStock(false);
    }, STOCK_MS);
    await reportReady();
  }
  if (window.pywebview && window.pywebview.api && window.pywebview.api.state) init();
  else window.addEventListener('pywebviewready', init, { once: true });
})();
