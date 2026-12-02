# Player lookup by nickname through the bitjita API (/api/players?q=) and the shared JSON request helper.
# Rate limiting is global: after an HTTP 429 no request of the program goes out until the time from
# Retry-After has passed (at least a minute, at most an hour); fetch_json raises RateLimited at once.
import json
import math
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlencode

from minimap_lib import i18n, version

PLAYERS_URL = "https://bitjita.com/api/players"
MAX_OPTIONS = 10
TIMEOUT = 15.0
RATE_LIMIT_PAUSE = 60.0
USER_AGENT = f"bitcraft-minimap/{version.VERSION}"


def net_error():
    return i18n.t("No connection to bitjita — check your internet and try again")


def rate_error():
    return i18n.t("bitjita asks to slow down — wait a minute")


_lock = threading.Lock()
_not_before = 0.0


# Raised instead of sending a request while the 429 pause lasts. It mimics HTTPError (code, headers with
# Retry-After) so callers handle a real 429 and this local refusal the same way.
class RateLimited(OSError):
    def __init__(self, wait):
        super().__init__(f"bitjita asks to slow down, {wait:.0f} s more")
        self.code = 429
        self.headers = {"Retry-After": str(max(1, int(wait + 0.999)))}


RETRY_AFTER_MAX = 3600.0


# How long to wait after a 429: the Retry-After value in seconds, not less than minimum and not more than
# RETRY_AFTER_MAX (the minimum wins over the cap). A missing, non-numeric or non-finite value -> minimum.
def retry_after(err, minimum=RATE_LIMIT_PAUSE):
    try:
        v = float((getattr(err, "headers", None) or {}).get("Retry-After") or 0)
    except (TypeError, ValueError):
        return minimum
    if not math.isfinite(v):
        return minimum
    return max(minimum, min(v, RETRY_AFTER_MAX))


def wait_left(now=None):
    now = time.monotonic() if now is None else now
    with _lock:
        return max(0.0, _not_before - now)


def note_rate_limited(seconds, now=None):
    global _not_before
    now = time.monotonic() if now is None else now
    with _lock:
        _not_before = max(_not_before, now + seconds)


def fetch_json(url: str, timeout: float = TIMEOUT, opener=None) -> dict:
    left = wait_left()
    if left > 0:
        raise RateLimited(left)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 429:
            note_rate_limited(retry_after(e))
        raise


def error_text(err):
    return rate_error() if getattr(err, "code", None) == 429 else net_error()


def find_player(nick: str, fetch=fetch_json) -> dict:
    nick = nick.strip()
    if len(nick) < 2:
        return {"status": "error", "message": i18n.t("Nickname: at least 2 characters")}
    try:
        data = fetch(f"{PLAYERS_URL}?{urlencode({'q': nick})}")
        raw = data.get("players") if isinstance(data, dict) else None
    except Exception as e:
        return {"status": "error", "message": error_text(e), "detail": f"{type(e).__name__}: {e}"[:300]}
    items = []
    for p in raw if isinstance(raw, list) else []:
        if isinstance(p, dict) and p.get("entityId") is not None and p.get("username"):
            items.append({"id": str(p["entityId"]), "name": str(p["username"])})
    if not items:
        return {"status": "none"}
    exact = [o for o in items if o["name"].casefold() == nick.casefold()]
    if exact:
        return {"status": "ok", **exact[0]}
    if len(items) == 1:
        return {"status": "ok", **items[0]}
    return {"status": "many", "options": items[:MAX_OPTIONS]}
