# Code injected into the map page: the diagnostic snippet DIAG_JS and the assembly of ui/*.js and the
# theme CSS into two scripts (early and full), see ui_scripts.
import base64
import functools
import json
import re
from pathlib import Path

from minimap_lib import i18n, uisel

APP = Path(__file__).resolve().parents[1]

# Page diagnostics on demand: when a flag file data/minimap_<computer>.dump appears, the program runs this
# snippet in the page, writes its answer to the log and deletes the flag. The code is fixed and read-only:
# page address, visibility, canvas size and WebGL state, recent map-related network entries, visible error
# banners, and the state of the program's own hooks.
DIAG_JS = r"""(() => {
  const c = document.querySelector('canvas');
  let lost = null; try { lost = c ? c.getContext('webgl2').isContextLost() : null; } catch (e) { lost = 'err'; }
  const res = performance.getEntriesByType('resource').filter(e => /mapdata|relay|manifest|tile/i.test(e.name))
    .slice(-8).map(e => [e.name.replace(/^https?:\/\//, '').slice(0, 80), Math.round(e.startTime), Math.round(e.duration),
      e.transferSize, e.responseStatus]);
  const errs = [...document.querySelectorAll('[role=alert], .text-destructive')].map(e => e.textContent.trim().slice(0, 120));
  let bcm = null;
  if (/bitcraftmap\.com$/.test(location.hostname)) {
    let d = null, ls = null, map = null;
    try { d = Object.getOwnPropertyDescriptor(window, 'L'); } catch (e) {}
    try { ls = [localStorage.getItem('activeLayers'), localStorage.getItem('activeBaseLayer')]; } catch (e) { ls = 'err'; }
    let marks = null;
    try {
      const m = window.mmLeaflet && window.mmLeaflet(); map = m ? [m.getZoom(), !!m.getContainer().isConnected] : null;
      if (m) { marks = []; m.eachLayer(l => { const e = l.getElement && l.getElement();
        if (e && e.classList.contains('player-marker-icon')) marks.push([!!(l.getPopup && l.getPopup()), l.getLatLng().lat | 0, l.getLatLng().lng | 0]); }); }
    } catch (e) { map = 'err ' + e; }
    bcm = {hook: !!window.__mmLfHook, late: !!window.__mmLfLate, splash: window.mmSplash ? [window.mmSplash.from, window.mmSplash.stage] : null,
      lAccessor: d ? !!d.get : null, lType: typeof window.L, lHooked: !!(window.L && window.L.__mmHooked),
      lMap: !!(window.L && window.L.Map), map, ls, prefs: window.__MM_BCM_PREFS || null,
      leafletEls: document.querySelectorAll('.leaflet-container').length, pageErrs: window.__mmPageErrs || null, marks};
  }
  return JSON.stringify({url: location.href.slice(0, 200), vis: document.visibilityState, age: Math.round(performance.now()),
    canvas: c ? [c.width, c.height, c.clientWidth, c.clientHeight] : null, lost, gl: window.mmGlCam ? window.mmGlCam() : null,
    glEvents: window.__mmGlEvents || null, ws: window.__mmWs || null, res, errs, dpr: devicePixelRatio, bcm,
    relay: window.mmRelay ? window.mmRelay.state() : null});
})()"""


UI_EARLY = ("i18n.js", "core.js", "camhook.js", "lfhook.js", "splash.js")
UI_PAGE = ("overlay.js", "sitefollow.js", "bcmtrack.js", "relay.js", "trail.js", "guard.js", "canary.js", "links.js")


FONT_URL = re.compile(r'url\("fonts/([\w.-]+\.woff2)"\)')


@functools.lru_cache(maxsize=8)
def _font_data_uri(path):
    try:
        raw = Path(path).read_bytes()
    except OSError:
        return None
    return "data:font/woff2;base64," + base64.b64encode(raw).decode("ascii")


# @font-face rule for the foreign page with the font embedded as a data: URI - a font file cannot be loaded
# into the map page from file://. This relies on an observed fact: the map sites send no
# Content-Security-Policy header, so data: fonts are not forbidden. If that changes, the header falls
# back to system monospace fonts and the page console shows a font-src refusal.
def font_face_css(theme):
    try:
        face = (theme / "font.css").read_text(encoding="utf-8")
    except OSError:
        return ""
    m = FONT_URL.search(face)
    data = _font_data_uri(str(theme / "fonts" / m.group(1))) if m else None
    if not data:
        return ""
    return face[: m.start()] + f'url("{data}")' + face[m.end() :]


def theme_text(theme, name):
    try:
        return (theme / name).read_text(encoding="utf-8")
    except OSError:
        return ""


def page_css(ui):
    theme = ui / "theme"
    over = uisel.render_css((ui / "overlay.css").read_text(encoding="utf-8"))
    parts = (font_face_css(theme), theme_text(theme, "tokens.css"), theme_text(theme, "frame.css"), over)
    return "\n".join(part for part in parts if part)


# Returns (early, full). early runs at document creation: styles, selector table, language, pure helpers,
# map camera hooks, window frame and loading screen. full = early + header, price card, following,
# mirror, trail and the rest; it is injected after each page load. Every piece guards against being
# installed twice, so full can safely run after early.
def ui_scripts(app=APP, bcm_prefs=None, bj_prefs=None):
    ui = app / "ui"

    def read(name):
        return (ui / name).read_text(encoding="utf-8")

    css = page_css(ui)
    head = (
        f"window.__MM_CSS = {json.dumps(css)};\n"
        f"window.__MM_SEL = {json.dumps(uisel.for_page())};\n"
        f"window.__MM_BCM_PREFS = {json.dumps(bcm_prefs, ensure_ascii=False)};\n"
        f"window.__MM_BJ_PREFS = {json.dumps(bj_prefs, ensure_ascii=False)};\n" + i18n.page_js()
    )
    frame = theme_text(ui / "theme", "frame.js")
    icons = theme_text(ui / "theme", "icons.js")
    early = (
        head + (frame + "\n" if frame else "") + (icons + "\n" if icons else "") + "\n".join(read(n) for n in UI_EARLY)
    )
    return early, early + "\n" + "\n".join(read(n) for n in UI_PAGE)
