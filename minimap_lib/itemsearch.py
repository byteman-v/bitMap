# Item search for the info card: every item and cargo of the game reference, by English or translated
# name, with an optional tier filter. Pure functions; the index is built once per reference load.
from dataclasses import dataclass
from pathlib import Path

from minimap_lib import uses
from minimap_lib.catalog import _norm


@dataclass(frozen=True)
class ItemEntry:
    kind: str
    id: int
    name_en: str
    name_ru: str
    tier: int
    rarity: str
    compendium: bool

    def label(self) -> str:
        text = f"{self.name_ru} ({self.name_en})" if self.name_ru else self.name_en
        if self.rarity:
            text += f" ({self.rarity})"
        if self.tier > 0:
            text += f" · T{self.tier}"
        return text


def _rows(path):
    return uses._rows(path) if Path(path).exists() else []


def build(ref_dir, ru: dict) -> list[ItemEntry]:
    ref = Path(ref_dir)
    rows = [("item", r) for r in _rows(ref / "item_desc.json")] + [("cargo", r) for r in _rows(ref / "cargo_desc.json")]
    rows = [(k, r) for k, r in rows if isinstance(r.get("id"), int) and r.get("name")]

    def rarity(r):
        raw = r.get("rarity")
        return raw[0] if isinstance(raw, list) and raw else raw

    def tier_of(r):
        return r.get("tier") if isinstance(r.get("tier"), int) else 0

    def in_compendium(k, r):
        return k == "cargo" or bool(r.get("compendium_entry", True))

    real = {(k, str(r["name"]), rarity(r), tier_of(r)) for k, r in rows if in_compendium(k, r)}
    rows = [(k, r) for k, r in rows if in_compendium(k, r) or (k, str(r["name"]), rarity(r), tier_of(r)) not in real]
    kinds = {}
    for k, r in rows:
        kinds.setdefault((k, str(r["name"])), set()).add(rarity(r))
    out = []
    for k, r in rows:
        name = str(r["name"])
        rar = ""
        if len(kinds[(k, name)]) > 1:
            eng = uses.RARITY.get(rarity(r))
            rar = (ru.get(eng) or eng) if eng else ""
        tier = tier_of(r)
        out.append(ItemEntry(k, r["id"], name, ru.get(name, ""), tier, rar, in_compendium(k, r)))
    return out


def _rank(name: str, q: str) -> int:
    at = name.find(q)
    if at < 0:
        return 3
    if at == 0:
        return 0
    while at > 0:
        if not name[at - 1].isalnum():
            return 1
        at = name.find(q, at + 1)
    return 2


def search(index: list[ItemEntry], query: str, tier: int | None = None, limit: int = 15) -> list[ItemEntry]:
    q = _norm(str(query).strip())
    if not q:
        return []
    hits = []
    for e in index:
        if tier is not None and e.tier != tier:
            continue
        rank = min(_rank(_norm(e.name_ru), q), _rank(_norm(e.name_en), q))
        if rank < 3:
            hits.append((rank, not e.compendium, _norm(e.name_ru or e.name_en), e.tier, e.rarity, e.kind, e.id, e))
    hits.sort(key=lambda h: h[:7])
    return [h[7] for h in hits[:limit]]
