# Item price card: parses text copied from an item in the game, asks the bitjita market API
# (/api/market/{item|cargo}/{id} and .../price-history), summarises orders per region, caches for an hour.
# Text copied from an item in the game contains "(item=1210038)"; for cargo - "(cargo=1200)".
import re
import time

from minimap_lib import i18n, mapurl

MARKET_URL = "https://bitjita.com/api/market/{kind}/{id}"
HISTORY_QUERY = "/price-history?bucket=1%20day"
CLIP_MAX = 2000
CACHE_TTL = 3600.0

_CLIP = re.compile(r"\((item|cargo)=(\d{1,12})\)")


# Clipboard text -> ("item" | "cargo", id) or None. Text longer than CLIP_MAX is not an item copy and is
# not searched at all.
def parse_clip(text):
    if not isinstance(text, str) or len(text) > CLIP_MAX:
        return None
    m = _CLIP.search(text)
    return (m.group(1), int(m.group(2))) if m else None


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _orders(market, key):
    raw = market.get(key) if isinstance(market, dict) else None
    return [o for o in raw if isinstance(o, dict)] if isinstance(raw, list) else []


def summarize(market, history, regions, mine=()):
    names = {}
    sells, buys = {}, {}
    for key, bucket in (("sellOrders", sells), ("buyOrders", buys)):
        for o in _orders(market, key):
            rid, p = _int(o.get("regionId")), _int(o.get("priceThreshold"))
            if rid is None or p is None:
                continue
            names.setdefault(rid, regions.get(rid) or o.get("regionName") or i18n.t("region {id}", id=rid))
            bucket.setdefault(rid, []).append((p, max(0, _int(o.get("quantity")) or 0)))
    for rid in mine:
        names.setdefault(rid, regions.get(rid) or i18n.t("region {id}", id=rid))
    rows = []
    for rid, name in names.items():
        s, b = sells.get(rid), buys.get(rid)
        rows.append(
            {
                "region": name,
                "sell": min(p for p, _ in s) if s else None,
                "sell_qty": sum(q for _, q in s) if s else 0,
                "buy": max(p for p, _ in b) if b else None,
                "mine": rid in mine,
            }
        )
    rows.sort(key=lambda r: (r["sell"] is None, r["sell"] if r["sell"] is not None else 0, r["region"]))
    stats = history.get("priceStats") if isinstance(history, dict) else None
    stats = stats if isinstance(stats, dict) else {}
    sold, bought = _int(stats.get("soldVolume7d")), _int(stats.get("boughtVolume7d"))
    avg = stats.get("avg7d")
    item = market.get("item") if isinstance(market, dict) else None
    return {
        "name": str((item or {}).get("name") or ""),
        "rows": rows,
        "vol7d": None if sold is None and bought is None else (sold or 0) + (bought or 0),
        "avg7d": avg if isinstance(avg, (int, float)) and not isinstance(avg, bool) else None,
    }


def build_card(kind, id_, fetch, ru, at, mine=()):
    url = MARKET_URL.format(kind=kind, id=id_)
    market = fetch(url)
    try:
        history = fetch(url + HISTORY_QUERY)
    except Exception:
        history = None
    card = summarize(market, history, mapurl.REGIONS, tuple(mine))
    en = card["name"]
    return {
        "kind": kind,
        "id": id_,
        "name": ru.get(en) or en,
        "name_en": en,
        "rows": card["rows"],
        "vol7d": card["vol7d"],
        "avg7d": card["avg7d"],
        "at": at,
    }


# Ready cards by (kind, id), kept for CACHE_TTL seconds: the same card is requested from the site at most
# once an hour unless the user presses refresh.
class PriceCache:
    def __init__(self, ttl=CACHE_TTL, clock=time.monotonic):
        self._ttl, self._clock, self._data = ttl, clock, {}

    def get(self, kind, id_):
        hit = self._data.get((kind, id_))
        if hit is None:
            return None
        if self._clock() - hit[0] >= self._ttl:
            del self._data[(kind, id_)]
            return None
        return hit[1]

    def put(self, kind, id_, card):
        self._data[(kind, id_)] = (self._clock(), card)
