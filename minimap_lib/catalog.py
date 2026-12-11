# Search catalog of the map: resources and creatures from the game reference, with names in the selected
# language next to the English ones. Function and field names with "ru" date from the time when the only
# translation was Russian; they now mean "the selected language".
import csv
import functools
import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from minimap_lib import i18n, settings


@dataclass(frozen=True)
class Entry:
    kind: str
    id: int
    name_en: str
    name_ru: str | None
    tier: int | None
    tag: str | None
    dup: bool = False

    # Row text of the map search: "T2 | Name (English name) | tag". The tier goes first so it stays visible
    # when a long name is cut off in the narrow list.
    def label(self) -> str:
        text = f"{self.name_ru} ({self.name_en})" if self.name_ru else self.name_en
        if self.tier is not None and self.tier > 0:
            text = f"T{self.tier} | {text}"
        if self.kind == "mob":
            text += " | " + i18n.t("creature")
        elif self.tag:
            text += f" | {self.tag}"
        if self.dup:
            text += f" #{self.id}"
        return text


def load_ru(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        cols = {name: i for i, name in enumerate(next(reader, ()))}
        si, ti = cols.get("source"), cols.get("translation")
        need = sys.maxsize if si is None or ti is None else max(si, ti)
        for row in reader:
            if len(row) > need:
                src, tr = row[si], row[ti]
                if src and tr and src not in result:
                    result[src] = tr
    return result


class RuUnreadable(Exception):
    pass


# In-game names in the selected language: English name -> translation. English or no file -> empty dict
# (names stay English). A file that exists but cannot be read raises RuUnreadable.
def read_ru(ref_dir) -> dict[str, str]:
    path = i18n.names_path(ref_dir)
    if path is None:
        return {}
    try:
        return load_ru(path)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, csv.Error) as e:
        reason = e.strerror if isinstance(e, OSError) and e.strerror else str(e)
        raise RuUnreadable(f"translation i18n/{path.name} cannot be read: {type(e).__name__}: {reason}") from e


def ru_or_empty(ref_dir, ru_arg=None, log=None):
    if ru_arg is not None:
        return ru_arg
    try:
        return read_ru(ref_dir)
    except RuUnreadable as e:
        if log:
            log(str(e))
        return {}


def build_catalog(resources: list[dict], enemies: list[dict], ru: dict[str, str]) -> list[Entry]:
    counts = Counter(r["name"] for r in resources if r.get("name"))
    mob_counts = Counter(e["name"] for e in enemies if e.get("name"))
    out: list[Entry] = []
    for r in resources:
        name = r.get("name")
        if not name:
            continue
        out.append(Entry("res", r["id"], name, ru.get(name), r.get("tier"), r.get("tag"), dup=counts[name] > 1))
    for e in enemies:
        name = e.get("name")
        if not name:
            continue
        out.append(
            Entry("mob", e["enemy_type"], name, ru.get(name), e.get("tier"), e.get("tag"), dup=mob_counts[name] > 1)
        )
    return out


CATALOG_TABLES = ("resource_desc.json", "enemy_desc.json")


def load_catalog(root: Path, strict_ru: bool = False, log=None) -> list[Entry]:
    ref = settings.data_dir(root) / "reference"

    def rows(name):
        with open(ref / name, encoding="utf-8") as f:
            return json.load(f)["rows"]

    resources, enemies = (rows(name) for name in CATALOG_TABLES)
    return build_catalog(resources, enemies, read_ru(ref) if strict_ru else ru_or_empty(ref, log=log))


def _norm(s: str) -> str:
    return s.casefold().replace("ё", "е")


_norm_name = functools.lru_cache(maxsize=4096)(_norm)


def search(catalog: list[Entry], query: str, limit: int = 15, tier: int | None = None) -> list[Entry]:
    q = _norm(query.strip())
    if not q:
        return []
    hits = []
    for e in catalog:
        if tier is not None and e.tier != tier:
            continue
        ru = _norm_name(e.name_ru) if e.name_ru else ""
        en = _norm_name(e.name_en) if e.name_en else ""
        if q in ru or q in en:
            starts = ru.startswith(q) or en.startswith(q)
            no_tier = e.tier is None or e.tier <= 0
            hits.append((not starts, e.kind != "res", no_tier, 0 if no_tier else e.tier, e.label(), e))
    hits.sort(key=lambda h: h[:5])
    return [h[5] for h in hits[:limit]]


DROP_MIN = 3


def search_drops(
    catalog: list[Entry], drops: dict, query: str, limit: int = 15, tier: int | None = None, skip=()
) -> list[tuple[Entry, str]]:
    q = _norm(query.strip())
    if len(q) < DROP_MIN or limit <= 0 or not drops:
        return []
    skip = {(e.kind, e.id) for e in skip}
    hits = []
    for e in catalog:
        if e.kind != "res" or (e.kind, e.id) in skip or (tier is not None and e.tier != tier):
            continue
        gives = [ru or en for en, ru in drops.get(e.id, ()) if q in _norm_name(en) or (ru and q in _norm_name(ru))]
        if gives:
            no_tier = e.tier is None or e.tier <= 0
            names = ", ".join(gives[:2])
            text = (
                i18n.t("gives: {names} and {n} more", names=names, n=len(gives) - 2)
                if len(gives) > 2
                else i18n.t("gives: {names}", names=names)
            )
            hits.append((no_tier, 0 if no_tier else e.tier, e.label(), e, text))
    hits.sort(key=lambda h: h[:3])
    return [(h[3], h[4]) for h in hits[:limit]]


SAILING_TAG = "Sailing Cargo"
SAILING_SKILL = 21
# The "sailing cargo" group: one search result that selects all resources tagged Sailing Cargo at once.
# GROUP_WORDS is a UI string (comma-separated word stems, each language has its own) by which a query is
# recognised as this group. It is parsed at search time, because the language is chosen after import.
GROUP_WORDS = "sail,cargo,shipm,wreck,treasur,lost,sea find@@search words"
SAILING_LABEL = "Sailing cargo · {n} kind|Sailing cargo · {n} kinds"


@dataclass(frozen=True)
class Group:
    id: int
    ids: tuple
    label: str


def group_words() -> tuple:
    return tuple(w for w in (_norm(part.strip()) for part in i18n.t(GROUP_WORDS).split(",")) if w)


def group_matches(query: str) -> bool:
    q = _norm(query.strip())
    return bool(q) and any(w in q for w in group_words())


def load_sailing(ref_dir):
    ref = Path(ref_dir)
    try:
        with open(ref / "resource_desc.json", encoding="utf-8") as f:
            res = json.load(f)["rows"]
        with open(ref / "extraction_recipe_desc.json", encoding="utf-8") as f:
            ext = json.load(f)["rows"]
        cargo = {}
        for r in res:
            if isinstance(r, dict) and r.get("tag") == SAILING_TAG and type(r.get("id")) is int:
                name = r.get("name")
                if isinstance(name, str):
                    cargo[r["id"]] = name
        levels: dict[int, int] = {}
        for x in ext:
            if not isinstance(x, dict):
                continue
            rid = x.get("resource_id")
            if type(rid) is not int or rid not in cargo:
                continue
            reqs = x.get("level_requirements")
            for req in reqs if isinstance(reqs, (list, tuple)) else ():
                if isinstance(req, (list, tuple)) and len(req) == 2 and req[0] == SAILING_SKILL and type(req[1]) is int:
                    levels[rid] = min(req[1], levels.get(rid, req[1]))
        return sorted((lv, cargo[rid].startswith("Open"), rid) for rid, lv in levels.items())
    except Exception:
        return None


def sailing_group(ref_dir, cargo=None) -> "Group | None":
    if cargo is None:
        cargo = load_sailing(ref_dir)
    if not cargo:
        return None
    picked = [p for p in cargo if not p[1]]
    if not picked:
        return None
    kinds = len(picked)
    return Group(1, tuple(p[2] for p in picked), i18n.tn(kinds, SAILING_LABEL))
