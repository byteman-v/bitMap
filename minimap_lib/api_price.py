# Part of the minimap Api (a mixin): the price card - the item comes from the page or from the clipboard,
# names and recipes from the local reference, prices from the bitjita market API.
import time

from minimap_lib import catalog, i18n, mapurl, price, settings as cfg

FRESH_MIN_GAP = 2.0


class PriceApi:
    def set_my_markets(self, regions):
        if not isinstance(regions, (list, tuple)) or any(
            type(r) is not int or r not in mapurl.REGIONS for r in regions
        ):
            return {"error": i18n.t("Unknown region")}
        text = cfg.markets_text(regions)
        if text != self.settings.my_markets:
            self.settings.my_markets = text
            with self._price_lock:
                self._price_cache = price.PriceCache()
            self._persist()
        return {"my_markets": list(cfg.market_ids(self.settings.my_markets))}

    def _ru_names(self):
        ru = self._ru
        if ru is None:
            ru = catalog.ru_or_empty(self._ref, log=self.note_once)
            self._ru = ru
        return ru

    def _item(self, kind, id_):
        if kind is not None and id_ is not None:
            return kind, id_
        return price.parse_clip(self._clipboard())

    def price_local(self, kind=None, id_=None):
        self._refresh_ref()
        parsed = self._item(kind, id_)
        if parsed is None:
            return {"error": i18n.t("Copy an item link first: in-game Compendium → 🔗 button at the top right")}
        kind, id_ = parsed
        vid = 0 if kind == "item" else 1
        try:
            en = self._uses.name(vid, id_)
        except Exception as e:
            self.note_once(f"name of {kind}={id_}: {type(e).__name__}: {e}")
            en = None
        try:
            uses, more = self._uses.uses_with_more(vid, id_)
        except Exception as e:
            self.note_once(f"what is made from {kind}={id_}: {type(e).__name__}: {e}")
            uses, more = [], 0
        try:
            needs, needs_more, extract = self._uses.sources(vid, id_)
        except Exception as e:
            self.note_once(f"what {kind}={id_} is made from: {type(e).__name__}: {e}")
            needs, needs_more, extract = [], 0, []
        try:
            info = self._info.info(vid, id_)
        except Exception as e:
            self.note_once(f"stats of {kind}={id_}: {type(e).__name__}: {e}")
            info = {"facts": [], "desc": None}
        label = i18n.t("item {id}", id=id_) if kind == "item" else i18n.t("cargo {id}", id=id_)
        return {
            "kind": kind,
            "id": id_,
            "name": (self._ru_names().get(en) or en) if en else label,
            "name_en": en or "",
            "uses": uses,
            "uses_more": more,
            "needs": needs,
            "needs_more": needs_more,
            "extract": extract,
            "info": info,
        }

    # Prices by region, from the cache or the network. Two locks: _price_net_lock lets one market request
    # run at a time (a second caller waits and then finds the card in the cache); _price_lock guards only
    # the cache and is not held during the request, so other calls are not blocked by the network.
    # fresh=True skips the cache, at most once per FRESH_MIN_GAP; an early repeat is served as a normal call.
    # If the reference was reloaded during the request the card is returned but not cached.
    def price(self, kind=None, id_=None, fresh=False):
        self._refresh_ref()
        parsed = self._item(kind, id_)
        if parsed is None:
            return {"error": i18n.t("Copy an item link first: in-game Compendium → 🔗 button at the top right")}
        kind, id_ = parsed
        with self._price_net_lock:
            with self._price_lock:
                cache = self._price_cache
                mine = cfg.market_ids(self.settings.my_markets)
                now = time.monotonic()
                if fresh and self._fresh_at is not None and now - self._fresh_at < FRESH_MIN_GAP:
                    fresh = False
                card = None if fresh else cache.get(kind, id_)
                if card is not None:
                    return card
                if fresh:
                    self._fresh_at = now
            try:
                card = price.build_card(
                    kind, id_, self._price_fetch, self._ru_names(), time.strftime("%H:%M"), mine=mine
                )
            except Exception as e:
                self.note_once(f"price of {kind}={id_}: {type(e).__name__}: {e}")
                if getattr(e, "code", None) == 429:
                    return {"error": i18n.t("bitjita asks to slow down — try again in a minute")}
                return {"error": i18n.t("no connection to bitjita")}
            try:
                card["uses"], card["uses_more"] = self._uses.uses_with_more(0 if kind == "item" else 1, id_)
            except Exception as e:
                self.note_once(f"what is made from {kind}={id_}: {type(e).__name__}: {e}")
                card["uses"], card["uses_more"] = [], 0
            with self._price_lock:
                if self._price_cache is cache:
                    cache.put(kind, id_, card)
            return card
