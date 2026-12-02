# Calculator data: recipes from the local game reference in the shape the calculator page reads, and a
# snapshot of the player (skill levels, tools on the belt) for the "do I meet the requirements" check.
# A recipe is exported with all its outcomes: an output that is a container with an outcome list is
# unfolded into the actual items with their expected quantity per craft, so by-products are visible.
# Shape of the data for the page (key = "kind:id", kind 0 - item, 1 - cargo; item and cargo ids overlap):
#   names:  key -> display name (translated if available); en: key -> English name when names is translated
#   rec:    list of recipes {id, st (station), tier (station tier), skill, lvl, tool: [tool type, level] or
#           None, in: [[key, qty]], out: {key: [expected qty per craft, is random (0/1), share of crafts
#           where the item drops]}}
#   by:     item key -> indexes into rec of the recipes that have it among their outcomes
#   gather: key -> [{resource, skill, lvl, tool, chance}] - which resource it is gathered from and what
#           that needs; chance is per one gathering action (0..1)
#   tier:   key -> tier of the item or cargo (integer from 1; no entry when the item has no tier)
#   tool_tier / tool_name: tool type -> {level as string: tier / name of the tool item} - for labels only
# Tool level and item tier are different numbers: requirements and the belt are compared by tool level;
# the tier is what is shown to the user.
import threading
from pathlib import Path

from minimap_lib import catalog, i18n, refwatch, uses, xprate


def _merge(variants, more):
    out = []
    for p0, got0 in variants:
        for p1, got1 in more:
            got = dict(got0)
            for key, qty in got1.items():
                got[key] = got.get(key, 0) + qty
            out.append((p0 * p1, got))
    return out


def _first(value, n=2):
    if isinstance(value, list) and value and isinstance(value[0], list) and len(value[0]) >= n:
        return value[0][:n]
    return None


def _tool(value, tool_types, tr):
    need = _first(value)
    if need and type(need[0]) is int and need[0] in tool_types and type(need[1]) is int:
        return [tr(tool_types[need[0]]), need[1]]
    return None


def _skill_lvl(r, skills, tr):
    skill_id, lvl = _first(r.get("level_requirements")) or (None, None)
    skill = skills.get(skill_id) if type(skill_id) is int else None
    return tr(skill) if skill else None, lvl if type(lvl) is int else None


def _tiers_of(rows):
    return {r.get("id"): r["tier"] for r in rows if type(r.get("tier")) is int and r["tier"] >= 1}


def _tool_marks(ref, tool_types, item_tiers, item_names, tr):
    path = ref / "tool_desc.json"
    try:
        seen = {}
        for t in uses.rows(path) if path.exists() else ():
            kind, level = t.get("tool_type"), t.get("level")
            if type(kind) is int and kind in tool_types and type(level) is int:
                seen.setdefault((tr(tool_types[kind]), level), set()).add(t.get("item_id"))
        tiers_out, names_out = {}, {}
        for (name, level), ids in seen.items():
            tiers = {item_tiers.get(i) for i in ids}
            if len(tiers) == 1 and None not in tiers:
                tiers_out.setdefault(name, {})[str(level)] = next(iter(tiers))
            if len(ids) == 1 and item_names.get(next(iter(ids))):
                names_out.setdefault(name, {})[str(level)] = tr(item_names[next(iter(ids))])
    except (OSError, ValueError, AttributeError, TypeError):
        return {}, {}
    return tiers_out, names_out


# Reference -> the data described at the top of the module. Runs with the cyclic garbage collector
# paused: the build creates hundreds of thousands of acyclic dicts and lists, and the collector only
# wastes time walking them (measured).
def build(ref_dir, ru=None):
    with uses.gc_paused():
        return _build(Path(ref_dir), ru)


def _table(path):
    return uses.rows(path) if path.exists() else None


def _build(ref, ru):
    ru = catalog.ru_or_empty(ref, ru)
    item_path, cargo_path = ref / "item_desc.json", ref / "cargo_desc.json"
    item_rows = _table(item_path)
    items = uses.names_of(item_rows or ())
    cargo_rows = _table(cargo_path)
    cargo = uses.names_of(cargo_rows or ())
    skills, buildings = uses.names(ref / "skill_desc.json"), uses.names(ref / "building_type_desc.json")
    resources, tool_types = uses.names(ref / "resource_desc.json"), uses.names(ref / "tool_type_desc.json")
    item_tiers = _tiers_of(item_rows if item_rows is not None else uses.rows(item_path))
    tiers = (item_tiers, _tiers_of(cargo_rows if cargo_rows is not None else uses.rows(cargo_path)))
    info = uses.info_of(item_rows) if item_rows is not None else uses.item_info(ref)
    try:
        lists = uses.item_lists(ref)
    except (OSError, ValueError, AttributeError, TypeError, IndexError, KeyError):
        lists = {}
    names, en, tier = {}, {}, {}

    def tr(name):
        return ru.get(name) or name

    def known(k):
        return (items if k[0] == 0 else cargo).get(k[1])

    def key(kind, id_):
        k = f"{kind}:{id_}"
        if k not in names:
            e = known((kind, id_)) or k
            names[k] = tr(e)
            if names[k] != e:
                en[k] = e
            t = tiers[0 if kind == 0 else 1].get(id_)
            if t:
                tier[k] = t
        return k

    rec, by = [], {}
    for r in uses.rows(ref / "crafting_recipe_desc.json"):
        variants = [(1.0, {})]
        for s in map(uses.stack, r.get("crafted_item_stacks") or []):
            if s:
                variants = _merge(variants, uses.unfold(*s, lists, info))
        keys = {k for _, got in variants for k in got if known(k)}
        if not keys:
            continue
        out = {}
        for k in sorted(keys):
            exp = sum(p * got.get(k, 0) for p, got in variants)
            amounts = {got.get(k, 0) for p, got in variants if p > 0}
            shown = sum(p for p, got in variants if got.get(k, 0) > 0)
            out[key(*k)] = [round(exp, 4), 1 if len(amounts) > 1 else 0, round(shown, 4)]
        seen = {}
        for s in map(uses.stack, r.get("consumed_item_stacks") or []):
            if s:
                seen.setdefault((s[0], s[1]), s[2])
        skill, lvl = _skill_lvl(r, skills, tr)
        bld = r.get("building_requirement")
        bld = bld[1] if isinstance(bld, list) and len(bld) > 1 and isinstance(bld[1], dict) else {}
        st = buildings.get(bld.get("building_type"))
        tool = _tool(r.get("tool_requirements"), tool_types, tr)
        n = len(rec)
        rec.append(
            {
                "id": r.get("id"),
                "st": tr(st) if st else None,
                "tier": bld.get("tier") if st else None,
                "skill": skill,
                "lvl": lvl,
                "tool": tool,
                "in": [[key(k, i), q] for (k, i), q in seen.items()],
                "out": out,
            }
        )
        for k in out:
            by.setdefault(k, []).append(n)

    gather = {}
    ext = ref / "extraction_recipe_desc.json"
    for r in uses.rows(ext) if ext.exists() else ():
        res = resources.get(r.get("resource_id"))
        if res is None:
            continue
        skill, lvl = _skill_lvl(r, skills, tr)
        place = {
            "resource": tr(res),
            "skill": skill,
            "lvl": lvl,
            "tool": _tool(r.get("tool_requirements"), tool_types, tr),
        }
        chances = {}
        for part in r.get("extracted_item_stacks") or []:
            try:
                s, chance = uses.stack(part[0][1]), float(part[1])
            except (TypeError, ValueError, IndexError, KeyError):
                continue
            if not s or not chance > 0:
                continue
            share = {}
            for p, got in uses.unfold(*s, lists, info):
                for k, qty in got.items():
                    if qty > 0 and known(k):
                        share[k] = share.get(k, 0.0) + p
            # An item present in several stacks of one gathering recipe: the chances are not added (how
            # the game combines the stacks is not established), the larger one is taken.
            for k, p in share.items():
                chances[k] = max(chances.get(k, 0.0), min(1.0, chance * p))
        for k, chance in chances.items():
            chance = round(chance, 6) or 1e-06
            lst = gather.setdefault(key(*k), [])
            same = next((e for e in lst if all(e[f] == place[f] for f in place)), None)
            if same:
                same["chance"] = max(same["chance"], chance)
            else:
                lst.append(dict(place, chance=chance))
    tool_tier, tool_name = _tool_marks(ref, tool_types, item_tiers, items, tr)
    # Items of different rarity share one name; without a suffix two recipes for different items look
    # like duplicates. Items whose name occurs more than once get "name (rarity)".
    same = {}
    for k, n in names.items():
        if k.startswith("0:"):
            same.setdefault(n, []).append(k)
    for keys in same.values():
        if len(keys) < 2:
            continue
        for k in keys:
            eng = uses.RARITY.get(info.get(int(k[2:]), (0, 0))[1])
            if eng:
                if k in en:
                    en[k] = "%s (%s)" % (en[k], eng)
                names[k] = "%s (%s)" % (names[k], tr(eng))
    return {
        "names": names,
        "en": en,
        "rec": rec,
        "by": by,
        "gather": gather,
        "tier": tier,
        "tool_tier": tool_tier,
        "tool_name": tool_name,
    }


# Parsed reference files remembered by file fingerprint (mtime in ns, size): a file with the same
# fingerprint is not read again. Empty results and failures are not remembered. The returned object is
# shared between calls and must not be modified. No lock inside - the caller holds its own.
class FileMemo:
    def __init__(self):
        self._kept = {}

    def load(self, path, parse):
        try:
            st = path.stat()
        except OSError:
            return parse(path)
        stamp = (st.st_mtime_ns, st.st_size)
        hit = self._kept.get(path)
        if hit is None or hit[0] != stamp:
            got = parse(path)
            if not got:
                self._kept.pop(path, None)
                return got
            hit = self._kept[path] = (stamp, got)
        return hit[1]


def _tools_by_item(path):
    return {t.get("item_id"): t for t in uses.rows(path)} if path.exists() else None


def _belt_items(path):
    try:
        rows = uses.rows(path) if path.exists() else ()
        return (_tiers_of(rows), uses.names_of(rows)) if rows else None
    except (OSError, ValueError, AttributeError, TypeError, KeyError):
        return None


# Player snapshot for checking recipes: {levels: {skill name: level}, tools: {tool type: best tool level
# on the belt}, tool_tiers / tool_names: tier and name of that belt item, for labels}. Names are the same
# strings as in build(), so the page can match them. None instead of a part means "unknown" (no check is
# made), which is different from an empty dict ("has nothing").
def me(xp_by_skill, toolbelt_item_ids, ref_dir, ru=None, memo=None):
    ref = Path(ref_dir)
    load = memo.load if memo is not None else (lambda path, parse: parse(path))
    if ru is None:
        names = i18n.names_path(ref)
        ru = load(names, lambda _path: catalog.ru_or_empty(ref)) if names is not None else {}

    def tr(name):
        return ru.get(name) or name

    levels = None
    if xp_by_skill is not None:
        skills = load(ref / "skill_desc.json", uses.names)
        levels = {}
        for skill, xp in xp_by_skill.items():
            if type(skill) is int and skill in skills and type(xp) in (int, float) and xp >= 0:
                levels[tr(skills[skill])] = xprate.level_of(xp)[0]
    tools = tool_tiers = tool_names = None
    if toolbelt_item_ids is not None:
        tool_types = load(ref / "tool_type_desc.json", uses.names)
        by_item = load(ref / "tool_desc.json", _tools_by_item)
        tools = None if by_item is None else {}
        best = {}
        for item in toolbelt_item_ids if by_item is not None else ():
            t = by_item.get(item) if type(item) is int else None
            if t and t.get("tool_type") in tool_types and type(t.get("level")) is int:
                name = tr(tool_types[t["tool_type"]])
                if t["level"] > tools.get(name, 0):
                    best[name] = item
                tools[name] = max(tools.get(name, 0), t["level"])
        if tools is not None:
            item_tiers, item_names = (load(ref / "item_desc.json", _belt_items) if best else None) or ({}, {})
            tool_tiers = {name: item_tiers[item] for name, item in best.items() if item in item_tiers}
            tool_names = {name: tr(item_names[item]) for name, item in best.items() if item in item_names}
    return {"levels": levels, "tools": tools, "tool_tiers": tool_tiers, "tool_names": tool_names}


# In-memory calculator data: built on the first get(), rebuilt when the reference files change. If a
# rebuild fails the previous data stays (one log line); if the very first build fails the error is raised.
# rev is the build number; stale() tells that the next get() will rebuild.
class Cache:
    def __init__(self, ref_dir, ru=None, log=None, stamp=None):
        self._ref, self._ru, self._log = Path(ref_dir), ru, log
        self._stamp = stamp or refwatch.RefStamp(self._ref)
        self._lock = threading.Lock()
        self._data = None
        self._dirty = False
        self.rev = 0

    def _look(self):
        if self._stamp.changed():
            self._dirty = True
        return self._dirty

    def stale(self):
        with self._lock:
            return self._look()

    def get(self):
        with self._lock:
            if self._look() or self._data is None:
                self._dirty = False
                try:
                    self._data = build(self._ref, self._ru)
                    self.rev += 1
                except Exception as e:
                    if self._data is None:
                        raise
                    if self._log:
                        self._log(
                            f"calculator: reference not reloaded, keeping the previous data: {type(e).__name__}: {e}"
                        )
            return self._data
