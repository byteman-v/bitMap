# Page-to-program bridge and window protection for the crafting calculator (a separate process).
# Same scheme as bridge.py: a facade without attributes, a wrapper around pywebview's internal dispatcher,
# and a navigation filter. The difference is the trusted page: only the calculator's own local file
# ui/calc/calc.html. The window never leaves it, opens no external links and creates no new windows.
import re
import traceback
from pathlib import Path
from urllib.parse import unquote

from minimap_lib import bridge, calcstore, webguard
from minimap_lib.bridge import bad_input

MAX_LOG = 500
MAX_PARAMS = 3
MAX_REFUSED_LOG = 50
MAX_REFUSED_REPLIES = 500
NAV_LOG_MAX = 20

_VALUE_ID = re.compile(r"^[\w.-]{1,64}$")


# The page is loaded as file:// on purpose: pywebview then does not start its built-in HTTP server
# (observed: the page, its scripts and font load from disk).
def page_uri(app):
    return (Path(app) / "ui" / "calc" / "calc.html").resolve().as_uri()


def _norm(url):
    if not isinstance(url, str) or "\\" in url:
        return None
    base = url.split("#", 1)[0].split("?", 1)[0]
    if not base.lower().startswith("file:///"):
        return None
    return unquote(base).casefold()


def same_page(url, page):
    a = _norm(url)
    return a is not None and a == _norm(page)


# Facade for js_api (see bridge.make_bridge). Checks here: save_state takes a string no longer than
# calcstore.TEXT_MAX (its content is validated in calcstore.clean); me(refresh) and stock(refresh) take a real boolean;
# resize_to takes finite numbers; log takes text cut to MAX_LOG characters.
def make_bridge(api):
    class CalcBridge:
        __slots__ = ()

        def data(self):
            return api.data()

        def state(self):
            return api.state()

        def lang(self):
            return api.lang()

        def save_state(self, text):
            if not isinstance(text, str) or len(text) > calcstore.TEXT_MAX:
                return bad_input()
            return api.save_state(text)

        def me(self, refresh=False):
            if refresh is not True and refresh is not False:
                return bad_input()
            return api.me(refresh)

        # Own storages of the player (0.3.0, stock.StockSource): only a real boolean "refresh" (⟳).
        def stock(self, refresh=False):
            if refresh is not True and refresh is not False:
                return bad_input()
            return api.stock(refresh)

        def take_request(self):
            return api.take_request()

        def info_card(self, kind, id):
            item = bridge.explicit_item(kind, id)
            return api.info_card(*item) if item is not None and item[0] is not None else bad_input()

        def info_price(self, kind, id, fresh=False):
            item = bridge.explicit_item(kind, id)
            if item is None or item[0] is None or (fresh is not True and fresh is not False):
                return bad_input()
            return api.info_price(*item, fresh=fresh)

        # Icon of a recipe tree tile (0.3.0): only an explicit item, the same check as info_card, or a gathering
        # place - kind "resource" with a real int id in the same range (only here: a place has no card and no price).
        # The answer is a data: URL, None (no icon at all) or the string "later" (no icon for now: the page asks again
        # when a card is opened next time); the network part (one request at a time, with pauses) is in icons.IconStore.
        def info_icon(self, kind, id):
            if kind == "resource":
                place = bridge.explicit_item("item", id)
                return api.info_icon("resource", id) if place is not None else bad_input()
            item = bridge.explicit_item(kind, id)
            return api.info_icon(*item) if item is not None and item[0] is not None else bad_input()

        def info_search(self, query, tier=None):
            if tier is not None and not (type(tier) is int and 1 <= tier <= 10):
                return bad_input()
            return api.info_search(bridge.text(query, bridge.MAX_QUERY), tier)

        def close(self):
            return api.close()

        def hide(self):
            return api.hide()

        def window_size(self):
            return api.window_size()

        def resize_to(self, width, height):
            w, h = bridge.number(width), bridge.number(height)
            if w is None or h is None:
                return bad_input()
            return api.resize_to(w, h)

        def log(self, message):
            return api.log(bridge.text(message, MAX_LOG))

    return CalcBridge()


# Dispatcher wrapper for the calculator window: a call passes only if its name is a facade method (or a
# pywebview service call) and the window shows exactly the calculator page.
def guard(call, public, url_of, page, report=None, reply=None):
    refused = set()
    replies = [0]
    reply = reply or bridge.Replier()

    def guarded(window, func_name, param, value_id):
        name = func_name if isinstance(func_name, str) else ""
        try:
            url = url_of(window)
        except Exception:
            url = ""
        ok_name = name in bridge.PYWEBVIEW_OWN or (
            name in public
            and isinstance(param, list)
            and len(param) <= MAX_PARAMS
            and isinstance(value_id, str)
            and bool(_VALUE_ID.fullmatch(value_id))
        )
        if ok_name and same_page(url, page):
            return call(window, func_name, param, value_id)
        if name not in bridge.PYWEBVIEW_OWN and replies[0] < MAX_REFUSED_REPLIES:
            replies[0] += 1
            reply(window, bridge.refusal_js(func_name, value_id))
        key = bridge.text(name or repr(func_name), 80)
        if report and key not in refused and len(refused) < MAX_REFUSED_LOG:
            refused.add(key)
            report(f"calculator bridge: call {key!r} refused" + ("" if same_page(url, page) else " (not own page)"))
        return None

    guarded.mm_guarded = True
    return guarded


def install(module, public, url_of, page, report=None):
    orig = getattr(module, "js_bridge_call", None)
    if orig is None:
        return False
    if getattr(orig, "mm_guarded", False):
        return True
    module.js_bridge_call = guard(orig, public, url_of, page, report)
    return True


# Cancels every navigation except to the calculator page itself and about:blank. Hooks WebView2's
# NavigationStarting through pywebview's private window.native.webview, like webguard.guard_navigation.
def guard_navigation(window, page, say):
    said = set()

    def on_nav(sender, args):
        try:
            uri = str(args.Uri)
            if uri == "about:blank" or same_page(uri, page):
                return
            args.Cancel = True
            key = uri.split("?")[0].split("#")[0][:120]
            if key not in said and len(said) < NAV_LOG_MAX:
                said.add(key)
                say(f"calculator: window navigation to {key} cancelled")
        except Exception:
            say(f"calculator: navigation filter:\n{traceback.format_exc()}")

    def on_ready(sender, args):
        try:
            if args.IsSuccess:
                sender.CoreWebView2.NavigationStarting += on_nav
        except Exception:
            say(f"calculator: navigation filter (subscription):\n{traceback.format_exc()}")
        webguard.quiet_dialogs(sender, args, say)

    def before_show():
        try:
            window.native.webview.CoreWebView2InitializationCompleted += on_ready
        except Exception:
            say(f"calculator: navigation filter (subscription):\n{traceback.format_exc()}")

    window.events.before_show += before_show
    return on_nav


# window.open / target=_blank: marked as handled, so nothing opens - neither a window nor the browser.
def new_window_handler(say):
    said = [0]

    def on_new(sender, args):
        try:
            args.Handled = True
            if said[0] < NAV_LOG_MAX:
                said[0] += 1
                say(f"calculator: new window {str(args.Uri)[:120]} not opened")
        except Exception:
            say(f"calculator: new-window filter:\n{traceback.format_exc()}")

    return on_new
