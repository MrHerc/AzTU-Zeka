"""Tiny dependency-free HTTP layer (stdlib http.server)."""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
import mimetypes
import re
import secrets
import socket
import sys
import threading
import time
import traceback
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import clock, config, perms, reqctx
from .i18n import E, L, localize, norm_lang, tr
from .security import CFG, RateLimiter, client_ip, cross_site, header_ok

# A 10 MB upload is ~13.4 MB as base64 inside JSON; nothing larger is ever needed.
MAX_BODY = 16 * 1024 * 1024
MAX_INT = 2 ** 63 - 1            # SQLite INTEGER range
UNSAFE = ("POST", "PUT", "DELETE")
_TRACE_LIMIT = RateLimiter(30, 60)      # full tracebacks written to the error log per minute (log-flood guard)
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("application/manifest+json", ".webmanifest")      # Task 50: the installable portal (Python 3.10 lacks it)


class HTTPError(Exception):
    """An error answered to the client; ``message`` is an Azerbaijani catalog key or an i18n dict (``E(...)``). ``code``: a
    stable machine word the page acts on (Task 49: ``step_up_required`` opens the confirmation dialog). ``kept``: what the
    refusal itself records, ``kept(connection)``, written by the request layer after the request's own writes rolled
    back (MRG-SEC-4: a limit's alert or a step-up question raised inside another module's open write). ``data``: more
    fields of the answer (``other_role`` names the role)."""

    def __init__(self, status: int, message: str | dict, code: str | None = None, headers: list | None = None, kept=None, data: dict | None = None):
        super().__init__(message)
        self.status, self.message, self.code, self.headers, self.kept, self.data = status, message, code, headers or [], kept, data or {}


def _reject_constant(name):
    raise ValueError(f"non-standard JSON constant {name}")


def _bad_value(key):
    raise HTTPError(400, E("Yanlış dəyər: {field}", field=key))


def to_int(v, key: str, default=None, lo=None, hi=None):
    """Parse a client-supplied integer (JSON number or digit string); None/"" give ``default``; anything else is a 400."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return default
    if isinstance(v, bool):
        _bad_value(key)
    if isinstance(v, float):
        if not math.isfinite(v) or not v.is_integer():
            _bad_value(key)
        v = int(v)
    elif isinstance(v, str):
        t = v.strip()
        if not re.fullmatch(r"[+-]?\d{1,19}", t):
            _bad_value(key)
        v = int(t)
    elif not isinstance(v, int):
        _bad_value(key)
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    if not -MAX_INT <= v <= MAX_INT:
        _bad_value(key)
    return v


class Body(dict):
    """A parsed JSON request object with typed accessors.

    A value of the wrong JSON type is the client's mistake and is answered with 400 — it must never surface as a
    500 from deep inside a handler (``int("abc")``, ``[].strip()``, an unhashable list used as a SQL parameter…).
    """

    def text(self, key: str, limit: int | None = None, default: str = "") -> str:
        v = self.get(key)
        if v is None:
            return default
        if isinstance(v, bool) or not isinstance(v, (str, int, float)):
            _bad_value(key)
        out = str(v).strip()
        return out[:limit] if limit is not None else out

    def integer(self, key: str, default=None, lo=None, hi=None):
        return to_int(self.get(key), key, default, lo, hi)

    def number(self, key: str, default=None, lo=None, hi=None):
        v = self.get(key)
        if v is None or (isinstance(v, str) and not v.strip()):
            return default
        if isinstance(v, bool) or not isinstance(v, (str, int, float)):
            _bad_value(key)
        try:
            f = float(str(v).strip().replace(",", ".")) if isinstance(v, str) else float(v)
        except ValueError:
            _bad_value(key)
        if not math.isfinite(f):
            _bad_value(key)
        if lo is not None:
            f = max(lo, f)
        if hi is not None:
            f = min(hi, f)
        return f

    def array(self, key: str) -> list:
        v = self.get(key)
        if v is None:
            return []
        if not isinstance(v, list):
            _bad_value(key)
        return v

    def ids(self, key: str, limit: int = 100) -> list[int]:
        return [to_int(x, key, lo=None) for x in self.array(key)[:limit] if x not in (None, "")]

    def obj(self, key: str) -> dict:
        v = self.get(key)
        if v is None:
            return {}
        if not isinstance(v, dict):
            _bad_value(key)
        return v


class Request:
    def __init__(self, handler, method, path, query, params=None):
        self.handler, self.method, self.path, self.query = handler, method, path, query
        self.params = params or {}
        self.headers = handler.headers
        self.cookies = {}
        raw = self.headers.get("Cookie")
        if raw:
            ck = SimpleCookie()
            ck.load(raw)
            self.cookies = {k: v.value for k, v in ck.items()}
        self._json: Body | None = None
        self.user = None
        self.db = None
        self.lang = norm_lang(self.headers.get("X-Lang")) or norm_lang(query.get("lang")) or "az"
        self.raw_i18n = False
        self.ip = client_ip(handler)
        self.length = 0             # validated Content-Length (set by the dispatcher)
        self.body_read = False
        self.raw: bytes | None = None   # the body, read by the dispatcher before a handler slot is taken
        self.audit_kind = None          # the route's audit_read kind (Task 13); the handler names whose data it read:
        self.read_owner = None          # the person the data belongs to
        self.read_object = None         # the id of what was read
        self.route_scope = None         # Task 27: the route's scope ("exam" or None)
        self.route_stepup = False       # Task 49: the route asks the second factor again in prod (legacy/common.py)
        self.endpoint = None            # Task 39: the route's handler; its module and name go to the event log
        self.request_id = reqctx.new_id()   # Task 49: made here, never taken from the client (SA-26)
        self.upload: dict | None = None  # Task 50: a raw upload's spooled file (path, size, sha256) and what its checks found

    def content_length(self, limit: int | None = None) -> int:
        """The body's length; ``limit``: a raw upload route's own largest body (Task 50), else MAX_BODY."""
        raw = (self.headers.get("Content-Length") or "").strip()
        if not raw:
            return 0
        if not raw.isascii() or not raw.isdigit():     # also rejects negative values: read(-1) would block until EOF
            raise HTTPError(400, "Yanlış Content-Length")
        if len(raw) > 9 or int(raw) > (MAX_BODY if limit is None else limit):   # 5 000 digits would overflow int() into a logged ValueError
            raise HTTPError(413, "Sorğu çox böyükdür (maks. 16 MB)" if limit is None else
                            E("Fayl çox böyükdür (maks. {n} MB)", n=limit // (1024 * 1024)))
        return int(raw)

    def json(self) -> Body:
        if self._json is None:
            if self.raw is None:
                length = self.content_length()
                self.raw = self.handler.rfile.read(length) if length else b""
            self.body_read = True
            body = self.raw or b"{}"
            try:
                data = json.loads(body.decode("utf-8") or "{}", parse_constant=_reject_constant)
            except ValueError:
                raise HTTPError(400, "Yanlış JSON") from None
            if not isinstance(data, dict):
                raise HTTPError(400, "JSON obyekt olmalıdır")
            self._json = Body(data)
        return self._json

    def qint(self, key: str, default=None, lo=None, hi=None):
        """Integer from the query string (400 when it is not a number)."""
        return to_int(self.query.get(key), key, default, lo, hi)


class Response:
    def __init__(self, body=b"", status=200, ctype="application/json; charset=utf-8", headers=None):
        self.body = body if isinstance(body, bytes) else str(body).encode("utf-8")
        self.status, self.ctype = status, ctype
        self.headers = headers or []


def json_resp(data, status=200, headers=None):
    return Response(json.dumps(data, ensure_ascii=False, default=str), status, headers=headers)


def html_resp(text, status=200, headers=None):
    return Response(text, status, "text/html; charset=utf-8", headers)


def redirect(location, headers=None):
    return Response(b"", 302, "text/plain", [("Location", location)] + (headers or []))


# Handler gate (tasks/todo.md, Task 6). Measured on the demo: an unbounded number of handler threads contending for
# the GIL and SQLite gave 47 req/s at 20 clients and errors at 300; two at a time gave 226 req/s and none.
HANDLERS = max(1, int(os.environ.get("ZEKA_HANDLERS", "2")))
SLOW_HANDLERS = max(1, int(os.environ.get("ZEKA_SLOW", "4")))   # routes that wait on the network (slow=True) never take a GATE slot
QUEUE_WAIT = float(os.environ.get("ZEKA_QUEUE_WAIT", "10"))      # seconds a request may wait for a slot before a 503
GATE = threading.BoundedSemaphore(HANDLERS)
SLOW = threading.BoundedSemaphore(SLOW_HANDLERS)


# Raw uploads (Task 50, CW-10): a route declared with upload=Upload(...) takes its body as application/octet-stream and
# spools it to disk before a handler slot is taken, never into memory. At most UPLOAD_SLOTS bodies stream at once per
# process and one per person (SA-11); a whole upload has UPLOAD_SECONDS, each read the connection's 30 s.
UPLOAD_SLOTS = max(1, int(os.environ.get("ZEKA_UPLOADS", "4")))
UPLOAD_GATE = threading.BoundedSemaphore(UPLOAD_SLOTS)
UPLOAD_SECONDS = 600
LINGER_S = 2.0               # how long a refused request's body is still read (and thrown away) before the connection closes
_UPLOADING: set = set()
_UPLOADING_LOCK = threading.Lock()


class Upload:
    """A raw upload route's rules: the largest body; ``tmp()`` the folder its body is spooled to; ``admit(req)`` the checks
    before a byte is read, inside the request's database connection after the session is known (limits, quota, disk;
    it may set ``req.upload``); ``inspect(path, req)`` the checks of the spooled file, which may raise HTTPError and
    returns what they found (merged into ``req.upload``)."""

    def __init__(self, limit: int, tmp, admit=None, inspect=None):
        self.limit, self.tmp, self.admit, self.inspect = limit, tmp, admit, inspect


_INFLIGHT = [0]                 # requests between parsing and the last byte of their response
_IDLE = threading.Condition()
_STOPPING = [False]


def drain(timeout: float = QUEUE_WAIT) -> bool:
    """Graceful stop after the listening socket is closed: every answer from now on closes its keep-alive connection, and
    this returns once every started request has been answered (its response written), or after ``timeout``."""
    _STOPPING[0] = True
    with _IDLE:
        return _IDLE.wait_for(lambda: _INFLIGHT[0] == 0, timeout=timeout)


MAX_ID = 2 ** 63 - 1                     # the largest SQLite integer


def an_id(v) -> int | None:
    """``v`` when it is a row id a JSON body may carry (a positive integer SQLite can hold), else None."""
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 < v <= MAX_ID else None


class Router:
    def __init__(self):
        self.routes = []
        self.uploads: list = []         # (method, regex, rules) of the raw upload routes: looked up before every body is read

    def add(self, method, pattern, fn, roles=None, auth=True):
        # the literal parts are escaped: the "." of /api/v1/oneroster.zip or /.well-known/security.txt is a dot (Task 41)
        parts = re.split(r"(\{\w+(?::int)?\})", pattern)
        regex = "^" + "".join((f"(?P<{x[1:-1].split(':')[0]}>{'[0-9]+' if x.endswith(':int}') else '[^/]+'})" if i % 2 else re.escape(x))
                              for i, x in enumerate(parts)) + "$"
        self.routes.append((method, re.compile(regex), fn, roles, auth))

    def __call__(self, method, pattern, roles=None, auth=True, demo=False, slow=False, perm=None, audit_read=None, scope=None,
                 stepup=False, upload: Upload | None = None, body: int | None = None):
        if perm and roles:
            raise ValueError(f"{method} {pattern}: give roles= or perm=, not both")
        if stepup and (not auth or method == "GET"):
            raise ValueError(method + " " + pattern + ": a step-up confirms a signed-in user's change")

        def deco(fn):
            fn.demo_only = demo        # demo-only routes do not exist in prod mode (404, not 403)
            fn.slow = slow             # waits on an outside service: runs under SLOW, not GATE
            fn.perm = perm             # Task 13: a permission from core/perms.py, checked as the roles that hold it
            fn.audit_read = audit_read  # Task 13: reading another person's data of this kind is written to the audit log
            fn.scope = scope           # Task 27: "exam" routes answer only a session scoped to that exam, and only they do
            fn.stepup = stepup         # Task 49: prod asks the second factor again (legacy/common.py, within STEPUP_WINDOW)
            fn.upload = upload         # Task 50: a raw upload, spooled to disk before a handler slot (CW-10)
            fn.body_max = body         # Task 53 (SA-C34): a JSON body over this many bytes is refused before it is read
            self.add(method, pattern, fn, perms.roles_for(perm) if perm else roles, auth)
            if upload:
                self.uploads.append((method, self.routes[-1][1], upload))
            return fn
        return deco

    def upload_of(self, method, path) -> Upload | None:
        """The upload rules of the route this request is for, or None (any other route, or no route at all)."""
        return next((up for m, rx, up in self.uploads if m == method and rx.match(path)), None)

    def match(self, method, path):
        allowed = False
        for m, rx, fn, roles, auth in self.routes:
            mt = rx.match(path)
            if not mt or (config.prod() and getattr(fn, "demo_only", False)):
                continue
            allowed = True
            if m == method:
                # The path is already percent-decoded by the handler; decoding again would turn "%2541" into "A".
                # Only ASCII digits are converted ("²".isdigit() is True, but int("²") raises).
                raw = mt.groupdict()
                if any(v.isascii() and v.isdigit() and (len(v) > 19 or int(v) > MAX_ID) for v in raw.values()):
                    raise HTTPError(404, "Tapılmadı")          # SQLite would overflow (int() too, past 4300 digits)
                params = {k: int(v) if v.isascii() and v.isdigit() else v for k, v in raw.items()}
                return fn, params, roles, auth
        raise HTTPError(405 if allowed else 404, "Tapılmadı" if not allowed else "Metod dəstəklənmir")


SECURITY_HEADERS = [
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "same-origin"),
    ("X-Frame-Options", "SAMEORIGIN"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
    ("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"),
    ("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                "script-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
                                "form-action 'self'; frame-ancestors 'self'"),
]
HSTS = ("Strict-Transport-Security", "max-age=31536000")


def _body_length(req: Request, limit: int | None = None) -> int:
    """Validated request body length. Chunked bodies and ambiguous lengths are refused (request smuggling)."""
    if req.headers.get("Transfer-Encoding"):
        raise HTTPError(501, "Transfer-Encoding dəstəklənmir")
    if len({v.strip() for v in req.headers.get_all("Content-Length") or []}) > 1:
        raise HTTPError(400, "Yanlış Content-Length")
    return req.content_length(limit)


def make_server(port: int, router: Router, static_dir: Path, before, after, log=print, host: str = "127.0.0.1", reuse_port: bool = False):
    static_dir = static_dir.resolve()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "Zeka"
        sys_version = ""            # do not advertise the Python version
        timeout = 30                # idle/slow clients cannot hold a worker thread forever
        disable_nagle_algorithm = True   # headers and body are two writes: with Nagle the body waits ~40 ms for a delayed ACK

        def version_string(self):
            return self.server_version

        def log_message(self, fmt, *args):
            pass

        def _dispatch(self, method):
            with _IDLE:
                _INFLIGHT[0] += 1
            try:
                self._answer(method)
            finally:
                with _IDLE:
                    _INFLIGHT[0] -= 1
                    _IDLE.notify_all()

        def _answer(self, method):
            started = time.monotonic()
            parts = urllib.parse.urlsplit(self.path)
            path = urllib.parse.unquote(parts.path)
            shown = "/ical/…" if path.startswith("/ical/") else path      # a calendar feed's path is its secret: never logged
            query = dict(urllib.parse.parse_qsl(parts.query))
            req = Request(self, method, path, query)
            ctx = reqctx.start(ip=req.ip, request_id=req.request_id)   # cleared below: a keep-alive's next request starts clean
            try:
                up = router.upload_of(method, path)
                req.length = _body_length(req, up.limit if up else None)
                if method == "GET" and (path == "/" or path.startswith("/static/") or path == "/favicon.ico"):
                    resp = self._static("index.html" if path == "/" else path[len("/static/"):] if path != "/favicon.ico" else "img/favicon.svg")
                else:
                    if method in UNSAFE:
                        if cross_site(self.headers):
                            raise HTTPError(403, "Sorğu başqa saytdan göndərilib və rədd edildi")
                        media = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                        if up and not self.headers.get("Content-Length"):
                            raise HTTPError(411, "Content-Length göndərilməyib")
                        if not up and req.length and media != "application/json":
                            raise HTTPError(415, "Content-Type application/json olmalıdır")
                    fn, params, roles, auth = router.match(method, path)
                    req.params = params
                    req.audit_kind = getattr(fn, "audit_read", None)
                    req.route_scope = getattr(fn, "scope", None)
                    req.route_stepup = getattr(fn, "stepup", False)
                    req.endpoint = fn
                    if getattr(fn, "body_max", None) and req.length > fn.body_max:
                        raise HTTPError(413, E("Sorğu çox böyükdür (maks. {n} KB)", n=fn.body_max // 1024))
                    if up:
                        self._receive(req, roles, auth, up)
                    # a slow upload waits here on its own thread, never inside a handler slot; a request that cannot pass
                    # auth (no credential at all) is still answered without its body being read, then its connection closed
                    elif req.length and (not auth or self.headers.get("Cookie")):
                        req.raw = self.rfile.read(req.length)
                        req.body_read = True
                    sem = SLOW if getattr(fn, "slow", False) else GATE
                    if not sem.acquire(timeout=QUEUE_WAIT):
                        raise HTTPError(503, "Server məşğuldur, bir neçə saniyədən sonra yenidən cəhd edin")
                    try:
                        try:
                            before(req, roles, auth)      # inside the try: a 401/403 must still close the DB connection
                            resp = fn(req)
                            after(req, ok=True)
                        except BaseException:
                            after(req, ok=False)
                            raise
                        if isinstance(resp, (dict, list)):
                            resp = json_resp(resp if req.raw_i18n else localize(resp, req.lang))
                    finally:
                        sem.release()
            except HTTPError as e:
                resp = self._error(path, e.status, e.message, req.lang, e.code, e.data)
                resp.headers.extend(e.headers)          # Task 49: Retry-After of a 429, the expired cookie of an ended session
                if e.status == 503:
                    resp.headers.append(("Retry-After", "5"))
            except (ValueError, TypeError, OverflowError) as ex:      # malformed input a handler did not validate (an id > 2**63 too)
                if _TRACE_LIMIT.hit("trace"):
                    log(f"400 {method} {shown}: {type(ex).__name__}: {str(ex)[:200]}")
                resp = self._error(path, 400, "Sorğu məlumatı düzgün deyil", req.lang)
            except Exception:
                if _TRACE_LIMIT.hit("trace"):
                    log("".join(traceback.format_exception(*sys.exc_info())))
                resp = json_resp({"error": tr("Daxili server xətası", req.lang)}, 500)
            finally:
                reqctx.reset(ctx)
            resp.headers.append(("X-Request-Id", req.request_id))
            if req.upload and req.upload.get("path"):          # a spooled body the handler did not keep
                Path(req.upload["path"]).unlink(missing_ok=True)
            # An unread request body would be parsed as the next request on this keep-alive connection.
            close = bool(req.length and not req.body_read) or resp.status in (400, 413, 501) and not req.body_read
            try:
                self._send(resp, close or _STOPPING[0])
            except (BrokenPipeError, ConnectionResetError):    # the client went away (a dropped upload): nothing to answer
                self.close_connection = True
            if CFG.access_log:      # one JSON object per line, written at once: a path cannot forge or split an entry
                sys.stdout.write(json.dumps({"time": clock.now().isoformat(timespec="milliseconds"), "ip": req.ip,
                                             "method": method, "path": shown,
                                             "status": resp.status,
                                             "ms": round((time.monotonic() - started) * 1000), "worker": os.getpid()},
                                            ensure_ascii=False) + "\n")
                sys.stdout.flush()
            if close:
                self._linger()

        def _linger(self):
            """The answer went out while the client was still sending its body. Closing now resets the connection, and the client
            may lose the answer with it (Windows does: «connection closed» in place of «limit reached»). So say that this side
            is done, throw away what still arrives, and close when the client has, or after LINGER_S (RFC 9112, 9.6)."""
            until = time.monotonic() + LINGER_S
            try:
                self.connection.shutdown(socket.SHUT_WR)
                while (left := until - time.monotonic()) > 0:
                    self.connection.settimeout(left)
                    if not self.connection.recv(65536):
                        break
            except OSError:                                    # the time passed, or the client went away
                pass

        def _receive(self, req, roles, auth, up: Upload):
            """A raw upload (Task 50, CW-10): who sends it, its type and the limits first, without reading a byte of the body (SA-10);
            then one upload per person and UPLOAD_SLOTS per process (SA-11); then the body to disk and its checks, outside
            a handler slot and any database transaction (SA-14)."""
            uid = None
            slot = False
            try:
                try:
                    before(req, roles, auth)
                    media = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                    if media != "application/octet-stream":             # SA-13: exactly this type, never a form's
                        raise HTTPError(415, "Content-Type application/octet-stream olmalıdır")
                    uid = req.user["id"]
                    with _UPLOADING_LOCK:
                        if uid in _UPLOADING:
                            uid = None
                            raise HTTPError(429, "Bir fayl artıq yüklənir: o bitdikdən sonra növbətini göndərin")
                        _UPLOADING.add(uid)
                    slot = UPLOAD_GATE.acquire(blocking=False)
                    if not slot:
                        raise HTTPError(503, "Server məşğuldur, bir neçə saniyədən sonra yenidən cəhd edin")
                    if up.admit:
                        up.admit(req)
                    after(req, ok=True)
                except BaseException:
                    after(req, ok=False)
                    raise
                self._spool(req, up)
            finally:
                if slot:
                    UPLOAD_GATE.release()
                if uid is not None:
                    with _UPLOADING_LOCK:
                        _UPLOADING.discard(uid)
                req.user = None                 # the handler's own before() reads the session again

        def _spool(self, req, up: Upload):
            tmp = Path(up.tmp())
            tmp.mkdir(mode=0o700, parents=True, exist_ok=True)
            path = tmp / f"{secrets.token_hex(16)}.part"
            req.upload = {**(req.upload or {}), "path": path, "size": req.length}
            digest, left, started = hashlib.sha256(), req.length, time.monotonic()
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
            with os.fdopen(fd, "wb") as out:
                while left:
                    if time.monotonic() - started > UPLOAD_SECONDS:
                        raise HTTPError(408, "Fayl vaxtında göndərilmədi")
                    try:
                        chunk = self.rfile.read(min(65536, left))
                    except OSError:                      # the 30 s of one read passed, or the client went away
                        raise HTTPError(408, "Fayl vaxtında göndərilmədi") from None
                    if not chunk:
                        raise HTTPError(400, "Fayl tam göndərilməyib")
                    digest.update(chunk)
                    out.write(chunk)
                    left -= len(chunk)
            req.body_read = True
            req.upload["sha256"] = digest.hexdigest()
            if up.inspect:
                req.upload.update(up.inspect(path, req) or {})

        def _error(self, path, status, message, lang, code=None, data=None):
            msg = L(message, lang) if isinstance(message, dict) else tr(message, lang)
            if path.startswith("/api/"):
                return json_resp({"error": msg, **({"code": code} if code else {}), **(data or {})}, status)
            return html_resp(f'<!doctype html><html lang="{lang}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                             f"<title>{status}</title><h1>{status}</h1><p>{html.escape(str(msg))}</p>"
                             f'<p><a href="/">{html.escape(tr("Portala qayıt", lang))}</a></p></html>', status)

        def _static(self, rel):
            target = (static_dir / rel).resolve()
            if static_dir not in target.parents and target != static_dir or not target.is_file():
                raise HTTPError(404, "Fayl tapılmadı")
            ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript") or ctype.endswith("svg+xml"):
                ctype += "; charset=utf-8"
            cache = "public, max-age=86400" if target.suffix in (".woff2", ".png") else "no-cache"
            return Response(target.read_bytes(), 200, ctype, [("Cache-Control", cache)])

        def _send(self, resp, close=False):
            if not all(header_ok(k, v) for k, v in resp.headers):   # header injection (CR/LF) never reaches the wire
                resp = json_resp({"error": "Bad response header"}, 500)
            extra = [HSTS] if CFG.https else []
            if not any(k.lower() == "cache-control" for k, _ in resp.headers):
                extra.append(("Cache-Control", "no-store"))        # API data and documents are personal
            if close:
                self.close_connection = True
            self.send_response(resp.status)
            self.send_header("Content-Type", resp.ctype)
            self.send_header("Content-Length", str(len(resp.body)))
            own = {k.lower() for k, _ in resp.headers}          # a response's own header replaces the default (a file's CSP)
            for k, v in [h for h in SECURITY_HEADERS if h[0].lower() not in own] + extra + resp.headers:
                self.send_header(k, v)
            if self.close_connection:
                self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(resp.body)

        def do_GET(self):
            self._dispatch("GET")

        def do_HEAD(self):              # same headers as GET; _send() leaves out the body (health checks, uptime monitors)
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def do_PUT(self):
            self._dispatch("PUT")

        def do_DELETE(self):
            self._dispatch("DELETE")

    class Server(ThreadingHTTPServer):
        # socketserver's default listen backlog is 5: at 300 simultaneous clients the kernel dropped connection attempts
        # and clients hung in SYN retries for up to a minute (measured: 94 connection errors, p99 61 s).
        request_queue_size = 1024
        # On Windows SO_REUSEADDR lets a second program share a port that is in use; without it the bind fails, as elsewhere
        allow_reuse_address = os.name != "nt"

        def server_bind(self):
            if reuse_port:              # several worker processes share the port; the kernel spreads connections
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            super().server_bind()

    srv = Server((host, port), Handler)
    srv.daemon_threads = True
    return srv
