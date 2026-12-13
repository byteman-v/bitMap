# Market orders for sorting the "used to make" side of the recipe tree (0.3.0). One bitjita request,
# GET /api/market?hasOrders=true (every item with orders, world-wide, no prices; ~2.4 MB on 12.12), at most once per
# hour, only when the order is "orders" and a card is open on the Info tab. The answer is reduced to
# {"kind:id": [sell orders, buy orders]} and kept on disk next to the other data files (data/, not in git).
# Network: players.fetch_json (shared pause after 429); after a 403 nothing is asked until the next start.
# The request runs in its own thread; the page learns that the orders came from its own poll (InfoApi.tree_news).
import json
import math
import os
import threading
import time
from pathlib import Path

from minimap_lib import players

MARKET_URL = "https://bitjita.com/api/market?hasOrders=true"
ORDERS_TTL = 3600.0
ITEMS_MAX = 50000
BODY = "data"


def parse(data):
    body = data.get(BODY) if isinstance(data, dict) else None
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list):
        raise ValueError("market: no data.items in the answer")
    out = {}
    for it in items[:ITEMS_MAX]:
        if not isinstance(it, dict):
            continue
        kind, sid = it.get("itemType"), it.get("id")
        sell, buy = it.get("sellOrders"), it.get("buyOrders")
        if kind not in (0, 1) or type(kind) is not int or not isinstance(sid, (str, int)) or isinstance(sid, bool):
            continue
        try:
            id_ = int(sid)
        except ValueError:
            continue
        sell = sell if type(sell) is int and sell > 0 else 0
        buy = buy if type(buy) is int and buy > 0 else 0
        if id_ > 0 and sell + buy > 0:
            out[f"{kind}:{id_}"] = [sell, buy]
    return out


class MarketOrders:
    def __init__(self, file, fetch=None, wall=time.time, log=None, run=None):
        self._file = Path(file)
        self._fetch = fetch or players.fetch_json
        self._wall = wall
        self._log = log or (lambda text: None)
        self._run = run or (lambda fn: threading.Thread(target=fn, daemon=True).start())
        self._lock = threading.Lock()
        self._data = None
        self._read = False
        self._tried = None
        self._busy = False
        self._blocked = False

    def _load(self):
        if self._read:
            return
        self._read = True
        try:
            raw = json.loads(self._file.read_text(encoding="utf-8"))
            at, orders = raw.get("at"), raw.get("orders")
            # the time must be a real finite number (not a bool) and not from the future - otherwise the cache
            # counts as absent; a record whose counts are not non-negative integers is skipped
            if type(at) in (int, float) and at <= self._wall() and math.isfinite(at) and isinstance(orders, dict):
                self._data = (
                    float(at),
                    {
                        k: v
                        for k, v in orders.items()
                        if isinstance(k, str)
                        and isinstance(v, list)
                        and len(v) == 2
                        and all(type(x) is int and x >= 0 for x in v)
                    },
                )
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError, OverflowError) as e:
            self._log(f"market orders: cache not read: {type(e).__name__}")

    def get(self):
        with self._lock:
            self._load()
            return self._data

    def refresh(self):
        with self._lock:
            self._load()
            now = self._wall()
            fresh = self._data is not None and now - self._data[0] < ORDERS_TTL
            recent = self._tried is not None and now - self._tried < ORDERS_TTL
            if fresh or recent or self._busy or self._blocked:
                return False
            self._tried, self._busy = now, True
        try:
            self._run(self._ask_safe)
        except BaseException:
            # the thread did not start (or a synchronous run failed): the flag must not stay set forever
            with self._lock:
                self._busy = False
            raise
        return True

    # Whatever happens in the request (the log or the clock raised too), the flag is cleared - otherwise no
    # request would ever be made again.
    def _ask_safe(self):
        try:
            self._ask()
        finally:
            with self._lock:
                self._busy = False

    def _ask(self):
        got = None
        try:
            got = parse(self._fetch(MARKET_URL))
        except Exception as e:
            code = getattr(e, "code", None)
            if code == 403:
                self._blocked = True
            self._log(
                f"market orders not loaded: {type(e).__name__}"
                + (f" {code}" if code else "")
                + (" — no more requests until restart" if code == 403 else "")
            )
        with self._lock:
            self._busy = False
            if got is not None:
                self._data = (self._wall(), got)
                try:
                    self._file.parent.mkdir(parents=True, exist_ok=True)
                    tmp = self._file.with_name(self._file.name + ".tmp")
                    tmp.write_text(
                        json.dumps({"at": self._data[0], "orders": got}, separators=(",", ":")), encoding="utf-8"
                    )
                    os.replace(tmp, self._file)
                except OSError as e:
                    self._log(f"market orders: cache not written: {type(e).__name__}: {e.strerror or ''}")
