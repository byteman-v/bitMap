# Part of the minimap Api (a mixin): opening the crafting calculator, its one setting in the minimap menu,
# and closing it together with the minimap. Not to be confused with calc.CalcApi, the Api of the
# calculator's own window.
from minimap_lib import calclaunch, i18n, mapurl, settings as cfg
from minimap_lib.bridge import bad_input


class CalcApi:
    def set_calc_hide_unpack(self, on):
        if on is not True and on is not False:
            return bad_input()
        if on != self.settings.calc_hide_unpack:
            self.settings.calc_hide_unpack = on
            self._persist()
        return self.settings.calc_hide_unpack

    # Recipe tree on the Info tab: order of the "used to make" side and "mine first". Same path as calc_hide_unpack:
    # the value goes to the settings file, the calculator (a separate process) re-reads it from there.
    def set_calc_uses_order(self, value):
        if not isinstance(value, str) or value not in cfg.USES_ORDERS:
            return bad_input()
        if value != self.settings.calc_uses_order:
            self.settings.calc_uses_order = value
            self._persist()
        return self.settings.calc_uses_order

    def set_calc_mine_first(self, on):
        if on is not True and on is not False:
            return bad_input()
        if on != self.settings.calc_mine_first:
            self.settings.calc_mine_first = on
            self._persist()
        return self.settings.calc_mine_first

    # "My region" of the calculator (own-storage icons): one of mapurl.REGIONS. Same path as the settings above.
    def set_calc_region(self, region):
        if type(region) is not int or region not in mapurl.REGIONS:
            return bad_input()
        if region != self.settings.calc_region:
            self.settings.calc_region = region
            self._persist()
        return self.settings.calc_region

    # Rate-limited to once per OPEN_MIN_GAP whatever the page sends: each call writes a file and may
    # start a process.
    def open_calc(self, kind=None, id_=None, qty=1):
        req = calclaunch.make_request(kind, id_, qty)
        if req is None:
            return bad_input()
        with self._calc_lock:
            now = self._calc_clock()
            if self._calc_at is not None and now - self._calc_at < calclaunch.OPEN_MIN_GAP:
                return {"error": calclaunch.too_often()}
            self._calc_at = now
        try:
            return self._calc.open(req)
        except Exception as e:
            self.note_once(f"calculator: {type(e).__name__}: {e}")
            return {"error": i18n.t("The calculator did not open")}

    def start_calc_hidden(self):
        try:
            return self._calc.start_hidden()
        except Exception as e:
            self.note_once(f"calculator: hidden start: {type(e).__name__}: {e}")
            return False

    def close_calc(self):
        try:
            return self._calc.close()
        except Exception as e:
            self.note_once(f"calculator: close request: {type(e).__name__}: {e}")
            return False
