# WebView2 window hardening for the minimap: an early page script, a navigation filter (the window stays on
# the map site), one rule for external links, no modal dialogs from the page, page visibility when hidden.
# Most of it hooks pywebview internals (window.native.webview, the edgechromium module) and raw WebView2
# events that pywebview does not expose; this is why the pywebview version is pinned.
import threading
import time
import traceback

from minimap_lib import bridge


# Registers a script WebView2 runs at the creation of every document (the loading screen appears before the
# page markup). pywebview has no API for this, so we subscribe to the engine's init event in before_show.
# Failure is harmless: the loading screen is then added later, after the page has loaded.
def install_early_script(window, code, say):
    def on_ready(sender, args):
        try:
            if args.IsSuccess:
                sender.CoreWebView2.AddScriptToExecuteOnDocumentCreatedAsync(code)
        except Exception:
            say(f"early loading screen:\n{traceback.format_exc()}")

    def before_show():
        try:
            window.native.webview.CoreWebView2InitializationCompleted += on_ready
        except Exception:
            say(f"early loading screen (subscription):\n{traceback.format_exc()}")

    window.events.before_show += before_show


NAV_OPEN_MIN_GAP = 2.0
NAV_OPEN_MAX = 10
NAV_LOG_MAX = 20


# One rule for links that leave the map (window navigations and new windows): open in the system browser
# only http/https, only on a user action, at most once per NAV_OPEN_MIN_GAP seconds and NAV_OPEN_MAX times
# per run. The limits exist because WebView2 was observed to flag navigation started from script as
# user-initiated too, so that flag alone cannot be trusted.
class LinkPolicy:
    def __init__(self, opener, logger, clock=time.monotonic):
        self._opener = opener
        self._say, self._clock = logger, clock
        self._lock = threading.Lock()
        self._last = None
        self.opened = 0
        self._said = set()

    def external(self, uri, user, what):
        uri = str(uri or "")
        with self._lock:
            now = self._clock()
            go = (
                bool(user)
                and uri.startswith(("https://", "http://"))
                and "\\" not in uri
                and self.opened < NAV_OPEN_MAX
                and (self._last is None or now - self._last >= NAV_OPEN_MIN_GAP)
            )
            if go:
                self._last, self.opened = now, self.opened + 1
            key = uri.split("?")[0].split("#")[0][:120]
            say = key not in self._said and len(self._said) < NAV_LOG_MAX
            if say:
                self._said.add(key)
        if go:
            threading.Thread(target=self._opener, args=(uri,), daemon=True).start()
        if say:
            self._say(f"{what} {key} — not in the window" + (", opened in the browser" if go else ""))
        return go


# Navigation filter: an address outside the map page is cancelled and handed to LinkPolicy. Also turns off
# the page's system dialogs (quiet_dialogs) once the engine is ready.
def guard_navigation(window, say, links):
    def on_nav(sender, args):
        try:
            uri = str(args.Uri)
            if bridge.navigation_allowed(uri):
                return
            args.Cancel = True
            links.external(uri, args.IsUserInitiated, "window navigation to")
        except Exception:
            say(f"navigation filter:\n{traceback.format_exc()}")

    def on_ready(sender, args):
        try:
            if args.IsSuccess:
                sender.CoreWebView2.NavigationStarting += on_nav
        except Exception:
            say(f"navigation filter (subscription):\n{traceback.format_exc()}")
        quiet_dialogs(sender, args, say)

    def before_show():
        try:
            window.native.webview.CoreWebView2InitializationCompleted += on_ready
        except Exception:
            say(f"navigation filter (subscription):\n{traceback.format_exc()}")

    window.events.before_show += before_show
    return on_nav


DIALOG_LOG_MAX = 5


# alert/confirm/prompt/beforeunload from the page (frames included) must not show modal windows. pywebview
# enables the default dialogs; we disable them, WebView2 then raises ScriptDialogOpening, and a dialog nobody
# answers counts as cancelled (confirm -> false, prompt -> null). Our init handler is subscribed after
# pywebview's own, so it runs after it.
def quiet_dialogs(sender, args, say):
    said = [0]

    def on_dialog(s, a):
        try:
            if said[0] < DIALOG_LOG_MAX:
                said[0] += 1
                say(f"the page opened a system dialog ({a.Kind}) — not shown: {str(a.Message)[:200]}")
        except Exception:
            pass

    try:
        if args.IsSuccess:
            core = sender.CoreWebView2
            core.Settings.AreDefaultScriptDialogsEnabled = False
            core.ScriptDialogOpening += on_dialog
    except Exception:
        say(f"page system dialogs:\n{traceback.format_exc()}")
    return on_dialog


# window.open / target=_blank: no new window is created and our window does not navigate; the link goes
# through LinkPolicy.
def new_window_handler(links, say):
    def on_new(sender, args):
        try:
            args.Handled = True
            links.external(str(args.Uri), args.IsUserInitiated, "new window")
        except Exception:
            say(f"new-window filter:\n{traceback.format_exc()}")

    return on_new


# Stand-in for the System.Windows.Forms namespace inside pywebview's edgechromium module, with MessageBox
# replaced by a logger: pywebview shows the page's alert() as a modal message box, bypassing the bridge.
# Everything else is forwarded to the real WinForms.
class NoAlertForms:
    ALERT_LOG_MAX = 5

    def __init__(self, real, say):
        self._real, self._say, self._count = real, say, 0
        outer = self

        class Box:
            @staticmethod
            def Show(*args, **kwargs):
                if outer._count < outer.ALERT_LOG_MAX:
                    outer._count += 1
                    outer._say("the page called alert() — the dialog was not shown: " + " ".join(map(str, args))[:200])
                return None

        self.MessageBox = Box

    def __getattr__(self, name):
        return getattr(self._real, name)


# Patches internals of pywebview's edgechromium module (ec); written against the pinned pywebview version.
# Must run in before_show, before the engine subscribes to NewWindowRequested. 1) new windows go to our
# handler instead of pywebview's unchecked webbrowser.open; 2) alert() shows no modal window.
def harden_engine(ec, on_new, say):
    ok = True
    try:
        ec.EdgeChrome.on_new_window_request = lambda self, sender, args: on_new(sender, args)
    except Exception:
        ok = False
        say(f"new-window filter (hook):\n{traceback.format_exc()}")
    try:
        if not isinstance(ec.WinForms, NoAlertForms):
            ec.WinForms = NoAlertForms(ec.WinForms, say)
    except Exception:
        ok = False
        say(f"page alert() (hook):\n{traceback.format_exc()}")
    return ok


def _ui_invoke(form, fn):
    from System import Func, Type

    form.Invoke(Func[Type](fn))


# Tells WebView2 the page is not visible while the window is hidden, so Chromium treats the tab as hidden
# (document.visibilityState = 'hidden': the map stops drawing, page timers slow down). pywebview has no API
# for it; we set Visible on its private WinForms WebView2 control, on the window thread. After the first
# error it stops trying.
def webview_visibility(get_window, say, invoke=_ui_invoke):
    broken = [False]

    def set_visible(visible):
        if broken[0]:
            return
        try:
            form = get_window().native
            ctl = form.browser.webview

            def apply():
                ctl.Visible = bool(visible)

            invoke(form, apply)
        except Exception:
            broken[0] = True
            say(f"page visibility when hiding the window:\n{traceback.format_exc()}")

    return set_visible
