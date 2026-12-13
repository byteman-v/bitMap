# BitCraft crafting calculator: its own frameless always-on-top window with the local page ui/calc.
# A separate process next to the minimap, started by it on demand. Recipes come from the local game
# reference; the network is used for the player's skill levels and tools (bitjita) and, since 0.3.0, for the
# player's own storages (the game mirror, minimap_lib/stock.py). The calculator closes together
# with the minimap: on exit the minimap leaves a "close" request, and MapWatch covers its crash.
# Since 11.12 the X only hides the window: the process and the page live on, the next request from the
# minimap shows the same window. The minimap starts the calculator hidden (--hidden) soon after its own
# start, so the first click shows a ready window.
import sys
import threading
import time
import traceback
from pathlib import Path

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

from minimap_lib import (
    anchor,
    bridge,
    calcbridge,
    calcdata,
    calclaunch,
    calcme,
    calcstore,
    consts,
    i18n,
    infoapi,
    lifecycle,
    orders,
    refwatch,
    settings as cfg,
    stock,
    webguard,
    winctl,
    winpos,
)

ROOT = cfg.data_root(APP)

WINDOW_TITLE = calclaunch.WINDOW_TITLE
PANEL_COLOR = "#2b2d30"
DEFAULT_X, DEFAULT_Y, DEFAULT_W, DEFAULT_H = 80, 80, 440, 680
DEFAULT_PLACE = (DEFAULT_X, DEFAULT_Y, DEFAULT_W, DEFAULT_H)
MIN_W, MIN_H = cfg.MIN_W, cfg.MIN_H
SAVE_DELAY = 1.0
EXIT_SAVE_WAIT = 2.0
PREFS_GAP = 5.0
MAP_CHECK = 2.0
MAP_GONE = 10.0
PAGE_CLOSE_WAIT = 3.0
PAGE_CLOSE_CHECK = 0.5
WAKE_GAP = 0.1
LOG_MAX = 200 * 1024
LOG_ONCE_MAX = 100
HWND_TRIES, HWND_PAUSE = 15, 0.2
# Pinned for the same reason as in minimap.py: the bridge guard and window filters rely on pywebview
# internals.
PYWEBVIEW_PINNED = "6.2.1"
HIDDEN_ARG = calclaunch.HIDDEN_ARG
# Pushes the page to poll right away once the hidden window is shown (the page sets window.mmCalcPoll).
NUDGE_JS = "window.mmCalcPoll && window.mmCalcPoll(), 1"
USER_CLOSING = 3


def bridge_failed():
    return consts.msg(
        "Calculator did not start: could not close the page's access to the program (the pywebview "
        "bridge wrapper was not installed). pywebview {pinned} is required: "
        "pip install pywebview=={pinned}",
        pinned=PYWEBVIEW_PINNED,
    )


def log_path():
    return cfg.sibling_path(cfg.settings_path(ROOT), "calc", ".log")


def log(text, path=None):
    try:
        path = Path(path or log_path())
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > LOG_MAX:
            path.write_text("", encoding="utf-8")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + str(text).rstrip() + "\n")
    except Exception:
        pass
    try:
        print(text, file=sys.stderr)
    except Exception:
        pass


def log_exc(where):
    log(f"{where}:\n{traceback.format_exc()}")


# Startup timing for the log: where the time goes between the click and a ready page. mark(name) records
# the first moment a milestone is reached; report() returns, once per run, a line with milliseconds from
# the start (the first line of calc.pyw, or the import of this module if started another way).
class StartMarks:
    def __init__(self, t0=None, clock=time.perf_counter):
        self.clock = clock
        self.t0 = clock() if t0 is None else t0
        self._at = {}
        self._said = False
        self.before = ""

    def mark(self, name):
        self._at.setdefault(name, self.clock())

    def report(self):
        if self._said:
            return None
        self._said = True
        steps = sorted(self._at.items(), key=lambda step: step[1])
        return (
            "start milestones, ms from the first line of calc.pyw: "
            + ", ".join(f"{name} {round((at - self.t0) * 1000)}" for name, at in steps)
            + self.before
        )


def _started():
    t0 = getattr(sys.modules.get("__main__"), "STARTED", None)
    return t0 if type(t0) is float else None


MARKS = StartMarks(_started())


def process_age():
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32")
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    k32.GetSystemTimePreciseAsFileTime.argtypes = [ctypes.POINTER(wintypes.FILETIME)]
    k32.GetSystemTimePreciseAsFileTime.restype = None
    made, ended, kernel, user, now = (wintypes.FILETIME() for _ in range(5))
    if not k32.GetProcessTimes(k32.GetCurrentProcess(), made, ended, kernel, user):
        raise OSError("GetProcessTimes")
    k32.GetSystemTimePreciseAsFileTime(now)
    ticks = lambda ft: (ft.dwHighDateTime << 32) | ft.dwLowDateTime
    return (ticks(now) - ticks(made)) / 1e7, ticks(made) / 1e7 - 11644473600


# Suffix for the timing line: what happened before the clock started - interpreter startup (process
# creation -> first line of calc.pyw) and, if the request file belongs to this launch (written at most a
# minute before the process was created), the time from the minimap's request to process creation.
def before_start(marks, request_file, age=process_age):
    try:
        old, born = age()
        text = f"; before it: from process creation {round((old - (marks.clock() - marks.t0)) * 1000)} ms"
        asked = calclaunch.request_time(request_file)
        if asked is not None and 0 <= born - asked <= 60:
            text += f", from the minimap request to process creation {round((born - asked) * 1000)} ms"
        return text
    except Exception:
        return ""


class CalcApi:
    def __init__(
        self,
        store,
        cache,
        me,
        request_file,
        logger=None,
        save_later=None,
        flush=None,
        win=None,
        screen=None,
        hide_unpack=None,
        clock=time.monotonic,
        wall=time.time,
        marks=None,
        info=None,
        stock=None,
    ):
        self._store, self._cache, self._me, self._request_file = store, cache, me, Path(request_file)
        self._info = info
        self._stock = stock
        self._logger = logger
        self._later = save_later or (lambda delay: store.save())
        self._flush = flush or (lambda: None)
        self._win = win or winctl
        self._screen = screen or winctl.virtual_screen
        self._window = None
        self._logged, self._noted = set(), set()
        self._marks = marks
        self._hide_unpack, self._clock = hide_unpack, clock
        self._unpack = True
        self._unpack_at = None
        self._unpack_sent = None
        self._born = wall()
        self._close_asked = False
        self._write_told = None
        self._close_lock = threading.Lock()
        self._closing = False
        self.closed = threading.Event()
        self.hwnd = 0
        self._hidden = False
        self._hidden_start = False
        self._quiet = None
        self._req_lock = threading.Lock()
        self._handoff = None
        self._loaded = False

    @property
    def hidden(self):
        return self._hidden

    def _say(self, text):
        (self._logger or log)(text)

    def _once(self, text, seen):
        text = " ".join(str(text).split())[:600]
        if not text or text in seen or len(seen) >= LOG_ONCE_MAX:
            return
        seen.add(text)
        self._say(text)

    def _mark(self, name):
        if self._marks is not None:
            self._marks.mark(name)

    def note_once(self, text):
        self._once(text, self._noted)

    def _read_unpack(self):
        self._unpack_at = self._clock()
        if self._hide_unpack is not None:
            try:
                self._unpack = self._hide_unpack() is not False
            except Exception as e:
                self.note_once(f"unpack setting not read: {type(e).__name__}: {getattr(e, 'strerror', None) or e}")
        return self._unpack

    def _unpack_changed(self):
        if self._unpack_sent is None or self._clock() - self._unpack_at < PREFS_GAP:
            return False
        return self._read_unpack() != self._unpack_sent

    def data(self):
        self._mark("data: asked")
        try:
            data = self._cache.get()
            self._unpack_sent = self._read_unpack()
            self._mark("data: answered")
            return dict(data, rev=self._cache.rev, hide_unpack=self._unpack_sent)
        except Exception as e:
            reason = e.strerror if isinstance(e, OSError) and e.strerror else str(e)
            self.note_once(f"recipe data not built: {type(e).__name__}: {reason}")
            return {"error": i18n.t("The game reference (data/reference) cannot be read — no recipes")}

    def lang(self):
        return i18n.page_data()

    def state(self):
        page = self._store.page()
        self._mark("state")
        return page

    def save_state(self, text):
        r = self._store.set_page(text)
        if "error" not in r:
            self._later(SAVE_DELAY)
        return r

    def me(self, refresh=False):
        try:
            return self._me.get(refresh)
        except Exception as e:
            self.note_once(f"player snapshot: {type(e).__name__}: {e}")
            return None

    # Own storages of the player for the tree icons (stock.StockSource.get). The read itself runs in its own
    # thread; a hidden window gets only what is already known (no reads while nobody looks).
    def stock(self, refresh=False):
        if self._stock is None:
            return None
        try:
            return self._stock.get(refresh, fetch=not self._hidden)
        except Exception as e:
            self.note_once(f"stock: {type(e).__name__}: {e}")
            return None

    # Info tab: the item card (instant, from the local reference), prices by region (network) and the item
    # search. The work is done by infoapi.InfoApi; a failure here becomes an answer for the page, not a crash.
    def _info_call(self, what, call, empty):
        if self._info is None:
            return empty
        try:
            return call()
        except Exception as e:
            self.note_once(f"info: {what}: {type(e).__name__}: {e}")
            return empty

    def info_card(self, kind, id_):
        return self._info_call(
            "card", lambda: self._info.card(kind, id_), {"error": i18n.t("Item info is not available")}
        )

    def info_price(self, kind, id_, fresh=False):
        return self._info_call(
            "price", lambda: self._info.price(kind, id_, fresh=fresh), {"error": i18n.t("Item info is not available")}
        )

    def info_search(self, query, tier=None):
        return self._info_call("search", lambda: self._info.search(query, tier), [])

    def _tree_news(self):
        news = getattr(self._info, "tree_news", None)
        return self._info_call("tree news", lambda: bool(news and news()), False)

    def info_icon(self, kind, id_):
        return self._info_call("icon", lambda: self._info.icon(kind, id_), None)

    # Polled by the page every 120 ms. Possible answers: a request from the minimap ({"kind", "id",
    # "qty"} - new calculation, {"show": True} - raise the window, {"info": True} with an optional "kind" and "id" -
    # show the Info tab, on that item if given); {"data": True} - recipe data should be
    # re-read; {"close": True} - save and close (repeated on every poll); None - nothing.
    # Saving of calculations is deferred, so its failure is reported here: "write" appears once when the
    # state changes (failed / works again), "unwritten" is in every answer while the last write failed.
    def take_request(self):
        if self._close_asked:
            return dict(calclaunch.CLOSE)
        with self._req_lock:
            req, self._handoff = self._handoff, None
            if req is None:
                req = calclaunch.take_request(self._request_file, since=self._born)
        if req is not None and "close" in req:
            self._close_asked = True
            self._say("minimap closed — the calculator closes with it")
            return req
        if req is not None:
            self.raise_window()
            answer = req
        else:
            answer = {"data": True} if self._cache.stale() or self._unpack_changed() else None
            if answer is None and self._tree_news():
                answer = {"tree": True}
        why = self._store.write_error()
        news = self._write_news(why)
        more = {} if news is None else {"write": news}
        if why is not None:
            more["unwritten"] = why
        return dict(answer or {}, **more) if more else answer

    def _write_news(self, why):
        if (why is None) == (self._write_told is None):
            return None
        self._write_told = why
        return {"ok": True} if why is None else {"ok": False, "why": why}

    def raise_window(self):
        if self._reveal():
            return
        if self.hwnd:
            try:
                self._win.show_no_activate(self.hwnd)
            except Exception as e:
                self.note_once(f"showing the window: {type(e).__name__}: {e}")

    def ask_close(self):
        self._close_asked = True
        if self._hidden:
            self.close()

    def start_hidden(self):
        self._hidden = self._hidden_start = True
        self._say("started hidden by the minimap — the window is shown on the first request")

    def quiet_window(self, window):
        if not self._hidden_start:
            return
        try:
            hwnd = self.hwnd or int(window.native.Handle.ToInt64())
            window.native.Opacity = 0
            self._quiet = (hwnd, self._win.quiet(hwnd))
        except Exception as e:
            self.note_once(f"quiet start: {type(e).__name__}: {e}")

    def hide(self):
        self._flush()
        self._store.save()
        with self._close_lock:
            if self.closed.is_set() or self._closing or self._close_asked:
                return None
            self._hidden = True
        try:
            if self._window is not None:
                self._window.hide()
        except Exception as e:
            self._hidden = False
            self.note_once(f"hiding the window: {type(e).__name__}: {e}")
            return None
        self._say("window hidden — the calculator keeps running")
        return None

    def _reveal(self):
        with self._close_lock:
            if not self._hidden or self.closed.is_set() or self._closing:
                return False
            self._hidden = False
        quiet, self._quiet = self._quiet, None
        if quiet is not None:
            try:
                self._win.unquiet(*quiet)
            except Exception as e:
                self.note_once(f"quiet start: restoring the window style: {type(e).__name__}: {e}")
        try:
            if self._window is not None:
                self._window.show()
        except Exception as e:
            self.note_once(f"showing the window: {type(e).__name__}: {e}")
        self._say("window shown on a minimap request")
        return True

    # Wake-up for the hidden window, called every WAKE_GAP by wake_loop. The page's timers may sleep in a
    # hidden WebView2 window, so the program takes the request itself: "close" closes the process at once,
    # any other request is kept for the page's next poll (_handoff), the window is shown and the page is
    # pushed to poll now. A bare "show" does not replace an item request the page has not taken yet.
    def wake(self):
        if not self._hidden or not self._loaded or self._close_asked or self.closed.is_set():
            return None
        if not self._request_file.exists():
            return None
        with self._req_lock:
            if not self._hidden:
                return None
            req = calclaunch.take_request(self._request_file, since=self._born)
            if req is None:
                return None
            closing = "close" in req
            if closing:
                self._close_asked = True
            elif not (calclaunch.is_bare(req) and self._handoff is not None and "kind" in self._handoff):
                self._handoff = req
        if closing:
            self._say("minimap closed — the hidden calculator closes with it")
            self.close()
            return None
        self._reveal()
        return self._nudge()

    def _nudge(self):
        window = self._window
        if window is None:
            return None

        def run():
            try:
                window.evaluate_js(NUDGE_JS)
            except Exception as e:
                self.note_once(f"poll nudge: {type(e).__name__}: {e}")

        t = threading.Thread(target=run, daemon=True)
        t.start()
        return t

    def user_close(self, run=None):
        if self._close_asked or self._closing or self.closed.is_set():
            return False
        (run or (lambda fn: threading.Thread(target=fn, daemon=True).start()))(self.hide)
        return True

    def warm_info(self):
        if self._info is None:
            return
        try:
            t0 = time.perf_counter()
            self._info.warm()
            self._say(f"info indexes built: {time.perf_counter() - t0:.2f} s")
        except Exception as e:
            self._say(f"info indexes not built: {type(e).__name__}: {e}")

    def close(self):
        self._flush()
        self._store.save()
        with self._close_lock:
            if self.closed.is_set() or self._closing:
                return
            self._closing = True
        try:
            if self._window is not None:
                self._window.destroy()
            self.closed.set()
        finally:
            self._closing = False

    def window_size(self):
        w = self._window
        return [int(w.width), int(w.height)] if w is not None else [DEFAULT_W, DEFAULT_H]

    def resize_to(self, width, height):
        if self._window is not None:
            _, _, sw, sh = self._screen()
            w = max(MIN_W, min(int(width), max(MIN_W, sw)))
            h = max(MIN_H, min(int(height), max(MIN_H, sh)))
            self._window.resize(w, h)

    def log(self, text):
        text = " ".join(str(text).split())
        if text:
            self._once("page: " + text, self._logged)
        if self._marks is not None and text.startswith("ready"):
            self._marks.mark("ready")
            line = self._marks.report()
            if line:
                self._say(line)

    def attach_window(self, window):
        self._window = window

    def page_loaded(self):
        self._loaded = True


def map_alive(win=winctl):
    return win.mutex_exists(consts.MUTEX_NAME)


# Safety net for a minimap crash: the minimap's single-instance mutex is probed every MAP_CHECK seconds.
# Gone for MAP_GONE seconds in a row (allowing for its own restart) -> the page is asked to close; if it
# has not closed the window within PAGE_CLOSE_WAIT, the window is closed from here. Nothing is closed
# until the minimap has been seen at least once (calculator started on its own). A failed probe does not
# count as "gone".
class MapWatch:
    def __init__(self, alive, api, clock=time.monotonic, say=None, seen=False):
        self._alive, self._api, self._clock, self._say = alive, api, clock, say or log
        self._seen = seen
        self._gone_at = None
        self._asked_at = None
        self._probe_said = False

    def _there(self):
        try:
            return bool(self._alive())
        except Exception as e:
            if not self._probe_said:
                self._probe_said = True
                self._say(f"minimap watch: probe failed: {type(e).__name__}: {e}")
            return True

    def tick(self):
        now = self._clock()
        if self._asked_at is not None:
            if self._api.closed.is_set():
                return None
            if now - self._asked_at < PAGE_CLOSE_WAIT:
                return PAGE_CLOSE_CHECK
            self._say("the page did not close the window — closing it myself")
            self._api.close()
            return None
        if self._there():
            self._seen, self._gone_at = True, None
            return MAP_CHECK
        if not self._seen:
            return MAP_CHECK
        if self._gone_at is None:
            self._gone_at = now
        if now - self._gone_at < MAP_GONE:
            return MAP_CHECK
        self._say(f"no minimap for {MAP_GONE:.0f} s — the calculator is closing")
        self._asked_at = now
        self._api.ask_close()
        return PAGE_CLOSE_CHECK


def watch_loop(stop, watch):
    pause = MAP_CHECK
    while not stop.wait(pause):
        try:
            pause = watch.tick()
        except Exception:
            log_exc("minimap watch")
            pause = MAP_CHECK
        if pause is None:
            return


# Wake-up thread of the hidden window: api.wake() every WAKE_GAP until the window is closed (stop).
def wake_loop(stop, api, gap=WAKE_GAP):
    said = False
    while not stop.wait(gap):
        try:
            api.wake()
        except Exception:
            if not said:
                said = True
                log_exc("wake-up of the hidden window")


def user_closing(reason):
    try:
        return str(reason) == "UserClosing" or int(reason) == USER_CLOSING
    except Exception:
        return False


def on_form_closing(api, args, run=None):
    try:
        if user_closing(args.CloseReason) and api.user_close(run):
            args.Cancel = True
    except Exception:
        log_exc("window closing")


def hook_user_close(window, api):
    def on_closing(sender, args):
        on_form_closing(api, args)

    try:
        window.native.FormClosing += on_closing
    except Exception:
        log_exc("window closing hook")


def tree_prefs_from(settings_file):
    s = cfg.load_settings(settings_file, strict=True)
    return s.calc_uses_order, s.calc_mine_first


def _setting_from(settings_file, field, first):
    last = [first]

    def read():
        try:
            last[0] = getattr(cfg.load_settings(settings_file, strict=True), field)
        except OSError:
            pass
        return last[0]

    return read


def calc_region_from(settings_file):
    return _setting_from(settings_file, "calc_region", 0)


def hide_unpack_from(settings_file):
    return cfg.load_settings(settings_file, strict=True).calc_hide_unpack


def player_id_from(settings_file):
    return _setting_from(settings_file, "player_id", "")


def default_place(settings_file):
    try:
        s = cfg.load_settings(settings_file, strict=True)
        w = max(MIN_W, int(s.width))
        return int(s.x), int(s.y) + int(s.height), w, 2 * w
    except Exception:
        return DEFAULT_PLACE


def window_place(win, screen, default=None):
    left, top, sw, sh = screen
    x, y, w, h = (win["x"], win["y"], win["w"], win["h"]) if win else (default or DEFAULT_PLACE)
    s = cfg.clamp_to_screen(cfg.Settings(x=x, y=y, width=max(MIN_W, w), height=max(MIN_H, h)), sw, sh, left, top)
    return s.x, s.y, s.width, s.height


def own_hwnd(window, tries=HWND_TRIES, pause=HWND_PAUSE):
    try:
        h = int(window.native.Handle.ToInt64())
    except Exception:
        h = 0
    if h and winctl.is_window(h):
        return h
    for _ in range(tries):
        h = winctl.find_own_window(WINDOW_TITLE)
        if h:
            return h
        time.sleep(pause)
    return 0


def remember_place(api, store, saver, event=None, placed=None):
    prev = store.win() or (dict(zip("xywh", placed)) if placed else None)
    rect = winctl.window_rect(api.hwnd) if api.hwnd else None
    corner = rect or event or ()
    if len(corner) >= 2 and all(type(v) in (int, float) and v <= anchor.MINIMIZED_XY for v in corner[:2]):
        return
    if rect:
        scale = winctl.dpi_scale(api.hwnd)
        vals = [
            winpos.to_logical(rect[i], scale, prev[k] if prev else int(rect[i] / scale) if scale > 0 else rect[i])
            for i, k in enumerate("xywh")
        ]
    else:
        vals = [(prev[k] if prev else None) if v is None else int(v) for v, k in zip(event or (None,) * 4, "xywh")]
        if None in vals:
            return
    store.set_win(*vals)
    if store.dirty:
        saver.later(SAVE_DELAY)


def on_loaded(webview, window, api):
    MARKS.mark("page loaded")
    api.page_loaded()
    if api.hwnd:
        return
    hwnd = own_hwnd(window)
    engine = getattr(webview, "renderer", None)
    api.hwnd = hwnd
    log(
        f"window created: engine {engine}, "
        + ("own window found" if hwnd else "own window not found — the place is not remembered")
        + f", page {bridge.window_url(window)[-40:]}"
    )


def guard_bridge(public, page):
    import webview.util as wvu

    ok = calcbridge.install(wvu, public, bridge.window_url, page, log)
    ec = sys.modules.get("webview.platforms.edgechromium")
    if ec is not None:
        ok = calcbridge.install(ec, public, bridge.window_url, page, log) and ok
    return ok


def recheck_guard(window, public, page, on_new, refused):
    if not guard_bridge(public, page):
        refused[0] = bridge_failed()
        log(refused[0].en)
        threading.Thread(target=window.destroy, daemon=True).start()
        return
    ec = sys.modules.get("webview.platforms.edgechromium")
    if ec is None or not webguard.harden_engine(ec, on_new, log):
        log("new-window filter / alert(): the hook was not installed — new windows are caught by the navigation filter")


def refuse_to_start(text, logged=False):
    if not logged:
        log(consts.en_of(text))
    try:
        winctl.message_box(text, WINDOW_TITLE)
    except Exception:
        log_exc("message box")


def show_running_copy(win=winctl, say=None, request_file=None):
    other = win.find_other_window(WINDOW_TITLE)
    if other and request_file is not None and not win.is_visible(other):
        try:
            if not Path(request_file).exists():
                calclaunch.write_request(request_file, {"show": True})
        except OSError as e:
            (say or log)(f"second launch: show request not written: {type(e).__name__}: {e.strerror or ''}")
    elif other:
        win.show_no_activate(other)
    (say or log)(
        "second launch: the calculator is already running"
        + (" — its window is shown" if other else ", window not found")
    )


def pywebview_version():
    try:
        from importlib.metadata import version

        return version("pywebview")
    except Exception:
        return "?"


# Builds the recipe data ahead of the page's first request, in a background thread. It is started only
# after the window is shown: measured earlier, building in parallel with the main thread loading the
# window modules delayed the window by the whole build time.
def warm(cache):
    try:
        MARKS.mark("data build: start")
        t0 = time.perf_counter()
        data = cache.get()
        MARKS.mark("data build: end")
        log(
            f"data built: recipes {len(data['rec'])}, items with a recipe {len(data['by'])}, "
            f"gatherable {len(data['gather'])}, {time.perf_counter() - t0:.2f} s"
        )
    except Exception as e:
        log(f"recipe data not built: {type(e).__name__}: {e}")


def save_on_exit(store, wait=None):
    t = threading.Thread(target=store.save, daemon=True)
    t.start()
    t.join(EXIT_SAVE_WAIT if wait is None else wait)
    if t.is_alive():
        log("calculator state: the write on exit did not finish in time — exiting without it")


def say_start(instance):
    version = pywebview_version()
    log(f"calculator start: pywebview {version}, Python {sys.version.split()[0]}")
    if instance is None:
        log("single instance: mutex was not created — starting without this check")
    if version != PYWEBVIEW_PINNED:
        log(
            f"pywebview {version}, but the calculator was tested with {PYWEBVIEW_PINNED} — protection and the window may not work properly"
        )


def make_parts(settings_file):
    ref = cfg.data_dir(ROOT) / "reference"
    store = calcstore.Store(calcstore.store_path(settings_file), log=log)
    saver = lifecycle.SaveScheduler(store.save)
    cache = calcdata.Cache(ref, log=log)
    me = calcme.MeSource(
        ref, player_id_from(settings_file), calcme.xp_file_path(settings_file), log=log, rev=lambda: cache.rev
    )
    request_file = calclaunch.request_path(settings_file)
    market = orders.MarketOrders(cfg.sibling_path(settings_file, "orders"), log=lambda text: api.note_once(text))
    info = infoapi.InfoApi(
        ref,
        settings_file,
        note_once=lambda text: api.note_once(text),
        refresh=refwatch.RefStamp(ref).changed,
        icon_dir=cfg.data_dir(ROOT) / "icons",
        prefs=lambda: tree_prefs_from(settings_file),
        orders=market,
    )
    stock_src = stock.StockSource(
        ref, player_id_from(settings_file), me.stock_base, log=log, region=calc_region_from(settings_file)
    )
    api = CalcApi(
        store,
        cache,
        me,
        request_file,
        save_later=saver.later,
        flush=saver.flush,
        hide_unpack=lambda: hide_unpack_from(settings_file),
        marks=MARKS,
        info=info,
        stock=stock_src,
    )
    return store, saver, cache, api, request_file


def bind_events(webview, window, api, store, saver, cache, placed, public, page, on_new, refused):
    def before_show():
        MARKS.mark("window created")
        api.quiet_window(window)
        recheck_guard(window, public, page, on_new, refused)
        if refused[0] is None:
            hook_user_close(window, api)

    def shown():
        MARKS.mark("window shown")
        warm(cache)
        api.warm_info()

    window.events.before_show += before_show
    window.events.shown += shown
    window.events.moved += lambda x, y: remember_place(api, store, saver, (x, y, None, None), placed)
    window.events.resized += lambda w, h: remember_place(api, store, saver, (None, None, w, h), placed)
    window.events.loaded += lambda: on_loaded(webview, window, api)


# Startup, step by step:
#  1. single-instance mutex; a second launch shows the running calculator's window and exits (the running
#     copy picks up the minimap's request file itself);
#  2. log versions; take the language from the minimap's settings file;
#  3. build the parts: calculation store, deferred saver, recipe cache, Api;
#  4. make the bridge facade and install the dispatcher guard - without it the calculator does not start;
#  5. create the window on the local page, add the navigation / new-window filters and event handlers;
#  6. start the minimap watch and the hidden-window wake-up threads; webview.start() blocks until the
#     window closes;
#  7. on exit: stop the threads, save calculations, release the mutex.
# With --hidden (started by the minimap) the window is created hidden and quiet; a second hidden start
# does nothing.
def main(argv=None):
    MARKS.mark("main")
    hidden = HIDDEN_ARG in (sys.argv[1:] if argv is None else argv)
    import webview

    MARKS.mark("webview imported")
    instance, running = winctl.single_instance(calclaunch.MUTEX_NAME)
    if running:
        if hidden:
            log("hidden start: the calculator is already running — nothing to do")
        else:
            show_running_copy(request_file=calclaunch.request_path(cfg.settings_path(ROOT)))
        return
    say_start(instance)

    settings_file = cfg.settings_path(ROOT)
    i18n.set_lang(cfg.load_settings(settings_file).lang)
    store, saver, cache, api, request_file = make_parts(settings_file)
    if hidden:
        api.start_hidden()
    facade = calcbridge.make_bridge(api)
    public = bridge.public_names(facade)
    page = calcbridge.page_uri(APP)
    if not guard_bridge(public, page):
        winctl.release_instance(instance)
        refuse_to_start(bridge_failed())
        return
    MARKS.before = before_start(MARKS, request_file)

    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
    x, y, w, h = placed = window_place(store.win(), winctl.virtual_screen(), default_place(settings_file))
    window = webview.create_window(
        WINDOW_TITLE,
        page,
        js_api=facade,
        x=x,
        y=y,
        width=w,
        height=h,
        frameless=True,
        on_top=True,
        resizable=True,
        easy_drag=False,
        min_size=(MIN_W, MIN_H),
        background_color=PANEL_COLOR,
        hidden=hidden,
    )
    api.attach_window(window)
    calcbridge.guard_navigation(window, page, log)
    on_new = calcbridge.new_window_handler(log)
    refused = [None]
    bind_events(webview, window, api, store, saver, cache, placed, public, page, on_new, refused)
    stop = threading.Event()
    threading.Thread(target=watch_loop, args=(stop, MapWatch(map_alive, api, seen=hidden)), daemon=True).start()
    threading.Thread(target=wake_loop, args=(stop, api), daemon=True).start()
    try:
        MARKS.mark("before webview.start")
        webview.start(gui="edgechromium")
    finally:
        stop.set()
        saver.cancel()
        save_on_exit(store)
        winctl.release_instance(instance)
        log("calculator closed")
    if refused[0]:
        refuse_to_start(refused[0], logged=True)


if __name__ == "__main__":
    main()
