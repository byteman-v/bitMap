# The player's own storages for the crafting calculator (0.3.0): how much of each item lies in the backpack,
# the settlement stash, the personal cache, on the player's transport and in the house cupboards - only in the
# region where the player is now. The calculator shows it as a hint next to the tree items; the calculation
# itself does not change.
# Source: the public mirror relay.bitcraftsync.app (no token, does not kick the player out of the game), one
# short connection on demand: greeting -> Subscribe (player's inventories, transport, house record) -> if the
# house is in the same region: Subscribe (house dimensions) -> Subscribe (buildings and inventories in them).
# The region is the "my region" setting of the minimap (calc_region); while it is not set - the region of the
# backpack record in the bitjita answer.
# In the v1 protocol a new Subscribe replaces the previous one and is answered with its own InitialSubscription.
# If the mirror fails, the fallback is the bitjita /api/players/{id}/inventories answer the calculator already
# has (calcme.MeSource): backpack, stash and cache of the player's region only - no house, no transport.
# No new requests to bitjita are made here.
import json
import re
import threading
import time
from pathlib import Path

from minimap_lib import calcdata, catalog, i18n, relay

STOCK_TTL = 180.0
REFRESH_GAP = 10.0
READ_TIMEOUT = 15.0
READ_TICK = 0.5
MAX_DIMS = 8
MAX_PLACES = 200
NAME_MAX = 60
LOG_MAX = 30
BACKPACK_INDEX = 0
BITJITA_BACKPACK = "Inventory"
BITJITA_STASH = "Settlement Stash"
BITJITA_CACHE = "Personal Cache"
_PID = re.compile(r"[0-9]{1,20}")


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _cut(text):
    return " ".join(str(text).split())[:NAME_MAX]


# One cell of a mirror inventory -> (key "kind:id", quantity) or None (empty or malformed). The kind comes from
# the item stack itself ([0|1, ...] - item or cargo); without it - by the cell number (>= cargo_index - cargo).
def cell(pocket, index, cargo_index):
    if not isinstance(pocket, list) or len(pocket) < 2:
        return None
    c = pocket[1]
    if not (
        isinstance(c, list) and len(c) == 2 and _int(c[0]) and c[0] == 0 and isinstance(c[1], list) and len(c[1]) >= 2
    ):
        return None
    st = c[1]
    iid, qty = st[0], st[1]
    if not (_int(iid) and iid >= 0 and _int(qty) and qty > 0):
        return None
    t = st[2] if len(st) > 2 else None
    if isinstance(t, list) and t and _int(t[0]) and t[0] in (0, 1):
        kind = t[0]
    else:
        kind = 1 if _int(cargo_index) and index >= cargo_index else 0
    return f"{kind}:{iid}", qty


def inventory_items(row):
    out = {}
    pockets = row.get("pockets") if isinstance(row, dict) else None
    if not isinstance(pockets, list):
        return out
    ci = row.get("cargo_index")
    for i, p in enumerate(pockets):
        got = cell(p, i, ci)
        if got:
            out[got[0]] = out.get(got[0], 0) + got[1]
    return out


def bitjita_items(inv):
    out = {}
    pockets = inv.get("pockets") if isinstance(inv, dict) else None
    for p in pockets if isinstance(pockets, list) else []:
        c = p.get("contents") if isinstance(p, dict) else None
        if not isinstance(c, dict):
            continue
        iid, kind, qty = c.get("itemId"), c.get("itemType"), c.get("quantity")
        if _int(iid) and iid >= 0 and _int(kind) and kind in (0, 1) and _int(qty) and qty > 0:
            key = f"{kind}:{iid}"
            out[key] = out.get(key, 0) + qty
    return out


def _id(v):
    if _int(v):
        return v
    if isinstance(v, str) and _PID.fullmatch(v):
        return int(v)
    return None


def region_of(invs):
    for inv in invs if isinstance(invs, list) else []:
        if isinstance(inv, dict) and inv.get("inventoryName") == BITJITA_BACKPACK and _int(inv.get("regionId")):
            return inv["regionId"]
    return None


def _stash_label(claim):
    claim = _cut(claim) if isinstance(claim, str) and claim.strip() else ""
    return i18n.t("Settlement stash ({claim})", claim=claim) if claim else i18n.t("Settlement stash")


# One rule for the inventory rows of the mirror, shared by relay_places and house_places: a row must be an object
# with an integer entity id; a repeated entity id is skipped; an empty inventory is skipped; a list/object instead
# of the owner number - only this row is skipped. The order is the caller's.
def _stores(rows):
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not _int(row.get("entity_id")) or row["entity_id"] in seen:
            continue
        seen.add(row["entity_id"])
        items = inventory_items(row)
        if items and not isinstance(row.get("owner_entity_id"), (list, dict)):
            yield row, items


# Mirror tables -> [(label, {key: qty})]. Classification by the row fields, not by the query that returned it:
# owner = player and index 0 - backpack (belt and wallet are skipped); owner is one of the player's deployables -
# transport (its nickname; the personal cache II is a deployable too - live read 12.12); player_owner = player -
# a self-owned inventory is labelled as the personal cache (bitjita showed one like that on 11.12; not seen in the
# mirror), otherwise the settlement stash. bitjita rows with the same entity id give the claim name.
def relay_places(tables, house, pid, invs=None, building_names=None, ru=None):
    pid = _id(pid)
    tables = tables if isinstance(tables, dict) else {}
    known = {_id(i.get("entityId")): i for i in (invs if isinstance(invs, list) else []) if isinstance(i, dict)}
    deploy = {}
    for d in tables.get("deployable_state_v2") or []:
        if isinstance(d, dict) and _int(d.get("entity_id")) and d.get("owner_id") == pid:
            nick = d.get("nickname")
            deploy[d["entity_id"]] = _cut(nick) if isinstance(nick, str) and nick.strip() else i18n.t("Transport")
    pack, own, moving = [], [], []
    for row, items in _stores(tables.get("inventory_state") or []):
        owner = row.get("owner_entity_id")
        if owner == pid:
            if row.get("inventory_index") == BACKPACK_INDEX:
                pack.append((i18n.t("Backpack"), items))
        elif owner in deploy:
            moving.append((deploy[owner], items))
        # Owner 0 with the player as player_owner is the bank of this region (measured 2026-12-12: an item put
        # into the bank appeared in that row). A stash is owned by its building, a personal cache by itself.
        elif row.get("player_owner_entity_id") == pid:
            if owner == 0:
                own.append((i18n.t("Bank"), items))
            elif owner == row["entity_id"]:
                own.append((i18n.t("Personal cache"), items))
            else:
                b = known.get(row["entity_id"]) or {}
                own.append((_stash_label(b.get("claimName")), items))
    return (pack + own + moving + house_places(house, building_names, ru))[:MAX_PLACES]


def house_places(house, building_names=None, ru=None):
    if not isinstance(house, dict):
        return []
    names, ru = building_names or {}, ru or {}
    # a building whose description id is a list/object is skipped (its storage gets the numbered label)
    kind = {
        b["entity_id"]: b.get("building_description_id")
        for b in house.get("building_state") or []
        if isinstance(b, dict)
        and _int(b.get("entity_id"))
        and not isinstance(b.get("building_description_id"), (list, dict))
    }
    out, n = [], 0
    rows = [r for r in house.get("inventory_state") or [] if isinstance(r, dict) and _int(r.get("entity_id"))]
    # the rows to show are picked by _stores - the same rule as in relay_places
    for row, items in _stores(
        sorted(rows, key=lambda r: (r.get("owner_entity_id") if _int(r.get("owner_entity_id")) else 0, r["entity_id"]))
    ):
        n += 1
        en = names.get(kind.get(row.get("owner_entity_id")))
        if isinstance(en, str) and en.strip():
            out.append((i18n.t("House: {name}", name=_cut(ru.get(en) or en)), items))
        else:
            out.append((i18n.t("House: storage {n}", n=n), items))
    return out


def bitjita_places(invs, region):
    out = []
    for inv in invs if isinstance(invs, list) else []:
        if not isinstance(inv, dict) or inv.get("regionId") != region or not _int(region):
            continue
        name = inv.get("inventoryName") if isinstance(inv.get("inventoryName"), str) else ""
        if name == BITJITA_BACKPACK:
            label = i18n.t("Backpack")
        elif name == BITJITA_STASH or inv.get("buildingName") == BITJITA_STASH:
            label = _stash_label(inv.get("claimName"))
        elif BITJITA_CACHE in name:
            label = _cut(name)
        # The bank as bitjita returns it (measured 2026-12-12): no inventory name, no building, owner "0",
        # the player as player owner.
        elif (
            not name
            and not inv.get("buildingName")
            and _id(inv.get("ownerEntityId")) == 0
            and _id(inv.get("playerOwnerEntityId"))
        ):
            label = i18n.t("Bank")
        else:
            continue
        items = bitjita_items(inv)
        if items:
            out.append((label, items))
    return out[:MAX_PLACES]


def by_item(places):
    acc = {}
    for label, items in places:
        for key, qty in items.items():
            m = acc.setdefault(key, {})
            m[label] = m.get(label, 0) + qty
    return {k: [[a, b] for a, b in sorted(m.items(), key=lambda x: -x[1])] for k, m in acc.items()}


def player_queries(pid):
    pid = pid if isinstance(pid, str) else ""
    if not _PID.fullmatch(pid):
        return None
    return [
        f"SELECT * FROM inventory_state WHERE owner_entity_id = {pid}",
        f"SELECT * FROM inventory_state WHERE player_owner_entity_id = {pid}",
        f"SELECT * FROM deployable_state_v2 WHERE owner_id = {pid}",
        "SELECT inventory_state.* FROM inventory_state JOIN deployable_state_v2 "
        f"ON inventory_state.owner_entity_id = deployable_state_v2.entity_id WHERE deployable_state_v2.owner_id = {pid}",
        f"SELECT * FROM player_housing_state WHERE entity_id = {pid}",
    ]


def dims_query(network):
    return f"SELECT * FROM dimension_description_state WHERE dimension_network_entity_id = {int(network)}"


def house_queries(dims):
    q = []
    for d in dims:
        d = int(d)
        q += [
            "SELECT building_state.* FROM building_state JOIN location_state "
            f"ON building_state.entity_id = location_state.entity_id WHERE location_state.dimension = {d}",
            "SELECT inventory_state.* FROM inventory_state JOIN location_state "
            f"ON inventory_state.owner_entity_id = location_state.entity_id WHERE location_state.dimension = {d}",
        ]
    return q


def _rows(msg):
    out = {}
    for t in relay._tables(msg):
        if not isinstance(t, dict) or not isinstance(t.get("table_name"), str):
            continue
        rows = out.setdefault(t["table_name"], [])
        for u in t.get("updates") if isinstance(t.get("updates"), list) else []:
            for s in u.get("inserts") if isinstance(u, dict) and isinstance(u.get("inserts"), list) else []:
                try:
                    r = json.loads(s) if isinstance(s, str) else s
                except ValueError:
                    continue
                if isinstance(r, dict):
                    rows.append(r)
    return out


class _Session:
    def __init__(self, conn, clock, deadline):
        self.conn, self.clock, self.deadline = conn, clock, deadline

    def _next(self):
        while True:
            left = self.deadline - self.clock()
            if left <= 0:
                raise TimeoutError("the mirror did not answer in time")
            text = self.conn.recv(min(READ_TICK, left))
            if text is None:
                continue
            try:
                return json.loads(text)
            except ValueError:
                continue

    def greet(self):
        self._next()

    # Sends one Subscribe and waits for its InitialSubscription (request_id must match when present);
    # updates of the previous subscription that arrive in between are skipped.
    def subscribe(self, rid, queries):
        self.conn.send_text(json.dumps({"Subscribe": {"request_id": rid, "query_strings": list(queries)}}))
        while True:
            msg = self._next()
            if not isinstance(msg, dict):
                continue
            if "SubscriptionError" in msg:
                raise ConnectionError("query refused: " + json.dumps(msg["SubscriptionError"])[:200])
            failed = relay.relay_failed(msg)
            if failed:
                raise ConnectionError("query refused: " + failed[:200])
            init = msg.get("InitialSubscription")
            if isinstance(init, dict) and init.get("request_id", rid) == rid:
                return _rows(msg)


def read_relay(pid, region, connect=None, clock=time.monotonic):
    ep, qs = relay.endpoint(region), player_queries(pid)
    if not ep or not qs:
        raise ValueError("no region or player id for the mirror")
    conn = (connect or relay.Conn)(*ep)
    try:
        s = _Session(conn, clock, clock() + READ_TIMEOUT)
        s.greet()
        tables = s.subscribe(1, qs)
        h = next((r for r in tables.get("player_housing_state") or [] if r.get("entity_id") == int(pid)), None)
        house = None
        if h and h.get("region_index") == region and _int(h.get("network_entity_id")):
            dims = s.subscribe(2, [dims_query(h["network_entity_id"])]).get("dimension_description_state") or []
            ids = sorted({d["dimension_id"] for d in dims if _int(d.get("dimension_id"))})[:MAX_DIMS]
            got = s.subscribe(3, house_queries(ids)) if ids else {}
            house = {
                "building_state": got.get("building_state") or [],
                "inventory_state": got.get("inventory_state") or [],
            }
        return tables, house
    finally:
        conn.close()


def _building_names(path):
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    rows = raw.get("rows") if isinstance(raw, dict) else raw
    return (
        {
            r["id"]: r["name"]
            for r in rows
            if isinstance(r, dict) and _int(r.get("id")) and isinstance(r.get("name"), str)
        }
        if isinstance(rows, list)
        else {}
    )


# The stock for the calculator page. get(refresh, fetch) never waits for the network: it returns what is known
# and, when due, starts one background read (one at a time). Auto reads at most once per STOCK_TTL; the manual
# refresh (⟳) at most once per REFRESH_GAP. base() is calcme.MeSource.stock_base: (player id, region,
# bitjita inventories, when they were received).
class StockSource:
    def __init__(
        self,
        ref_dir,
        player_id,
        base,
        connect=None,
        clock=time.monotonic,
        wall=time.time,
        log=None,
        spawn=None,
        region=None,
    ):
        self._ref, self._player_id, self._base = Path(ref_dir), player_id, base
        self._region, self._want = region, 0
        self._connect, self._clock, self._wall, self._log = connect, clock, wall, log
        self._spawn = spawn or (lambda fn: threading.Thread(target=fn, daemon=True).start())
        self._lock = threading.Lock()
        self._memo = calcdata.FileMemo()
        self._said = set()
        self._pid, self._data, self._tried_at, self._busy = None, None, None, False

    def _say(self, text):
        if self._log and text not in self._said and len(self._said) < LOG_MAX:
            self._said.add(text)
            self._log(text)

    def get(self, refresh=False, fetch=True):
        pid = self._player_id()
        if not isinstance(pid, str) or not _PID.fullmatch(pid):
            return None
        with self._lock:
            want = self._wanted()
            if pid != self._pid or want != self._want:
                self._pid, self._want, self._data, self._tried_at = pid, want, None, None
            now = self._clock()
            gap = REFRESH_GAP if refresh else STOCK_TTL
            start = fetch and not self._busy and (self._tried_at is None or now - self._tried_at >= gap)
            if start:
                self._busy, self._tried_at = True, now
        if start:
            try:
                self._spawn(lambda: self._work(pid))
            except Exception as e:
                with self._lock:
                    self._busy, self._tried_at = False, None
                self._say(f"stock: thread not started: {type(e).__name__}: {e}"[:300])
        with self._lock:
            items, at, src = self._data or (None, None, "")
            return {"items": items, "at": at, "from": src, "busy": self._busy}

    def _wanted(self):
        try:
            r = self._region() if self._region else 0
        except Exception:
            r = 0
        return r if _int(r) and r > 0 else 0

    def _names(self):
        names = self._memo.load(self._ref / "building_desc.json", _building_names)
        path = i18n.names_path(self._ref)
        ru = self._memo.load(path, lambda _p: catalog.ru_or_empty(self._ref)) if path is not None else {}
        return names, ru

    # The background read: mirror first; on its failure - the bitjita answer filtered to the player's region;
    # neither - the previous data stays (its time shows how old it is) and one line goes to the log.
    def _work(self, pid):
        try:
            got = None
            bpid, region, invs, invs_at = self._base()
            if bpid != pid:
                bpid, region, invs, invs_at = pid, None, None, None
            with self._lock:
                want = self._want
            region = want or region
            if region is None:
                self._say("stock: the player's region is not known yet (no inventories answer from bitjita)")
                with self._lock:
                    if self._pid == pid:
                        self._tried_at = None
            else:
                try:
                    tables, house = read_relay(pid, region, self._connect, self._clock)
                    names, ru = self._names()
                    got = (by_item(relay_places(tables, house, pid, invs, names, ru)), self._wall(), "relay")
                except Exception as e:
                    self._say(f"stock: mirror: {type(e).__name__}: {e}"[:300])
                    if invs is not None:
                        got = (by_item(bitjita_places(invs, region)), invs_at, "bitjita")
            if got is not None:
                # the answer is kept only if the player and "my region" it was read for are still the current
                # ones; otherwise it is dropped and the next get() starts a read for the new ones
                with self._lock:
                    if self._pid == pid and self._want == want:
                        self._data = got
            elif region is not None:
                self._say("stock: no data — no mirror and no bitjita inventories")
        except Exception as e:
            self._say(f"stock: {type(e).__name__}: {e}"[:300])
        finally:
            with self._lock:
                self._busy = False
