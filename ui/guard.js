// Guard for the "Layers & Live" panel of the bitjita map; runs in its page. A link with a player id
// makes the map open this panel, which scrolls the map container: in a small window the map slides up
// and leaves a black strip. A panel not opened by the user is closed with its own button; scroll is reset.
(function () {
  const S = window.__MM_SEL,
    core = window.mmCore;
  if (!S || window.__mmGuardOn || !document.getElementById('mm-bar')) return;
  if (!core || core.siteOf(location.hostname) !== 'bitjita') return;
  window.__mmGuardOn = true;
  const CHECK_MS = 1000;
  // userPanel - the panel was opened by the user (trusted click on the layers button, Enter/Space on it, or
  // the map's own "L" key); only then is it left open.
  let userPanel = false,
    panelWasOpen = false,
    queued = false;
  const panelOpen = () => !!document.querySelector(S.closePanel);
  document.addEventListener(
    'pointerdown',
    (e) => {
      if (!e.isTrusted || !e.target || !e.target.closest) return;
      if (e.target.closest(S.layersButton)) userPanel = !panelOpen();
      else if (e.target.closest(S.closePanel)) userPanel = false;
    },
    true,
  );
  window.addEventListener(
    'keydown',
    (e) => {
      const t = e.target,
        tag = (t && t.tagName) || '';
      if (!e.isTrusted || e.ctrlKey || e.metaKey || e.altKey) return;
      if ((e.key === 'Enter' || e.key === ' ') && t && t.closest && t.closest(S.layersButton)) {
        userPanel = !panelOpen();
        return;
      }
      if (
        (e.key === 'l' || e.key === 'L') &&
        !/^(INPUT|TEXTAREA|SELECT)$/.test(tag) &&
        !(t && t.closest && t.closest('#mm-bar, #mm-menu, #mm-price'))
      )
        userPanel = !panelOpen();
    },
    true,
  );
  // While sitefollow.js itself opens the panel to press the follow switch (class mm-bjquiet on <html>), the
  // guard stands by: that click is synthetic (isTrusted = false) and would look like a self-opened panel.
  const ours = () => document.documentElement.classList.contains('mm-bjquiet');
  function unscroll() {
    if (ours()) return;
    for (let e = document.querySelector('canvas'); e; e = e.parentElement)
      if (e.scrollTop || e.scrollLeft) {
        e.scrollTop = 0;
        e.scrollLeft = 0;
      }
  }
  function guard() {
    queued = false;
    if (ours()) return;
    const close = document.querySelector(S.closePanel),
      open = !!close;
    if (panelWasOpen && !open) userPanel = false;
    if (open && !userPanel) {
      close.click();
      panelWasOpen = false;
      window.mmPanelClosed = (window.mmPanelClosed || 0) + 1;
    } else panelWasOpen = open;
    unscroll();
  }
  const queue = () => {
    if (!queued) {
      queued = true;
      requestAnimationFrame(guard);
    }
  };
  new MutationObserver(queue).observe(document.body, { childList: true, subtree: true });
  document.addEventListener('scroll', unscroll, true);
  setInterval(guard, CHECK_MS);
  guard();
})();
