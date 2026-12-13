# Item info for the Info tab of the calculator window: the item card (name, recipes, stats - from the local
# reference), prices by region (bitjita market API) and the item search. Lives in the calculator process;
# the minimap only sends a request to show the tab (api_price.open_info). No clipboard here: the item is
# always explicit.
import threading
import time

from minimap_lib import (
    catalog,
    i18n,
    icons as icons_mod,
    iteminfo,
    itemsearch,
    players,
    price,
    settings as cfg,
    uses as uses_mod,
)

PREFS_GAP = 5.0
FRESH_MIN_GAP = 2.0


# Kind of the thing as a number, the way uses.UsesIndex counts it: 0 - item, 1 - cargo, uses.PLACE - a gathering
# place (only icons ask for it: the bridge lets "resource" through to info_icon alone).
def _vid(kind):
    return 0 if kind == "item" else uses_mod.PLACE if kind == "resource" else 1


class InfoApi:
    def __init__(
        self,
        ref_dir,
        settings_file,
        fetch=None,
        note_once=None,
        refresh=None,
        uses=None,
        clock=time.monotonic,
        icon_dir=None,
        icon_fetch=None,
        icon_sleep=time.sleep,
        prefs=None,
        orders=None,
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
        self._prefs_fn, self._orders = prefs, orders
        self._prefs = ("orders", True)
        self._prefs_at = None
        self._served = None
        self._icons = (
            None
            if icon_dir is None
            else icons_mod.IconStore(
                icon_dir,
                lambda kind, id_: self._uses.icon_name(kind, id_),
                fetch=icon_fetch,
                sleep=icon_sleep,
                log=self.note_once,
            )
        )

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
        self._uses.icon_name(0, 0)
        self._info.info(0, 0)
        self._ru_names()
        self._item_index()

    def card(self, kind, id_):
        self._refresh_ref()
        vid = _vid(kind)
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
        needs, uses, center = self._tiles(kind, id_, vid, needs, uses)
        order, mine_first, uses = self._order_uses(uses)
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
            "tile": center,
            "uses_order": order,
            "mine_first": mine_first,
        }

    # Recipe tree order (0.3.0): the settings are re-read from the minimap's settings file at most every PREFS_GAP
    # seconds. "orders" needs market orders: asked in the background (MarketOrders.refresh, at most hourly); none
    # yet - the card goes out ordered by level, and when they come the page is told to redraw (tree_news).
    def tree_prefs(self):
        now = self._clock()
        if self._prefs_fn is not None and (self._prefs_at is None or now - self._prefs_at >= PREFS_GAP):
            self._prefs_at = now
            try:
                order, mine = self._prefs_fn()
                self._prefs = (order if order in cfg.USES_ORDERS else "orders", mine is not False)
            except Exception as e:
                self.note_once(f"recipe tree settings not read: {type(e).__name__}")
        return self._prefs

    def _orders_now(self):
        if self._orders is None:
            return None
        self._orders.refresh()
        return self._orders.get()

    def _order_uses(self, uses):
        order, mine = self.tree_prefs()
        got = self._orders_now() if order == "orders" else None
        self._served = (order, mine, got[0] if got else None)
        if order == "orders" and got is None:
            if self._orders is not None:
                self.note_once("recipe tree: no market orders yet — ordered by skill level")
            return "level", mine, uses
        if got is None:
            return order, mine, uses
        table = got[1]

        def mark(u):
            sb = table.get(f"{u.get('out_kind')}:{u.get('out_id')}")
            return dict(u, out_sell=sb[0], out_buy=sb[1]) if sb else u

        return order, mine, [mark(u) for u in uses]

    def tree_news(self):
        if self._served is None:
            return False
        order, mine = self.tree_prefs()
        got = self._orders.get() if self._orders is not None and order == "orders" else None
        now = (order, mine, got[0] if got else None)
        if now == self._served:
            return False
        self._served = now
        return True

    # Recipe tree tiles (0.3.0): every input of "how to get", every input and the output of "used to make" and the
    # item itself get tier, rarity, "has an icon" and "something to unfold" (UsesIndex.tile). Copies only: the
    # index entries are shared and stay as they are. An index without tile() (or a failing one) gives bare tiles.
    def _tiles(self, kind, id_, vid, needs, uses):
        tile = getattr(self._uses, "tile", None)
        memo = {}

        def t(k, i):
            key = (k, i)
            if key not in memo:
                try:
                    memo[key] = tile(k, i) if tile else {}
                except Exception as e:
                    self.note_once(f"tiles of {kind}={id_}: {type(e).__name__}: {e}")
                    memo[key] = {}
            return memo[key]

        def ins(lst):
            return [dict(i, **t(i.get("kind"), i.get("id"))) for i in lst or ()]

        needs = [dict(n, inputs=ins(n.get("inputs"))) for n in needs]
        uses = [
            dict(
                u,
                inputs=ins(u.get("inputs")),
                **{"out_" + k: v for k, v in t(u.get("out_kind"), u.get("out_id")).items()},
            )
            for u in uses
        ]
        return needs, uses, t(vid, id_)

    # The answer as icons.IconStore.get gives it: a "data:" string, None (no icon at all) or icons.LATER (the
    # string "later": no icon for now - the page asks again when a card is opened next time).
    def icon(self, kind, id_):
        self._refresh_ref()
        if self._icons is None:
            return None
        return self._icons.get(_vid(kind), id_)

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
            with self._price_lock:
                if self._price_cache is cache:
                    cache.put(kind, id_, card)
            return card
