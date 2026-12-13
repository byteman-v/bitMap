# Live player position (and skill xp) from relay.bitcraftsync.app, a public community-run mirror of game
# data (not run by the game's developer); no token is needed. Positions arrive about every 0.2 s while the
# player moves, together with the point they are walking to.
# Python holds the connection, not the page: requests to this domain from the window's embedded browser
# failed when measured (cause unknown), so the page reads the latest position through the bridge.
# Flow: connect -> wait for the server's greeting -> one Subscribe message with two SQL queries (the
# player's row in mobile_entity_state and in experience_state) -> an initial snapshot (rows as objects),
# then updates (rows as arrays in column order). Connected only while there is someone to follow.
import base64
import hashlib
import json
import math
import os
import re
import socket
import ssl
import struct
import threading
import time

from minimap_lib import version

HOST = "relay.bitcraftsync.app"
# WebSocket subprotocol requested from the mirror (SpacetimeDB, JSON text messages); the handshake is
# rejected if the server picks another one.
PROTOCOL = "v1.json.spacetimedb"
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
USER_AGENT = f"bitcraft-minimap/{version.VERSION} (read-only)"
# MAX_MESSAGE: a larger message is treated as a protocol error (our own rows are a few hundred bytes).
# RETRY..RETRY_MAX: pause after a failure, doubling from 5 s up to 120 s.
MAX_MESSAGE = 4 * 1024 * 1024
MAX_HEAD = 16384
CONNECT_TIMEOUT = 10.0
GREET_TIMEOUT = 15.0
READ_TICK = 0.5
RETRY, RETRY_MAX = 5.0, 120.0
IDLE_WAIT = 1.0
# TCP keepalive: while the player stands still the mirror sends nothing, and a connection dropped without
# FIN/RST looks the same as silence. The OS sends the probes; no ping frames are sent to the service.
KEEPALIVE_IDLE, KEEPALIVE_STEP = 60, 10
KEEPALIVE_COUNT = 10
# Column order of mobile_entity_state as observed: in updates a row is a bare array, so names are assigned
# by position.
COLS = (
    "entity_id",
    "chunk_index",
    "timestamp",
    "location_x",
    "location_z",
    "destination_x",
    "destination_z",
    "dimension",
)
_PID = re.compile(r"[0-9]{1,20}")


# Each game region has its own mirror endpoint: port 3000 + region number, database name idc-<region>.
def endpoint(region):
    if not isinstance(region, int) or isinstance(region, bool) or not 1 <= region <= 999:
        return None
    return HOST, 3000 + region, f"/v1/database/idc-{region}/subscribe?compression=None"


# The player id is pasted into the SQL text, so it must be ASCII digits only (_PID); otherwise None.
def query(pid):
    pid = pid if isinstance(pid, str) else ""
    return f"SELECT * FROM mobile_entity_state WHERE entity_id = {pid}" if _PID.fullmatch(pid) else None


def xp_query(pid):
    pid = pid if isinstance(pid, str) else ""
    return f"SELECT * FROM experience_state WHERE entity_id = {pid}" if _PID.fullmatch(pid) else None


def _list(v):
    return v if isinstance(v, list) else []


# Table updates from either message kind: InitialSubscription (the snapshot) or a committed
# TransactionUpdate. Anything of an unexpected shape yields an empty list - mirror data is not trusted.
def _tables(msg):
    if not isinstance(msg, dict):
        return []
    if isinstance(msg.get("InitialSubscription"), dict):
        du = msg["InitialSubscription"].get("database_update")
        return _list(du.get("tables")) if isinstance(du, dict) else []
    st = (msg.get("TransactionUpdate") or {}).get("status") if isinstance(msg.get("TransactionUpdate"), dict) else None
    com = st.get("Committed") if isinstance(st, dict) else None
    return _list(com.get("tables")) if isinstance(com, dict) else []


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    try:
        return math.isfinite(v)
    except OverflowError:
        return False


# Last inserted position row of a message. The mirror sends coordinates in thousandths of a game unit,
# hence / 1000. x, z - where the player is; dx, dz - where they are heading; dim - dimension; t - timestamp.
def relay_row(msg):
    out = None
    for t in _tables(msg):
        if not isinstance(t, dict) or t.get("table_name") != "mobile_entity_state":
            continue
        for u in _list(t.get("updates")):
            for s in _list(u.get("inserts")) if isinstance(u, dict) else []:
                try:
                    r = json.loads(s) if isinstance(s, str) else s
                except ValueError:
                    continue
                if isinstance(r, list):
                    row = dict(zip(COLS, r))
                elif isinstance(r, dict):
                    row = r
                else:
                    continue
                v = [row.get(k) for k in ("location_x", "location_z", "destination_x", "destination_z")]
                if not all(_num(a) for a in v):
                    continue
                dim, ts = row.get("dimension"), row.get("timestamp")
                out = {
                    "x": v[0] / 1000,
                    "z": v[1] / 1000,
                    "dx": v[2] / 1000,
                    "dz": v[3] / 1000,
                    "dim": dim if _num(dim) else None,
                    "t": ts if _num(ts) else None,
                }
    return out


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _stacks(v):
    if not isinstance(v, list) or not all(isinstance(p, list) and len(p) == 2 and _int(p[0]) and _int(p[1]) for p in v):
        return None
    return {p[0]: p[1] for p in v}


# Last inserted experience_state row -> {skill id: total xp}. The snapshot row is an object with
# experience_stacks; an update row is an array [entity_id, [[skill, xp], ...]]. The column index is not
# hard-coded: the first element that is a list of integer pairs is taken.
def relay_xp(msg):
    out = None
    for t in _tables(msg):
        if not isinstance(t, dict) or t.get("table_name") != "experience_state":
            continue
        for u in _list(t.get("updates")):
            for s in _list(u.get("inserts")) if isinstance(u, dict) else []:
                try:
                    r = json.loads(s) if isinstance(s, str) else s
                except ValueError:
                    continue
                if isinstance(r, dict):
                    st = _stacks(r.get("experience_stacks"))
                elif isinstance(r, list):
                    st = next(
                        (x for x in map(_stacks, filter(lambda c: isinstance(c, list), r)) if x is not None), None
                    )
                else:
                    continue
                if st is not None:
                    out = st
    return out


def relay_failed(msg):
    tu = msg.get("TransactionUpdate") if isinstance(msg, dict) else None
    st = tu.get("status") if isinstance(tu, dict) else None
    return str(st["Failed"]) if isinstance(st, dict) and st.get("Failed") is not None else ""


# Minimal WebSocket client (RFC 6455) on the standard library, so the program needs no extra packages:
# handshake, masked client frames, reassembly of fragmented messages, ping -> pong, close.


def accept_key(key):
    return base64.b64encode(hashlib.sha1((key + WS_GUID).encode("ascii")).digest()).decode("ascii")


def encode_frame(opcode, payload, mask=None):
    mask = mask if mask is not None else os.urandom(4)
    n = len(payload)
    head = bytes([0x80 | opcode])
    if n < 126:
        head += bytes([0x80 | n])
    elif n < 65536:
        head += bytes([0x80 | 126]) + struct.pack(">H", n)
    else:
        head += bytes([0x80 | 127]) + struct.pack(">Q", n)
    return head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload))


# Incremental frame parser: feed() bytes, next() returns (opcode, payload) of a complete message or None
# if more bytes are needed. Control frames (opcode >= 8) are returned at once; data frames are collected
# until FIN. Both a single frame and the assembled message are limited by max_message.
class FrameReader:
    def __init__(self, max_message=MAX_MESSAGE):
        self.buf = bytearray()
        self.max = max_message
        self._op, self._parts, self._size = None, [], 0

    def feed(self, data):
        self.buf += data

    def next(self):
        while True:
            b = self.buf
            if len(b) < 2:
                return None
            fin, op, masked, n, i = b[0] & 0x80, b[0] & 0x0F, b[1] & 0x80, b[1] & 0x7F, 2
            if n == 126:
                if len(b) < 4:
                    return None
                n, i = struct.unpack(">H", bytes(b[2:4]))[0], 4
            elif n == 127:
                if len(b) < 10:
                    return None
                n, i = struct.unpack(">Q", bytes(b[2:10]))[0], 10
            if n > self.max:
                raise ValueError("message too large")
            mk = None
            if masked:
                if len(b) < i + 4:
                    return None
                mk, i = bytes(b[i : i + 4]), i + 4
            if len(b) < i + n:
                return None
            payload = bytes(b[i : i + n])
            del self.buf[: i + n]
            if mk:
                payload = bytes(x ^ mk[j % 4] for j, x in enumerate(payload))
            if op >= 8:
                return op, payload
            if op != 0:
                self._op, self._parts, self._size = op, [], 0
            elif self._op is None:
                raise ValueError("continuation without a message start")
            self._parts.append(payload)
            self._size += len(payload)
            if self._size > self.max:
                raise ValueError("message too large")
            if fin:
                op0, data = self._op, b"".join(self._parts)
                self._op, self._parts, self._size = None, [], 0
                return op0, data


def check_handshake(head, key):
    lines = head.split("\r\n")
    if not re.match(r"HTTP/1\.1 101\b", lines[0]):
        raise ConnectionError("the mirror did not accept the connection: " + lines[0][:80])
    h = {}
    for line in lines[1:]:
        k, _, v = line.partition(":")
        h[k.strip().lower()] = v.strip()
    if h.get("sec-websocket-accept") != accept_key(key):
        raise ConnectionError("wrong handshake response")
    if h.get("sec-websocket-protocol") != PROTOCOL:
        raise ConnectionError("the mirror chose another protocol: " + h.get("sec-websocket-protocol", "")[:40])


def set_keepalive(sock):
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    except Exception as e:
        return f"{type(e).__name__}: {e}"[:200]
    try:
        if hasattr(socket, "SIO_KEEPALIVE_VALS") and hasattr(sock, "ioctl"):
            sock.ioctl(socket.SIO_KEEPALIVE_VALS, (1, KEEPALIVE_IDLE * 1000, KEEPALIVE_STEP * 1000))
        else:
            for name, value in (
                ("TCP_KEEPIDLE", KEEPALIVE_IDLE),
                ("TCP_KEEPINTVL", KEEPALIVE_STEP),
                ("TCP_KEEPCNT", KEEPALIVE_COUNT),
            ):
                opt = getattr(socket, name, None)
                if opt is not None:
                    sock.setsockopt(socket.IPPROTO_TCP, opt, value)
    except Exception as e:
        return f"enabled, but the timings were not set ({type(e).__name__}: {e})"[:200]
    return ""


_WANT_READ = ssl.SSLWantReadError


class Conn:
    def __init__(self, host, port, path):
        raw = socket.create_connection((host, port), timeout=CONNECT_TIMEOUT)
        self.keepalive_error = set_keepalive(raw)
        self.sock = None
        try:
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            self.sock.sendall(
                (
                    f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
                    f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                    f"Sec-WebSocket-Protocol: {PROTOCOL}\r\nUser-Agent: {USER_AGENT}\r\n\r\n"
                ).encode("ascii")
            )
            head = b""
            while b"\r\n\r\n" not in head:
                chunk = self.sock.recv(4096)
                if not chunk:
                    raise ConnectionError("the mirror closed the connection during the handshake")
                head += chunk
                if len(head) > MAX_HEAD:
                    raise ConnectionError("handshake response too long")
            head, rest = head.split(b"\r\n\r\n", 1)
            check_handshake(head.decode("latin-1"), key)
        except BaseException:
            for s in (self.sock, raw):
                try:
                    if s is not None:
                        s.close()
                except OSError:
                    pass
            raise
        self.reader = FrameReader()
        self.reader.feed(rest)

    def send_text(self, text):
        self.sock.sendall(encode_frame(1, text.encode("utf-8")))

    def recv(self, timeout):
        self.sock.settimeout(timeout)
        while True:
            m = self.reader.next()
            if m:
                op, data = m
                if op == 1:
                    return data.decode("utf-8", "replace")
                if op == 8:
                    raise ConnectionError("the mirror closed the connection")
                if op == 9:
                    self.sock.sendall(encode_frame(10, data))
                continue
            try:
                chunk = self.sock.recv(65536)
            # Silence is Python's own read timeout and carries no errno (observed for plain and TLS sockets).
            # The same exception class with an errno is a real connection error from the OS.
            except (socket.timeout, TimeoutError) as e:
                if getattr(e, "errno", None) is not None:
                    raise
                return None
            # Measured 2026-12-12 (Windows 10, Python 3.11): a read on this socket, which has a timeout, sometimes
            # ends with SSLWantReadError - three times in one day, each time the mirror read was dropped. The
            # error means "no complete TLS record yet"; what was received stays in the TLS layer, so it is
            # treated as silence and the caller's next recv goes on. Why Python raises it here is not established.
            except _WANT_READ:
                return None
            if not chunk:
                raise ConnectionError("connection lost")
            self.reader.feed(chunk)

    def close(self):
        try:
            self.sock.settimeout(1.0)
            self.sock.sendall(encode_frame(8, b"\x03\xe8"))
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


# The subscription thread. target() returns (player id, region) or None - whom to listen to right now;
# it is re-checked every READ_TICK so a change of player or region drops the session at once.
class Relay:
    def __init__(self, target, connect=Conn, log=None, clock=time.monotonic):
        self._target, self._connect, self._clock = target, connect, clock
        self._log = log or (lambda text: None)
        self._lock = threading.Lock()
        self._ok, self._gen, self._pos, self._at, self._xp = False, 0, None, None, None
        self.fails = 0
        self._xp_off = False
        self._ka_logged = False

    def snapshot(self):
        with self._lock:
            ok = self._ok
            return {
                "ok": ok,
                "gen": self._gen,
                "pos": dict(self._pos) if ok and self._pos else None,
                "age": round(self._clock() - self._at, 1) if ok and self._at is not None else None,
            }

    def xp(self):
        with self._lock:
            return self._gen, dict(self._xp) if self._ok and self._xp else None

    def _off(self):
        with self._lock:
            self._ok, self._pos, self._at, self._xp = False, None, None, None

    # Main loop. A session that ends normally (target changed, stop) restarts at once. Any error -> pause
    # 5, 10, 20... up to 120 s (doubling with failures in a row), cut short if the target changes.
    def run(self, stop):
        while not stop.is_set():
            t = self._target()
            if not t:
                stop.wait(IDLE_WAIT)
                continue
            try:
                self._session(t, stop)
                continue
            except Exception as e:
                self._log(f"{type(e).__name__}: {e}"[:300])
            finally:
                self._off()
            wait = min(RETRY_MAX, RETRY * 2 ** min(self.fails, 10))
            self.fails += 1
            end = self._clock() + wait
            while not stop.is_set() and self._clock() < end and self._target() == t:
                stop.wait(min(IDLE_WAIT, max(0.0, end - self._clock())))

    def _session(self, t, stop):
        pid, region = t
        ep, qs = endpoint(region), (query(pid), xp_query(pid))
        if not ep or not all(qs):
            raise ValueError("no region or player id for the mirror")
        conn = self._connect(*ep)
        try:
            ka = getattr(conn, "keepalive_error", "")
            if ka and isinstance(ka, str) and not self._ka_logged:
                self._ka_logged = True
                self._log(
                    "connection liveness check (TCP keepalive): "
                    + ka
                    + " — a silently dropped connection may go unnoticed"
                )
            deadline = self._clock() + GREET_TIMEOUT
            while conn.recv(READ_TICK) is None:
                if stop.is_set() or self._target() != t:
                    return
                if self._clock() > deadline:
                    raise ConnectionError("no greeting")
            conn.send_text(
                json.dumps({"Subscribe": {"request_id": 1, "query_strings": list(qs[:1] if self._xp_off else qs)}})
            )
            while not stop.is_set() and self._target() == t:
                text = conn.recv(READ_TICK)
                if text is None:
                    continue
                try:
                    msg = json.loads(text)
                except ValueError:
                    continue
                failed = relay_failed(msg)
                if failed:
                    if "experience_state" in failed and not self._xp_off:
                        self._xp_off = True
                        self._log("the server rejected the xp query — position only from now on: " + failed[:200])
                        return
                    raise ConnectionError("query refused: " + failed[:200])
                initial = isinstance(msg, dict) and "InitialSubscription" in msg
                if initial:
                    with self._lock:
                        self._ok, self._gen = True, self._gen + 1
                    self._log(f"connected, region {region}")
                row = relay_row(msg)
                if row:
                    with self._lock:
                        self._pos, self._at = row, self._clock()
                    # Only a position row that was actually read resets the failure count; a malformed
                    # snapshot followed by a drop keeps the retry pause growing.
                    self.fails = 0
                xp = relay_xp(msg)
                if xp is not None:
                    with self._lock:
                        self._xp = xp
        finally:
            conn.close()
