# Daily update of the game reference: static game tables (items, recipes, resources...) published by the
# community on GitHub (repository BitCraftToolBox/BitCraft_GameData) are downloaded into data/reference.
# A new set replaces the old one only after every table passed the checks; a failed swap is rolled back.
import datetime
import json
import os
import re
import shutil
import tempfile
import time
import urllib.request
import zlib

TABLES = (
    "buff_desc",
    "building_type_desc",
    "cargo_desc",
    "character_stat_desc",
    "crafting_recipe_desc",
    "enemy_desc",
    "equipment_desc",
    "extraction_recipe_desc",
    "food_desc",
    "item_desc",
    "item_list_desc",
    "resource_desc",
    "skill_desc",
    "tool_desc",
    "tool_type_desc",
    "weapon_desc",
)
SOURCE = "BitCraftToolBox/BitCraft_GameData"
COMMIT_URL = "https://api.github.com/repos/BitCraftToolBox/BitCraft_GameData/commits/sats-json"
RAW_URL = "https://raw.githubusercontent.com/BitCraftToolBox/BitCraft_GameData/{sha}/static/{table}.json"
# STATE_NAME: small state file (commit sha, time of last check, time of last failure); the leading "_"
# keeps it out of the reference-change watcher. CHECK_EVERY: ask GitHub for a new commit once a day.
# RETRY_AFTER: after a failed update wait an hour. MAX_BYTES: cap on one response, raw and unpacked.
# PREV_DIR: copies of the replaced tables, used for rollback.
STATE_NAME = "_gamedata.json"
CHECK_EVERY = 86400
RETRY_AFTER = 3600
MAX_BYTES = 64 * 1024 * 1024
PREV_DIR = "_prev"
_SHA = re.compile(r"[0-9a-f]{40}")

# Top-level row fields the program actually reads, per table. An update is refused only if one of these
# fields disappears upstream; nested content is not covered. When code starts reading a new field or
# table, add it here.
READ_FIELDS = {
    "buff_desc": frozenset({"id", "description", "duration"}),
    "building_type_desc": frozenset({"id", "name"}),
    "cargo_desc": frozenset({"id", "name", "tier", "rarity", "description", "icon_asset_name"}),
    "character_stat_desc": frozenset({"stat_type", "name"}),
    "crafting_recipe_desc": frozenset(
        {
            "id",
            "crafted_item_stacks",
            "consumed_item_stacks",
            "level_requirements",
            "building_requirement",
            "tool_requirements",
        }
    ),
    "enemy_desc": frozenset({"enemy_type", "name", "tier", "tag"}),
    "equipment_desc": frozenset({"item_id", "level_requirement", "stats"}),
    "extraction_recipe_desc": frozenset(
        {"resource_id", "level_requirements", "extracted_item_stacks", "tool_requirements"}
    ),
    "food_desc": frozenset({"item_id", "hunger", "hp", "stamina", "teleportation_energy", "buffs"}),
    "item_desc": frozenset(
        {"id", "name", "tier", "rarity", "description", "item_list_id", "compendium_entry", "icon_asset_name"}
    ),
    "item_list_desc": frozenset({"id", "possibilities"}),
    "resource_desc": frozenset({"id", "name", "tier", "tag", "icon_asset_name"}),
    "skill_desc": frozenset({"id", "name"}),
    "tool_desc": frozenset({"item_id", "tool_type", "level", "power"}),
    "tool_type_desc": frozenset({"id", "name"}),
    "weapon_desc": frozenset({"item_id", "min_damage", "max_damage", "cooldown"}),
}


def http_get(url, timeout=30, limit=MAX_BYTES, opener=urllib.request.urlopen):
    req = urllib.request.Request(url, headers={"User-Agent": "bitcraft-minimap", "Accept-Encoding": "gzip"})
    with opener(req, timeout=timeout) as resp:
        raw = resp.read(limit + 1)
        if len(raw) > limit:
            raise ValueError(f"response is larger than {limit} bytes")
        if (resp.headers.get("Content-Encoding") or "").lower() == "gzip":
            d = zlib.decompressobj(16 + zlib.MAX_WBITS)
            raw = d.decompress(raw, limit + 1)
            if len(raw) > limit:
                raise ValueError(f"unpacked response is larger than {limit} bytes")
    return raw


def _read_state(ref_dir):
    try:
        with open(os.path.join(ref_dir, STATE_NAME), encoding="utf-8") as f:
            st = json.load(f)
        return st if isinstance(st, dict) else None
    except (OSError, ValueError):
        return None


def _write_state(ref_dir, state):
    tmp = os.path.join(ref_dir, "_gamedata.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, os.path.join(ref_dir, STATE_NAME))


# Is it time to check for an update. A timestamp from the future (clock was ahead, file came from another
# machine) counts as expired: the "0 <=" part keeps it from blocking checks until the clock catches up.
def due(ref_dir, now):
    st = _read_state(ref_dir)
    if st is None:
        return True
    try:
        failed = st.get("failed_at")
        if failed is not None and 0 <= now - float(failed) < RETRY_AFTER:
            return False
        if 0 <= now - float(st["checked_at"]) < CHECK_EVERY:
            return False
        return True
    except (KeyError, TypeError, ValueError, OverflowError):
        return True


def current_sha(ref_dir):
    sha = (_read_state(ref_dir) or {}).get("sha")
    return sha if isinstance(sha, str) else None


def _old_info(path):
    try:
        with open(path, encoding="utf-8") as f:
            rows = json.load(f)["rows"]
        first = frozenset(rows[0]) if rows and isinstance(rows[0], dict) else None
        return len(rows), first
    except (OSError, ValueError, KeyError, TypeError):
        return None, None


# Sanity checks of a downloaded table against our current file (old = row count and keys of its first
# row): it is a non-empty list of objects; no field the program reads (READ_FIELDS) has vanished - for a
# table not in READ_FIELDS, no field at all; the table has not shrunk to less than half. New extra fields
# are fine. Key fields differ between tables, which is why field sets are compared, not a fixed key name.
def _check_rows(table, rows, old):
    old_n, old_keys = old
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{table}: not a non-empty list")
    if not all(isinstance(r, dict) for r in rows):
        raise ValueError(f"{table}: rows are not objects")
    lost = old_keys - frozenset(rows[0]) if old_keys is not None else frozenset()
    if table in READ_FIELDS:
        lost &= READ_FIELDS[table]
    if lost:
        raise ValueError(f"{table}: fields lost: {', '.join(map(str, sorted(lost)))}"[:300])
    if old_n is not None and len(rows) * 2 < old_n:
        raise ValueError(f"{table}: {len(rows)} rows instead of {old_n}")


def _mark_failed(ref_dir, now):
    st = _read_state(ref_dir) or {}
    st = {k: st[k] for k in ("sha", "checked_at") if k in st}
    st["failed_at"] = now()
    try:
        _write_state(ref_dir, st)
    except OSError:
        pass


# One update pass. Returns "same" (no new commit) or "updated"; raises on any failure after recording it.
# 1) remove leftovers of an interrupted download; 2) get the latest commit sha of the data branch;
# 3) download and check every table into temp files - our files are untouched so far; 4) copy the current
# tables to _prev; 5) replace them one by one; if a replace fails, restore the already replaced ones from
# _prev (or delete tables that did not exist before) so the set is never mixed; 6) write the new state.
def update(ref_dir, get=http_get, now=time.time, replace=os.replace):
    ref_dir = str(ref_dir)
    tmps = []
    for name in os.listdir(ref_dir) if os.path.isdir(ref_dir) else ():
        if name.startswith("_tmp_") and name.endswith(".part"):
            try:
                os.remove(os.path.join(ref_dir, name))
            except OSError:
                pass
    try:
        sha = json.loads(get(COMMIT_URL)).get("sha")
        if not isinstance(sha, str) or not _SHA.fullmatch(sha):
            raise ValueError("no commit sha in the response")
        st = _read_state(ref_dir) or {}
        if st.get("sha") == sha:
            _write_state(ref_dir, {"sha": sha, "checked_at": now()})
            return "same"
        fetched = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        ready = []
        for t in TABLES:
            rows = json.loads(get(RAW_URL.format(sha=sha, table=t)))
            target = os.path.join(ref_dir, t + ".json")
            _check_rows(t, rows, _old_info(target))
            wrapped = {
                "meta": {"table": t, "source": "BitCraft_GameData", "sha": sha, "fetched_at": fetched},
                "rows": rows,
            }
            fd, tmp = tempfile.mkstemp(prefix="_tmp_", suffix=".part", dir=ref_dir)
            tmps.append(tmp)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(wrapped, f, ensure_ascii=False)
            ready.append((t, tmp, target))
        prev = os.path.join(ref_dir, PREV_DIR)
        os.makedirs(prev, exist_ok=True)
        had = set()
        for t, tmp, target in ready:
            if os.path.exists(target):
                shutil.copy2(target, os.path.join(prev, t + ".json"))
                had.add(t)
        done = []
        try:
            for t, tmp, target in ready:
                replace(tmp, target)
                tmps.remove(tmp)
                done.append((t, target))
        except BaseException:
            for t, target in done:
                try:
                    if t in had:
                        shutil.copy2(os.path.join(prev, t + ".json"), target)
                    else:
                        os.remove(target)
                except OSError:
                    pass
            raise
        _write_state(ref_dir, {"sha": sha, "checked_at": now()})
        return "updated"
    except BaseException:
        for tmp in tmps:
            try:
                os.remove(tmp)
            except OSError:
                pass
        _mark_failed(ref_dir, now)
        raise
