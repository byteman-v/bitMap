// Links to other pages of the map site open in the system browser, so the app window always stays on the
// map; runs in the map page. The site navigates its own links without a page load (history.pushState), which
// the window's navigation filter cannot see, so clicks are caught here and passed to window.open (the app
// opens that address in the browser). If the window still left the map, it is returned to the map address.
(function () {
  const mm = window.__mm,
    core = window.mmCore;
  if (window.top !== window || window.__mmLinksOn || !mm || !core) return;
  window.__mmLinksOn = true;
  const BACK_MS = 500;

  const isMap = (u) => u.origin === location.origin && core.isMapPage(u);
  function onClick(e) {
    if (e.defaultPrevented || e.button > 1) return;
    const a = e.target && e.target.closest && e.target.closest('a[href]');
    if (!a || a.closest('#mm-bar')) return;
    let u;
    try {
      u = new URL(a.getAttribute('href'), location.href);
    } catch (err) {
      return;
    }
    if (!/^https?:$/.test(u.protocol) || isMap(u)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    window.open(u.href, '_blank', 'noopener');
  }
  document.addEventListener('click', onClick, true);
  document.addEventListener('auxclick', onClick, true);

  let returning = false;
  setInterval(async () => {
    if (returning || core.isMapPage(location) || !core.siteOf(location.hostname)) return;
    returning = true;
    try {
      const st = await mm.api().state();
      if (st && core.isMapUrl(st.url)) location.replace(st.url);
    } catch (e) {}
    returning = false;
  }, BACK_MS);
})();
