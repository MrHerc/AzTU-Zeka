"""Security controls shared by the HTTP layer and the routes (stdlib only).

Configuration comes from environment variables and is finalised by run.py:

* ``ZEKA_ACCESS_CODE``      – shared code required for the password-less demo login (mandatory on a public host).
* ``ZEKA_ALLOW_OPEN_DEMO``  – "1" lets a public host run without an access code (not recommended).
* ``ZEKA_PROXY_HOPS``       – number of trusted reverse proxies in front of the app (X-Forwarded-For), default 0.
* ``ZEKA_ACCESS_LOG``       – "1"/"0" forces the per-request access log on or off (default: on for public hosts).
"""
from __future__ import annotations

import hmac
import os
import re
import sqlite3
import threading
import time
import urllib.parse
from collections import OrderedDict
from types import SimpleNamespace

LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def _env_int(name: str, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(int(os.environ.get(name, default)), hi))
    except ValueError:
        return default


CFG = SimpleNamespace(
    access_code=os.environ.get("ZEKA_ACCESS_CODE", "").strip(),
    proxy_hops=_env_int("ZEKA_PROXY_HOPS", 0, 0, 5),
    https=False,             # set by run.py when the public URL is HTTPS (HSTS, Secure cookie)
    allowed_hosts=set(),     # extra host[:port] values accepted in the Origin header (the public URL)
    access_log=False,
)


def access_code_ok(given) -> bool:
    """Constant-time comparison with the configured demo access code; always true when none is configured."""
    code = CFG.access_code
    if not code:
        return True
    return hmac.compare_digest(str(given or "").strip().encode("utf-8"), code.encode("utf-8"))


# ---------------------------------------------------------------- rate limiting
_SHARED_DB: list = []   # [path] once the database is attached: named limiters then count across worker processes


def attach_database(path) -> None:
    """Share the named limiters (LIMITS) through the rate_hits table of this SQLite file (migration 0070)."""
    _SHARED_DB[:] = [str(path)]


# A limiter's connection is kept for its next hit (Task 51, SA-T41): a new one reads the whole schema first, about 1.5 ms
# of every tutor question. Kept per process and database file (path, device, inode): a forked worker or a file made anew
# (a reset, a test) never writes through an old connection.
_KEPT: list = []
_KEPT_LOCK = threading.Lock()


def _file_key(path: str) -> tuple | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return os.getpid(), path, st.st_dev, st.st_ino


def _take(path: str) -> tuple[tuple | None, sqlite3.Connection]:
    key = _file_key(path)
    with _KEPT_LOCK:
        while _KEPT:
            k, c = _KEPT.pop()
            if k == key and key is not None:
                return key, c
            if k and k[0] == os.getpid():
                c.close()                   # another file's: a parent's connection is never closed by a child
    return key, sqlite3.connect(path, timeout=5, check_same_thread=False)


def _give(key: tuple | None, c: sqlite3.Connection) -> None:
    if c.in_transaction:
        c.rollback()
    with _KEPT_LOCK:
        if key is not None and len(_KEPT) < 4:
            _KEPT.append((key, c))
            return
    c.close()


def drain() -> None:
    """Close this process's kept connections (``store.drain``): Windows does not remove a database file that is open."""
    with _KEPT_LOCK:
        mine = [c for k, c in _KEPT if k and k[0] == os.getpid()]
        _KEPT.clear()
    for c in mine:
        c.close()


class RateLimiter:
    """Events per key in a window. In memory (fixed window, per process) until attach_database(); then the named
    limiters keep a sliding window in the database, so N worker processes share one limit."""

    def __init__(self, limit: int, window: float, max_keys: int = 20000, name: str | None = None):
        self.limit, self.window, self.max_keys, self.name = limit, window, max_keys, name
        self._b: OrderedDict = OrderedDict()
        self._lock = threading.Lock()
        self._swept = 0.0           # last sweep of this limiter's expired rows (per process)

    def _db(self, key, cost: int, count: bool, conn=None) -> bool:
        # Own connection and transaction, committed at once: the request's transaction never holds this lock. ``conn``: a
        # transaction that already writes (Task 49: a journal write inside another module's change) counts in itself.
        held, c = (None, conn) if conn is not None else _take(_SHARED_DB[0])
        try:
            if conn is None:
                c.execute("BEGIN IMMEDIATE")
            t = time.time()
            if t - self._swept > 60:        # keys that never come back would otherwise stay in rate_hits for ever
                c.execute("DELETE FROM rate_hits WHERE name=? AND ts<?", (self.name, t - self.window))
                self._swept = t
            c.execute("DELETE FROM rate_hits WHERE name=? AND key=? AND ts<?", (self.name, str(key), t - self.window))
            n = c.execute("SELECT COUNT(*) FROM rate_hits WHERE name=? AND key=?", (self.name, str(key))).fetchone()[0]
            ok = n + cost <= self.limit if count else n >= self.limit
            if count and ok:
                c.executemany("INSERT INTO rate_hits(name,key,ts) VALUES(?,?,?)", [(self.name, str(key), t)] * cost)
            if conn is None:
                c.execute("COMMIT")
            return ok
        finally:
            if conn is None:
                _give(held, c)

    def hit(self, key, cost: int = 1, conn=None) -> bool:
        """Count ``cost`` events for key; False (and nothing counted) when they would pass its limit for the current
        window. ``conn``: count inside that open write transaction instead of a transaction of its own."""
        if self.name and _SHARED_DB:
            return self._db(key, cost, True, conn)
        t = time.monotonic()
        with self._lock:
            start, n = self._b.get(key, (t, 0))
            if t - start >= self.window:
                start, n = t, 0
            n += cost
            self._b[key] = (start, n)
            self._b.move_to_end(key)
            while len(self._b) > self.max_keys:
                self._b.popitem(last=False)
            return n <= self.limit

    def blocked(self, key) -> bool:
        """True when key has already used up its limit (does not count an event)."""
        if self.name and _SHARED_DB:
            return self._db(key, 0, False)
        t = time.monotonic()
        with self._lock:
            start, n = self._b.get(key, (t, 0))
            return t - start < self.window and n >= self.limit

    def reset(self):
        with self._lock:
            self._b.clear()
        if self.name and _SHARED_DB:
            c = sqlite3.connect(_SHARED_DB[0], timeout=5)
            try:
                c.execute("DELETE FROM rate_hits WHERE name=?", (self.name,))
                c.commit()
            finally:
                c.close()


LIMITS = {
    "login": RateLimiter(30, 60),           # demo logins per client per minute
    "login_fail": RateLimiter(10, 600),     # wrong access codes per client per 10 minutes
    "ai": RateLimiter(30, 60),              # tutor / assistant / generator calls per user per minute
    "ai_test": RateLimiter(5, 600),         # «Bağlantını yoxla» calls to the model per administrator per 10 minutes (Task 51, SA-T06)
    "tutor_forward": RateLimiter(5, 600),   # tutor questions a student forwards to the teacher per 10 minutes (Task 51, SA-T27)
    "tutor_forward_day": RateLimiter(20, 86400),  # ... and per day
    "upload": RateLimiter(40, 600),         # uploads per user per 10 minutes
    "preview": RateLimiter(30, 60),         # PDF/DOCX previews per user per minute
    "link": RateLimiter(120, 60),           # one-time document links per user per minute
    "verify": RateLimiter(60, 60),          # public verification lookups per client per minute
    # Checkpoint B: failed password sign-ins per client (IPv6: /64) per 15 minutes, whatever the account; generous,
    # because a campus puts many students behind one address. Stops one client spraying passwords or tying up scrypt.
    "password_fail": RateLimiter(100, 900),
    "sso": RateLimiter(30, 60),             # single sign-on starts per client per minute
    "room": RateLimiter(60, 60),            # public room pages (QR codes on the doors, Task 18) per client per minute
    "club_post": RateLimiter(20, 60),       # club channel messages per user per minute (Task 35)
    "club_ask": RateLimiter(10, 600),       # club proposals, join requests and reports per user per 10 minutes (Checkpoint E)
    "ical": RateLimiter(30, 60),            # fetches of one calendar feed (Task 19) per minute
    "ical_client": RateLimiter(600, 60),    # calendar feed fetches per client per minute (calendar services share addresses)
    "export": RateLimiter(5, 3600),         # a person's own data exports per hour: each reads every inventory table (Checkpoint F, AR-F4)
    "syllabus_note": RateLimiter(30, 600),  # a reviewer's syllabus notes per user per 10 minutes (the syllabus program, SA-9)
    "step_up": RateLimiter(5, 300),         # step-up codes per account per 5 minutes, whatever the session (Task 49, SA-22)
    # Task 49 (I-20, SA-33): cells a user writes, counted per account across sessions and workers; a request over the limit
    # writes nothing (429) and is an alert
    "grade_change": RateLimiter(60, 3600),  # published scores changed per hour
    "grade_draft": RateLimiter(600, 600),   # draft scores per 10 minutes
    "attendance": RateLimiter(500, 600),    # attendance marks changed per 10 minutes
    # Task 49 (I-18, SA-25): password self-service; a refused request is answered exactly like an accepted one
    "forgot_ip": RateLimiter(5, 3600),      # links asked per client per hour
    "forgot_account": RateLimiter(3, 3600),  # links asked per account per hour
    "forgot_all": RateLimiter(300, 3600),   # links asked in all per hour: more is an alert
    "reset": RateLimiter(20, 3600),         # link uses tried per client per hour
    # Task 49 (I-17, N7): students' temporary passwords, address changes and provider links per administrator per hour
    # before an alert (they are not refused)
    "student_access": RateLimiter(10, 3600),
    "refusal_trace": RateLimiter(30, 60),   # Task 49: refused writes one person leaves in the append-only audit per minute
    "push_sub": RateLimiter(10, 3600),      # new push subscriptions per user per hour (Task 50, SA-30)
    "cw_upload_mb": RateLimiter(200, 86400),  # megabytes of classwork files a student uploads per day (Task 50, SA-12)
    "cw_comment": RateLimiter(20, 600),     # private comments on classwork per user per 10 minutes (Task 50, SA-40)
    "cw_upload_mb_staff": RateLimiter(1024, 86400),  # megabytes of classwork files a teacher uploads per day (SA-12)
    "cw_assign": RateLimiter(30, 3600),     # new assignments per teacher per hour (SA-40)
    "cw_submit": RateLimiter(20, 3600),     # versions a student hands in to one assignment per hour: append-only rows (SA-12)
    "cw_post": RateLimiter(10, 3600),       # class posts per teacher and course per hour (SA-40)
    "cw_remind": RateLimiter(5, 3600),      # «Xatırlat» presses per teacher and assignment per hour (SA-40)
    # Task 52 (messaging, decision 20): counted per person across the workers, for a message that is written only
    "msg_send": RateLimiter(30, 60),        # messages per minute
    "msg_day": RateLimiter(600, 86400),     # messages per day
    "msg_start": RateLimiter(20, 3600),     # new direct conversations per hour
    "msg_report": RateLimiter(10, 3600),    # reports of messages per hour
    "oh_book": RateLimiter(10, 3600),       # a student's office-hours bookings and cancels per hour (Task 52, MSA-44)
    "msg_review": RateLimiter(30, 3600),    # a moderator's readings of a report's copy per hour (MSA-12)
    "msg_upload_mb": RateLimiter(100, 86400),        # megabytes of message files a student uploads per day (MSA-52)
    "msg_upload_mb_staff": RateLimiter(300, 86400),  # megabytes of message files a member of staff uploads per day
    # MSA-51: reads, counted in each process's memory (a named limit would open a write transaction at every poll)
    "msg_poll": RateLimiter(120, 60),       # reads of conversations per person per minute
    "msg_search": RateLimiter(30, 60),      # searches per person per minute
    "msg_people": RateLimiter(30, 60),      # people searches per person per minute
    # Task 53 (teaching documents, SA-C30, SA-C36, SA-C20): per person across the workers
    "content_save": RateLimiter(30, 60),    # autosaves, versions, restores and title pages per minute
    "content_confirm": RateLimiter(120, 60),  # confirmed blocks per minute: a draft has dozens, and they are read one by one
    "content_new": RateLimiter(20, 3600),   # new documents per hour
    "content_draft": RateLimiter(10, 600),  # offline drafts per 10 minutes
    "content_assist": RateLimiter(6, 60),   # model calls per minute ...
    "content_assist_hour": RateLimiter(60, 3600),  # ... and per hour
    "content_note": RateLimiter(30, 600),   # a reviewer's notes per 10 minutes
    "content_step": RateLimiter(20, 3600),  # submissions, decisions and publications per hour
    "content_upload_mb": RateLimiter(200, 86400),  # megabytes of figures a teacher uploads per day
    "content_read": RateLimiter(60, 60),    # comparisons, prints and source searches per minute (in memory: a GET writes nothing)
    "planner_write": RateLimiter(60, 60),   # Task 54 (STA-03): a student's planner writes (blocks, skips, preferences) per minute
    "planner_ask": RateLimiter(20, 60),     # Task 54 (STA-33): questions to the student assistant per minute (in memory: no write)
}
MEMORY_ONLY = ("msg_poll", "msg_search", "msg_people", "planner_ask", "content_read")
for _name, _lim in LIMITS.items():
    _lim.name = None if _name in MEMORY_ONLY else _name


# ---------------------------------------------------------------- request helpers
def client_ip(handler) -> str:
    """The client address; behind N trusted proxies, the N-th address from the right of X-Forwarded-For."""
    peer = handler.client_address[0] if handler.client_address else ""
    hops = CFG.proxy_hops
    if hops:
        xff = [p.strip() for p in (handler.headers.get("X-Forwarded-For") or "").split(",") if p.strip()]
        if len(xff) >= hops:
            return xff[-hops][:64]
    return peer


def cross_site(headers) -> bool:
    """True when a browser marked the request as coming from another site (CSRF defence for unsafe methods).

    Uses Fetch Metadata (Sec-Fetch-Site) where the browser sends it and the Origin header otherwise.
    Requests without either header come from non-browser clients and are not affected.
    """
    site = (headers.get("Sec-Fetch-Site") or "").strip().lower()
    if site:
        return site not in ("same-origin", "none")
    origin = headers.get("Origin")
    if origin is None:
        return False
    if origin.strip().lower() == "null":
        return True
    netloc = urllib.parse.urlsplit(origin.strip()).netloc.lower()
    allowed = {(headers.get("Host") or "").strip().lower()} | CFG.allowed_hosts
    return not netloc or netloc not in allowed


_SAFE_PATH = re.compile(r"/(?![/\\])[A-Za-z0-9/#?&=._~%:+,-]*")


def safe_next(target, default: str = "/") -> str:
    """A same-site relative redirect target, or default. Rejects scheme-relative URLs, backslashes, whitespace and controls."""
    t = str(target or "")
    return t if len(t) <= 512 and _SAFE_PATH.fullmatch(t) else default


_BAD_HEADER = re.compile(r"[\r\n\x00]")


def header_ok(name: str, value: str) -> bool:
    return not (_BAD_HEADER.search(str(name)) or _BAD_HEADER.search(str(value)))
