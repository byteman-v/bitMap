# Part of the minimap Api (a mixin): opening the crafting calculator, its one setting in the minimap menu,
# and closing it together with the minimap. Not to be confused with calc.CalcApi, the Api of the
# calculator's own window.
from minimap_lib import calclaunch, i18n
from minimap_lib.bridge import bad_input


class CalcApi:
    def set_calc_hide_unpack(self, on):
        if on is not True and on is not False:
            return bad_input()
        if on != self.settings.calc_hide_unpack:
            self.settings.calc_hide_unpack = on
            self._persist()
        return self.settings.calc_hide_unpack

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
