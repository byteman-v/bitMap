# Page-to-program bridge (pywebview js_api) for the minimap window, and its trust model.
# The window shows a third-party site (bitjita.com or bitcraftmap.com), so the page is untrusted input:
# 1. the page gets a facade (make_bridge) that has methods only, no attributes; the real Api object lives
#    in a closure and every method validates its arguments;
# 2. pywebview's dispatcher is wrapped (install/guard): a call passes only if its name is exactly a facade
#    method (or one of pywebview's own service calls) and the window shows an https page of a map site;
# 3. the window may navigate only to the map page (navigation_allowed); other links go to the browser.
# Why the wrapper: pywebview's dispatcher (webview.util.js_bridge_call) resolves a dotted function name with
# plain getattr on each part, so handing it a normal object would let any page reach e.g. os.system through
# attribute chains.
import json
import queue
import re
import threading
from urllib.parse import urlsplit

from minimap_lib import i18n, view
from minimap_lib.mapurl import REGIONS, SITES
from minimap_lib.settings import HOME_MAX, MENU_GROUPS

KINDS = ("res", "mob")
MAX_QUERY = 64
PICK_ALL_MAX = 15
MAX_NAME = 64
MAX_HASH = 300
MAX_LOG = 500
MAX_ID_DIGITS = 20
MAX_REFUSED_LOG = 50

# pywebview's own service calls (window dragging, DOM events, evaluate_js replies, shared state): always let
# through by name, but still only from a map-site page
PYWEBVIEW_OWN = frozenset(
    {
        "pywebviewMoveWindow",
        "pywebviewEventHandler",
        "pywebviewAsyncCallback",
        "pywebviewStateUpdate",
        "pywebviewStateDelete",
    }
)

_HOST = re.compile(r"(^|\.)(bitjita|bitcraftmap)\.com$")
_BCM_HOST = re.compile(r"(^|\.)bitcraftmap\.com$")
_VALUE_ID = re.compile(r"^[\w.-]{1,64}$")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


# The address check behind every bridge call: https page of bitjita.com / bitcraftmap.com or a subdomain.
# A backslash is rejected outright: browsers read it as "/", urlsplit does not, so the two would see
# different hosts.
def on_site(url, schemes=("https",)):
    if "\\" in str(url or ""):
        return False
    try:
        p = urlsplit(str(url or ""))
        host = p.hostname or ""
    except ValueError:
        return False
    return p.scheme in schemes and bool(_HOST.search(host))


# Where the window itself may navigate: only the map page (bitjita.com/map or the root of bitcraftmap.com)
# and about:blank, the engine's empty page. Any other page of those sites opens in the system browser.
def navigation_allowed(url):
    if str(url or "") == "about:blank":
        return True
    if not on_site(url):
        return False
    try:
        p = urlsplit(str(url))
    except ValueError:
        return False
    return p.path == ("/" if _BCM_HOST.search(p.hostname or "") else "/map")


def text(value, limit):
    if not isinstance(value, str):
        return ""
    return _CTRL.sub(" ", value)[:limit]


def digits(value, limit=MAX_ID_DIGITS):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        value = str(value) if value >= 0 else ""
    # [0-9] rather than \d: \d also matches non-ASCII digits, and this id goes into settings and requests
    if isinstance(value, str) and re.fullmatch(rf"[0-9]{{1,{limit}}}", value):
        return value
    return None


def explicit_item(kind, id_):
    if kind is None and id_ is None:
        return (None, None)
    if kind in ("item", "cargo") and type(id_) is int and 1 <= id_ <= 999_999_999_999:
        return (kind, id_)
    return None


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return None
    return int(max(-1e6, min(1e6, value)))


def home_point(map_hash):
    if not isinstance(map_hash, str) or len(map_hash) > MAX_HASH:
        return None
    try:
        v = view.parse_view(map_hash)
    except (ValueError, OverflowError):
        return None
    if v is None or not all(type(c) is int and abs(c) <= HOME_MAX for c in v[1:]):
        return None
    return v[1], v[2]


def region_list(value):
    if not isinstance(value, list) or len(value) > len(REGIONS):
        return None
    if any(type(r) is not int or r not in REGIONS for r in value) or len(set(value)) != len(value):
        return None
    return list(value)


def bad_input():
    return {"error": i18n.t("Invalid data from the page")}


# The facade handed to pywebview as js_api. __slots__ = () and a closure over api: there is no attribute
# through which a dotted name could reach the real object. What each method checks before passing on:
#   search / set_search_tier - query cut to MAX_QUERY chars, no control chars; tier
#     is an int 1..10 (0..10 for the set_ methods);
#   select / pick - kind is "res", "mob" or "grp" and the id is a string of digits; for select an empty kind
#     clears the selection, for pick it is refused; set_query - text cut to MAX_QUERY chars, no control chars;
#   set_region - up to 3 digits; set_home - a "zoom/N/E" map view with coordinates inside the world;
#   set_my_markets - list of known region numbers without repeats;
#   find_player / choose_player - nickname cut to MAX_NAME chars, player id is up to 20 ASCII digits;
#   open_calc - item kind and a positive int id within bounds, quantity is an int 1..1,000,000; open_info - no input;
#   set_site / set_lang - value from the known list; set_alpha - int; resize_to - finite numbers;
#   report_view / log_once - plain text with a length cap; set_follow / set_auto_hide / set_show_empires - only
#     True counts;
#   set_everywhere - kind "res", "mob" or "grp" (the group only with id 1), id a positive int of up to 10 digits,
#     only True switches it on;
#   set_menu_closed - a list of strings no longer than the number of menu groups (names are checked by the Api).
# Bad input returns {"error": ...} instead of raising.
def make_bridge(api):
    class MinimapBridge:
        __slots__ = ()

        def search(self, query, tier=None):
            if tier is not None and not (type(tier) is int and 1 <= tier <= 10):
                return bad_input()
            return api.search(text(query, MAX_QUERY), tier)

        def quick(self):
            return api.quick()

        def set_search_tier(self, tier):
            if not (type(tier) is int and 0 <= tier <= 10):
                return bad_input()
            return api.set_search_tier(tier)

        def select(self, kind, id):
            if kind is None or kind == "":
                return api.select(None, None)
            i = digits(id, 10)
            if kind == "grp":
                return api.select("grp", 1) if i == "1" else bad_input()
            if kind not in KINDS or i is None:
                return bad_input()
            return api.select(kind, int(i))

        def pick(self, kind, id):
            i = digits(id, 10)
            if kind == "grp":
                return api.pick("grp", 1) if i == "1" else bad_input()
            if kind not in KINDS or i is None:
                return bad_input()
            return api.pick(kind, int(i))

        def pick_all(self, items):
            if not isinstance(items, (list, tuple)) or len(items) > PICK_ALL_MAX:
                return bad_input()
            out = []
            for it in items:
                if not isinstance(it, (list, tuple)) or len(it) != 2 or it[0] not in KINDS:
                    return bad_input()
                i = digits(it[1], 10)
                if i is None or int(i) < 1:
                    return bad_input()
                out.append((it[0], int(i)))
            return api.pick_all(out)

        def set_everywhere(self, kind, id, on):
            i = digits(id, 10)
            if i is None or int(i) < 1 or (kind == "grp" and i != "1") or (kind != "grp" and kind not in KINDS):
                return bad_input()
            return api.set_everywhere(kind, int(i), on is True)

        def set_query(self, query):
            return api.set_query(text(query, MAX_QUERY))

        def set_region(self, region):
            r = digits(region, 3)
            return api.set_region(int(r)) if r is not None else bad_input()

        def set_home(self, map_hash):
            p = home_point(map_hash)
            return api.set_home(*p) if p is not None else bad_input()

        def set_my_markets(self, regions):
            r = region_list(regions)
            return api.set_my_markets(r) if r is not None else bad_input()

        def reset_view(self):
            return api.reset_view()

        def report_view(self, map_hash):
            return api.report_view(text(map_hash, MAX_HASH))

        def find_player(self, nick):
            return api.find_player(text(nick, MAX_NAME))

        def choose_player(self, id, name):
            i, n = digits(id), text(name, MAX_NAME).strip()
            if i is None or not n:
                return bad_input()
            return api.choose_player(i, n)

        def here(self):
            return api.here()

        def trail(self):
            return api.trail()

        def relay(self):
            return api.relay()

        def xp(self):
            return api.xp()

        def open_info(self):
            return api.open_info()

        def open_calc(self, kind=None, id=None, qty=1):
            if kind is None and id is None:
                return api.open_calc(None, None, 1) if type(qty) is int and qty == 1 else bad_input()
            if not (
                type(kind) is int
                and kind in (0, 1)
                and type(id) is int
                and 1 <= id <= 999_999_999_999
                and type(qty) is int
                and 1 <= qty <= 1_000_000
            ):
                return bad_input()
            return api.open_calc(kind, id, qty)

        def set_calc_hide_unpack(self, on):
            if on is not True and on is not False:
                return bad_input()
            return api.set_calc_hide_unpack(on)

        def set_calc_uses_order(self, value):
            if type(value) is not str or value not in ("orders", "name", "level"):
                return bad_input()
            return api.set_calc_uses_order(value)

        def set_calc_mine_first(self, on):
            if on is not True and on is not False:
                return bad_input()
            return api.set_calc_mine_first(on)

        def set_calc_region(self, region):
            if type(region) is not int:
                return bad_input()
            return api.set_calc_region(region)

        def set_auto_hide(self, on):
            return api.set_auto_hide(on is True)

        def set_menu_closed(self, names):
            if not (isinstance(names, list) and len(names) <= len(MENU_GROUPS) and all(type(n) is str for n in names)):
                return bad_input()
            return api.set_menu_closed(names)

        def set_follow(self, on):
            return api.set_follow(on is True)

        def set_show_empires(self, on):
            return api.set_show_empires(on is True)

        def set_site(self, site):
            return api.set_site(site) if site in SITES else bad_input()

        def save_bcm_layers(self, layers, base):
            return api.save_bcm_layers(layers, base)

        def save_bj_colors(self, colors):
            return api.save_bj_colors(colors) if isinstance(colors, dict) else bad_input()

        def set_alpha(self, value):
            if isinstance(value, bool) or not isinstance(value, int):
                return bad_input()
            return api.set_alpha(value)

        def hide(self):
            return api.hide()

        def close(self):
            return api.close()

        def reset_all(self):
            return api.reset_all()

        def set_lang(self, lang):
            if not (isinstance(lang, str) and lang in i18n.LANGS):
                return bad_input()
            return api.set_lang(lang)

        def update_names(self, replace=False):
            if replace is not True and replace is not False:
                return bad_input()
            return api.update_names(replace)

        def done_typing(self):
            return api.done_typing()

        def resize_to(self, width, height):
            w, h = number(width), number(height)
            if w is None or h is None:
                return bad_input()
            return api.resize_to(w, h)

        def window_size(self):
            return api.window_size()

        def log_once(self, message):
            return api.log_once(text(message, MAX_LOG))

        def state(self):
            return api.state()

    return MinimapBridge()


def public_names(bridge):
    return frozenset(n for n in dir(type(bridge)) if not n.startswith("_") and callable(getattr(bridge, n)))


MAX_REFUSED_REPLIES = 500
REFUSED = {"message": "Call refused by the minimap", "name": "BridgeRefused", "stack": ""}


# JS that rejects the page-side promise waiting for a refused call (otherwise it would hang forever).
# It reaches into pywebview's private page object (_returnValuesCallbacks). Name and id come from the page,
# so they are embedded only through json.dumps.
def refusal_js(func_name, value_id):
    n, v = json.dumps(str(func_name)[:200]), json.dumps(str(value_id)[:200])
    e = json.dumps(json.dumps(REFUSED))
    return (
        "(function(){var c=window.pywebview&&window.pywebview._returnValuesCallbacks;"
        f"var f=c&&c[{n}]&&c[{n}][{v}];if(typeof f==='function')f({{isError:true,value:{e}}});}})()"
    )


REPLY_QUEUE_MAX = 20


# Sends refusal replies from one worker thread with a short queue. The dispatcher runs on the window thread
# and evaluate_js waits for that same thread, so the reply cannot be sent from it; a thread per refusal would
# let a page spawn threads without limit. When the queue is full the reply is dropped.
class Replier:
    def __init__(self, maxsize=REPLY_QUEUE_MAX):
        self._q = queue.Queue(maxsize=maxsize)
        self._lock = threading.Lock()
        self._worker = None
        self.dropped = 0

    def __call__(self, window, code):
        try:
            self._q.put_nowait((window, code))
        except queue.Full:
            self.dropped += 1
            return False
        with self._lock:
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._run, daemon=True)
                self._worker.start()
        return True

    def _run(self):
        while True:
            try:
                window, code = self._q.get(timeout=5)
            except queue.Empty:
                # "empty, so exit" is decided under the same lock __call__ uses to check the worker is alive;
                # otherwise a reply queued between Empty and the exit would sit there until the next refusal
                with self._lock:
                    if self._q.empty():
                        self._worker = None
                        return
                continue
            try:
                window.evaluate_js(code)
            except Exception:
                pass


_reply_in_thread = Replier()


# Wraps pywebview's dispatcher. call is the original js_bridge_call, public is the set of facade method
# names, url_of(window) returns the address of the page in the window. A call is passed on only when the name
# is allowed, the argument list and reply id have the expected shape, and the page is a map site; anything
# else gets a rejected promise and one log line per name. If the address cannot be read the call is refused.
def guard(call, public, url_of, report=None, reply=_reply_in_thread):
    refused = set()
    replies = [0]

    def guarded(window, func_name, param, value_id):
        name = func_name if isinstance(func_name, str) else ""
        try:
            url = url_of(window)
        except Exception:
            url = ""
        ok_name = name in PYWEBVIEW_OWN or (
            name in public
            and isinstance(param, list)
            and len(param) <= 4
            and isinstance(value_id, str)
            and bool(_VALUE_ID.fullmatch(value_id))
        )
        if ok_name and on_site(url):
            return call(window, func_name, param, value_id)
        if name not in PYWEBVIEW_OWN and replies[0] < MAX_REFUSED_REPLIES:
            replies[0] += 1
            reply(window, refusal_js(func_name, value_id))
        key = text(name or repr(func_name), 80)
        if report and key not in refused and len(refused) < MAX_REFUSED_LOG:
            refused.add(key)
            try:
                host = urlsplit(str(url or "")).hostname or "?"
            except ValueError:
                host = "?"
            report(f"bridge: call {key!r} refused (page {host})")
        return None

    guarded.mm_guarded = True
    return guarded


# Replaces module.js_bridge_call (a pywebview internal, not a public API) with the guarded version; the
# mm_guarded mark prevents double wrapping. Returns False when the function is not there - the caller then
# refuses to start, because without the wrapper any page in the window could call into the program.
def install(module, public, url_of, report=None):
    orig = getattr(module, "js_bridge_call", None)
    if orig is None:
        return False
    if getattr(orig, "mm_guarded", False):
        return True
    module.js_bridge_call = guard(orig, public, url_of, report)
    return True


# Current page address taken from pywebview's private objects (window.native.browser.url, edgechromium
# backend); pywebview keeps it up to date itself and it can be read from any thread.
def window_url(window):
    native = getattr(window, "native", None)
    browser = getattr(native, "browser", None)
    url = getattr(browser, "url", None)
    return str(url) if url is not None else ""
