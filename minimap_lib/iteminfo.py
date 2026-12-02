# Item facts for the price card: tier, rarity, volume, food effects, equipment stats, tool and weapon
# numbers, description - from the local game reference, no network. Built lazily on first use.
# Items and cargo are told apart strictly by (kind, id): 0 - item, 1 - cargo.
import csv
import threading
from pathlib import Path

from minimap_lib import catalog, i18n
from minimap_lib.uses import _rows

RARITY = {1: "Common", 2: "Uncommon", 3: "Rare", 4: "Epic", 5: "Legendary", 6: "Mythic"}
MAX_STATS = 8


def num(v, digits=6):
    s = f"{float(v):,.{digits}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.replace(",", " ").replace(".", ",") if i18n.lang() == "ru" else s


def signed(v, digits=6):
    if v > 0:
        return "+" + num(v, digits)
    if v < 0:
        return "−" + num(-v, digits)
    return "0"


def duration(sec):
    sec = int(sec)
    if sec >= 3600:
        h, m = divmod(sec, 3600)
        m //= 60
        return i18n.t("{h} h {m} min", h=h, m=m) if m else i18n.t("{h} h", h=h)
    if sec >= 60:
        return i18n.t("{m} min", m=sec // 60)
    return i18n.t("{s} s", s=sec)


def _opt(path):
    return _rows(path) if Path(path).exists() else []


def _by(rows, key):
    return {r[key]: r for r in rows if key in r}


class ItemInfo:
    def __init__(self, ref_dir, ru=None, log=None):
        self._ref = Path(ref_dir)
        self._ru_arg = ru
        self._log = log
        self._lock = threading.RLock()
        self._data = None

    def info(self, kind, id_):
        data = self._get()
        if not data:
            return {"facts": [], "desc": None}
        ru = data["ru"]

        def tr(s):
            return ru.get(s) or s

        base = (data["items"] if kind == 0 else data["cargo"]).get(id_)
        facts = []
        desc = None
        if base:
            parts = []
            tier = base.get("tier")
            if isinstance(tier, (int, float)) and tier > 0:
                parts.append(i18n.t("T{n}@@tier", n=int(tier)))
            rar = base.get("rarity")
            rid = rar[0] if isinstance(rar, list) and rar else None
            if rid in RARITY:
                parts.append(tr(RARITY[rid]))
            vol = base.get("volume")
            if isinstance(vol, (int, float)) and vol > 0:
                parts.append(i18n.t("volume {v}", v=num(vol)))
            if parts:
                facts.append(" · ".join(parts))
            d = base.get("description")
            desc = tr(d) if d else None
        if kind == 0:
            facts += self._food(data, id_, tr)
            facts += self._equipment(data, id_, tr)
            facts += self._tool(data, id_, tr)
            facts += self._weapon(data, id_)
        return {"facts": facts, "desc": desc}

    @staticmethod
    def _food(data, id_, tr):
        f = data["food"].get(id_)
        if not f:
            return []
        parts = []
        hunger = f.get("hunger")
        if isinstance(hunger, (int, float)) and hunger != 0:
            parts.append(i18n.t("satiation {v}", v=num(hunger)))
        for key, label in (
            ("hp", i18n.t("health")),
            ("stamina", i18n.t("stamina")),
            ("teleportation_energy", i18n.t("teleportation energy")),
        ):
            v = f.get(key)
            if isinstance(v, (int, float)) and v != 0:
                parts.append(f"{label} {signed(v)}")
        out = [" · ".join(parts)] if parts else []
        effects = []
        for b in f.get("buffs") or []:
            try:
                buff = data["buffs"].get(b[0])
                if not buff or not buff.get("description"):
                    continue
                dur = b[1][1] if b[1][0] == 0 else buff.get("duration")
                effects.append(f"{tr(buff['description'])} {duration(dur)}")
            except (TypeError, IndexError, KeyError, ValueError):
                continue
        if effects:
            out.append(" · ".join(effects))
        return out

    @staticmethod
    def _equipment(data, id_, tr):
        e = data["equip"].get(id_)
        if not e:
            return []
        parts = []
        req = e.get("level_requirement")
        if isinstance(req, list) and len(req) > 1 and isinstance(req[1], dict) and "skill_id" in req[1]:
            skill = data["skills"].get(req[1]["skill_id"])
            if skill and skill.get("name"):
                lvl = num(req[1].get("level") or 0)
                parts.append(
                    i18n.t("requires: level {level}", level=lvl)
                    if skill["name"] == "ANY"
                    else i18n.t("requires: {skill} {level}", skill=tr(skill["name"]), level=lvl)
                )
        for st in (e.get("stats") or [])[:MAX_STATS]:
            try:
                stat = data["stats"].get(st[0][0])
                if not stat or not stat.get("name"):
                    continue
                name, val = tr(stat["name"]), st[1]
                parts.append(f"{name} {signed(val * 100, 1)} %" if st[2] else f"{name} {signed(val)}")
            except (TypeError, IndexError, KeyError, ValueError):
                continue
        return [" · ".join(parts)] if parts else []

    @staticmethod
    def _tool(data, id_, tr):
        t = data["tools"].get(id_)
        if not t:
            return []
        tt = data["tool_types"].get(t.get("tool_type"))
        if not tt or not tt.get("name"):
            return []
        return [
            i18n.t(
                "{name} · lvl {level} · power {power}",
                name=tr(tt["name"]),
                level=num(t.get("level") or 0),
                power=num(t.get("power") or 0),
            )
        ]

    @staticmethod
    def _weapon(data, id_):
        w = data["weapons"].get(id_)
        if not w or "min_damage" not in w or "max_damage" not in w:
            return []
        return [
            i18n.t(
                "damage {min}–{max} · cooldown {cd} s",
                min=num(w["min_damage"]),
                max=num(w["max_damage"]),
                cd=num(w.get("cooldown") or 0),
            )
        ]

    def _get(self):
        with self._lock:
            if self._data is None:
                try:
                    data = self._build()
                except OSError:
                    return None
                except (ValueError, csv.Error, AttributeError, TypeError, KeyError) as e:
                    data = dict.fromkeys(
                        (
                            "items",
                            "cargo",
                            "food",
                            "equip",
                            "tools",
                            "weapons",
                            "buffs",
                            "stats",
                            "tool_types",
                            "skills",
                            "ru",
                        ),
                        {},
                    )
                    if self._log:
                        self._log(
                            "item reference not parsed — stats and description in the card are empty: "
                            f"{type(e).__name__}: {e}"
                        )
                if data is None:
                    return None
                self._data = data
            return self._data

    def _ru(self):
        return catalog.ru_or_empty(self._ref, self._ru_arg)

    def _build(self):
        ref = self._ref
        if not (ref / "item_desc.json").exists() and not (ref / "cargo_desc.json").exists():
            return None
        return {
            "items": _by(_opt(ref / "item_desc.json"), "id"),
            "cargo": _by(_opt(ref / "cargo_desc.json"), "id"),
            "food": _by(_opt(ref / "food_desc.json"), "item_id"),
            "equip": _by(_opt(ref / "equipment_desc.json"), "item_id"),
            "tools": _by(_opt(ref / "tool_desc.json"), "item_id"),
            "weapons": _by(_opt(ref / "weapon_desc.json"), "item_id"),
            "buffs": _by(_opt(ref / "buff_desc.json"), "id"),
            "stats": _by(_opt(ref / "character_stat_desc.json"), "stat_type"),
            "tool_types": _by(_opt(ref / "tool_type_desc.json"), "id"),
            "skills": _by(_opt(ref / "skill_desc.json"), "id"),
            "ru": self._ru(),
        }
