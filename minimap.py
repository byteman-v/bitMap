# BitCraft minimap: a frameless always-on-top window that shows a community map site (bitjita.com or
# bitcraftmap.com) with the program's own header injected: search, player tracking, prices, calculator.
# This module holds the Api object the page talks to (through the bridge facade) and the startup sequence.
import functools
import json
import subprocess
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
    calclaunch,
    calcme,
    catalog,
    consts,
    firstrun,
    gamedata,
    i18n,
    lifecycle,
    mapurl,
    players,
    refwatch,
    relay as relay_mod,
    settings as cfg,
    trail,
    webguard,
    winctl,
    winpos,
    xprate,
)
from minimap_lib.pagecode import DIAG_JS, ui_scripts
from minimap_lib.consts import (
    ALPHA_STEPS,
    DEFAULT_REGION,
    HOTKEY_WAIT,
    HWND_PAUSE,
    HWND_TRIES,
    MUTEX_NAME,
    POLL_TICK,
    SAVE_DELAY,
    WINDOW_TITLE,
)
from minimap_lib.webguard import _ui_invoke
from minimap_lib.api_prefs import SitePrefsApi
from minimap_lib.api_price import PriceApi
from minimap_lib.api_window import WindowApi
from minimap_lib.api_player import PlayerApi
from minimap_lib.api_map import MapApi
from minimap_lib.api_calc import CalcApi

ROOT = cfg.data_root(APP)
CALC_PRESTART_DELAY = 2.0


LOG_MAX = 200 * 1024


def log(text, path=None):
    try:
        path = Path(path or cfg.settings_path(ROOT).with_suffix(".log"))
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > LOG_MAX:
            path.write_text("", encoding="utf-8")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text.rstrip() + "\n")
    except Exception:
        pass
    try:
        print(text, file=sys.stderr)
    except Exception:
        pass


def log_exc(where):
    log(f"{where}:\n{traceback.format_exc()}")


def nearest_alpha(value):
    return min(ALPHA_STEPS, key=lambda a: abs(a - max(0, min(100, value))))


class ReferenceBroken(Exception):
    pass


# Everything the page can ask the program to do; the methods are split by topic into the mixins in
# minimap_lib/api_*.py. The page never gets this object: it is wrapped by bridge.make_bridge. Network,
# clipboard, window and clock dependencies are constructor parameters so they can be replaced.
class Api(MapApi, PlayerApi, PriceApi, SitePrefsApi, WindowApi, CalcApi):
    LOG_ONCE_MAX = 100

    def __init__(
        self,
        root,
        settings,
        save,
        finder=None,
        entries=None,
        save_later=None,
        flush=None,
        position=None,
        logger=None,
        poller=None,
        screen=None,
        win=None,
        set_visible=None,
        relay=None,
        meter=None,
        clipboard=None,
        ref_stamp=None,
        calc=None,
        calc_clock=None,
        clip_seq=None,
    ):
        self.settings = settings
        self._root = Path(root)
        self._ref = cfg.data_dir(self._root) / "reference"
        self._save = save
        self._later = save_later or (lambda delay: save(settings))
        self._flush = flush or (lambda: None)
        self._set_visible = set_visible or (lambda visible: None)
        self._finder = finder or players.find_player
        self._position_fetch = position or trail.fetch_raw
        self._poller = poller
        self._relay = relay
        self._meter = meter
        self._clipboard = clipboard or winctl.clipboard_text
        self._clip_seq = clip_seq or winctl.clipboard_seq
        self._link_seq = None
        self._sel_lock = threading.Lock()
        # "Search everywhere": ticked positions (kind, id) shown in all regions; memory only, off after a restart
        self._everywhere = set()
        self._calc = calc or calclaunch.Opener(
            calclaunch.request_path(cfg.settings_path(self._root)), APP, self._root, log=self.note_once
        )
        self._calc_lock = threading.Lock()
        self._calc_at = None
        self._calc_clock = calc_clock or time.monotonic
        self._screen = screen or winctl.virtual_screen
        self._win = win or winctl
        self._logger = logger
        self._ref_stamp = ref_stamp or refwatch.RefStamp(self._ref)
        self._own_catalog = entries is None
        self._logged = set()
        self._noted = set()
        if entries is None:
            try:
                entries = catalog.load_catalog(self._root, log=self.note_once)
            except Exception as e:
                raise ReferenceBroken(f"{type(e).__name__}: {e}") from e
        self._catalog = entries
        self._ref_lock = threading.Lock()
        self._sailing = None
        self._drops = None
        self._page_hidden = False
        self._vis_lock = threading.RLock()
        self._pos = None
        self._pos_lock = threading.Lock()
        self._find_lock = threading.Lock()
        self._last_find = None
        self._find_at = None
        self._prev_fg = 0
        self._auto_hidden = False
        self._fg_last = None
        self._exe = (0, "")
        self._window = None
        self.restart_requested = False
        self.restart_keep = False
        self.hwnd = 0
        self.hotkey_ok = False
        self.hotkey_checked = False
        self.fatal = ""
        s = self.settings
        s.alpha = nearest_alpha(s.alpha)
        if s.region not in mapurl.REGIONS:
            s.region = DEFAULT_REGION
        if s.site not in mapurl.SITES:
            s.site = mapurl.DEFAULT_SITE
        if not (type(s.search_tier) is int and 0 <= s.search_tier <= 10):
            s.search_tier = 0
        if not (type(s.item_tier) is int and 0 <= s.item_tier <= 10):
            s.item_tier = 0

    # Reference files changed on disk (the daily update): rebuild what depends on them. The new catalog is
    # built first and swapped in only on success; on error the old one stays. Never raises.
    def _refresh_ref(self):
        try:
            with self._ref_lock:
                if not self._ref_stamp.changed():
                    return
                if self._own_catalog:
                    try:
                        had_ru = any(getattr(entry, "name_ru", None) for entry in self._catalog)
                        self._catalog = catalog.load_catalog(self._root, strict_ru=had_ru, log=self.note_once)
                    except catalog.RuUnreadable as e:
                        self.note_once(str(e))
                    except Exception as e:
                        self.note_once(f"reference not reloaded: {type(e).__name__}: {e}")
                self._sailing = None
                self._drops = None
        except Exception as e:
            self.note_once(f"reference: {type(e).__name__}: {e}")

    def _persist(self):
        self._save(self.settings)

    def _say(self, text):
        (self._logger or log)(text)

    def _once(self, text, seen):
        text = " ".join(str(text).split())[:500]
        if not text or text in seen or len(seen) >= self.LOG_ONCE_MAX:
            return
        seen.add(text)
        self._say(text)

    def log_once(self, text):
        self._once(text, self._logged)

    def note_once(self, text):
        self._once(text, self._noted)

    def state(self):
        self._refresh_ref()
        s = self.settings
        chosen = self._chosen()
        sel = bool(chosen)
        return {
            "url": self._url(),
            "regions": [[i, n] for i, n in mapurl.REGIONS.items()],
            "region": s.region,
            "nick": s.nick,
            "follow": s.follow,
            "alpha": s.alpha,
            "hotkey_ok": self.hotkey_ok,
            "label": self._label(),
            "fatal": self.fatal,
            "hotkey_checked": self.hotkey_checked,
            "selected": sel,
            "selected_kind": chosen[-1]["kind"] if sel else "",
            "chosen": chosen,
            "query": s.search_query,
            "site": s.site,
            "search_tier": s.search_tier,
            "auto_hide": s.auto_hide,
            "show_empires": s.show_empires,
            "track": self._track(),
            "home": [s.home_n, s.home_e],
            "my_markets": list(cfg.market_ids(s.my_markets)),
            "calc_hide_unpack": s.calc_hide_unpack,
            "calc_uses_order": s.calc_uses_order,
            "calc_mine_first": s.calc_mine_first,
            "calc_region": s.calc_region,
            "lang": s.lang,
            "names": self._names_state(),
            "menu_closed": list(s.menu_closed),
        }


PANEL_COLOR = "#2b2d30"


def install_early_script(window, code, logger=None):
    return webguard.install_early_script(window, code, logger or log)


class LinkPolicy(webguard.LinkPolicy):
    def __init__(self, opener=None, logger=None, clock=time.monotonic):
        super().__init__(opener or _open_in_browser, logger or log, clock)


def guard_navigation(window, opener=None, logger=None, clock=time.monotonic, links=None):
    say = logger or log
    links = links or LinkPolicy(opener, say, clock)
    return webguard.guard_navigation(window, say, links)


def new_window_handler(links, logger=None):
    return webguard.new_window_handler(links, logger or log)


def harden_engine(ec, on_new, logger=None):
    return webguard.harden_engine(ec, on_new, logger or log)


def webview_visibility(get_window, logger=None, invoke=_ui_invoke):
    return webguard.webview_visibility(get_window, logger or log, invoke)


def _open_in_browser(uri):
    import webbrowser

    try:
        webbrowser.open(uri)
    except Exception:
        log_exc("opening a link in the browser")


# Installs the bridge guard over pywebview's dispatcher. It is put into webview.util before webview.start:
# the edgechromium backend imports the function from there when it loads and so picks up the wrapped one.
# If the backend is already loaded it holds its own reference, which is patched as well.
def guard_bridge(public):
    import sys as _sys
    import webview.util as wvu

    ok = bridge.install(wvu, public, bridge.window_url, log)
    ec = _sys.modules.get("webview.platforms.edgechromium")
    if ec is not None:
        ok = bridge.install(ec, public, bridge.window_url, log) and ok
    return ok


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


# The pywebview version the program was tested with. It is pinned because the bridge guard, the new-window
# filter and page visibility rely on pywebview internals (private attributes and module-level functions)
# that may change in any release. Another version only produces a warning in the log and the header.
PYWEBVIEW_PINNED = "6.2.1"


def version_notice(version):
    if version == PYWEBVIEW_PINNED:
        return ""
    return consts.msg(
        "pywebview {version}, but the minimap was tested with {pinned} — protection and the window may "
        "not work properly: pip install pywebview=={pinned} (requirements.txt)",
        version=version,
        pinned=PYWEBVIEW_PINNED,
    )


def pywebview_version():
    try:
        from importlib.metadata import version

        return version("pywebview")
    except Exception:
        return "?"


def bridge_failed():
    return consts.msg(
        "Minimap did not start: could not close the page's access to the program (the pywebview bridge "
        "wrapper was not installed). pywebview {pinned} is required: pip install pywebview=={pinned}",
        pinned=PYWEBVIEW_PINNED,
    )


REF_DIR = "data/reference"


def reference_problem(root, exc):
    ref = cfg.data_dir(root) / "reference"
    missing = [f"{REF_DIR}/{name}" for name in catalog.CATALOG_TABLES if not (ref / name).is_file()]
    if missing:
        return consts.msg(
            "Minimap did not start: the game reference is missing. Not found: {files}. The reference "
            "tables must be in the {dir} folder of the project.",
            files=", ".join(missing),
            dir=REF_DIR,
        )
    names = ", ".join(f"{REF_DIR}/{name}" for name in catalog.CATALOG_TABLES)
    return consts.msg(
        "Minimap did not start: the game reference cannot be read ({files}) — {error}",
        files=names,
        error=f"{type(exc).__name__}: {str(exc)[:200]}",
    )


# First start in a new place: if not a single reference table exists, ask the user and download them from
# GitHub with the same routine as the daily update, showing a progress window. Returns whether startup may
# continue: True - some table exists or everything was downloaded; False - declined, cancelled or failed.
def first_reference(ref_dir, ask=None, update=None, refuse=None):
    ref_dir = Path(ref_dir)
    if any((ref_dir / f"{t}.json").exists() for t in gamedata.TABLES):
        return True
    text = i18n.t(
        "First start: the game reference (recipes, items, resources — about 15 MB) will be downloaded from GitHub ({source}). This can take up to a minute; the map opens when it is done.",
        source=gamedata.SOURCE,
    )
    if not (ask or winctl.ask_box)(text, WINDOW_TITLE):
        log("first start: the reference download was declined")
        return False
    try:
        ref_dir.mkdir(parents=True, exist_ok=True)
        update(ref_dir) if update else firstrun.run(ref_dir, WINDOW_TITLE)
    except firstrun.Cancelled:
        log("first start: the reference download was cancelled")
        return False
    except Exception as e:
        (refuse or refuse_to_start)(
            consts.msg(
                "Minimap did not start: the game reference could not be downloaded — {error}. Check the internet connection and start the program again.",
                error=f"{type(e).__name__}: {str(e)[:200]}",
            )
        )
        return False
    log("first start: the reference is downloaded")
    return True


# The program cannot start (no bridge guard, or no game reference): write the reason to the log in English
# and show it in a message box in the chosen language. The program runs without a console, so a silent
# exit would leave the user with nothing.
def refuse_to_start(text, logged=False, box=None):
    if not logged:
        log(consts.en_of(text))
    try:
        (box or winctl.message_box)(text, WINDOW_TITLE)
    except Exception:
        log_exc("message box")


def relaunch(popen=subprocess.Popen):
    exe = sys.executable
    try:
        pyw = Path(exe).with_name("pythonw.exe")
        if pyw.exists():
            exe = str(pyw)
    except Exception:
        pass
    try:
        popen([exe, "-I", str(Path(__file__).with_name("minimap.pyw"))], cwd=ROOT)
    except Exception as e:
        log(f"restart failed: {type(e).__name__}: {e}")


def feed_meter(mirror, meter, xp_log, xp_file=None, player_id=None):
    try:
        gen, stacks = mirror.xp()
        for skill, delta in meter.feed(gen, stacks, time.monotonic()):
            xprate.write_xp_log(
                xp_log, f"xp: {meter.name(skill)} +{xprate.fmt(delta)} (total {xprate.fmt(meter.total(skill))})"
            )
    except Exception:
        log_exc("xp meter")
        return
    if xp_file is not None:
        try:
            xp_file.offer(player_id() if player_id else "", stacks, gen)
        except Exception:
            log_exc("xp for the calculator")


def gamedata_loop(stop, ref_dir):
    if stop.wait(120):
        return
    while not stop.is_set():
        try:
            if gamedata.due(ref_dir, time.time()):
                try:
                    res = gamedata.update(ref_dir)
                    sha = gamedata.current_sha(ref_dir) or ""
                    log(f"reference: updated to {sha[:7]}" if res == "updated" else "reference: no changes")
                except Exception as e:
                    log(f"reference: update failed: {e}")
        except Exception:
            log_exc("reference update")
        stop.wait(600)


def show_running_copy():
    other = winctl.find_other_window(WINDOW_TITLE)
    if other:
        winctl.show_no_activate(other)
    log("second launch: the program is already running" + (" — its window is shown" if other else ", window not found"))


def log_start(instance):
    version = pywebview_version()
    log(f"start: minimap {consts.VERSION}, pywebview {version}, Python {sys.version.split()[0]}")
    if instance is None:
        log("single instance: mutex was not created — starting without this check")
    notice = version_notice(version)
    if notice:
        log(consts.en_of(notice))
    return notice


def settings_on_screen(path):
    s = cfg.load_settings(path)
    left, top, screen_w, screen_h = winctl.virtual_screen()
    s = cfg.clamp_to_screen(s, screen_w, screen_h, left, top)
    return s


def write_settings(path, st):
    try:
        cfg.save_settings(path, st)
    except OSError as e:
        log(f"Could not save settings: {e}")


def inspect_page(get_window):
    try:
        log("page inspection: " + str(get_window().evaluate_js(DIAG_JS)))
    except Exception:
        log_exc("page inspection")


# The poll thread, one pass every POLL_TICK: player position, xp meter, page visibility, auto-hide, the
# anchor to the game window, and page diagnostics on request (a flag file appears -> DIAG_JS is run in the
# page and its answer goes to the log). Diagnostics run in their own thread: evaluate_js waits for the page
# without a timeout, and a hung page must not stop polling.
def poll_loop(
    stop, poller, api, mirror, meter, xp_log, game_anchor, dump_flag, get_window, xp_file=None, player_id=None
):
    diag = [None]
    while not stop.is_set():
        try:
            poller.tick(time.monotonic())
            if poller.detail:
                api.note_once(f"position poll: {poller.detail}")
            feed_meter(mirror, meter, xp_log, xp_file, player_id)
            api.sync_visibility()
            api.track_foreground()
            api.auto_visibility()
            game_anchor.tick()
            if dump_flag.exists():
                dump_flag.unlink()
                if diag[0] is not None and diag[0].is_alive():
                    log("page inspection: the previous one has not answered yet — a new one is not started")
                else:
                    diag[0] = threading.Thread(target=inspect_page, args=(get_window,), daemon=True)
                    diag[0].start()
        except Exception:
            log_exc("position poll")
        stop.wait(POLL_TICK)


# Runs in before_show, when the engine module is certainly loaded: the bridge guard must be in place there
# too, otherwise the window is destroyed and the reason is kept in refused[0] for a message box after exit.
# The new-window / alert hooks are best effort: without them new windows still hit the navigation filter.
def recheck_guard(window, public, on_new, refused):
    if not guard_bridge(public):
        refused[0] = bridge_failed()
        log(refused[0].en)
        threading.Thread(target=window.destroy, daemon=True).start()
        return
    ec = sys.modules.get("webview.platforms.edgechromium")
    if ec is None or not harden_engine(ec, on_new):
        log("new-window filter / alert(): the hook was not installed — new windows go through the navigation filter")


def physical(api):
    hwnd = api.hwnd
    rect = winctl.window_rect(hwnd) if hwnd else None
    return (rect, winctl.dpi_scale(hwnd)) if rect else (None, 1.0)


def on_moved(x, y, api, s, saver, game_anchor):
    rect, scale = physical(api)
    if rect:
        s.x, s.y = winpos.to_logical(rect[0], scale, s.x), winpos.to_logical(rect[1], scale, s.y)
    else:
        s.x, s.y = int(x), int(y)
    saver.later(SAVE_DELAY)
    try:
        game_anchor.moved()
    except Exception:
        log_exc("game anchor")


def on_resized(w, h, api, s, saver):
    rect, scale = physical(api)
    if rect:
        s.width = winpos.to_logical(rect[2], scale, s.width)
        s.height = winpos.to_logical(rect[3], scale, s.height)
    else:
        s.width, s.height = int(w), int(h)
    saver.later(SAVE_DELAY)


def toggle_safe(api):
    try:
        api.toggle()
    except Exception:
        log_exc("hotkey")


# Injects the program's header into the page after every load - only if the page is a map site. A foreign
# page (a navigation that somehow was not cancelled) gets neither the header nor access to the program.
def inject(window, page_js):
    url = bridge.window_url(window)
    if not bridge.on_site(url):
        log(f"header not injected: the page is not a map site ({url[:120]})")
        return
    try:
        window.evaluate_js(page_js)
    except Exception:
        log_exc("header injection")


def go_to_player(api, window):
    try:
        url = api.locate_player()
        if url:
            window.evaluate_js(f"window.mmGo && window.mmGo({json.dumps(url)})")
    except Exception:
        log_exc("go to player")


def on_loaded(webview, window, api, s, page_js, hotkey):
    inject(window, page_js)
    if api.hwnd:
        return
    hwnd = own_hwnd(window)
    if not hwnd:
        log("Own window not found: opacity and Ctrl+Shift+M do not work")
        return
    engine = getattr(webview, "renderer", None)
    if engine != "edgechromium":
        text = consts.msg(
            "The Edge WebView2 engine did not start (current: {engine}). The map may not work: "
            "install WebView2 Runtime from microsoft.com and restart the program.",
            engine=engine,
        )
        log(text.en)
        api.fatal = f"{api.fatal} · {text}" if api.fatal else text
        try:
            window.evaluate_js(f"window.showFatal({json.dumps(text)})")
        except Exception:
            log_exc("showFatal")
    if api.fatal:
        try:
            window.evaluate_js(f"window.showFatal && window.showFatal({json.dumps(api.fatal)})")
        except Exception:
            log_exc("showFatal")
    api.hwnd = hwnd
    try:
        winctl.set_tool_window(hwnd)
    except Exception:
        log_exc("tool window")
    winctl.set_alpha(hwnd, s.alpha)
    hk = winctl.Hotkey(functools.partial(toggle_safe, api))
    api.set_hotkey(hk.start_and_wait(HOTKEY_WAIT))
    hotkey[0] = hk
    try:
        window.evaluate_js(f"window.setHotkeyState && window.setHotkeyState({str(api.hotkey_ok).lower()})")
    except Exception:
        log_exc("setHotkeyState")

    def names_notify(note):
        return window.evaluate_js(f"window.namesAuto ? (window.namesAuto({json.dumps(note)}), true) : false") is True

    api.names_notify = names_notify
    threading.Thread(target=go_to_player, args=(api, window), daemon=True).start()
    threading.Thread(target=prestart_calc, args=(api,), daemon=True, name="calc-prestart").start()


# The calculator is started hidden a little after the minimap's window is ready, so the two starts do not
# compete; the first click on the calculator or Info button then only shows a ready window.
def prestart_calc(api, wait=None, sleep=time.sleep):
    sleep(CALC_PRESTART_DELAY if wait is None else wait)
    api.start_calc_hidden()


# Exit sequence, in this order: stop threads and the hotkey, save settings (defaults after "reset
# everything", so late writes from the page do not leak in), tell the calculator to close (not on a
# reset-restart), release the single-instance mutex, and relaunch if a restart was requested.
def shut_down(stop, hotkey, saver, save_now, api, s, instance):
    stop.set()
    if hotkey[0]:
        hotkey[0].stop()
    saver.cancel()
    save_now(cfg.reset_defaults() if api.restart_requested and not api.restart_keep else s)
    if not api.restart_requested or api.restart_keep:
        api.close_calc()
    winctl.release_instance(instance)
    if api.restart_requested:
        relaunch()


# Startup, step by step:
#  1. single-instance mutex; a second launch just shows the window of the running copy and exits;
#  2. log the versions; load settings and fit the window to the screen; set the process language;
#  3. first start without a game reference: offer to download it, exit if declined or failed;
#  4. build the helpers (deferred settings saver, position poller, mirror client, xp meter) and the Api;
#     a broken reference ends here with a message box;
#  5. make the bridge facade and install the dispatcher guard - without the guard the program does not start;
#  6. start background threads: poll loop, mirror connection, daily reference update;
#  7. create the window on the map URL, register the early script, navigation filter and event handlers;
#  8. webview.start() blocks until the window closes; then shut_down() always runs.
def main():
    import webview

    instance, running = winctl.single_instance(MUTEX_NAME)
    if running:
        show_running_copy()
        return
    notice = log_start(instance)

    path = cfg.settings_path(ROOT)
    s = settings_on_screen(path)
    i18n.set_lang(s.lang)
    save_now = functools.partial(write_settings, path)
    if not first_reference(cfg.data_dir(ROOT) / "reference"):
        winctl.release_instance(instance)
        return

    saver = lifecycle.SaveScheduler(lambda: save_now(s))
    gate = lifecycle.TrailGate(s, lambda: api.hwnd, winctl.is_visible)
    poller = trail.Poller(trail.fetch_raw, gate)
    mirror = relay_mod.Relay(poller.target, log=lambda t: api.note_once("relay mirror: " + t))
    meter = xprate.XpMeter(xprate.skill_names(ROOT))
    try:
        api = Api(
            ROOT,
            s,
            save_now,
            save_later=saver.later,
            flush=saver.flush,
            poller=poller,
            set_visible=webview_visibility(lambda: window),
            relay=mirror,
            meter=meter,
        )
    except ReferenceBroken as broken:
        log_exc("start: catalog from the reference")
        refuse_to_start(reference_problem(ROOT, broken.__cause__))
        winctl.release_instance(instance)
        return
    api.fatal = consts.fresh(notice)
    game_anchor = anchor.GameAnchor(s, winctl, lambda: api.hwnd, lambda: saver.later(SAVE_DELAY))
    facade = bridge.make_bridge(api)
    public = bridge.public_names(facade)
    if not guard_bridge(public):
        refuse_to_start(bridge_failed())
        winctl.release_instance(instance)
        return
    stop = threading.Event()
    dump_flag = path.with_suffix(".dump")
    window = None

    xp_log = xprate.xp_log_path(path)
    xp_file = calcme.XpFile(calcme.xp_file_path(path), log=log)

    threading.Thread(
        target=poll_loop,
        args=(
            stop,
            poller,
            api,
            mirror,
            meter,
            xp_log,
            game_anchor,
            dump_flag,
            lambda: window,
            xp_file,
            lambda: s.player_id,
        ),
        daemon=True,
    ).start()
    threading.Thread(target=mirror.run, args=(stop,), daemon=True).start()

    ref_dir = cfg.data_dir(ROOT) / "reference"

    threading.Thread(target=gamedata_loop, args=(stop, ref_dir), daemon=True).start()
    threading.Thread(target=api.autoload_names, daemon=True).start()
    # Fallback in case the new-window hook below does not install: with this setting off pywebview does not
    # call webbrowser.open unchecked but navigates the window to the link, where the navigation filter
    # catches it.
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
    links = LinkPolicy()
    on_new = new_window_handler(links)
    refused = [None]
    window = webview.create_window(
        WINDOW_TITLE,
        api.initial_url(),
        js_api=facade,
        x=s.x,
        y=s.y,
        width=s.width,
        height=s.height,
        frameless=True,
        on_top=True,
        resizable=True,
        easy_drag=False,
        min_size=(cfg.MIN_W, cfg.MIN_H),
        background_color=PANEL_COLOR,
    )
    api.attach_window(window)
    early_js, page_js = ui_scripts(bcm_prefs=api.bcm_prefs(), bj_prefs=api.bj_prefs())
    install_early_script(window, early_js)
    guard_navigation(window, links=links)
    hotkey = [None]
    window.events.before_show += lambda: recheck_guard(window, public, on_new, refused)
    window.events.moved += lambda x, y: on_moved(x, y, api, s, saver, game_anchor)
    window.events.resized += lambda w, h: on_resized(w, h, api, s, saver)
    window.events.loaded += lambda: on_loaded(webview, window, api, s, page_js, hotkey)
    try:
        webview.start(gui="edgechromium")
    finally:
        shut_down(stop, hotkey, saver, save_now, api, s, instance)
    if refused[0]:
        refuse_to_start(refused[0], logged=True)


if __name__ == "__main__":
    main()
