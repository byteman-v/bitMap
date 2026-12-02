# Minimap constants (window title, opacity steps, delays and limits) and the Msg helper for texts that go
# both to the user (translated) and to the log (always English).
from minimap_lib import anchor, i18n, settings, version

# The window title is an identifier, not UI text: the program finds its own window and the window of an
# already running copy by it (before a language is chosen), so it is the same in every language.
WINDOW_TITLE = "BitCraft — minimap"
VERSION = version.VERSION
MUTEX_NAME = "Local\\bitcraft-minimap"
ALPHA_STEPS = (100, 85, 70, 55)
DEFAULT_REGION = settings.NEUTRAL_REGION
SAVE_DELAY = 1.0
VIEW_SAVE_DELAY = 10.0
POS_MIN_INTERVAL = 2.0
HERE_CACHE = 10.0
FIND_REPEAT = 2.0
GAME_EXE = anchor.GAME_EXE
POLL_TICK = 0.5
HOTKEY_WAIT = 2.0
HWND_TRIES, HWND_PAUSE = 15, 0.2


def hide_refused():
    return i18n.t("Ctrl+Shift+M is taken — the window cannot be hidden: there would be no way to bring it back")


def en(text, **kw):
    return i18n.en(text, **kw)


# A user-facing text in the language chosen when it was created. It is a plain str (goes to the page or
# a message box as is) with three extras: en - the same text in English for the log; key and kw - the
# source string and its substitutions, so fresh() can rebuild it in another language.
class Msg(str):
    en, key, kw = "", "", {}


def msg(text, **kw):
    out = Msg(i18n.t(text, **kw))
    out.en, out.key, out.kw = en(text, **kw), text, kw
    return out


def en_of(text):
    return text.en if isinstance(text, Msg) else text


# Rebuilds a Msg in the current language. Needed for texts created before the language was known: startup
# lines are produced before the settings are read.
def fresh(text):
    return msg(text.key, **text.kw) if isinstance(text, Msg) else text
