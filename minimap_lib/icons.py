# Item icons for the recipe tree on the Info tab (0.3.0). The reference names an icon in icon_asset_name; the
# picture is downloaded once, on first show, into the user's data folder (data/icons/, outside git and outside the
# public copy - the icons belong to Clockwork Labs, see knowledge/tools-and-data.md) and served from disk after that.
# Source: the studio's public repository (PNG), fallback: bitjita (WebP). Requests go one at a time with a pause;
# "no such icon" is remembered on disk for MISS_DAYS; 429/403 stop the downloads until the next start; no network
# pauses them for OFFLINE_PAUSE. The page gets the picture as a data: URL, never a path on disk.
# Answer of IconStore.get (the contract with ui/calc/info.js): a "data:" string - the picture; None - there is no
# icon at all (no name in the reference, or not found at any source - the page may remember that); LATER (the
# string "later") - no icon for now (no network, 5xx, 429/403, a pause): the page keeps the text tile and asks
# again the next time a card is opened.
# Requests to bitjita obey the program-wide silence after a 429 (players.wait_left) and their own 429 starts it,
# as players.fetch_json does. A 5xx pauses that source for OFFLINE_PAUSE and the next source is tried. A file on
# disk that is not a picture (or is too big) counts as absent and is downloaded again in the usual way; an answer
# shorter than its Content-Length is an error, not an icon.
# No more requests than before these rules: while the verdict on an icon waits for a skipped source, a source that
# has already answered "no" (404) is not asked again for OFFLINE_PAUSE (kept in memory, SEEN_MAX icons; an older
# "no" does not count - "no icon at all" is written only from answers not older than that); an icon that could
# not be written to disk is not downloaded again until the next start.
import base64
import hashlib
import http.client
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from minimap_lib import players

GITHUB = (
    "https://raw.githubusercontent.com/clockworklabs/BitCraftPublic/master/Assets/_Project/StaticAssets/"
    "_AddressedAssets/Sprites/"
)
BITJITA = "https://bitjita.com/"
GAP = 0.5
MISS_DAYS = 30
OFFLINE_PAUSE = 120
MAX_BYTES = 256 * 1024
TIMEOUT = 10
NAME_MAX = 200
MISSING = "missing.json"
LATER = "later"
SEEN_MAX = 600
MIME = {".png": "image/png", ".webp": "image/webp"}

_OK_CHARS = re.compile(r"^[A-Za-z0-9 _'+()./-]+$")
_TAIL = re.compile(r"\[[^\]]*\]$")
_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]")


def clean(name):
    if not isinstance(name, str):
        return None
    name = _TAIL.sub("", name.strip()).strip()
    if not name or len(name) > NAME_MAX or not _OK_CHARS.match(name) or name.startswith("/"):
        return None
    if any(part in ("", ".", "..") for part in name.split("/")):
        return None
    return name


# The bitjita rule (5 examples, then 3 checks on 12.12): "GeneratedIcons/Other/GeneratedIcons/" becomes
# "GeneratedIcons/"; a name not under "GeneratedIcons/" gets it in front. The studio repository has the same layout.
def normal(name):
    if name.startswith("GeneratedIcons/Other/GeneratedIcons/"):
        name = "GeneratedIcons/" + name[len("GeneratedIcons/Other/GeneratedIcons/") :]
    if not name.startswith("GeneratedIcons/"):
        name = "GeneratedIcons/" + name
    return name


def urls(name):
    q = lambda p: urllib.parse.quote(p, safe="/'()+")
    norm = normal(name)
    out = [GITHUB + q(norm) + ".png"]
    if not name.startswith("GeneratedIcons/"):
        out.append(GITHUB + q(name) + ".png")
    out.append(BITJITA + q(norm) + ".webp")
    return out


def file_stem(name):
    flat = name.replace("/", "__")
    safe = _UNSAFE.sub("_", flat)
    if safe != flat:
        safe += "-" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
    return safe


def _kind(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


# Content-Length of the answer as a number, or None: no header, not a number, negative.
def _declared(resp):
    try:
        n = int((getattr(resp, "headers", None) or {}).get("Content-Length"))
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


# One icon request. bitjita only: while the program-wide silence after a 429 lasts (players.wait_left) nothing is
# sent - players.RateLimited is raised at once; a 429 answer starts that silence (players.note_rate_limited), the
# same way players.fetch_json does. The studio repository is another host: its answers do not touch that term.
# An answer shorter than its Content-Length (the connection was cut) raises OSError.
def fetch_bytes(url, opener=None):
    bitjita = url.startswith(BITJITA)
    if bitjita:
        left = players.wait_left()
        if left > 0:
            raise players.RateLimited(left)
    req = urllib.request.Request(url, headers={"User-Agent": players.USER_AGENT})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=TIMEOUT) as resp:
            data = resp.read(MAX_BYTES + 1)
            want = _declared(resp)
    except urllib.error.HTTPError as e:
        if bitjita and e.code == 429:
            players.note_rate_limited(players.retry_after(e))
        raise
    if want is not None and len(data) < min(want, MAX_BYTES + 1):
        raise OSError(f"icon answer cut short: {len(data)} bytes of {want}")
    return data


class IconStore:
    def __init__(self, folder, name_of, fetch=None, clock=time.monotonic, wall=time.time, sleep=time.sleep, log=None):
        self._dir = Path(folder)
        self._name_of = name_of
        self._fetch = fetch or fetch_bytes
        self._clock, self._wall, self._sleep = clock, wall, sleep
        self._log = log or (lambda text: None)
        self._net = threading.Lock()
        self._missing = None
        self._blocked = False
        self._offline_until = None
        self._host_until = {}
        self._seen = {}
        self._unsaved = {}
        self._last = None
        self._said = set()

    def _say(self, key, text):
        if key not in self._said:
            self._said.add(key)
            self._log(text)

    # The picture from disk as a data: URL, or None. A file that is not a picture (or is too big) counts as absent:
    # the other extension is looked at, and then the icon is downloaded again in the usual way.
    def _from_disk(self, name):
        stem = file_stem(name)
        for ext in MIME:
            p = self._dir / (stem + ext)
            if p.is_file():
                src = self._data_url(p)
                if src is not None:
                    return src
        return None

    @staticmethod
    def _data_url(path):
        data = path.read_bytes()
        ext = _kind(data)
        if ext is None or len(data) > MAX_BYTES:
            return None
        return f"data:{MIME[ext]};base64," + base64.b64encode(data).decode("ascii")

    def _missing_map(self):
        if self._missing is None:
            try:
                got = json.loads((self._dir / MISSING).read_text(encoding="utf-8"))
                self._missing = (
                    {k: v for k, v in got.items() if isinstance(k, str) and isinstance(v, (int, float))}
                    if isinstance(got, dict)
                    else {}
                )
            except (OSError, ValueError):
                self._missing = {}
        return self._missing

    def _is_missing(self, name):
        at = self._missing_map().get(name)
        return at is not None and self._wall() - at < MISS_DAYS * 86400

    def _remember_missing(self, name):
        m = self._missing_map()
        m[name] = self._wall()
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            tmp = self._dir / (MISSING + ".tmp")
            tmp.write_text(json.dumps(m, ensure_ascii=False, sort_keys=True), encoding="utf-8")
            os.replace(tmp, self._dir / MISSING)
        except OSError as e:
            self._say("missing", f"icons: list of missing icons not written: {type(e).__name__}: {e.strerror or ''}")

    def _save(self, name, data, ext):
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._dir / (file_stem(name) + ext)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
        return path

    # In-process memory with a ceiling. A record is good for OFFLINE_PAUSE (the length of a source pause): an older
    # "no" is asked again, so "no icon at all" is never written from a stale answer. When the memory is full, the
    # expired records are dropped; if it is still full, the oldest record goes (insertion order) and the rest
    # stays. The cost: an icon pushed out is asked once more. A set of more than SEEN_MAX icons asked round and
    # round is not held by any memory of this size - each round pushes out what the next one needs.
    def _note_no(self, name, url):
        now = self._clock()
        if name not in self._seen and len(self._seen) >= SEEN_MAX:
            for old in [n for n, urls_ in self._seen.items() if not self._fresh(urls_, now)]:
                del self._seen[old]
            while len(self._seen) >= SEEN_MAX:
                del self._seen[next(iter(self._seen))]
        self._seen.setdefault(name, {})[url] = now

    @staticmethod
    def _fresh(answers, now):
        return {u for u, at in answers.items() if 0 <= now - at < OFFLINE_PAUSE}

    # The same ceiling: when it is full the oldest name goes (insertion order), the rest stays.
    def _note_unsaved(self, name):
        while name not in self._unsaved and len(self._unsaved) >= SEEN_MAX:
            del self._unsaved[next(iter(self._unsaved))]
        self._unsaved[name] = True

    def _can_ask(self):
        return not self._blocked and (self._offline_until is None or self._clock() >= self._offline_until)

    def get(self, kind, id_):
        try:
            name = clean(self._name_of(kind, id_))
        except Exception as e:
            self._say("name", f"icons: icon name not read: {type(e).__name__}: {e}")
            return None
        if name is None:
            return None
        try:
            src = self._from_disk(name)
            if src is not None:
                return src
            if self._is_missing(name) or name in self._unsaved:
                return None
            if not self._can_ask():
                return LATER
            with self._net:
                src = self._from_disk(name)
                if src is not None:
                    return src
                if self._is_missing(name) or name in self._unsaved:
                    return None
                if not self._can_ask():
                    return LATER
                return self._download(name)
        except OSError as e:
            self._say("disk", f"icons: {type(e).__name__}: {e.strerror or e}")
            return None

    def _pause(self):
        if self._last is not None:
            wait = GAP - (self._clock() - self._last)
            if wait > 0:
                self._sleep(wait)

    # -> a data: URL, None ("no icon at any source", remembered on disk) or LATER. "Missing" is remembered only when
    # every source was really asked and none had the icon: a source that was skipped (its pause) or failed makes
    # the answer LATER. A 5xx pauses that source for OFFLINE_PAUSE and the next source is tried; any other odd code
    # (400, 418...) loses only this icon, as before: None, no pause, the next source is not asked. The program-wide
    # silence after a 429 (players.RateLimited) skips bitjita without any pause of its own - that term is kept in
    # players. While the answer is LATER, a source that has said "no" for this icon (404, or not a picture) less
    # than OFFLINE_PAUSE ago is not asked again (_seen); when the skipped source answers too, the verdict is the
    # usual one. An exit without a verdict that sets no pause (odd code, 403/429) drops the record.
    # An icon that could not be written to disk is not downloaded again until the next start (_unsaved).
    def _download(self, name):
        later = False
        seen = self._fresh(self._seen.get(name, {}), self._clock())
        if not seen:
            self._seen.pop(name, None)
        for url in urls(name):
            if url in seen:
                continue
            host = url.split("/")[2]
            until = self._host_until.get(host)
            if until is not None and self._clock() < until:
                later = True
                continue
            self._pause()
            asked = True
            try:
                data = self._fetch(url)
            except players.RateLimited:
                asked = False
                later = True
                self._say("quiet", "icons: bitjita asks to slow down — its icons are text for now")
                continue
            except urllib.error.HTTPError as e:
                code = e.code
                if code == 404:
                    self._note_no(name, url)
                    continue
                if code in (403, 429):
                    self._seen.pop(name, None)
                    self._blocked = True
                    self._say("blocked", f"icons: HTTP {code} from {host} — no more icon downloads until restart")
                    return LATER
                self._say(f"http{code}", f"icons: HTTP {code} from {host}")
                if not 500 <= code <= 599:
                    self._seen.pop(name, None)
                    return None
                self._host_until[host] = self._clock() + OFFLINE_PAUSE
                later = True
                continue
            except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
                self._offline_until = self._clock() + OFFLINE_PAUSE
                self._say("offline", f"icons: no connection ({type(e).__name__}) — icons are text for now")
                return LATER
            finally:
                if asked:
                    self._last = self._clock()
            ext = _kind(data or b"")
            if ext is None or len(data) > MAX_BYTES:
                self._say("odd", f"icons: answer from {host} is not an icon — skipped")
                self._note_no(name, url)
                continue
            self._seen.pop(name, None)
            try:
                path = self._save(name, data, ext)
            except OSError:
                self._note_unsaved(name)
                raise
            return self._data_url(path)
        if later:
            return LATER
        self._seen.pop(name, None)
        self._remember_missing(name)
        return None
