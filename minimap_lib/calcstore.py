# Calculator storage: the working calculation, the list of saved ones and the window place, in
# data/minimap_calc_<computer>.json next to the minimap settings file.
# State: {"work": the calculation on screen or None, "saved": [up to KEEP saved calculations]}, plus the
# optional fields of the Info tab and the Notes text ("notes", up to NOTES_MAX characters; see _info, _notes).
# The state is written by the page, i.e. it is untrusted input: everything goes through clean() (shape
# and size caps), the rest is dropped. Window place is written by the program only.
# A calculation: {id, v: 2, name, item: key, qty, open: [keys expanded on screen], rec: {tree path
# "a>b>c": chosen recipe index, or -1 for "gather / take as is"}, plus: [tree paths marked for the total],
# done: [crossed-out keys], ts: time of the last edit}. A key is "kind:id" as in calcdata.
# Three file conditions are kept apart: missing (first run, empty state); broken (empty state, and the
# file is first copied aside as <name>.bad-YYYYMMDD-HHMMSS); present but unreadable right now (busy):
# nothing is written or copied until it has been read, so unread calculations are never overwritten.
import copy
import json
import math
import os
import re
import threading
import time
from pathlib import Path

from minimap_lib import i18n, settings as cfg

# Caps for what the page may store. KEEP - saved calculations (the page uses the same number);
# NAME_MAX - name length; LIST_MAX - expanded / crossed-out items and chosen recipes per calculation;
# PLUS_MAX and PLUS_TEXT_MAX - marked tree paths per calculation, by count and by total characters (the
# heaviest real calculation measured was just under the text cap); PATH_MAX - length of one tree path;
# TEXT_MAX - the whole state from the page; BAD_KEEP - copies of a broken file that are kept.
KEEP = 5
NAME_MAX = 60
LIST_MAX = 2000
PLUS_MAX = 5000
PATH_MAX = 600
PLUS_TEXT_MAX = 650_000
REC_TEXT_MAX = 40_000
TEXT_MAX = 5_000_000
QTY_MAX = 1_000_000
WIN_MAX = 1_000_000
INFO_Q_MAX = 80
# NOTES_MAX - characters in the Notes tab (one dense A4 page); the page uses the same number (calc.js).
NOTES_MAX = 3000
ID_MAX = 999_999_999_999
BAD_KEEP = 3


def default_name():
    return i18n.t("Calculation")


def bad_page():
    return i18n.t("State not saved: invalid data from the page")


def unread():
    return i18n.t("State not saved: earlier calculations were not read (the file is busy)")


_KEY = re.compile(r"[01]:[0-9]{1,12}")
_PATH = re.compile(r"[01]:[0-9]{1,12}(?:>[01]:[0-9]{1,12})*")
_ID = re.compile(r"[a-z0-9]{1,24}")
_CTRL = re.compile(r"[\x00-\x1f\x7f]+")
_NOTES_JUNK = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\ud800-\udfff]+")


def store_path(settings_file):
    return cfg.sibling_path(settings_file, "calc")


def is_key(value):
    return isinstance(value, str) and bool(_KEY.fullmatch(value))


def _keys(value, limit):
    seen = dict.fromkeys(k for k in value if is_key(k)) if isinstance(value, list) else {}
    out = list(seen)
    return out[:limit], len(out) > limit


def _calc(raw):
    if not isinstance(raw, dict):
        return None, True
    id_, item, qty = raw.get("id"), raw.get("item"), raw.get("qty")
    if not (isinstance(id_, str) and _ID.fullmatch(id_) and is_key(item) and type(qty) is int and 1 <= qty <= QTY_MAX):
        return None, True
    name = _CTRL.sub(" ", raw["name"]).strip()[:NAME_MAX] if isinstance(raw.get("name"), str) else ""
    opened, cut1 = _keys(raw.get("open"), LIST_MAX)
    done, cut2 = _keys(raw.get("done"), LIST_MAX)
    rec_raw = raw.get("rec") if isinstance(raw.get("rec"), dict) else {}
    rec, rec_size = {}, 0
    cut3 = any(isinstance(k, str) and len(k) > PATH_MAX for k in rec_raw)
    for k, v in rec_raw.items():
        if not (isinstance(k, str) and len(k) <= PATH_MAX and _PATH.fullmatch(k) and type(v) is int and -1 <= v < 1000):
            continue
        if ">" not in k and k != item:
            continue
        if len(rec) >= LIST_MAX or rec_size + len(k) > REC_TEXT_MAX:
            cut3 = True
            break
        rec[k] = v
        rec_size += len(k)
    plus_raw = raw.get("plus") if isinstance(raw.get("plus"), list) else []
    plus, size = [], 0
    cut4 = any(isinstance(p, str) and len(p) > PATH_MAX for p in plus_raw)
    for p in dict.fromkeys(p for p in plus_raw if isinstance(p, str) and len(p) <= PATH_MAX and _PATH.fullmatch(p)):
        if len(plus) >= PLUS_MAX or size + len(p) > PLUS_TEXT_MAX:
            cut4 = True
            break
        plus.append(p)
        size += len(p)
    ts = raw.get("ts")
    ts = int(ts) if type(ts) in (int, float) and math.isfinite(ts) and 0 <= ts < 1e15 else 0
    return (
        {
            "id": id_,
            "v": 2,
            "name": name or default_name(),
            "item": item,
            "qty": qty,
            "open": opened,
            "rec": rec,
            "plus": plus,
            "done": done,
            "ts": ts,
        },
        cut1 or cut2 or cut3 or cut4,
    )


def _newest(items):
    cut, by_id = len(items) > KEEP * 20, {}
    for item in items[: KEEP * 20]:
        c, c_cut = _calc(item)
        cut = cut or c_cut
        if c is not None and (c["id"] not in by_id or by_id[c["id"]]["ts"] <= c["ts"]):
            cut = cut or c["id"] in by_id
            by_id[c["id"]] = c
    return sorted(by_id.values(), key=lambda c: -c["ts"]), cut


# The Info tab of the window: "info" - the last item shown {"kind": 0|1, "id"}, "info_q" / "info_tier" - the
# search query and tier, "tab" - the open tab: 1 Info, 2 Notes. Only valid non-default values are kept, so a
# state without them (and every file written before 0.2.0) keeps its old shape.
def _info(raw):
    out = {}
    item = raw.get("info")
    if (
        isinstance(item, dict)
        and type(item.get("kind")) is int
        and item["kind"] in (0, 1)
        and type(item.get("id")) is int
        and 1 <= item["id"] <= ID_MAX
    ):
        out["info"] = {"kind": item["kind"], "id": item["id"]}
    q = raw.get("info_q")
    if isinstance(q, str) and q:
        out["info_q"] = _CTRL.sub(" ", q)[:INFO_Q_MAX]
    tier = raw.get("info_tier")
    if type(tier) is int and 1 <= tier <= 10:
        out["info_tier"] = tier
    if type(raw.get("tab")) is int and raw["tab"] in (1, 2):
        out["tab"] = raw["tab"]
    return out


# The Notes tab: "notes" - one plain-text sheet, not tied to any calculation. Line breaks become "\n";
# tabs and "\n" stay, other control characters and lone surrogates (half of a UTF-16 pair - they would
# break the UTF-8 write of the whole file) are dropped; longer than NOTES_MAX is cut. Empty is not stored.
def _notes(raw):
    text = raw.get("notes")
    if not isinstance(text, str):
        return None, False
    text = _NOTES_JUNK.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    return text[:NOTES_MAX] or None, len(text) > NOTES_MAX


def clean(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get("saved"), list):
        return None, True
    saved, cut = _newest(raw["saved"])
    work, work_cut = (None, False) if raw.get("work") is None else _calc(raw["work"])
    notes, notes_cut = _notes(raw)
    out = dict({"work": work, "saved": saved[:KEEP]}, **_info(raw))
    if notes is not None:
        out["notes"] = notes
    return out, cut or work_cut or notes_cut or len(saved) > KEEP


def from_old(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get("list"), list) or "saved" in raw:
        return None
    calcs, _ = _newest(raw["list"])
    cur = raw.get("cur")
    work = next((c for c in calcs if c["id"] == cur), None)
    return {"work": work, "saved": [c for c in calcs if c is not work][:KEEP]}


def clean_win(raw):
    if not isinstance(raw, dict):
        return None
    vals = [raw.get(k) for k in ("x", "y", "w", "h")]
    if any(type(v) is not int or abs(v) > WIN_MAX for v in vals) or vals[2] <= 0 or vals[3] <= 0:
        return None
    return dict(zip(("x", "y", "w", "h"), vals))


class Store:
    def __init__(self, path, log=None, now=time.localtime):
        self._path, self._log, self._now = Path(path), log or (lambda text: None), now
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._state, self._win = {"work": None, "saved": []}, None
        self.dirty = False
        self._unread = False
        self._unread_said = False
        self._blind = False
        self._write_error = None
        self._load()

    def _load(self):
        self._unread = False
        try:
            text = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return
        except OSError as e:
            self._unread = True
            if not self._unread_said:
                self._unread_said = True
                self._log(f"calculator state not read ({self._path.name}): {type(e).__name__}: {e.strerror or ''}")
            return
        except UnicodeDecodeError:
            text = ""
        try:
            raw = json.loads(text)
        except (ValueError, RecursionError):
            raw = None
        state = clean(raw)[0] or from_old(raw)
        if state is None:
            self._log(
                f"calculator state: file {self._path.name} is broken — starting with an empty list{self._keep_bad()}"
            )
            return
        self._state, self._win = state, clean_win(raw.get("place"))

    # Copies a broken state file aside before the first save overwrites it; returns a suffix for the log
    # line. No copy for an empty file, and none if any existing copy already has the same bytes (so
    # identical copies do not push out older ones). The copy is written to a temp name and renamed, so an
    # interrupted write leaves no truncated copy. Only the BAD_KEEP newest copies are kept; only regular
    # files matching the copy name pattern next to the state file are ever deleted.
    def _keep_bad(self):
        try:
            data = self._path.read_bytes()
            if not data:
                return ""
            mark = re.compile(re.escape(self._path.name) + r"\.bad-[0-9]{8}-[0-9]{6}")
            copies = sorted(p for p in self._path.parent.iterdir() if mark.fullmatch(p.name) and p.is_file())
        except OSError as e:
            return f"; copy not saved: {type(e).__name__}: {e.strerror or ''}"
        for old in copies:
            try:
                if old.read_bytes() == data:
                    return f"; a copy already exists — {old.name}"
            except OSError:
                pass
        copy_ = self._path.with_name(self._path.name + time.strftime(".bad-%Y%m%d-%H%M%S", self._now()))
        tmp = copy_.with_name(copy_.name + ".tmp")
        try:
            tmp.write_bytes(data)
            os.replace(tmp, copy_)
        except OSError as e:
            try:
                tmp.unlink()
            except OSError:
                pass
            return f"; copy not saved: {type(e).__name__}: {e.strerror or ''}"
        for old in [c for c in copies if c != copy_][: -(BAD_KEEP - 1)]:
            try:
                old.unlink()
            except OSError:
                pass
        return f"; copy — {copy_.name}"

    def _readable(self):
        if self._unread:
            win = self._win
            self._load()
            if not self._unread and win is not None:
                self._win = win
        return not self._unread

    def page(self):
        with self._lock:
            self._blind = not self._readable()
            return None if self._blind else copy.deepcopy(self._state)

    def set_page(self, text):
        if not isinstance(text, str):
            return {"error": bad_page()}
        if len(text) > TEXT_MAX:
            return {"error": i18n.t("State not saved: the calculations are too large")}
        try:
            raw = json.loads(text)
        except (ValueError, RecursionError):
            return {"error": bad_page()}
        state, cut = clean(raw)
        if state is None:
            return {"error": bad_page()}
        with self._lock:
            # A page that was answered None has not seen the earlier calculations: its state would wipe
            # them even if the file has become readable since. Accept only after it got the real state.
            if self._blind or not self._readable():
                return {"error": unread()}
            if state != self._state:
                self._state, self.dirty = state, True
        return {"ok": True, "cut": True} if cut else {"ok": True}

    def win(self):
        with self._lock:
            return dict(self._win) if self._win else None

    def set_win(self, x, y, w, h):
        win = clean_win({"x": x, "y": y, "w": w, "h": h})
        if win is None:
            return
        with self._lock:
            if win != self._win:
                self._win, self.dirty = win, True

    def write_error(self):
        with self._lock:
            return self._write_error

    # Writes the file if something changed. Saves are strictly serialised (three threads call this) and
    # the snapshot is taken under the write lock, so the latest state is what ends up on disk. On failure
    # the state stays "dirty" for the next save and the reason is kept for the page (write_error).
    def save(self):
        with self._write_lock:
            with self._lock:
                if not self.dirty:
                    return True
                if not self._readable():
                    return False
                data = dict(copy.deepcopy(self._state), place=dict(self._win) if self._win else None)
                self.dirty = False
            try:
                cfg.save_json(self._path, data)
                with self._lock:
                    self._write_error = None
                return True
            except (OSError, UnicodeError) as e:
                why = getattr(e, "strerror", None) or ""
                with self._lock:
                    self.dirty = True
                    self._write_error = why or type(e).__name__
                self._log(f"calculator state not saved ({self._path.name}): {type(e).__name__}: {why}")
                return False
