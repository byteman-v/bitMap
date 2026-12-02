# How the minimap starts the crafting calculator and hands it a request.
# The calculator is a separate process with its own window: the minimap's bridge accepts calls only from
# map-site pages, while the calculator shows its own local page. They talk through a file in the data
# folder: the minimap writes a request to data/minimap_calcreq_<computer>.json (atomically; a new request
# replaces the previous one) and starts the calculator if it is not running; the calculator takes the file
# at startup and then by polling about twice a second. One calculator instance is ensured by a mutex.
# Requests: {"show": true} - show the window; {"kind": 0|1, "id": N, "qty": Q} - new calculation (kind
# 0 - item, 1 - cargo); {"close": true} - the minimap is exiting, close too. The file also carries "at",
# the time of writing: a request older than REQUEST_TTL is ignored (left over from a failed start), and
# a "close" written before the calculator's own start is not meant for it.
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

from minimap_lib import i18n, settings as cfg, winctl

WINDOW_TITLE = "BitCraft — crafting calculator"
EXE_NAMES = frozenset({"python.exe", "pythonw.exe", Path(sys.executable).name.lower()})
MUTEX_NAME = "Local\\bitcraft-minimap-calc"
OPEN_MIN_GAP = 1.0
REQUEST_TTL = 60.0
ID_MAX = 999_999_999_999
QTY_MAX = 1_000_000
CLOSE = {"close": True}


def too_often():
    return i18n.t("Calculator: no more than once a second")


def request_path(settings_file):
    return cfg.sibling_path(settings_file, "calcreq")


def make_request(kind, id_, qty):
    if kind is None and id_ is None and type(qty) is int and qty == 1:
        return {"show": True}
    if (
        type(kind) is int
        and kind in (0, 1)
        and type(id_) is int
        and 1 <= id_ <= ID_MAX
        and type(qty) is int
        and 1 <= qty <= QTY_MAX
    ):
        return {"kind": kind, "id": id_, "qty": qty}
    return None


def write_request(path, req, wall=time.time, save=cfg.save_json):
    save(path, dict(req, at=wall()))


# Takes the request out of the file. The file is renamed first, then read and deleted: a new request
# written at that very moment lands in a fresh file and is not lost together with the old one.
def take_request(path, now=None, ttl=REQUEST_TTL, since=None):
    path = Path(path)
    taken = path.with_name(path.name + ".taken")
    try:
        os.replace(path, taken)
    except OSError:
        return None
    try:
        raw = _read(taken)
    finally:
        try:
            os.unlink(taken)
        except OSError:
            pass
    return _parse(raw, now, ttl, since)


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None


def _at(raw):
    at = raw.get("at") if isinstance(raw, dict) else None
    return at if type(at) in (int, float) and math.isfinite(at) else None


def _parse(raw, now=None, ttl=REQUEST_TTL, since=None):
    if not isinstance(raw, dict):
        return None
    now = time.time() if now is None else now
    at = _at(raw)
    if at is None or not 0 <= now - at <= ttl:
        return None
    if raw.get("close") is True:
        return dict(CLOSE) if since is None or at >= since else None
    if raw.get("show") is True:
        return {"show": True}
    req = make_request(raw.get("kind"), raw.get("id"), raw.get("qty"))
    return req if req and "kind" in req else None


def request_time(path):
    return _at(_read(path))


def pending_item(path, now=None, ttl=REQUEST_TTL):
    req = _parse(_read(path), now, ttl)
    return req is not None and "kind" in req


def is_running():
    return winctl.mutex_exists(MUTEX_NAME)


def launch(app_dir, cwd, popen=subprocess.Popen):
    exe = sys.executable
    try:
        pyw = Path(exe).with_name("pythonw.exe")
        if pyw.exists():
            exe = str(pyw)
    except Exception:
        pass
    return popen([exe, "-I", str(Path(app_dir) / "calc.pyw")], cwd=cwd)


# Minimap side. open(request): write the request file, then start the calculator unless its mutex exists
# (a running calculator picks the request up itself). A bare "show" does not overwrite a fresh item
# request that has not been taken yet. close(): leave a "close" request, only if the calculator is running.
class Opener:
    def __init__(
        self, request_file, app_dir, cwd, running=is_running, popen=subprocess.Popen, log=None, wall=time.time
    ):
        self.request_file, self.app_dir, self._cwd = Path(request_file), Path(app_dir), cwd
        self._running, self._popen, self._wall = running, popen, wall
        self._log = log or (lambda text: None)
        self._proc = None

    def _check_last_start(self):
        proc, self._proc = self._proc, None
        try:
            code = proc.poll() if proc is not None else None
        except Exception:
            return
        if code is None and proc is not None:
            self._proc = proc
        elif code:
            self._log(f"calculator exited on start, code {code}")

    def open(self, req):
        self._check_last_start()
        try:
            if not ("show" in req and pending_item(self.request_file, self._wall())):
                write_request(self.request_file, req, self._wall)
        except OSError as e:
            self._log(
                f"calculator: request not written ({self.request_file.name}): {type(e).__name__}: {e.strerror or ''}"
            )
            return {"error": i18n.t("The calculator did not open: the request was not written")}
        if self._running():
            return {"ok": True, "started": False}
        try:
            self._proc = launch(self.app_dir, self._cwd, self._popen)
        except Exception as e:
            try:
                os.unlink(self.request_file)
            except OSError:
                pass
            self._log(f"calculator did not start: {type(e).__name__}: {e}")
            return {"error": i18n.t("The calculator did not start")}
        return {"ok": True, "started": True}

    def close(self):
        try:
            if not self._running():
                return False
            write_request(self.request_file, CLOSE, self._wall)
            return True
        except Exception as e:
            self._log(
                f"calculator: close request not written ({self.request_file.name}): {type(e).__name__}: "
                f"{getattr(e, 'strerror', None) or e}"
            )
            return False
