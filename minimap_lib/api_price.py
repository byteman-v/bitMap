# Part of the minimap Api (a mixin): the Info button and the "my markets" setting. The item card itself
# (names, recipes, prices, item search) lives in the calculator window, on its Info tab (infoapi.InfoApi).
from minimap_lib import calclaunch, i18n, mapurl, price, settings as cfg


class PriceApi:
    def set_my_markets(self, regions):
        if not isinstance(regions, (list, tuple)) or any(
            type(r) is not int or r not in mapurl.REGIONS for r in regions
        ):
            return {"error": i18n.t("Unknown region")}
        text = cfg.markets_text(regions)
        if text != self.settings.my_markets:
            self.settings.my_markets = text
            self._persist()
        return {"my_markets": list(cfg.market_ids(self.settings.my_markets))}

    # Info button. The item link in the clipboard is sent along only if it was copied after the last time
    # the button opened a link (clipboard change number); otherwise the tab shows what it showed last. An
    # unknown change number keeps the old rule: a link always opens. Same rate limit as open_calc.
    def open_info(self):
        with self._calc_lock:
            now = self._calc_clock()
            if self._calc_at is not None and now - self._calc_at < calclaunch.OPEN_MIN_GAP:
                return {"error": calclaunch.too_often()}
            self._calc_at = now
        req = calclaunch.make_info_request()
        try:
            seq = self._clip_seq()
            parsed = price.parse_clip(self._clipboard())
            if parsed is not None and (seq is None or seq != self._link_seq):
                with_item = calclaunch.make_info_request(0 if parsed[0] == "item" else 1, parsed[1])
                if with_item is not None:
                    req, self._link_seq = with_item, seq
        except Exception as e:
            self.note_once(f"info: clipboard: {type(e).__name__}: {e}")
        try:
            return self._calc.open(req)
        except Exception as e:
            self.note_once(f"calculator: {type(e).__name__}: {e}")
            return {"error": i18n.t("The calculator did not open")}
