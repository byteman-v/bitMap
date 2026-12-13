# Part of the minimap Api (a mixin): the player - position, lookup by nickname, centering the view on the
# player, the trail, the live mirror and the xp meter.
import time

from minimap_lib import i18n, mapurl, players, settings as cfg, view
from minimap_lib.consts import FIND_REPEAT, HERE_CACHE, POS_MIN_INTERVAL

FIND_MIN_GAP = 2.0


def find_refused():
    return i18n.t("Too often — repeat the search in a couple of seconds")


class PlayerApi:
    # Player position with a small cache shared by "find", "reset view" and the marker: an answer younger
    # than max_age is reused, otherwise one request is made (requests are serialised by the lock).
    # "online" here means "on the world map": inside a building the coordinates are not world coordinates.
    def _position(self, pid, max_age):
        with self._pos_lock:
            now = time.monotonic()
            c = self._pos
            if c and c["pid"] == pid and now - c["at"] < max_age:
                return c
            try:
                raw = self._position_fetch(pid)
                err = ""
            except Exception as e:
                raw, err = None, players.error_text(e)
                self.note_once(f"player position: {type(e).__name__}: {e}")
            signed_in = bool(raw and raw.get("online"))
            inside = signed_in and bool(raw.get("inside"))
            online = signed_in and not inside
            c = {
                "pid": pid,
                "online": online,
                "inside": inside,
                "x": raw["x"] if online else None,
                "z": raw["z"] if online else None,
                "region": raw.get("region") if raw else None,
                "at": now,
                "error": err,
            }
            self._pos = c
        self._first_calc_region(c)
        return c

    # "My region" of the calculator is filled once: with the region where the character is first seen. After that
    # only the menu changes it (user decision 12.12).
    def _first_calc_region(self, c):
        s = self.settings
        if not s.calc_region and c["pid"] == s.player_id and type(c["region"]) is int and c["region"] in mapurl.REGIONS:
            s.calc_region = c["region"]
            self._persist()

    def _player_info(self, c):
        if c["error"]:
            return {"player": "error", "message": c["error"]}
        if c.get("inside"):
            return {"player": "inside"}
        if not c["online"]:
            return {"player": "offline"}
        return {"player": "ok", "player_region": c["region"], "player_region_name": mapurl.REGIONS.get(c["region"], "")}

    def reset_view(self):
        s = self.settings
        d = cfg.Settings()
        self.resize_to(d.width, d.height)
        info, pos = {"player": "none"}, None
        if s.player_id:
            c = self._position(s.player_id, POS_MIN_INTERVAL)
            info = self._player_info(c)
            if c["online"]:
                pos = view.position_to_view(c["x"], c["z"])
        n, e = pos or (s.home_n, s.home_e)
        s.view_z, s.view_n, s.view_e = view.DEFAULT_ZOOM, n, e
        self._persist()
        return {"url": self._url(), "region": s.region, **info}

    def locate_player(self):
        s = self.settings
        default = (view.DEFAULT_ZOOM, s.home_n, s.home_e)
        if not s.player_id or (s.view_z, s.view_n, s.view_e) != default:
            return None
        c = self._position(s.player_id, POS_MIN_INTERVAL)
        if not c["online"] or (s.view_z, s.view_n, s.view_e) != default:
            return None
        s.view_n, s.view_e = view.position_to_view(c["x"], c["z"])
        self._persist()
        return self._url()

    # Lookup by nickname with three guards against request floods from the page: a search already running
    # -> "busy"; the same nickname within FIND_REPEAT -> the remembered answer; another nickname sooner
    # than FIND_MIN_GAP after the last network search -> refused without a request.
    def find_player(self, nick):
        nick = str(nick).strip()
        if not self._find_lock.acquire(blocking=False):
            return {"status": "busy"}
        try:
            now, key, lf = time.monotonic(), nick.casefold(), self._last_find
            if lf and lf[0] == key and now - lf[1] < FIND_REPEAT:
                res = lf[2]
            elif self._find_at is not None and now - self._find_at < FIND_MIN_GAP:
                return {"status": "error", "message": find_refused()}
            else:
                before, self._find_at = self._find_at, now
                res = self._finder(nick)
                if res.get("status") == "error" and not res.get("detail"):
                    self._find_at = before
                self._last_find = (key, now, res)
                if res.get("detail"):
                    self._say(f"player search «{nick}»: {res['detail']}")
            res = {k: v for k, v in res.items() if k != "detail"}
            if res.get("status") != "ok":
                return res
            return self._adopt(res["name"], res["id"], res)
        finally:
            self._find_lock.release()

    # Remembers the player and, if they are in the game, centers the map on them and switches the region
    # list to the player's region (resource points are shown only for the selected region).
    def _adopt(self, name, id, res=None):
        s = self.settings
        s.nick, s.player_id = str(name), str(id)
        c = self._position(s.player_id, POS_MIN_INTERVAL)
        region_changed = False
        if c["online"]:
            if not s.view_z:
                s.view_z = view.DEFAULT_ZOOM
            s.view_n, s.view_e = view.position_to_view(c["x"], c["z"])
            if c["region"] in mapurl.REGIONS and c["region"] != s.region:
                s.region, region_changed = c["region"], True
        self._persist()
        out = {"status": "ok", "id": s.player_id, "name": s.nick, **(res or {})}
        out.update(
            self._player_info(c),
            url=self._url(),
            moved=c["online"],
            region=s.region,
            region_name=mapurl.REGIONS.get(s.region, ""),
            region_changed=region_changed,
        )
        return out

    def choose_player(self, id, name):
        if not self._find_lock.acquire(blocking=False):
            return {"status": "busy"}
        try:
            return self._adopt(name, id)
        finally:
            self._find_lock.release()

    def here(self):
        s = self.settings
        if not s.player_id:
            return {"points": [], "age": None}
        c = self._position(s.player_id, HERE_CACHE)
        if not c["online"]:
            return {"points": [], "age": None, **self._player_info(c)}
        return {"points": [[c["x"], c["z"]]], "age": time.monotonic() - c["at"], "player": "ok"}

    def trail(self):
        if self._poller is None:
            return {"points": [], "active": False, "online": None, "error": ""}
        snap = self._poller.snapshot(time.monotonic())
        switch = self._follow_region()
        if switch:
            snap["region_switch"] = switch
        return snap

    # While following, the region of resource points goes after the player's region: it switches once per
    # change of the player's region (and once after follow is turned on), so a region picked by hand in the
    # menu stays until the player moves to another region.
    def _follow_region(self):
        s = self.settings
        if not s.follow:
            self._auto_region = None
            return None
        target = getattr(self._poller, "target", None)
        t = target() if target else None
        if not t or t[1] == getattr(self, "_auto_region", None):
            return None
        self._auto_region = region = t[1]
        if region not in mapurl.REGIONS or region == s.region:
            return None
        s.region = region
        self._persist()
        return {"region": region, "url": self._url()}

    def relay(self):
        if self._relay is None:
            return {"ok": False, "gen": 0, "pos": None, "age": None}
        return self._relay.snapshot()

    def xp(self):
        if self._meter is None:
            return None
        return self._meter.status(time.monotonic())
