# In-game names for the selected language: the translation file published by Clockwork Labs in their public
# repository (clockworklabs/BitCraftPublic, I18N/<lang>.csv) is downloaded to the user's own machine, into
# <reference>/i18n/<lang>.csv. The program does not ship these files: the game's license counts
# localization files as assets that must not be redistributed.
# A request goes out only when the user presses "Update names" or when the selected language has no file
# yet; there is no background polling (GitHub allows 60 anonymous API requests per hour).
# A new file replaces the old one only after it passed the checks; a failed download changes nothing.
# A file the program did not download itself (the user's own) is never replaced without replace_own=True.
import csv
import io
import json
import os
import re
import tempfile
import time
from pathlib import Path

from minimap_lib import gamedata, i18n, settings as cfg

REPO = "clockworklabs/BitCraftPublic"
PATH = "Assets/_Project/StaticAssets/_AddressedAssets/I18N/{lang}.csv"
COMMITS_URL = "https://api.github.com/repos/" + REPO + "/commits?path={path}&per_page=1"
RAW_URL = "https://raw.githubusercontent.com/" + REPO + "/{sha}/{path}"
# STATE_NAME: what was downloaded, per language: {lang: {sha, date, size, checked_at}}. The leading "_"
# keeps it out of the reference-change watcher. MIN_ROWS: a real file has over 23 000 rows; fewer than
# this is a truncated or wrong response. MAX_BYTES: cap on one response (the Russian file is about 3 MB).
STATE_NAME = "_names.json"
MIN_ROWS = 5000
MAX_BYTES = 16 * 1024 * 1024
_SHA = re.compile(r"[0-9a-f]{40}")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class NamesError(Exception):
    def __init__(self, text, missing=False):
        super().__init__(text)
        self.missing = missing


def _lang(lang):
    if not isinstance(lang, str) or lang == i18n.DEFAULT or lang not in i18n.LANGS:
        raise ValueError(f"no names file for language {lang!r}")
    return lang


def _file(ref_dir, lang):
    return Path(ref_dir) / "i18n" / f"{lang}.csv"


def _read_state(ref_dir):
    try:
        st = json.loads((Path(ref_dir) / "i18n" / STATE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return st if isinstance(st, dict) else {}


def _entry(ref_dir, lang):
    e = _read_state(ref_dir).get(lang)
    if not isinstance(e, dict) or not isinstance(e.get("sha"), str) or not _SHA.fullmatch(e["sha"]):
        return None
    try:
        size = _file(ref_dir, lang).stat().st_size
    except OSError:
        return None
    return e if type(e.get("size")) is int and e["size"] == size else None


def _date(e):
    d = e.get("date") if e else None
    return d if isinstance(d, str) and _DATE.fullmatch(d) else None


# What is on disk for the language: "file" - a names file exists; "ours" - the program downloaded it and it
# has not been changed since (same size); "date" - the date of that version in the studio's repository.
def status(ref_dir, lang):
    lang = _lang(lang)
    e = _entry(ref_dir, lang)
    return {"file": _file(ref_dir, lang).is_file(), "ours": e is not None, "date": _date(e)}


def _latest(path, get):
    try:
        data = json.loads(get(COMMITS_URL.format(path=path), limit=MAX_BYTES))
    except Exception as e:
        raise NamesError(f"names: commit list: {type(e).__name__}: {e}") from e
    if isinstance(data, list) and not data:
        raise NamesError(f"names: no such file in {REPO}: {path}", missing=True)
    try:
        sha, date = data[0]["sha"], data[0]["commit"]["committer"]["date"][:10]
    except (TypeError, KeyError, IndexError) as e:
        raise NamesError("names: unexpected commit list") from e
    if not isinstance(sha, str) or not _SHA.fullmatch(sha) or not _DATE.fullmatch(date):
        raise NamesError("names: no commit sha or date in the answer")
    return sha, date


def _check(body):
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as e:
        raise NamesError("names: the file is not UTF-8") from e
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        head = next(reader, ())
        if "source" not in head or "translation" not in head:
            raise NamesError("names: no source/translation columns")
        n = sum(1 for _ in reader)
    except csv.Error as e:
        raise NamesError(f"names: not a csv file: {e}") from e
    if n < MIN_ROWS:
        raise NamesError(f"names: only {n} rows")


def _write(path, body, replace=os.replace):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(body)
            fh.flush()
            os.fsync(fh.fileno())
        replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# One check-and-download pass. Returns {"result", "date"}: "same" - the downloaded version is the latest;
# "updated" - a new file is in place; "own" - the file on disk is not ours and replace_own is False (nothing
# is downloaded, "date" is the date of the studio's latest version). Raises NamesError on any failure.
def update(ref_dir, lang, replace_own=False, get=gamedata.http_get, now=time.time):
    lang = _lang(lang)
    path, target = PATH.format(lang=lang), _file(ref_dir, lang)
    sha, date = _latest(path, get)
    mine = _entry(ref_dir, lang)
    if target.is_file() and mine is None and not replace_own:
        return {"result": "own", "date": date}
    if mine is not None and mine["sha"] == sha:
        return {"result": "same", "date": _date(mine) or date}
    try:
        body = get(RAW_URL.format(sha=sha, path=path), limit=MAX_BYTES)
    except Exception as e:
        raise NamesError(f"names: download: {type(e).__name__}: {e}", missing=getattr(e, "code", None) == 404) from e
    _check(body)
    try:
        _write(target, body)
        st = _read_state(ref_dir)
        st[lang] = {"sha": sha, "date": date, "size": len(body), "checked_at": now()}
        cfg.save_json(target.parent / STATE_NAME, st)
    except OSError as e:
        raise NamesError(f"names: write: {type(e).__name__}: {e}") from e
    return {"result": "updated", "date": date}
