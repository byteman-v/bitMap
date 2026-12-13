# Part of the minimap Api (a mixin): map and search - the map URL, the current selection, catalog search,
# region, saved view, follow mode and the choice of map site.
from minimap_lib import catalog, i18n, mapurl, settings as cfg, uses, view
from minimap_lib.consts import VIEW_SAVE_DELAY


class MapApi:
    def _group(self):
        try:
            if self._sailing is None:
                self._sailing = catalog.load_sailing(self._ref)
            return catalog.sailing_group(None, cargo=self._sailing) if self._sailing else None
        except Exception as e:
            self.note_once(f"sailing cargo: {type(e).__name__}: {e}")
            return None

    def _drop_index(self):
        if self._drops is None:
            try:
                with uses.gc_paused():
                    self._drops = uses.drops(self._ref, catalog.ru_or_empty(self._ref, log=self.note_once))
            except Exception as e:
                self.note_once(f"search by drops: {type(e).__name__}: {e}")
                return {}
        return self._drops

    # Multi-selection (user decision 09.12): settings.selection "res:20,mob:5,grp:1" in the order of ticking.
    # Empty means the old single choice last_kind/last_id still applies - that is how an old settings file
    # keeps its selection after the update. The sailing group is one position; its ids go into res=.
    def _items(self):
        s = self.settings
        items = cfg.parse_selection(s.selection) or []
        if not items and s.last_kind:
            items = [(s.last_kind, s.last_id)]
        return items

    def _ids(self):
        res, mob = [], []
        for kind, id_ in self._items():
            if kind == "grp":
                g = self._group()
                more = list(g.ids) if g and g.ids else []
            else:
                more = [id_]
            dst = mob if kind == "mob" else res
            dst.extend(i for i in more if i not in dst)
        return res, mob

    # "Search everywhere" (docs/superpowers/specs/2026-12-12-minimap-search-everywhere-design.md): while at least one
    # ticked position has it on, the map shows all regions for everything ticked - the sites have one region set
    # for the whole selection. Following and a manual region change do not switch it off.
    def _everywhere_on(self):
        return bool(self._everywhere & set(self._items()))

    def _url(self):
        s = self.settings
        v = (s.view_z, s.view_n, s.view_e) if s.view_z else None
        res, mob = self._ids()
        kind, ids = ("res", res) if res else ("mob", mob) if mob else (None, None)
        return mapurl.map_url(
            kind,
            ids,
            s.region,
            s.player_id,
            s.follow,
            view=v,
            site=s.site,
            mob=mob if res else None,
            everywhere=self._everywhere_on(),
        )

    def _track(self):
        res, mob = self._ids()
        want = [("res", i) for i in res] + [("mob", i) for i in mob]
        by = {(e.kind, e.id): e for e in self._catalog}
        return [
            {"kind": k, "id": i, "name": by[(k, i)].name_en, "tier": by[(k, i)].tier} for k, i in want if (k, i) in by
        ]

    def _label_of(self, kind, id_):
        if kind == "grp":
            g = self._group()
            return g.label if g and g.ids else ""
        for e in self._catalog:
            if e.kind == kind and e.id == id_:
                return e.label()
        return ""

    def _chosen(self):
        out = []
        for kind, id_ in self._items():
            label = self._label_of(kind, id_)
            if label or kind != "grp":
                c = {"kind": kind, "id": id_, "label": label or f"#{id_}"}
                if kind == "grp":
                    g = self._group()
                    c["ids"] = list(g.ids) if g and g.ids else []
                if (kind, id_) in self._everywhere:
                    c["everywhere"] = True
                out.append(c)
        return out

    def _label(self):
        items = self._items()
        return self._label_of(*items[0]) if len(items) == 1 else ""

    def _set_items(self, items):
        self._everywhere &= set(items)
        s = self.settings
        s.selection = cfg.selection_text(items)
        s.last_kind, s.last_id = items[-1] if items else ("", 0)
        self._persist()
        return {"url": self._url(), "track": self._track(), "chosen": self._chosen()}

    # "Select all": tick every found row at once. New items are added in order while there is room
    # (SELECTION_MAX); "skipped" tells how many did not fit. The group is never touched here; an invisible
    # group gives up its place by the same rule as in pick().
    def pick_all(self, items):
        with self._sel_lock:
            have = self._items()
            new = [k for k in dict.fromkeys((kind, int(id_)) for kind, id_ in items) if k not in have]
            if new and len(have) >= cfg.SELECTION_MAX and ("grp", 1) in have and not self._label_of("grp", 1):
                have.remove(("grp", 1))
            room = max(0, cfg.SELECTION_MAX - len(have))
            add = new[:room]
            if not add:
                return {"url": self._url(), "track": self._track(), "chosen": self._chosen(), "skipped": len(new)}
            return dict(self._set_items(have + add), skipped=len(new) - len(add))

    def search(self, query, tier=None):
        self._refresh_ref()
        out = []
        if catalog.group_matches(query):
            g = self._group()
            if g and g.ids:
                out.append({"kind": "grp", "id": g.id, "label": g.label})
        named = catalog.search(self._catalog, query, limit=15 - len(out), tier=tier)
        out += [{"kind": e.kind, "id": e.id, "label": e.label()} for e in named]
        if len(out) < 15 and len(str(query).strip()) >= catalog.DROP_MIN:
            out += [
                {"kind": e.kind, "id": e.id, "label": e.label() + " | " + gives}
                for e, gives in catalog.search_drops(
                    self._catalog, self._drop_index(), query, limit=15 - len(out), tier=tier, skip=named
                )
            ]
        return out

    def quick(self):
        self._refresh_ref()
        try:
            g = self._group()
            return [{"kind": "grp", "id": g.id, "label": g.label}] if g and g.ids else []
        except Exception:
            return []

    def set_search_tier(self, tier):
        if type(tier) is not int or not 0 <= tier <= 10:
            return {"error": i18n.t("Invalid tier")}
        self.settings.search_tier = tier
        self._persist()
        return {"tier": tier}

    def select(self, kind, id):
        self._refresh_ref()
        with self._sel_lock:
            self._everywhere.clear()
            return self._set_items([] if kind is None else [(kind, int(id))])

    def pick(self, kind, id):
        self._refresh_ref()
        with self._sel_lock:
            items, key = self._items(), (kind, int(id))
            if key in items:
                items.remove(key)
                return self._set_items(items)
            if len(items) >= cfg.SELECTION_MAX and ("grp", 1) in items and not self._label_of("grp", 1):
                items.remove(("grp", 1))
            if len(items) >= cfg.SELECTION_MAX:
                return {"error": i18n.t("No more than {n} at once — untick something first", n=cfg.SELECTION_MAX)}
            items.append(key)
            return self._set_items(items)

    # "Search everywhere" / "Here only" for one ticked position (the bridge checks kind, id and on). Answers like
    # pick(); a position that is not ticked is left alone. Kept in memory only: settings are not written.
    def set_everywhere(self, kind, id, on):
        self._refresh_ref()
        with self._sel_lock:
            key = (kind, int(id))
            if key in self._items():
                if on:
                    self._everywhere.add(key)
                else:
                    self._everywhere.discard(key)
            return {"url": self._url(), "track": self._track(), "chosen": self._chosen()}

    def set_query(self, text):
        self.settings.search_query = str(text)[: cfg.QUERY_LEN]
        self._persist()
        return {"query": self.settings.search_query}

    def set_region(self, region):
        region = int(region)
        if region in mapurl.REGIONS:
            self.settings.region = region
            self._persist()
        return {"url": self._url()}

    def report_view(self, map_hash):
        v = view.parse_view(map_hash)
        if v is None:
            return
        s = self.settings
        if (s.view_z, s.view_n, s.view_e) != v:
            s.view_z, s.view_n, s.view_e = v
            self._later(VIEW_SAVE_DELAY)

    def initial_url(self):
        s = self.settings
        if not s.view_z:
            s.view_z, s.view_n, s.view_e = view.DEFAULT_ZOOM, s.home_n, s.home_e
            self._persist()
        return self._url()

    def set_home(self, n, e):
        s = self.settings
        s.home_n, s.home_e = int(n), int(e)
        self._persist()
        return {"home": [s.home_n, s.home_e]}

    def set_follow(self, on):
        if on and not self.settings.player_id:
            return {"error": i18n.t("Enter a nickname first")}
        self.settings.follow = bool(on)
        self._persist()
        return {"url": self._url()}

    def set_site(self, site):
        if site not in mapurl.SITES:
            return {"error": i18n.t("Unknown map site")}
        self.settings.site = site
        self._persist()
        return {"url": self._url(), "site": site}
