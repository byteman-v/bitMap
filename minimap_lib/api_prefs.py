# Part of the minimap Api (a mixin): per-site map preferences - enabled layers and base map of
# bitcraftmap, point colors of the bitjita map. The window keeps no browser data between runs, so the
# program stores these itself and hands them back to the site through the early script.
import json
import re

from minimap_lib import i18n
from minimap_lib.consts import VIEW_SAVE_DELAY


class SitePrefsApi:
    BCM_DEFAULT_LAYERS = ["Events", "Wonders", "Temples", "Ruined Cities", "Roads", "Grids"]
    BCM_BASES = ("terrain", "game")
    BCM_LAYER_MAX, BCM_LAYER_LEN = 60, 40
    # The bitcraftmap layer of empire territories. It is never stored with the other layers: the setting
    # show_empires decides it (docs/superpowers/specs/2026-12-12-minimap-empires-design.md).
    BCM_EMPIRES = "Territories"

    def _bcm_layers_ok(self, layers):
        return (
            isinstance(layers, list)
            and len(layers) <= self.BCM_LAYER_MAX
            and all(isinstance(x, str) and 0 < len(x) <= self.BCM_LAYER_LEN for x in layers)
        )

    def bcm_prefs(self):
        s = self.settings
        try:
            layers = json.loads(s.bcm_layers) if s.bcm_layers else None
        except ValueError:
            layers = None
        if not self._bcm_layers_ok(layers):
            layers = list(self.BCM_DEFAULT_LAYERS)
        layers = [x for x in layers if x != self.BCM_EMPIRES] + ([self.BCM_EMPIRES] if s.show_empires else [])
        return {"layers": layers, "base": s.bcm_base if s.bcm_base in self.BCM_BASES else ""}

    def save_bcm_layers(self, layers, base):
        if not self._bcm_layers_ok(layers) or base not in self.BCM_BASES + ("",):
            return {"error": i18n.t("Invalid map layers")}
        layers = [x for x in layers if x != self.BCM_EMPIRES]
        s, text = self.settings, json.dumps(layers, ensure_ascii=False)
        if (s.bcm_layers, s.bcm_base) != (text, base):
            s.bcm_layers, s.bcm_base = text, base
            self._later(VIEW_SAVE_DELAY)
        return None

    BJ_DEFAULT_COLORS = {
        "res-node/1477126404": "#cfd3d8",
        "res-node/278317122": "#5fd068",
        "res-node/1043012047": "#4fb3ff",
        "res-node/1293969473": "#ffc933",
    }
    BJ_COLOR_MAX = 200
    BJ_KEY = re.compile(r"(res-node|mob-spawn)/\d{1,12}", re.ASCII)
    BJ_COLOR = re.compile(r"#[0-9a-f]{6}", re.ASCII)

    def _bj_clean(self, colors):
        out = {}
        if not isinstance(colors, dict):
            return out
        for k, v in colors.items():
            if len(out) >= self.BJ_COLOR_MAX:
                break
            if (
                isinstance(k, str)
                and isinstance(v, str)
                and self.BJ_KEY.fullmatch(k)
                and self.BJ_COLOR.fullmatch(v.lower())
            ):
                out[k] = v.lower()
        return out

    def bj_prefs(self):
        try:
            user = json.loads(self.settings.bj_colors) if self.settings.bj_colors else {}
        except ValueError:
            user = {}
        return {
            "colors": {**self.BJ_DEFAULT_COLORS, **self._bj_clean(user)},
            "show_empires": self.settings.show_empires,
        }

    def set_show_empires(self, on):
        self.settings.show_empires = on is True
        self._persist()
        return self.settings.show_empires

    def save_bj_colors(self, colors):
        if not isinstance(colors, dict):
            return {"error": i18n.t("Invalid map colors")}
        own = {k: v for k, v in self._bj_clean(colors).items() if self.BJ_DEFAULT_COLORS.get(k) != v}
        text = json.dumps(own, ensure_ascii=False, sort_keys=True)
        if self.settings.bj_colors != text:
            self.settings.bj_colors = text
            self._later(VIEW_SAVE_DELAY)
        return None

    BJ_PULL_JS = (
        "(function(){try{var v=JSON.parse(localStorage.getItem('bitjita-map:v1'));"
        "var c=v&&v.plotColors;return (c&&typeof c==='object')?c:null;}catch(e){return null;}})()"
    )

    def _pull_bj_colors(self):
        try:
            colors = self._window.evaluate_js(self.BJ_PULL_JS)
            if isinstance(colors, dict):
                self.save_bj_colors(colors)
        except Exception as e:
            self.note_once(f"map colors on close: {type(e).__name__}: {e}")
