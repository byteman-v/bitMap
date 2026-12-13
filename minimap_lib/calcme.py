# The player for the calculator: skill levels and tools on the belt, to show what is missing for a recipe.
# Levels come live from the minimap: it writes a small file with xp per skill (XpFile); the calculator,
# a separate process, reads it when it is fresh and for the same player. Otherwise the bitjita API is
# asked: /api/players/{id} for xp and /api/players/{id}/inventories for the "Toolbelt" inventory.
# Being polite to the site (MeSource): an answer is reused for ME_TTL; manual refresh at most once per
# REFRESH_GAP; retries after failures back off (RETRY_GAPS); the two requests go one after another with
# a pause; after a 403 nothing more is requested until a manual refresh or a restart.
import json
import math
import re
import threading
import time
from pathlib import Path

from minimap_lib import calcdata, i18n, players, settings as cfg, stock

XP_FILE_GAP = 10.0
XP_FILE_KEEP = 60.0
XP_FILE_FRESH = 180.0
ME_TTL = 600.0
REFRESH_GAP = 30.0
RETRY_GAPS = (30.0, 60.0, 120.0, 300.0, 600.0)
NET_PAUSE = 1.0
LOG_MAX = 30
PLAYER_URL = "https://bitjita.com/api/players/"
TOOLBELT = "Toolbelt"
NO_XP = "bitjita: no experience in the player response"
NO_TOOLBELT = "bitjita: no toolbelt in the response"


def no_player_text():
    return i18n.t("bitjita does not know this player (404)")


def blocked_text():
    return i18n.t("bitjita denied access (403) — checking stopped; ⟳ — try again")


_PID = re.compile(r"[0-9]{1,20}")


def valid_pid(value):
    return isinstance(value, str) and bool(_PID.fullmatch(value))


def xp_file_path(settings_file):
    return cfg.sibling_path(settings_file, "xplevels")


# Minimap side: writes the xp snapshot for the calculator. Written when the snapshot changed, or every
# XP_FILE_KEEP seconds to keep the timestamp fresh, but never more often than XP_FILE_GAP.
# gen is the mirror's connection number: xp belongs to the player the connection was opened for. Right
# after the player is switched the mirror may still hold the old connection - then nothing is written,
# otherwise the previous player's xp would be stored under the new player's id.
class XpFile:
    def __init__(self, path, clock=time.monotonic, wall=time.time, save=cfg.save_json, log=None):
        self._path, self._clock, self._wall, self._save, self._log = Path(path), clock, wall, save, log
        self._last = None
        self._tried_at = None
        self._saved_at = None
        self._gen, self._gen_pid = None, None
        self._said = False

    def offer(self, player_id, stacks, gen=None):
        if not valid_pid(player_id) or not stacks:
            return False
        if gen is not None:
            if gen != self._gen:
                self._gen, self._gen_pid = gen, player_id
            if player_id != self._gen_pid:
                return False
        snap = (player_id, tuple(sorted(stacks.items())))
        now = self._clock()
        if snap == self._last and now - self._saved_at < XP_FILE_KEEP:
            return False
        if self._tried_at is not None and now - self._tried_at < XP_FILE_GAP:
            return False
        self._tried_at = now
        try:
            self._save(self._path, {"player_id": player_id, "at": self._wall(), "xp": {str(k): v for k, v in snap[1]}})
        except (OSError, TypeError, ValueError) as e:
            if self._log and not self._said:
                self._said = True
                self._log(f"xp for the calculator not written ({self._path.name}): {type(e).__name__}")
            return False
        self._last, self._saved_at = snap, now
        return True


def _amount(v):
    return type(v) in (int, float) and math.isfinite(v) and v >= 0


def read_xp_file(path, player_id, now=None, fresh=XP_FILE_FRESH):
    now = time.time() if now is None else now
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(raw, dict) or raw.get("player_id") != player_id or not isinstance(raw.get("xp"), dict):
        return None
    at = raw.get("at")
    if type(at) not in (int, float) or not math.isfinite(at) or not 0 <= now - at <= fresh:
        return None
    xp = {
        int(k): v for k, v in raw["xp"].items() if isinstance(k, str) and re.fullmatch(r"[0-9]{1,9}", k) and _amount(v)
    }
    return xp or None


def player_xp(data):
    player = data.get("player") if isinstance(data, dict) else None
    rows = player.get("experience") if isinstance(player, dict) else None
    if not isinstance(rows, list):
        return None
    xp = {
        r["skill_id"]: r["quantity"]
        for r in rows
        if isinstance(r, dict) and type(r.get("skill_id")) is int and _amount(r.get("quantity"))
    }
    return xp or None


def toolbelt_items(data):
    invs = data.get("inventories") if isinstance(data, dict) else None
    belt = (
        next((i for i in invs if isinstance(i, dict) and i.get("inventoryName") == TOOLBELT), None)
        if isinstance(invs, list)
        else None
    )
    if belt is None or not isinstance(belt.get("pockets"), list):
        return None
    out = []
    for pocket in belt["pockets"]:
        contents = pocket.get("contents") if isinstance(pocket, dict) else None
        if isinstance(contents, dict) and type(contents.get("itemId")) is int:
            out.append(contents["itemId"])
    return out


class MeSource:
    def __init__(
        self,
        ref_dir,
        player_id,
        xp_path,
        fetch=None,
        clock=time.monotonic,
        wall=time.time,
        sleep=time.sleep,
        log=None,
        ru=None,
        rev=None,
    ):
        self._ref, self._player_id, self._xp_path = Path(ref_dir), player_id, Path(xp_path)
        self._fetch = fetch or players.fetch_json
        self._clock, self._wall, self._sleep, self._log, self._ru = clock, wall, sleep, log, ru
        self._rev = rev or (lambda: 0)
        self._lock = threading.Lock()
        self._said = set()
        self._made = (None, None)
        self._tables = calcdata.FileMemo()
        self._stopped_at = None
        self._tried_at = None
        self._reset(None)

    def _reset(self, pid):
        self._pid = pid
        self._net_xp, self._xp_at = None, None
        self._items, self._items_at = None, None
        self._invs, self._invs_wall = None, None
        self._fails = 0
        self._error, self._at = "", ""

    def _say(self, text):
        if self._log and text not in self._said and len(self._said) < LOG_MAX:
            self._said.add(text)
            self._log(text)

    def _load(self, pid, need_xp, need_items, now):
        self._error = ""
        try:
            if need_xp:
                xp = player_xp(self._fetch(PLAYER_URL + pid))
                if xp is None:
                    self._error = i18n.t(NO_XP)
                    self._say("calculator: " + NO_XP)
                    self._fails += 1
                    return
                self._net_xp, self._xp_at = xp, now
            if need_items:
                if need_xp:
                    self._sleep(NET_PAUSE)
                data = self._fetch(PLAYER_URL + pid + "/inventories")
                invs = data.get("inventories") if isinstance(data, dict) else None
                if isinstance(invs, list):
                    self._invs, self._invs_wall = [i for i in invs if isinstance(i, dict)], self._wall()
                items = toolbelt_items(data)
                if items is None:
                    self._error = i18n.t(NO_TOOLBELT)
                    self._say("calculator: " + NO_TOOLBELT)
                else:
                    self._items, self._items_at = items, now
            if not self._error:
                self._at = time.strftime("%H:%M", time.localtime(self._wall()))
        except Exception as e:
            code = getattr(e, "code", None)
            if code == 403:
                self._stopped_at = now
                self._error = blocked_text()
            elif code == 404:
                self._error = no_player_text()
            else:
                self._error = players.error_text(e)
            self._say(f"calculator: player from bitjita: {type(e).__name__}: {e}"[:300])
        self._fails = self._fails + 1 if self._error else 0

    # For the stock (stock.StockSource): the last /inventories answer of the current player, without any request.
    def stock_base(self):
        with self._lock:
            invs = self._invs
            return self._pid, stock.region_of(invs), invs, self._invs_wall

    # Returns the snapshot, going to the network only when needed and allowed: xp is requested only if
    # the minimap's file gave nothing; cached answers older than ME_TTL are refreshed; after failures the
    # wait grows; a manual refresh bypasses that wait but not REFRESH_GAP; a 403 stops automatic requests
    # for the whole process (not per player) until a manual refresh.
    def get(self, refresh=False):
        pid = self._player_id()
        if not valid_pid(pid):
            return None
        with self._lock:
            if pid != self._pid:
                self._reset(pid)
            now = self._clock()
            file_xp = read_xp_file(self._xp_path, pid, self._wall())
            old = lambda at: at is None or now - at >= ME_TTL
            need_items = refresh or old(self._items_at)
            need_xp = file_xp is None and (refresh or old(self._xp_at))
            gap = REFRESH_GAP if refresh or not self._fails else RETRY_GAPS[min(self._fails, len(RETRY_GAPS)) - 1]
            if self._stopped_at is not None and refresh and now - self._stopped_at >= REFRESH_GAP:
                self._stopped_at = None
            blocked = self._stopped_at is not None
            may = (self._tried_at is None or now - self._tried_at >= gap) and not blocked
            if (need_items or need_xp) and may:
                self._tried_at = now
                self._load(pid, need_xp, need_items, now)
            elif blocked:
                self._error = blocked_text()
            xp = file_xp if file_xp is not None else self._net_xp
            key = (
                pid,
                tuple(sorted(xp.items())) if xp is not None else None,
                tuple(self._items) if self._items is not None else None,
                self._rev(),
            )
            if self._made[0] != key:
                try:
                    self._made = (key, calcdata.me(xp, self._items, self._ref, self._ru, self._tables))
                except Exception as e:
                    self._say(f"calculator: levels and tools not parsed: {type(e).__name__}: {e}"[:300])
                    self._made = (key, {"levels": None, "tools": None})
            made = self._made[1]
            return {
                "levels": made["levels"],
                "tools": made["tools"],
                "tool_tiers": made.get("tool_tiers"),
                "tool_names": made.get("tool_names"),
                "levels_from": "" if xp is None else i18n.t("minimap@@source") if file_xp is not None else "bitjita",
                "at": self._at,
                "error": self._error,
            }
