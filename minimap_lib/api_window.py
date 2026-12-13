# Part of the minimap Api (a mixin): the window - opacity, hide/show, close and reset, size, focus,
# automatic hiding when the game is not the active window.
import dataclasses
import time

from minimap_lib import calclaunch, consts, i18n, names, settings as cfg
from minimap_lib.bridge import bad_input
from minimap_lib.consts import ALPHA_STEPS, GAME_EXE


class WindowApi:
    def set_alpha(self, value):
        if isinstance(value, bool) or value not in ALPHA_STEPS:
            return {"error": i18n.t("Opacity: allowed values are {steps}", steps=", ".join(map(str, ALPHA_STEPS)))}
        self.settings.alpha = value
        if self.hwnd:
            self._win.set_alpha(self.hwnd, value)
        self._persist()
        return value

    # Manual hide. Refused when the global hotkey could not be registered: there would be no way to bring
    # the window back (it is not on the taskbar).
    def hide(self):
        if not self.hwnd:
            return None
        if not self.hotkey_ok:
            return {"error": consts.hide_refused()}
        self._auto_hidden = False
        self._hide_window()
        return None

    def _hide_window(self):
        self._flush()
        with self._vis_lock:
            self._set_visible(False)
            self._page_hidden = True
            self._win.hide(self.hwnd)

    def _show_window(self):
        with self._vis_lock:
            self.track_foreground()
            self._set_visible(True)
            self._page_hidden = False
            self._win.show_no_activate(self.hwnd)

    def close(self):
        if self._window is not None and self.settings.site == "bitjita":
            self._pull_bj_colors()
        self._flush()
        self._persist()
        if self._window is not None:
            self._window.destroy()

    # "Reset everything": copy defaults into the same Settings object (main() holds a reference to it),
    # save, mark a restart and close the window; main() relaunches the program after exit. If closing
    # fails the restart mark is cleared, so a later normal exit saves the settings as they are.
    def reset_all(self):
        fresh = cfg.reset_defaults()
        for f in dataclasses.fields(fresh):
            setattr(self.settings, f.name, getattr(fresh, f.name))
        self._persist()
        self.restart_requested = True
        self._flush()
        if self._window is not None:
            try:
                self._window.destroy()
            except BaseException:
                self.restart_requested = False
                raise
        return {"restart": True}

    # Language change. The language is chosen once per process (pages receive the dictionary together
    # with their code), so changing it means: save settings, close as usual and restart - without
    # resetting the settings (restart_keep).
    def set_lang(self, lang):
        if lang not in i18n.LANGS:
            return {"error": i18n.t("Unknown language")}
        if lang == self.settings.lang:
            return {"lang": lang}
        self.settings.lang = lang
        self.restart_requested = self.restart_keep = True
        try:
            self.close()
        except BaseException:
            self.restart_requested = self.restart_keep = False
            raise
        return {"lang": lang, "restart": True}

    # In-game names of the selected language (names.py). update_names is the "Update names" button of the
    # menu: at most one request per NAMES_MIN_GAP seconds whatever the page sends. autoload_names runs once
    # at startup, in its own thread, and downloads the file only when the language has none.
    NAMES_MIN_GAP = 5.0
    _names_update = staticmethod(names.update)
    _names_clock = staticmethod(time.monotonic)
    _names_at = None
    _names_asked = False
    _names_auto = False
    # What the startup download is doing, for the page: "loading", then {"result": "updated", "date"} or
    # {"error": text}. The page gets the outcome once - pushed through names_notify (set by the program
    # once the window exists; returns True when the page took it) or with its next state().
    _names_auto_note = None
    names_notify = None

    def _names_fetch(self, replace):
        try:
            r = self._names_update(self._ref, self.settings.lang, replace_own=replace)
        except names.NamesError as e:
            self.note_once(str(e))
            return {
                "error": i18n.t("The studio has no names file for this language yet")
                if e.missing
                else i18n.t("Names were not downloaded — no connection to GitHub")
            }
        if r.get("result") == "updated":
            self._ref_stamp.expire()
        return r

    def update_names(self, replace=False):
        if self.settings.lang == i18n.DEFAULT:
            return {"error": i18n.t("English names need no file")}
        now = self._names_clock()
        confirm, self._names_asked = replace is True and self._names_asked, False
        if not confirm and self._names_at is not None and now - self._names_at < self.NAMES_MIN_GAP:
            return {"error": i18n.t("Too often — wait a few seconds")}
        self._names_at = now
        r = self._names_fetch(replace is True)
        if r.get("result") == "own":
            self._names_asked = True
            return {"own": True, "date": r.get("date")}
        return r

    def autoload_names(self):
        if self._names_auto or self.settings.lang == i18n.DEFAULT:
            return False
        self._names_auto = True
        try:
            if names.status(self._ref, self.settings.lang)["file"]:
                return False
            self._names_auto_note = "loading"
            r = self._names_fetch(False)
        except Exception as e:
            self.note_once(f"names: {type(e).__name__}: {e}")
            if self._names_auto_note is None:
                return False
            r = {}
        ok = r.get("result") == "updated"
        note = (
            {"result": "updated", "date": r.get("date")}
            if ok
            else {"error": r.get("error") or i18n.t("Names were not downloaded — no connection to GitHub")}
        )
        self._names_auto_note = note
        try:
            if self.names_notify is not None and self.names_notify(note) is True:
                self._names_auto_note = None
        except Exception:
            pass
        return ok

    def _names_state(self):
        if self.settings.lang == i18n.DEFAULT:
            return None
        try:
            st = names.status(self._ref, self.settings.lang)
        except Exception:
            st = {"file": False, "date": None}
        out = {"file": st["file"], "date": st["date"]}
        note = self._names_auto_note
        if note is not None:
            out["auto"] = note
            if note != "loading":
                self._names_auto_note = None
        return out

    def done_typing(self):
        w, t = self._win, self._prev_fg
        if not self.hwnd or not t or t == self.hwnd:
            return
        if w.foreground() != self.hwnd or not w.is_window(t) or not w.is_visible(t) or w.is_own(t):
            return
        w.set_foreground(t)

    def resize_to(self, width, height):
        if self._window is not None:
            _, _, sw, sh = self._screen()
            w = max(cfg.MIN_W, min(int(width), max(cfg.MIN_W, sw)))
            h = max(cfg.MIN_H, min(int(height), max(cfg.MIN_H, sh)))
            self._window.resize(w, h)

    def window_size(self):
        w = self._window
        return [int(w.width), int(w.height)] if w is not None else [self.settings.width, self.settings.height]

    def attach_window(self, window):
        self._window = window

    def set_hotkey(self, ok):
        self.hotkey_ok, self.hotkey_checked = bool(ok), True

    def track_foreground(self):
        if not self.hwnd:
            return
        fg = self._win.foreground()
        if fg and fg != self.hwnd and not self._win.is_own(fg):
            self._prev_fg = fg

    def toggle(self):
        if not self.hwnd:
            return
        self._auto_hidden = False
        with self._vis_lock:
            if self._win.is_visible(self.hwnd):
                self._hide_window()
            else:
                self._show_window()

    # Whose window is active: "own" (the minimap, or the calculator window - recognised by title plus
    # process file name), "game" (process bitcraft.exe), "other", or None. The process name of the last
    # seen window is cached, so it is not queried on every tick.
    def _fg_kind(self, fg):
        if not fg:
            return None
        if fg == self.hwnd or self._win.is_own(fg):
            return "own"
        if self._exe[0] != fg:
            self._exe = (fg, (self._win.process_name(fg) or "").lower())
        if self._exe[1] in calclaunch.EXE_NAMES and self._win.window_text(fg) == calclaunch.WINDOW_TITLE:
            return "own"
        return "game" if self._exe[1] == GAME_EXE else "other"

    # Auto-hide, called every poll tick. Acts only on a CHANGE of the active window kind:
    #   game -> other: hide the window and remember that we hid it (_auto_hidden);
    #   other -> game: show it again, but only if it was hidden by this rule (not by the user).
    # _fg_last holds the previous kind ("game" / "other"); None means "no observation yet", so the first
    # look after startup never hides anything. Own windows do not change the state.
    # Hiding requires a working hotkey (otherwise a hidden window could not be brought back if the game is
    # closed). While the hotkey is still being registered (hotkey_checked is False) a change is not
    # consumed: it is evaluated on a later tick, once it is known whether hiding is allowed.
    def auto_visibility(self):
        if not self.hwnd or not self.settings.auto_hide:
            self._fg_last = None
            return
        kind = self._fg_kind(self._win.foreground())
        if kind in (None, "own"):
            return
        prev = self._fg_last
        if prev is not None and kind != prev and not self.hotkey_checked:
            return
        self._fg_last = kind
        if prev is None or kind == prev:
            return
        if kind == "other" and self.hotkey_ok and self._win.is_visible(self.hwnd):
            self._auto_hidden = True
            self._hide_window()
        elif kind == "game" and self._auto_hidden:
            self._auto_hidden = False
            if not self._win.is_visible(self.hwnd):
                self._show_window()

    def set_auto_hide(self, on):
        self.settings.auto_hide = bool(on)
        if not on and self._auto_hidden:
            self._auto_hidden = False
            if self.hwnd and not self._win.is_visible(self.hwnd):
                self._show_window()
        self._persist()
        return self.settings.auto_hide

    # Settings menu: which groups are collapsed. Unknown names and repeats are dropped (settings.menu_groups);
    # the file is written only when the list changes. Returns the saved list (a copy).
    def set_menu_closed(self, names):
        if not isinstance(names, list):
            return bad_input()
        closed = cfg.menu_groups(names)
        if closed != self.settings.menu_closed:
            self.settings.menu_closed = closed
            self._persist()
        return list(self.settings.menu_closed)

    def sync_visibility(self):
        with self._vis_lock:
            if self._page_hidden and self.hwnd and self._win.is_visible(self.hwnd):
                self._set_visible(True)
                self._page_hidden = False
