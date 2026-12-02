// bitcraftmap.com: selects a resource / creature and regions with the page's own controls, without a reload;
// runs in its page. The site reads its address only at load, but changes the selection itself and
// writes it to the address: region buttons and "Remove tracking" in the "Tracking" panel, the site search.
// The panel is hidden meanwhile. On failure apply() reports ok: false and overlay.js loads the page instead.
(function () {
  if (window.mmBcmTrack) return;
  const core = window.mmCore;
  // WAIT_MS: the panel and search results appear within tens of ms; this is a wide margin. UNQUIET_MS: the
  // panel slides away with a 0.25 s animation, so it is made visible again only after that.
  const WAIT_MS = 1500;
  const TICK_MS = 50;
  const UNQUIET_MS = 300;
  const KIND_GROUP = { res: 'Resources', mob: 'Creatures' };

  const sel = () => window.__MM_SEL || {};
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  async function waitFor(fn, ms) {
    const t0 = Date.now();
    for (;;) {
      let v = null;
      try {
        v = fn();
      } catch (e) {
        v = null;
      }
      if (v) return v;
      if (Date.now() - t0 >= ms) return null;
      await sleep(TICK_MS);
    }
  }
  class Fail extends Error {}
  const fail = (why) => {
    throw new Fail(why);
  };
  const norm = (s) =>
    String(s || '')
      .replace(/\s+/g, ' ')
      .trim();

  // The site has two "Tracking" tab buttons (wide and mobile layout) for the same panel. State is read
  // from the site's CSS classes: an open tab has blue text, an enabled region button has a blue background.
  const tabs = () => [...document.querySelectorAll(sel().bcmTabTracking)];
  const tabOpen = () => tabs().some((b) => /\btext-blue-400\b/.test(b.className));
  const allRegionsBtn = () =>
    [...document.querySelectorAll('button')].find((b) => /^All Regions\b/.test(norm(b.textContent)));
  async function openPanel() {
    if (tabOpen() && allRegionsBtn()) return false;
    const b = tabs()[0];
    if (!b) fail('no Tracking tab');
    b.click();
    if (!(await waitFor(allRegionsBtn, WAIT_MS))) fail('the Tracking panel did not open');
    return true;
  }
  function closePanel() {
    const b = tabs()[0];
    if (b && tabOpen()) b.click();
  }
  function regionBtn(n) {
    const all = allRegionsBtn(),
      grid = all && all.nextElementSibling;
    return grid ? [...grid.querySelectorAll('button')].find((b) => norm(b.textContent) === String(n)) : null;
  }
  const regionOn = (b) => /\bbg-blue-500\/30\b/.test(b.className);
  async function setRegions(r) {
    if (r.all) {
      const a = allRegionsBtn();
      if (!a) fail('no All Regions button');
      a.click();
      return;
    }
    for (const [list, on] of [
      [r.add, true],
      [r.remove, false],
    ]) {
      for (const n of list) {
        const b = regionBtn(n);
        if (!b || b.disabled) fail('no button for region ' + n);
        if (regionOn(b) !== on) b.click();
        if (
          !(await waitFor(() => {
            const x = regionBtn(n);
            return x && regionOn(x) === on;
          }, WAIT_MS))
        )
          fail('region ' + n + ' did not switch');
      }
    }
  }
  function trackRows(name) {
    const want = 'Tracking: ' + name + ', Tier';
    return [...document.querySelectorAll(sel().bcmRemoveTrack)].filter(
      (b) => b.parentElement && norm(b.parentElement.textContent).startsWith(want),
    );
  }
  const trackRow = (name) => trackRows(name)[0] || null;
  async function untrack(kind, id, names) {
    const n = names.get(kind + ':' + id);
    if (!n) fail('no name for ' + kind + ' ' + id);
    const rows = trackRows(n.name),
      b = rows[0];
    if (!b) fail('no row "' + n.name + '" in Tracking');
    // Rows are matched by name without the tier. Rows with different text - no guessing, fail. Rows with the
    // same text are one row in two layouts: in a narrow window the site keeps the hidden wide panel and the
    // visible narrow one in the DOM (observed), and a click on the first removes the object in both.
    if (new Set(rows.map((r) => norm(r.parentElement.textContent))).size > 1)
      fail('several rows "' + n.name + '" in Tracking');
    b.click();
    if (!(await waitFor(() => !trackRow(n.name), WAIT_MS))) fail('the row "' + n.name + '" did not go away');
  }

  function results(input) {
    const box = input.closest(sel().bcmSearch);
    const list = box && box.querySelector('div.overflow-y-auto');
    if (!list) return [];
    const out = [];
    let group = '';
    for (const el of list.children) {
      if (el.tagName === 'DIV' && /\buppercase\b/.test(el.className)) {
        group = norm(el.textContent).replace(/\s*\.\.\.$/, '');
        continue;
      }
      const b = el.firstElementChild;
      if (!b || b.tagName !== 'BUTTON') continue;
      const name = b.querySelector('span.truncate'),
        tier = b.querySelector('span.ml-auto');
      out.push({ group, button: b, name: norm(name && name.textContent), tier: norm(tier && tier.textContent) });
    }
    return out;
  }
  function pick(rows, kind, n) {
    const same = rows.filter((x) => x.group === KIND_GROUP[kind] && x.name === n.name);
    if (same.length === 1) return same[0];
    const t = same.filter((x) => x.tier === 'T' + n.tier);
    return t.length === 1 ? t[0] : null;
  }
  function typeInto(input, text) {
    input.value = text;
    input.dispatchEvent(new Event('input', { bubbles: true }));
  }
  async function track(kind, id, names) {
    const n = names.get(kind + ':' + id);
    if (!n) fail('no name for ' + kind + ' ' + id);
    const input = document.querySelector(sel().bcmSearchInput);
    if (!input) fail('no site search field');
    // The site shows the result list only on the field's "focus" event; the event alone is dispatched, the
    // window does not need real focus. A result row is chosen by "mousedown", as the site expects.
    input.dispatchEvent(new FocusEvent('focus'));
    typeInto(input, n.name);
    const row = await waitFor(() => pick(results(input), kind, n), WAIT_MS);
    if (!row) {
      typeInto(input, '');
      fail('the site search did not find "' + n.name + '"');
    }
    row.button.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true, button: 0 }));
    typeInto(input, '');
    input.dispatchEvent(new FocusEvent('blur'));
  }

  async function run(names, wantSearch) {
    const root = document.documentElement;
    const plan = core.bcmPlan(location.search, wantSearch);
    if (!plan) return { ok: false, why: 'the player, follow or other address parameters changed' };
    if (plan.same) return { ok: true };
    let opened = false;
    root.classList.add('mm-bcmquiet');
    try {
      const reg = plan.regions,
        rm = plan.res.remove.length + plan.mob.remove.length;
      if (reg.all || reg.add.length || reg.remove.length || rm) {
        opened = await openPanel();
        await setRegions(reg);
        for (const id of plan.res.remove) await untrack('res', id, names);
        for (const id of plan.mob.remove) await untrack('mob', id, names);
      }
      for (const id of plan.res.add) await track('res', id, names);
      for (const id of plan.mob.add) await track('mob', id, names);
      const ok = await waitFor(() => {
        const p = core.bcmPlan(location.search, wantSearch);
        return p && p.same;
      }, WAIT_MS);
      if (!ok) fail('the site address does not match: ' + location.search);
      return { ok: true };
    } catch (e) {
      return { ok: false, why: e instanceof Fail ? e.message : 'error ' + ((e && e.message) || e) };
    } finally {
      if (opened) {
        try {
          closePanel();
        } catch (e) {}
      }
      setTimeout(() => root.classList.remove('mm-bcmquiet'), UNQUIET_MS);
    }
  }
  let busy = null;
  async function apply(names, wantSearch) {
    while (busy) {
      try {
        await busy;
      } catch (e) {}
    }
    const p = run(names, wantSearch);
    busy = p;
    try {
      return await p;
    } finally {
      if (busy === p) busy = null;
    }
  }
  window.mmBcmTrack = {
    apply,
    get busy() {
      return !!busy;
    },
  };
})();
