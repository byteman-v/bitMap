# Part of the minimap Api (a mixin): map and search - the map URL, the current selection, catalog search,
# region, saved view, follow mode and the choice of map site.
from minimap_lib import catalog, i18n, mapurl, uses, view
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

    def _url(self):
        s = self.settings
        v = (s.view_z, s.view_n, s.view_e) if s.view_z else None
        kind, id_ = s.last_kind or None, s.last_id if s.last_kind else None
        if kind == "grp":
            g = self._group()
            kind, id_ = ("res", g.ids) if g and g.ids else (None, None)
        return mapurl.map_url(kind, id_, s.region, s.player_id, s.follow, view=v, site=s.site)

    def _track(self):
        s = self.settings
        if s.last_kind == "grp":
            g = self._group()
            want = [("res", i) for i in (g.ids if g else ())]
        elif s.last_kind in ("res", "mob"):
            want = [(s.last_kind, s.last_id)]
        else:
            return []
        by = {(e.kind, e.id): e for e in self._catalog}
        return [
            {"kind": k, "id": i, "name": by[(k, i)].name_en, "tier": by[(k, i)].tier} for k, i in want if (k, i) in by
        ]

    def _label(self):
        s = self.settings
        if s.last_kind == "grp":
            g = self._group()
            return g.label if g and g.ids else ""
        for e in self._catalog:
            if e.kind == s.last_kind and e.id == s.last_id:
                return e.label()
        return ""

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
                {"kind": e.kind, "id": e.id, "label": e.label() + " · " + gives}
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
        s = self.settings
        if kind is None:
            s.last_kind, s.last_id = "", 0
        else:
            s.last_kind, s.last_id = kind, int(id)
        self._persist()
        return {"url": self._url(), "track": self._track()}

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
