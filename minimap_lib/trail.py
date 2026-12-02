# Player trail: polls the player's position from the bitjita API and keeps the last few points.
# One request (GET /api/players/positions?ids=<id>) every `interval` seconds (2 s by default), only while
# the gate is open: the window is visible and a player is set. On an error the pause grows (up to 60 s);
# on HTTP 429 it is at least a minute, or what Retry-After says. No bursts: after the gate reopens the
# next request still waits out the interval since the previous one.
# Points are raw game coordinates; the page converts them to map pixels.
import threading
from urllib.parse import quote

from minimap_lib import i18n, players

POSITIONS_URL = "https://bitjita.com/api/players/positions"


# dimension 1 is the open world. Inside a building or a dungeon the dimension is another number and the
# coordinates start from zero there, so they must not move the map or be added to the trail.
OVERWORLD = 1


def fetch_raw(player_id, fetch=players.fetch_json):
    data = fetch(f"{POSITIONS_URL}?ids={quote(str(player_id), safe='')}")
    rows = data.get("players") if isinstance(data, dict) else None
    p = rows[0] if isinstance(rows, list) and rows else None
    if not isinstance(p, dict):
        return None
    x, z = p.get("locationX"), p.get("locationZ")
    if not isinstance(x, (int, float)) or not isinstance(z, (int, float)):
        return None
    dim = p.get("dimension")
    inside = isinstance(dim, int) and not isinstance(dim, bool) and dim != OVERWORLD
    return {"x": x, "z": z, "region": p.get("regionId"), "online": p.get("signedIn") is True, "inside": inside}


# The last points of the path. min_step - a smaller move (game units) is jitter, not a new point;
# jump - a longer leap (teleport) or a region change starts the trail anew; gap - this many seconds
# without an answer also breaks the trail, otherwise a straight line the player never walked would be
# drawn; max_age - points older than this are dropped (the last one is always kept).
class Trail:
    def __init__(self, max_points=10, max_age=120.0, min_step=1.5, jump=900.0, gap=15.0):
        self.max_points, self.max_age, self.min_step, self.jump = max_points, max_age, min_step, jump
        self.gap = gap
        self._pts = []
        self._region = None

    def clear(self):
        self._pts = []
        self._region = None

    def add(self, t, x, z, region):
        if self._pts:
            _, lx, lz = self._pts[-1]
            d = ((x - lx) ** 2 + (z - lz) ** 2) ** 0.5
            if region != self._region or d > self.jump or t - self._pts[-1][0] > self.gap:
                self._pts = []
            elif d < self.min_step:
                self._pts[-1][0] = t
                return
        self._region = region
        self._pts.append([t, x, z])
        del self._pts[: -self.max_points]

    def points(self, now):
        if not self._pts:
            return []
        keep = [p for p in self._pts[:-1] if now - p[0] <= self.max_age] + [self._pts[-1]]
        self._pts = keep
        return [[x, z] for _, x, z in keep]


class Poller:
    MAX_FAILS = 10

    def __init__(
        self, fetch, gate, interval=2.0, max_backoff=60.0, rate_limit_pause=players.RATE_LIMIT_PAUSE, trail=None
    ):
        self.interval = interval
        self.max_backoff = max_backoff
        self.rate_limit_pause = rate_limit_pause
        self._fetch, self._gate = fetch, gate
        self.trail = trail or Trail(gap=max(3 * interval, 15.0))
        self.detail = ""
        self._lock = threading.Lock()
        self._next = None
        self._fails = 0
        self._pid = None
        self._error = ""
        self._online = None
        self._last_ok = None
        self._region = None

    # Call often; it decides itself whether a request is due. Error pause: interval * 2^fails capped by
    # max_backoff; for 429 - players.retry_after. The deadline is first set to the maximum and only then
    # computed, so a failure inside the error handling can never leave polling without a pause.
    def tick(self, now):
        pid = self._gate()
        if not pid or (self._next is not None and now < self._next):
            return
        if pid != self._pid:
            with self._lock:
                self.trail.clear()
                self._pid, self._online, self._last_ok, self._region = pid, None, None, None
        try:
            pos = self._fetch(pid)
        except Exception as e:
            self._next = now + self.max_backoff
            self._fails = min(self._fails + 1, self.MAX_FAILS)
            self.detail = f"{type(e).__name__}: {e}"[:300]
            if getattr(e, "code", None) == 429:
                wait = players.retry_after(e, self.rate_limit_pause)
                self._error = i18n.t("bitjita asks to slow down (429)")
            else:
                wait = min(self.max_backoff, self.interval * 2**self._fails)
                self._error = i18n.t("no connection to bitjita")
            self._next = now + wait
            return
        self._fails, self._error = 0, ""
        self._next = now + self.interval
        with self._lock:
            self._online = bool(pos and pos.get("online"))
            if pos and isinstance(pos.get("region"), int) and not isinstance(pos.get("region"), bool):
                self._region = pos["region"]
            if pos and pos.get("online") and not pos.get("inside"):
                self.trail.add(now, pos["x"], pos["z"], pos.get("region"))
                self._last_ok = now

    # Whom the live mirror (relay.py) should listen to: (player id, region) while the gate is open, the
    # last answer is about this player, the player is online and the region is known; otherwise None.
    def target(self):
        pid = self._gate()
        with self._lock:
            if not pid or pid != self._pid or not self._online or self._region is None:
                return None
            return str(pid), self._region

    def snapshot(self, now):
        pid = self._gate()
        active = bool(pid)
        with self._lock:
            pts = self.trail.points(now) if active and pid == self._pid else []
            age = now - self._last_ok if pts and self._last_ok is not None else None
        return {
            "points": pts,
            "active": active,
            "online": self._online,
            "age": age,
            "error": self._error if active else "",
        }
