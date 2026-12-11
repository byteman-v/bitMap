# Item info for the Info tab of the calculator window: the item card (name, recipes, stats - from the local
# reference), prices by region (bitjita market API) and the item search. Lives in the calculator process;
# the minimap only sends a request to show the tab (api_price.open_info). No clipboard here: the item is
# always explicit.
import threading
import time

from minimap_lib import catalog, i18n, iteminfo, itemsearch, players, price, settings as cfg, uses as uses_mod

FRESH_MIN_GAP = 2.0


class InfoApi:
    def __init__(
        self, ref_dir, settings_file, fetch=None, note_once=None, refresh=None, uses=None, clock=time.monotonic
    ):
        self._ref, self._settings_file = ref_dir, settings_file
        self._fetch = fetch or players.fetch_json
        self.note_once = note_once or (lambda text: None)
        self._changed = refresh or (lambda: False)
        self._clock = clock
        self._own_uses = uses is None
        self._uses = uses or uses_mod.UsesIndex(ref_dir, ru=None, log=self.note_once)
        self._info = iteminfo.ItemInfo(ref_dir, ru=None, log=self.note_once)
        self._item_idx = None
        self._ru = None
        self._mine = ()
        self._price_cache = price.PriceCache()
        self._ref_lock = threading.Lock()
        self._price_lock = threading.Lock()
        self._price_net_lock = threading.Lock()
        self._fresh_at = None

    # Reference files changed on disk (the daily update): drop what was built from the old ones, cached
    # price cards included (they carry names and recipes). Never raises.
    def _refresh_ref(self):
        try:
            with self._ref_lock:
                if not self._changed():
                    return
                if self._own_uses:
                    self._uses = uses_mod.UsesIndex(self._ref, ru=None, log=self.note_once)
                    self._info = iteminfo.ItemInfo(self._ref, ru=None, log=self.note_once)
                self._item_idx = None
                with self._price_lock:
                    self._price_cache = price.PriceCache()
                self._ru = None
        except Exception as e:
            self.note_once(f"reference: {type(e).__name__}: {e}")

    def _ru_names(self):
        ru = self._ru
        if ru is None:
            ru = catalog.ru_or_empty(self._ref, log=self.note_once)
            self._ru = ru
        return ru

    # "My markets" are set in the minimap menu; its settings file is read on every price request. A file
    # that exists but could not be read (busy) keeps the previous marks.
    def _my_markets(self):
        try:
            return cfg.market_ids(cfg.load_settings(self._settings_file, strict=True).my_markets)
        except OSError as e:
            self.note_once(f"my markets not read: {type(e).__name__}: {e.strerror or ''}")
            return self._mine

    # Warm-up after the calculator has built its recipe data (calc.CalcApi.warm_info, background thread):
    # builds what the first card and the first search would build on demand. The reference check comes
    # first, so nothing is built from files that have just been replaced.
    def warm(self):
        self._refresh_ref()
        self._uses.name(0, 0)
        self._uses.sources(0, 0)
        self._info.info(0, 0)
        self._ru_names()
        self._item_index()

    def card(self, kind, id_):
        self._refresh_ref()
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

    def _item_index(self):
        idx = self._item_idx
        if idx is None:
            try:
                idx = itemsearch.build(self._ref, self._ru_names())
            except Exception as e:
                self.note_once(f"item search: {type(e).__name__}: {e}")
                return []
            self._item_idx = idx
        return idx

    def search(self, query, tier=None):
        self._refresh_ref()
        return [
            {"kind": e.kind, "id": e.id, "label": e.label()}
            for e in itemsearch.search(self._item_index(), str(query), tier=tier)
        ]

    # Prices by region, from the cache or the network. Two locks: _price_net_lock lets one market request
    # run at a time (a second caller waits and then finds the card in the cache); _price_lock guards only
    # the cache and is not held during the request, so other calls are not blocked by the network.
    # fresh=True skips the cache, at most once per FRESH_MIN_GAP; an early repeat is served as a normal call.
    # If the reference was reloaded during the request the card is returned but not cached.
    # Cards are built with the "my markets" marks of that moment: changed marks start a new cache.
    def price(self, kind, id_, fresh=False):
        self._refresh_ref()
        with self._price_net_lock:
            mine = self._my_markets()
            with self._price_lock:
                if mine != self._mine:
                    self._mine, self._price_cache = mine, price.PriceCache()
                cache = self._price_cache
                now = self._clock()
                if fresh and self._fresh_at is not None and now - self._fresh_at < FRESH_MIN_GAP:
                    fresh = False
                card = None if fresh else cache.get(kind, id_)
                if card is not None:
                    return card
                if fresh:
                    self._fresh_at = now
            try:
                card = price.build_card(kind, id_, self._fetch, self._ru_names(), time.strftime("%H:%M"), mine=mine)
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
