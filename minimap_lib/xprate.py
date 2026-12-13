# XP meter for the header: gains computed from experience snapshots of the live mirror, xp per hour,
# level and time to the next level.
# Input is Relay.xp(): (gen, {skill: total xp} or None). gen counts connections: after a reconnect the
# first snapshot is only a new baseline, so a jump between connections is not counted as a gain.
import csv
import json
import threading
import time
from collections import deque
from pathlib import Path

from minimap_lib import catalog, i18n, settings
from minimap_lib.levels import LEVEL_XP

# SHOW_FOR: the meter stays visible this long after the last gain. WINDOW: the rate uses gains of the
# last 3 minutes (was 10: pauses dragged the rate down and it reacted slowly). MIN_ELAPSED: the divisor is never less than a minute, so the very first gain does not
# produce a huge rate. XP_LOG_MAX: when the xp log grows past this, its older half is dropped.
SHOW_FOR = 30.0
WINDOW = 180.0
XP_LOG_MAX = 300 * 1024
MIN_ELAPSED = 60.0


def level_of(xp):
    level = 1
    for i, need in enumerate(LEVEL_XP):
        if xp < need:
            break
        level = i + 1
    if level >= len(LEVEL_XP):
        return level, None
    return level, LEVEL_XP[level] - xp


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


def xp_log_path(settings_path):
    p = Path(settings_path)
    return p.with_name(p.stem.replace("minimap_", "minimap_xp_", 1) + ".log")


def write_xp_log(path, text, cap=XP_LOG_MAX):
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > cap:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines(True)
            path.write_text("".join(lines[len(lines) // 2 :]), encoding="utf-8")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text.rstrip() + "\n")
    except OSError:
        pass


def skill_names(root):
    try:
        rows = json.loads((settings.data_dir(root) / "reference" / "skill_desc.json").read_text(encoding="utf-8"))[
            "rows"
        ]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    try:
        ru = catalog.read_ru(settings.data_dir(root) / "reference")
    except (OSError, ValueError, KeyError, csv.Error, catalog.RuUnreadable):
        ru = {}
    out = {}
    if not isinstance(rows, list):
        return out
    for r in rows:
        if isinstance(r, dict) and type(r.get("id")) is int and isinstance(r.get("name"), str) and r["name"]:
            out[r["id"]] = ru.get(r["name"], r["name"])
    return out


class XpMeter:
    def __init__(self, names=None):
        self._names = names or {}
        self._gen = None
        self._last = {}
        self._gains = {}
        self._recent = None
        self._lock = threading.Lock()

    def name(self, skill):
        return self._names.get(skill) or i18n.t("skill {id}", id=skill)

    def total(self, skill):
        with self._lock:
            return self._last.get(skill)

    def feed(self, gen, stacks, now):
        with self._lock:
            return self._feed(gen, stacks, now)

    def _feed(self, gen, stacks, now):
        if stacks is None:
            return []
        if gen != self._gen:
            self._gen = gen
            self._last = dict(stacks)
            return []
        out = []
        for skill, xp in stacks.items():
            old = self._last.get(skill)
            if old is not None and xp > old:
                out.append((skill, xp - old))
                self._gains.setdefault(skill, deque()).append((now, xp - old))
                self._recent = (skill, xp - old, now)
            self._last[skill] = xp
        return out

    def status(self, now):
        with self._lock:
            return self._status(now)

    # Rate = xp gained in the window / time since the first gain in the window, per hour. The first gain
    # only starts the clock (n gains span n-1 intervals), so its xp is left out of the sum - unless it is
    # the only gain, where it is used as the estimate instead of showing 0.
    def _status(self, now):
        if self._recent is None or now - self._recent[2] > SHOW_FOR:
            return None
        skill, gain, _ = self._recent
        q = self._gains[skill]
        while q and now - q[0][0] > WINDOW:
            q.popleft()
        per_hour = 0
        if q:
            elapsed = max(now - q[0][0], MIN_ELAPSED)
            got = sum(g for _, g in q) if len(q) == 1 else sum(g for _, g in list(q)[1:])
            per_hour = int(round(got / elapsed * 3600))
        level, to_next = level_of(self._last.get(skill, 0))
        eta = round(to_next / per_hour * 3600) if to_next is not None and per_hour > 0 else None
        return {
            "skill": skill,
            "name": self.name(skill),
            "gain": gain,
            "per_hour": per_hour,
            "level": level,
            "to_next": to_next,
            "eta_s": eta,
        }
