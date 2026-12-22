"""The real HTTP server: keep-alive, HEAD, request-size limits, static files, error pages, connection cleanup."""
import json
import re
import socket
import time
from pathlib import Path

import pytest

from zeka.legacy import common
from zeka.core import web


def raw_exchange(server, payload: bytes, timeout=3.0) -> bytes:
    """Send raw bytes on one connection and read until the server closes it or goes quiet."""
    s = socket.create_connection(("127.0.0.1", server.port), timeout=timeout)
    s.sendall(payload)
    data = b""
    try:
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
    except TimeoutError:
        pass
    finally:
        s.close()
    return data


def statuses(data: bytes) -> list[int]:
    return [int(x) for x in re.findall(rb"HTTP/1\.[01] (\d{3})", data)]


def post(path: str, body: bytes, extra: str = "") -> bytes:
    return (f"POST {path} HTTP/1.1\r\nHost: t\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n{extra}\r\n").encode() + body


GET_CONTACT = b"GET /api/contact HTTP/1.1\r\nHost: t\r\nConnection: close\r\n\r\n"


def test_a_port_in_use_is_refused_not_shared(server):
    """On Windows SO_REUSEADDR let a second program bind the same port, and requests went to either of the two."""
    with pytest.raises(OSError):
        web.make_server(server.port, web.Router(), Path(__file__).parent, None, None).server_close()


# ---------------------------------------------------------------- keep-alive
@pytest.mark.parametrize("path, first_status", [
    ("/api/tutor/1/ask", 401),        # rejected by auth before the handler reads the body
    ("/api/does-not-exist", 404),     # rejected by the router
    ("/api/bootstrap", 405),          # wrong method
])
def test_unread_request_body_does_not_corrupt_the_next_request(app_db, path, first_status):
    body = json.dumps({"message": "Om qanunu nədir?"}).encode()
    data = raw_exchange(app_db, post(path, body) + GET_CONTACT)
    # regression: the body stayed in the socket and the next request failed with "400 Bad request syntax".
    # The server does not read a body it rejected: it answers once and closes the connection (docs/SECURITY_REVIEW.md).
    assert statuses(data) == [first_status]
    assert b"Connection: close" in data and b"info@aztu.edu.az" not in data


def test_wrong_content_type_body_is_also_discarded(app_db):
    payload = (b"POST /api/auth/demo HTTP/1.1\r\nHost: t\r\nContent-Type: text/plain\r\nContent-Length: 5\r\n\r\nhello" + GET_CONTACT)
    data = raw_exchange(app_db, payload)
    assert statuses(data) == [415] and b"Connection: close" in data


def test_two_valid_requests_share_a_connection(app_db):
    data = raw_exchange(app_db, post("/api/auth/demo", json.dumps({"role": "student"}).encode()) + GET_CONTACT)
    assert statuses(data) == [200, 200]


def test_keep_alive_answers_are_not_held_by_nagle(app_db):
    # Task 27: headers and body are two writes; with Nagle on, the body waited for the client's delayed ACK and every
    # answer on a kept-alive connection took ~40 ms (200 ms on Windows) while the server's own work took 3-7 ms.
    import http.client
    import statistics
    import time
    conn = http.client.HTTPConnection("127.0.0.1", app_db.port, timeout=5)
    took = []
    try:
        for _ in range(12):
            t = time.perf_counter()
            conn.request("GET", "/api/contact")
            r = conn.getresponse()
            r.read()
            assert r.status == 200 and r.getheader("Connection") != "close"
            took.append(time.perf_counter() - t)
    finally:
        conn.close()
    assert statistics.median(took[2:]) < 0.025, took


# ---------------------------------------------------------------- Content-Length
@pytest.mark.parametrize("value", ["abc", "-1", "1.5"])
def test_invalid_content_length_is_400_and_closes_the_connection(app_db, value):
    payload = (f"POST /api/auth/demo HTTP/1.1\r\nHost: t\r\nContent-Type: application/json\r\nContent-Length: {value}\r\n\r\n").encode()
    data = raw_exchange(app_db, payload, timeout=5)
    # regression: "abc" answered 500 and "-1" blocked the server thread in rfile.read(-1)
    assert statuses(data) == [400]
    assert b"Connection: close" in data


def test_oversized_body_is_413_without_reading_it(app_db, monkeypatch):
    token = re.search(r"zeka_sid=([^;]+)", app_db.client().post("/api/auth/demo", {"role": "student"}).headers["Set-Cookie"]).group(1)
    monkeypatch.setattr(web, "MAX_BODY", 1000)
    payload = (f"POST /api/files HTTP/1.1\r\nHost: t\r\nCookie: zeka_sid={token}\r\nContent-Type: application/json\r\n"
               "Content-Length: 5000000\r\n\r\n").encode()
    data = raw_exchange(app_db, payload)
    assert statuses(data) == [413] and b"Connection: close" in data


def test_rejected_request_with_a_large_body_closes_the_connection(app_db):
    payload = (f"POST /api/files HTTP/1.1\r\nHost: t\r\nContent-Type: application/json\r\nContent-Length: {1024 * 1024 + 1}\r\n\r\n").encode()
    data = raw_exchange(app_db, payload)
    assert statuses(data) == [401] and b"Connection: close" in data


def test_a_client_that_is_still_sending_gets_the_refusal_not_a_reset(app_db):
    """The server answered and closed at once: the rest of the body met a reset connection, and on Windows the answer was
    lost with it (an upload over the limit showed a network error)."""
    r = app_db.client().request("POST", "/api/files", raw=b"x" * (24 * 1024 * 1024), headers={"Content-Type": "application/json"})
    assert r.status in (401, 413) and r.json["error"]


def test_a_client_that_never_stops_sending_is_cut_off(app_db, monkeypatch):
    monkeypatch.setattr(web, "LINGER_S", 0.3)
    s = socket.create_connection(("127.0.0.1", app_db.port), timeout=5)
    try:
        s.sendall(b"POST /api/files HTTP/1.1\r\nHost: t\r\nContent-Type: application/json\r\nContent-Length: 900000000\r\n\r\n")
        started = time.monotonic()
        with pytest.raises(OSError):
            while time.monotonic() - started < 4:
                s.sendall(b"x" * 1000)
                time.sleep(0.01)
        assert time.monotonic() - started < 3
    finally:
        s.close()


# ---------------------------------------------------------------- HEAD
@pytest.mark.parametrize("path, ctype", [("/", "text/html"), ("/api/achievements", "application/json"), ("/static/css/app.css", "text/css")])
def test_head_returns_headers_without_body(app_db, path, ctype):
    data = raw_exchange(app_db, f"HEAD {path} HTTP/1.1\r\nHost: t\r\nConnection: close\r\n\r\n".encode())
    head, _, body = data.partition(b"\r\n\r\n")
    # regression: HEAD answered "501 Unsupported method" although _send() was written to support it
    assert statuses(head) == [200]
    assert ctype.encode() in head and int(re.search(rb"Content-Length: (\d+)", head).group(1)) > 0
    assert body == b""


def test_unsupported_method_is_501(app_db):
    assert statuses(raw_exchange(app_db, b"PATCH /api/me HTTP/1.1\r\nHost: t\r\nConnection: close\r\n\r\n")) == [501]


# ---------------------------------------------------------------- static files
def test_index_and_static_assets(anon):
    r = anon.get("/")
    assert r.status == 200 and r.headers["Content-Type"] == "text/html; charset=utf-8" and r.headers["Cache-Control"] == "no-cache"
    js = anon.get("/static/js/main.js")
    assert js.status == 200 and js.headers["Content-Type"] == "text/javascript; charset=utf-8"
    font = anon.get("/static/fonts/inter-latin.woff2")
    assert font.headers["Content-Type"] == "font/woff2" and font.headers["Cache-Control"] == "public, max-age=86400"
    fav = anon.get("/favicon.ico")
    assert fav.status == 200 and fav.headers["Content-Type"].startswith("image/svg+xml")


@pytest.mark.parametrize("path", [
    "/static/../app/web.py", "/static/%2e%2e/app/web.py", "/static/..%2fapp%2fweb.py", "/static//etc/passwd",
    "/static/", "/static/js", "/static/nope.js",
])
def test_static_never_serves_outside_the_static_folder(anon, path):
    r = anon.get(path)
    assert r.status == 404 and b"def make_server" not in r.body and b"root:" not in r.body


def test_security_headers_on_every_response(anon):
    for path in ("/", "/api/bootstrap", "/api/nope", "/verify/XXXX-XXXX"):
        h = anon.get(path).headers
        assert h["X-Content-Type-Options"] == "nosniff" and "default-src 'self'" in h["Content-Security-Policy"]
        assert h["Referrer-Policy"] == "same-origin"


# ---------------------------------------------------------------- errors
def test_api_errors_are_json_and_translated(anon):
    for lang, text in (("az", "Daxil olmamısınız"), ("en", "You are not signed in")):
        r = anon.get("/api/courses", lang=lang)
        assert r.status == 401 and r.json == {"error": text}
    r = anon.get("/api/courses?lang=ru")
    assert r.status == 401 and re.search("[а-я]", r.json["error"])


def test_non_api_errors_are_escaped_html(anon):
    r = anon.get("/no/such/<script>")
    assert r.status == 404 and r.headers["Content-Type"].startswith("text/html")
    assert "<script>" not in r.text


def test_malformed_json_bodies(student):
    assert student.request("POST", "/api/tutor/1/ask", raw=b"{oops", headers={"Content-Type": "application/json"}).status == 400
    assert student.request("POST", "/api/tutor/1/ask", raw=b"[1]", headers={"Content-Type": "application/json"}).status == 400
    nan = student.request("POST", "/api/feedback", raw=b'{"score": 5, "nps": NaN}', headers={"Content-Type": "application/json"})
    assert nan.status == 400 and nan.json["error"] == "Yanlış JSON"


# ---------------------------------------------------------------- DB connections
def test_every_request_gives_back_its_database_connection(app_db, monkeypatch):
    # Task 49 (I-31): a request takes a kept connection or a new one and gives it back, kept or closed
    taken, given = [], []
    real_take, real_give = common.store.take, common.store.give
    monkeypatch.setattr(common.store, "take", lambda: taken.append(real_take()) or taken[-1])
    monkeypatch.setattr(common.store, "give", lambda c: given.append(c) or real_give(c))
    anon, student = app_db.client(), app_db.client("student")
    anon.get("/api/courses")              # 401 raised in before()
    student.get("/api/analytics")         # 403 raised in before()
    student.get("/api/courses/999")       # 404 raised in the handler
    student.get("/api/courses")           # 200
    # regression: connections opened by before() were never closed when it raised 401/403
    assert taken and given == taken and not any(c.in_transaction for c in given)


# ---------------------------------------------------------------- Task 49 (I-31): a request's connection is kept for the next
def test_a_request_s_connection_is_kept_and_never_outlives_its_database_file(app_db, tmp_path, monkeypatch):
    from zeka.legacy import store
    store.drain()
    c = store.take()
    c.execute("BEGIN IMMEDIATE")
    c.execute("UPDATE settings SET value=value WHERE key='university'")
    store.give(c)                                           # an open transaction is rolled back before the connection is kept
    again = store.take()
    assert again is c and not again.in_transaction
    store.give(again)
    other = tmp_path / "other.db"
    monkeypatch.setattr(store, "DB_PATH", other)            # another database file: the kept connection is not handed out
    fresh = store.take()
    assert fresh is not c and fresh.execute("PRAGMA database_list").fetchone()[2] == str(other)
    fresh.close()
    monkeypatch.undo()
    store.drain()
    last = store.take()
    assert last is not c
    store.give(last)


def test_a_read_on_a_kept_connection_records_no_activity_event(app_db):
    from zeka.legacy import store
    student = app_db.client("student")
    student.get("/api/courses")                             # the connection now counts the sign-in's changes
    c = store.connect()
    try:
        before = c.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    finally:
        c.close()
    for _ in range(3):
        assert student.get("/api/courses").status == 200
    c = store.connect()
    try:
        assert c.execute("SELECT COUNT(*) FROM events").fetchone()[0] == before, "Task 39: a read is not an event"
    finally:
        c.close()


def test_a_committed_act_is_never_a_500_because_its_root_could_not_go_outside_yet(app_db, monkeypatch):
    """Task 49 review: after the commit the root's line is written; a locked database or a full disk there leaves the line
    to audit.export and answers the act as done."""
    import sqlite3
    from types import SimpleNamespace

    from zeka.core import reqctx
    from zeka.legacy import store
    from zeka.modules.integrity import service as integrity

    def locked(c, ids=None):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(integrity, "sink_roots", locked)
    req = SimpleNamespace(db=store.take(), path="/api/journal/x", user=None, changes_from=None, audit_kind=None, first_write=None,
                          held=(0.0, 0.0), method="POST")
    token = reqctx.start()
    reqctx.update(roots=[1])
    try:
        common.after(req, ok=True)
    finally:
        reqctx.reset(token)
    assert req.db is None
