# "What can be made from this item" for the price card: a reverse index over crafting recipes, plus what
# an item is made from and where it is gathered. Built once from the local game reference on first use.
# A recipe stack is [id, quantity, [kind, ...], ...]; kind 0 - item, 1 - cargo. Item and cargo ids
# overlap, so everything is keyed by (kind, id).
import contextlib
import csv
import gc
import json
import threading
from pathlib import Path

from minimap_lib import catalog

RARITY = {1: "Common", 2: "Uncommon", 3: "Rare", 4: "Epic", 5: "Legendary", 6: "Mythic"}
# Safety cap on rows sent to the page. The recipe tree (0.3.0) gets full lists and hides the rest behind its own
# "more" row; the largest list in the reference on 12.12 is 461 uses (container outcomes included).
SHOWN = 1000


@contextlib.contextmanager
def _gc_paused():
    was = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if was:
            gc.enable()


def _rows(path):
    with open(path, encoding="utf-8") as f:
        rows = json.load(f).get("rows")
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _names(path):
    if not Path(path).exists():
        return {}
    return names_of(_rows(path))


def names_of(rows):
    return {r["id"]: str(r["name"]) for r in rows if "id" in r and r.get("name")}


def _stack(s):
    try:
        return (int(s[2][0]), int(s[0]), int(s[1]))
    except (TypeError, ValueError, IndexError, KeyError):
        return None


rows, names, stack = _rows, _names, _stack
gc_paused = _gc_paused

UNFOLD_DEPTH = 3

# Kind of a gathering place (a row of resource_desc) for icons: 0 - item, 1 - cargo, 2 - place. Its ids overlap
# with item and cargo ids, so it is a kind of its own.
PLACE = 2
# The one rule "a gathering place has a picture" for the whole module: its icon_asset_name is a string under
# GeneratedIcons/. Measured on 13.12 (knowledge/tools-and-data.md): 803 names under GeneratedIcons/ (served by the
# same rule as item icons), 91 under Resources/, 30 empty; the checked Resources/SchoolOfMuckfin was found neither
# in the studio repository nor on bitjita, so Resources/ names are not asked at all (three wasted requests each).
# How to notice the fact is stale: files named Resources/... appear in the studio repository or on bitjita.
PICTURE_PREFIX = "GeneratedIcons/"


def place_picture(name):
    return name if isinstance(name, str) and name.startswith(PICTURE_PREFIX) else None


def item_info(ref):
    path = Path(ref) / "item_desc.json"
    if not path.exists():
        return {}
    return info_of(_rows(path))


def info_of(rows):
    info = {}
    for r in rows:
        rar = r.get("rarity")
        rar = rar[0] if isinstance(rar, list) and rar else 0
        info[r.get("id")] = (r.get("item_list_id") or 0, rar if isinstance(rar, int) else 0)
    return info


# Outcome lists: list id -> (sum of weights, [(weight, [stacks])]). An item that refers to such a list is
# a container: crafting or gathering it actually yields one of the weighted possibilities.
def item_lists(ref):
    path = Path(ref) / "item_list_desc.json"
    if not path.exists():
        return {}
    out = {}
    for r in _rows(path):
        poss = []
        for p in r.get("possibilities") or []:
            try:
                stacks = [st for st in map(_stack, p[1]) if st]
                poss.append((float(p[0]), stacks))
            except (IndexError, KeyError, TypeError, ValueError):
                continue
        total = sum(w for w, _ in poss)
        if total > 0:
            out[r.get("id")] = (total, poss)
    return out


# Stack -> [(probability, {(kind, id): qty})]. A container is replaced by its possible outcomes
# (probability = weight / total weight), nested containers too, down to UNFOLD_DEPTH; an ordinary stack
# is itself with probability 1.
def unfold(kind, id_, qty, lists, info, depth=0):
    lst = lists.get(info.get(id_, (0, 0))[0]) if kind == 0 else None
    if not lst or depth > UNFOLD_DEPTH:
        return [(1.0, {(kind, id_): qty})]
    total, poss = lst
    out = []
    for w, stacks in poss:
        combos = [(w / total, {})]
        for k, i, q in stacks:
            nxt = []
            for p0, got0 in combos:
                for p1, got1 in unfold(k, i, q * qty, lists, info, depth + 1):
                    got = dict(got0)
                    for kk, v in got1.items():
                        got[kk] = got.get(kk, 0) + v
                    nxt.append((p0 * p1, got))
            combos = nxt
        out.extend(combos)
    return out


# Resource id -> names of the items and cargo gathered from it (containers unfolded). Used by the map
# search: typing an item name also finds the resource nodes that yield it.
def drops(ref, ru=None):
    ref, ru = Path(ref), ru or {}
    ext = ref / "extraction_recipe_desc.json"
    if not ext.exists():
        return {}
    items, cargo = _names(ref / "item_desc.json"), _names(ref / "cargo_desc.json")
    info = item_info(ref)
    try:
        lists = item_lists(ref)
    except (OSError, ValueError, AttributeError, TypeError, IndexError, KeyError):
        lists = {}
    found = {}
    for r in _rows(ext):
        rid = r.get("resource_id")
        if type(rid) is not int:
            continue
        got = found.setdefault(rid, {})
        for part in r.get("extracted_item_stacks") or []:
            try:
                st = _stack(part[0][1])
            except (TypeError, IndexError, KeyError):
                continue
            if st is None:
                continue
            keys = [(st[0], st[1])]
            for _p, inner in unfold(*st, lists, info) if lists else ():
                keys += [k for k, qty in inner.items() if qty > 0]
            for k, i in keys:
                name = (items if k == 0 else cargo).get(i)
                if name:
                    got.setdefault(name, ru.get(name))
    return {rid: tuple(got.items()) for rid, got in found.items() if got}


# Lazy index with three maps keyed by (kind, id): recipes that consume the item, recipes that produce it,
# and gathering places. Missing files -> empty answers and a retry on the next call (the reference may
# still be arriving); unparsable files -> empty answers for good and one log line.
class UsesIndex:
    def __init__(self, ref_dir, ru=None, log=None):
        self._ref = Path(ref_dir)
        self._ru_arg = ru
        self._log = log
        self._lock = threading.RLock()
        self._index = None
        self._tables = None
        self._meta = None

    # Tile of the recipe tree: tier (None when the reference has none), rarity (0 - none), whether an icon name
    # exists, whether there is something to unfold to the left (recipes or gathering: "src") or to the right (it
    # is consumed somewhere: "use").
    def tile(self, kind, id_):
        tier, rarity, icon = self._meta_table().get((kind, id_), (None, 0, None))
        index, needs, extract = self._get()
        key = (kind, id_)
        return {
            "tier": tier,
            "rarity": rarity,
            "icon": icon is not None,
            "src": bool(needs.get(key) or extract.get(key)),
            "use": bool(index.get(key)),
        }

    def icon_name(self, kind, id_):
        # A place id must be a real int: True would find place 1, a list cannot be a key.
        if kind == PLACE and type(id_) is not int:
            return None
        return self._meta_table().get((kind, id_), (None, 0, None))[2]

    def _meta_table(self):
        with self._lock:
            if self._meta is not None:
                return self._meta
            meta = {}
            for kind, file in ((0, "item_desc.json"), (1, "cargo_desc.json"), (PLACE, "resource_desc.json")):
                path = self._ref / file
                try:
                    rows = _rows(path) if path.exists() else []
                except (OSError, ValueError, AttributeError, TypeError):
                    rows = []
                for r in rows:
                    # A gathering place: only a whole id and only the picture name (place_picture); tier and rarity
                    # are not shown on its tile.
                    if kind == PLACE:
                        if type(r.get("id")) is int:
                            meta[(PLACE, r["id"])] = (None, 0, place_picture(r.get("icon_asset_name")))
                        continue
                    # a list/object instead of the id - only this row is skipped
                    if isinstance(r.get("id"), (list, dict)):
                        continue
                    tier, rar, icon = r.get("tier"), r.get("rarity"), r.get("icon_asset_name")
                    rar = rar[0] if isinstance(rar, list) and rar else 0
                    meta[(kind, r.get("id"))] = (
                        tier if type(tier) is int and tier > 0 else None,
                        rar if type(rar) is int else 0,
                        icon if isinstance(icon, str) and icon.strip() else None,
                    )
                if kind == 1 and not meta:
                    return meta
            self._meta = meta
            return meta

    def name(self, kind, id_):
        try:
            items, cargo = self._names_tables()
        except (OSError, ValueError, AttributeError, TypeError):
            return None
        return (items if kind == 0 else cargo).get(id_)

    def _names_tables(self):
        with self._lock:
            if self._tables is not None:
                return self._tables
            tables = (_names(self._ref / "item_desc.json"), _names(self._ref / "cargo_desc.json"))
            if any(tables):
                self._tables = tables
            return tables

    def uses_with_more(self, kind, id_):
        full = self._get()[0].get((kind, id_), [])
        return full[:SHOWN], max(0, len(full) - SHOWN)

    def sources(self, kind, id_):
        _, needs, extract = self._get()
        full = needs.get((kind, id_), [])
        return full[:SHOWN], max(0, len(full) - SHOWN), extract.get((kind, id_), [])[:SHOWN]

    def _get(self):
        with self._lock:
            if self._index is None:
                try:
                    with _gc_paused():
                        self._index = self._build()
                except OSError:
                    return {}, {}, {}
                except (ValueError, csv.Error, AttributeError, TypeError) as e:
                    self._index = ({}, {}, {})
                    if self._log:
                        self._log(
                            "recipe reference not parsed — «can be made», «requires» and «gathered from» "
                            f"in the card are empty: {type(e).__name__}: {e}"
                        )
            return self._index

    def _ru(self):
        return catalog.ru_or_empty(self._ref, self._ru_arg)

    def _build(self):
        ref, ru = self._ref, self._ru()
        recipes = _rows(ref / "crafting_recipe_desc.json")
        items, cargo = self._names_tables()
        skills, buildings = _names(ref / "skill_desc.json"), _names(ref / "building_type_desc.json")

        def tr(name):
            return ru.get(name) or name

        def sort_key(e):
            return (e["level"] is None, e["level"] or 0, e["out"])

        item_info = self._item_info(ref)
        try:
            lists = self._lists(ref)
        except (OSError, ValueError, AttributeError, TypeError, IndexError, KeyError):
            lists = {}
        index, needs = {}, {}
        for r in recipes:
            out = next((s for s in map(_stack, r.get("crafted_item_stacks") or []) if s), None)
            if out is None:
                continue
            out_name = (items if out[0] == 0 else cargo).get(out[1])
            if out_name is None:
                continue
            rid = r.get("id") if type(r.get("id")) is int else None
            level = r.get("level_requirements")
            skill_id, lvl = None, None
            if isinstance(level, list) and level and isinstance(level[0], list) and len(level[0]) >= 2:
                skill_id, lvl = level[0][0], level[0][1]
            bld = r.get("building_requirement")
            bld = bld[1] if isinstance(bld, list) and len(bld) > 1 and isinstance(bld[1], dict) else {}
            station = buildings.get(bld.get("building_type"))
            skill = skills.get(skill_id)
            base = {
                "skill": tr(skill) if skill else None,
                "level": lvl if isinstance(lvl, int) else None,
                "station": tr(station) if station else None,
                "tier": bld.get("tier") if station else None,
            }
            seen = {}
            for s in map(_stack, r.get("consumed_item_stacks") or []):
                if s:
                    seen.setdefault((s[0], s[1]), s[2])
            inputs = []
            for (k, i), qty in seen.items():
                n = (items if k == 0 else cargo).get(i)
                inputs.append({"kind": k, "id": i, "name": tr(n) if n else None, "qty": qty})
            outcomes = self._outcomes(out, items, cargo, lists, item_info, tr, ru) or [
                (out[0], out[1], tr(out_name), out[2], None)
            ]
            for ok, oi, oname, oqty, chance in outcomes:
                entry = dict(base, out=oname, out_qty=oqty, need_qty=0, chance=chance, recipe=rid)
                for key, qty in seen.items():
                    index.setdefault(key, []).append(dict(entry, need_qty=qty, out_kind=ok, out_id=oi, inputs=inputs))
                needs.setdefault((ok, oi), []).append(
                    {
                        "out": oname,
                        "out_qty": oqty,
                        "skill": base["skill"],
                        "level": base["level"],
                        "station": base["station"],
                        "tier": base["tier"],
                        "inputs": inputs,
                        "chance": chance,
                        "recipe": rid,
                    }
                )
            if len(outcomes) > 1 or outcomes[0][:2] != (out[0], out[1]):
                needs.setdefault((out[0], out[1]), []).append(
                    {
                        "out": tr(out_name),
                        "out_qty": out[2],
                        "skill": base["skill"],
                        "level": base["level"],
                        "station": base["station"],
                        "tier": base["tier"],
                        "inputs": inputs,
                        "chance": None,
                        "recipe": rid,
                    }
                )
        for lst in list(index.values()) + list(needs.values()):
            lst.sort(key=sort_key)
        for lst in needs.values():
            for e in lst:
                del e["out"]
        try:
            extract = self._extract(ref, tr, skills, items, cargo, lists, item_info)
        except (OSError, ValueError, AttributeError, TypeError):
            extract = {}
        return index, needs, extract

    _item_info = staticmethod(item_info)
    _lists = staticmethod(item_lists)

    @staticmethod
    def _outcomes(out, items, cargo, lists, item_info, tr, ru):
        if out[0] != 0:
            return []
        list_id = item_info.get(out[1], (0, 0))[0]
        found = lists.get(list_id) if list_id else None
        if not found:
            return []
        total, poss = found
        res = []
        for weight, stacks in poss:
            for k, i, qty in stacks:
                name = (items if k == 0 else cargo).get(i)
                if name is None:
                    continue
                res.append((k, i, tr(name), qty * out[2], weight / total))
        ids = {}
        for r in res:
            ids.setdefault(r[2], set()).add((r[0], r[1]))
        for n, (k, i, name, qty, ch) in enumerate(res):
            if len(ids[name]) > 1 and k == 0:
                rar = item_info.get(i, (0, 0))[1]
                eng = RARITY.get(rar)
                if eng:
                    res[n] = (k, i, "%s (%s)" % (name, ru.get(eng) or eng), qty, ch)
        return res

    @staticmethod
    def _extract(ref, tr, skills, items=None, cargo=None, lists=None, item_info=None):
        items, cargo, lists, item_info = items or {}, cargo or {}, lists or {}, item_info or {}
        if not (ref / "extraction_recipe_desc.json").exists() or not (ref / "resource_desc.json").exists():
            return {}
        res_rows = _rows(ref / "resource_desc.json")
        resources = names_of(res_rows)
        # Places with a picture (place_picture) - the "icon" flag of a gathering record; res_id is the place's own id.
        pictured = {r["id"] for r in res_rows if type(r.get("id")) is int and place_picture(r.get("icon_asset_name"))}
        found = {}
        for r in _rows(ref / "extraction_recipe_desc.json"):
            res = resources.get(r.get("resource_id"))
            if res is None:
                continue
            rid = r.get("resource_id")
            rid = rid if type(rid) is int and rid > 0 else None
            level = r.get("level_requirements")
            skill_id, lvl = None, None
            if isinstance(level, list) and level and isinstance(level[0], list) and len(level[0]) >= 2:
                skill_id, lvl = level[0][0], level[0][1]
            skill = skills.get(skill_id)
            for part in r.get("extracted_item_stacks") or []:
                try:
                    st, chance = _stack(part[0][1]), float(part[1])
                except (TypeError, ValueError, IndexError, KeyError):
                    continue
                if st is None:
                    continue
                e = {
                    "resource": tr(res),
                    "skill": tr(skill) if skill else None,
                    "level": lvl if isinstance(lvl, int) else None,
                    "chance": chance,
                    "res_id": rid,
                    "icon": rid in pictured,
                }
                lst = found.setdefault((st[0], st[1]), [])
                if e not in lst:
                    lst.append(e)
                share = {}
                for p, got in unfold(*st, lists, item_info) if lists else ():
                    for key, qty in got.items():
                        if qty > 0 and key != (st[0], st[1]) and (items if key[0] == 0 else cargo).get(key[1]):
                            share[key] = share.get(key, 0.0) + p
                for key, p in share.items():
                    inner = dict(e, chance=min(1.0, round(chance * p, 6)))
                    lst = found.setdefault(key, [])
                    if inner not in lst:
                        lst.append(inner)
        for lst in found.values():
            lst.sort(key=lambda e: (e["level"] is None, e["level"] or 0, e["resource"]))
        return found
