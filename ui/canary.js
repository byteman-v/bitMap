// Layout canary for the map site; runs in the map page (bitjita and bitcraftmap). The overlay CSS hides and
// restyles parts of the site by selectors from window.__MM_SEL. If a selector no longer matches, or the map
// center is covered by some element, one line is written to the app log per run.
(function () {
  const S = window.__MM_SEL,
    mm = window.__mm,
    core = window.mmCore;
  if (!S || !mm || !core || window.__mmCanaryOn) return;
  const BCM = core.siteOf(location.hostname) === 'bitcraftmap';
  window.__mmCanaryOn = true;
  // First check 3 s after injection, then up to TRIES retries every 2 s while something is still missing;
  // while the loading screen covers the map the check waits. CENTER_Y: the probe point is below the middle,
  // because the top of the map is occupied by buttons and the map's own badge.
  const FIRST_MS = 3000,
    RETRY_MS = 2000,
    SPLASH_WAIT_MS = 1000,
    TRIES = 10;
  const CENTER_Y = 0.6;

  function checkLayout(triesLeft) {
    if (!core.isMapPage(location)) return;
    const sp = window.mmSplash;
    if (sp && sp.failed) return;
    if (sp && sp.visible) {
      setTimeout(() => checkLayout(triesLeft), SPLASH_WAIT_MS);
      return;
    }
    if (BCM) {
      const missing = (S.canary.bcm || []).filter((k) => !document.querySelector(S[k]));
      const noMap = !(window.mmLeaflet && window.mmLeaflet());
      if ((missing.length || noMap) && triesLeft > 0) {
        setTimeout(() => checkLayout(triesLeft - 1), RETRY_MS);
        return;
      }
      if (missing.length)
        mm.safe(
          mm
            .api()
            .log_once(
              'bitcraftmap map: not found ' +
                missing.join(', ') +
                ' — the site layout has changed, extra elements may stay visible (minimap_lib/uisel.py)',
            ),
        );
      if (noMap)
        mm.safe(
          mm
            .api()
            .log_once(
              'bitcraftmap map: the Leaflet map hook did not work — no trail and no remembered view (ui/lfhook.js)',
            ),
        );
      return missing;
    }
    const keys = S.canary.always.concat(mm.state && mm.state.selected ? S.canary.selected : []);
    const missing = keys.filter((k) => !document.querySelector(S[k]));
    if (missing.length && triesLeft > 0) {
      setTimeout(() => checkLayout(triesLeft - 1), RETRY_MS);
      return;
    }
    if (missing.length)
      mm.safe(
        mm
          .api()
          .log_once(
            'bitjita map: not found ' +
              missing.join(', ') +
              ' — the site layout has changed, extra elements may stay visible (minimap_lib/uisel.py)',
          ),
      );
    const c = document.querySelector('canvas'),
      root = document.querySelector(S.map);
    if (!c || !root) return;
    const r = root.getBoundingClientRect();
    const el = document.elementFromPoint(r.left + r.width / 2, r.top + r.height * CENTER_Y);
    if (el && el !== c && !c.contains(el) && !el.contains(c))
      mm.safe(
        mm
          .api()
          .log_once(
            'bitjita map: the map center is covered by element ' +
              el.tagName +
              '.' +
              String(el.className).slice(0, 80) +
              ' — the mouse may not reach the map',
          ),
      );
    return missing;
  }
  setTimeout(() => checkLayout(TRIES), FIRST_MS);
  window.mmCheckLayout = checkLayout;
})();
