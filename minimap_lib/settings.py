# Minimap settings: the Settings record, loading with validation, atomic saving, and keeping the window
# on screen. The calculator (a separate process) reads the same file.
import dataclasses
import json
import math
import os
import platform
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from minimap_lib import i18n, mapurl, view

MIN_W, MIN_H = 320, 240
NEUTRAL_REGION = next(iter(mapurl.REGIONS))
HOME_MAX = 1_000_000
_MARKETS = re.compile(r"(?:[0-9]{1,3}(?:,[0-9]{1,3})*)?")
MARKETS_LEN = 64
LAST_KINDS = ("", "res", "mob", "grp")
SELECTION_MAX = 20
QUERY_LEN = 64
_SEL_ITEM = re.compile(r"(res|mob|grp):([0-9]{1,10})")


def parse_selection(text: str):
    if not text:
        return []
    out = []
    for part in text.split(","):
        m = _SEL_ITEM.fullmatch(part)
        if not m:
            return None
        item = (m.group(1), int(m.group(2)))
        if item in out or (item[0] == "grp" and item[1] != 1):
            return None
        out.append(item)
    return out if len(out) <= SELECTION_MAX else None


def selection_text(items) -> str:
    return ",".join(f"{k}:{i}" for k, i in items)


@dataclass
class Settings:
    x: int = 60
    y: int = 60
    width: int = 384
    height: int = 316
    alpha: int = 100
    region: int = NEUTRAL_REGION
    nick: str = ""
    player_id: str = ""
    follow: bool = True
    last_kind: str = ""
    last_id: int = 0
    selection: str = ""
    search_query: str = ""
    view_z: float = 0.0
    view_n: int = 0
    view_e: int = 0
    search_tier: int = 0
    item_tier: int = 0
    site: str = "bitjita"
    bcm_layers: str = ""
    bcm_base: str = ""
    bj_colors: str = ""
    # Empire territories on the map: one setting for both sites, off by default; it wins over the site's own
    # layer panel (bitjita category "territory", bitcraftmap layer "Territories").
    show_empires: bool = False
    auto_hide: bool = True
    game_anchor: bool = False
    game_dx: int = 0
    game_dy: int = 0
    home_n: int = view.DEFAULT_CENTER[0]
    home_e: int = view.DEFAULT_CENTER[1]
    my_markets: str = ""
    calc_hide_unpack: bool = True
    # Info tab, recipe tree, right side ("used to make"): order of the recipes - "orders" (market orders, the
    # default), "name" or "level" (skill level); and whether recipes the player can do by level go first.
    calc_uses_order: str = "orders"
    calc_mine_first: bool = True
    # The player's region for the calculator's own-storage icons (0.3.0): the game mirror of this region is read.
    # 0 - not set yet: the minimap writes the region where it first sees the character; then only the menu changes it.
    calc_region: int = 0
    lang: str = i18n.DEFAULT
    # Collapsed groups of the settings menu (names from MENU_GROUPS, in that order); empty - all groups are open.
    # Kept by the app, not in the page's localStorage: the page is a third-party site and there are two of them.
    menu_closed: list = dataclasses.field(default_factory=list)


MENU_GROUPS = ("player", "map", "window", "calc")
USES_ORDERS = ("orders", "name", "level")


def menu_groups(value) -> list:
    if not isinstance(value, list):
        return []
    return [g for g in MENU_GROUPS if g in value]


def market_ids(text) -> tuple:
    if not isinstance(text, str) or len(text) > MARKETS_LEN or not _MARKETS.fullmatch(text):
        return ()
    want = {int(x) for x in text.split(",") if x}
    return tuple(r for r in mapurl.REGIONS if r in want)


def markets_text(ids) -> str:
    want = set(ids)
    return ",".join(str(r) for r in mapurl.REGIONS if r in want)


def reset_defaults() -> Settings:
    return Settings()


def data_root(app: Path) -> Path:
    return Path(app)


def data_dir(root: Path) -> Path:
    return Path(root) / "data"


# The settings file carries the computer name: data/minimap_<computer>.json. The program folder may be
# copied or synced between computers, while window position and size are per-machine, so each computer
# gets its own file in the data folder. Characters
# other than letters, digits, "_" and "-" in the name are replaced with "_". Sibling files (logs, calculator
# state) follow the same naming, see sibling_path.
def settings_path(root: Path) -> Path:
    node = re.sub(r"[^A-Za-z0-9_-]", "_", platform.node() or "local")
    return data_dir(root) / f"minimap_{node}.json"


# Loads settings; a missing or broken file gives defaults. Each value is kept only if its type matches the
# default's type exactly, then checked further: the file may have been edited by hand or damaged, and some
# values go straight into the map URL (view, selection kind, home point). JSON also lets NaN/Infinity
# through. Invalid values fall back to defaults one by one, the rest of the file is still used.
def load_settings(path: Path, strict: bool = False) -> Settings:
    defaults = Settings()
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return defaults
    except OSError:
        if strict:
            raise
        return defaults
    except ValueError:
        return defaults
    if not isinstance(raw, dict):
        return defaults
    kept = {}
    for f in dataclasses.fields(Settings):
        if f.name in raw and type(raw[f.name]) is type(getattr(defaults, f.name)):
            kept[f.name] = raw[f.name]
    if not math.isfinite(kept.get("view_z", 0.0)):
        del kept["view_z"]
    if kept.get("last_kind", "") not in LAST_KINDS:
        kept.pop("last_kind")
        kept.pop("last_id", None)
    if any(abs(kept.get(name, 0)) > HOME_MAX for name in ("home_n", "home_e")):
        kept.pop("home_n", None)
        kept.pop("home_e", None)
    elif ("home_n" in kept) != ("home_e" in kept):
        kept.pop("home_n", None)
        kept.pop("home_e", None)
    if kept.get("lang", i18n.DEFAULT) not in i18n.LANGS:
        del kept["lang"]
    if kept.get("calc_uses_order", "orders") not in USES_ORDERS:
        del kept["calc_uses_order"]
    if kept.get("calc_region", 0) and kept["calc_region"] not in mapurl.REGIONS:
        del kept["calc_region"]
    if "menu_closed" in kept:
        kept["menu_closed"] = menu_groups(kept["menu_closed"])
    if "selection" in kept and kept["selection"] and parse_selection(kept["selection"]) is None:
        del kept["selection"]
    if len(kept.get("search_query", "")) > QUERY_LEN:
        del kept["search_query"]
    if "my_markets" in kept and (len(kept["my_markets"]) > MARKETS_LEN or not _MARKETS.fullmatch(kept["my_markets"])):
        del kept["my_markets"]
    return Settings(**kept)


# The target file may be briefly held open by a file-sync tool or an antivirus: os.replace then fails with
# PermissionError, so it is retried 3 times, 0.1 s apart.
REPLACE_TRIES, REPLACE_PAUSE = 3, 0.1


def _replace(tmp, path, tries=REPLACE_TRIES, pause=REPLACE_PAUSE, sleep=time.sleep):
    for i in range(tries):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            sleep(pause)


# Atomic save: write a temp file next to the target, fsync it, then replace the target. After a power
# loss or a crash the file is either the old one or the new one, never empty or half-written.
def save_settings(path: Path, s: Settings, replace=_replace) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(dataclasses.asdict(s), fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save_json(path: Path, data, replace=_replace) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
            fh.flush()
            os.fsync(fh.fileno())
        replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def sibling_path(settings_file: Path, part: str, suffix: str = ".json") -> Path:
    p = Path(settings_file)
    return p.with_name(p.stem.replace("minimap_", f"minimap_{part}_", 1) + suffix)


DEFAULT_X, DEFAULT_Y = 60, 60


# Keeps the saved window reachable: if less than half of it is inside the virtual screen (all monitors
# together; left/top can be negative), it is moved to the default spot on the primary monitor.
def clamp_to_screen(s: Settings, screen_w: int, screen_h: int, left: int = 0, top: int = 0) -> Settings:
    w = max(MIN_W, min(s.width, screen_w))
    h = max(MIN_H, min(s.height, screen_h))
    right, bottom = left + screen_w, top + screen_h
    vis_w = max(0, min(s.x + w, right) - max(s.x, left))
    vis_h = max(0, min(s.y + h, bottom) - max(s.y, top))
    if vis_w * vis_h * 2 < w * h:
        return dataclasses.replace(s, x=DEFAULT_X, y=DEFAULT_Y, width=w, height=h)
    return dataclasses.replace(s, width=w, height=h)
