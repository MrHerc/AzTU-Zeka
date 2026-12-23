"""The job push.send (Task 50, CW-04; security amendments SA-32, SA-33, SA-35, SA-37, SA-38, SA-60).

A fake push service stands in for ``comms.service._post`` (tests/integration/pushfake.py): the network is never reached
and the list of push services is never widened. It opens each body with the browser's keys, so a test reads what the
phone would show. ``_post`` itself is tested against a plain local HTTP server: no redirect is followed and at most 4 KB
of an answer is read.
"""
import http.client
import http.server
import json
import ssl
import threading
import time
from datetime import datetime, timedelta

import pytest

from tests.integration.pushfake import Browser, PushService, q, run
from zeka.core import clock, ops, webpush
from zeka.core.i18n import S
from zeka.legacy import store
from zeka.modules.comms import service as comms


@pytest.fixture(autouse=True)
def _clean(app_db):
    run("DELETE FROM push_outbox")
    run("DELETE FROM push_subscriptions")
    yield
    left = q("SELECT id, status FROM push_outbox WHERE status<>'pending' AND payload IS NOT NULL")
    assert not left, f"an ended row keeps its text (SA-38): {left}"


@pytest.fixture
def student(app_db):
    s = app_db.client("student")
    run("UPDATE users SET prefs='{}', status='active' WHERE id=?", (s.user["id"],))
    return s


@pytest.fixture
def service(monkeypatch):
    svc = PushService()
    monkeypatch.setattr(comms, "_post", svc)
    return svc


def subscribe(client, service=None, host="fcm.googleapis.com") -> Browser:
    b = Browser(host)
    assert client.post("/api/push/subscribe", b.json()).status == 200
    if service is not None:
        service.add(b)
    run("DELETE FROM push_outbox")            # the new-device notice of earlier browsers
    return b


def notify(uid, kind="grade", title="Yeni qiymət: Fizika", body="", link="/student/courses/1", times=1, **kw):
    c = store.connect()
    try:
        for _ in range(times):
            store.notify(c, uid, kind, title, body, link, **kw)
        c.commit()
    finally:
        c.close()


def job(now=None) -> str:
    c = store.connect()
    try:
        return comms.send_push(c, now)
    finally:
        c.close()


def rows(uid=None):
    return q("SELECT * FROM push_outbox" + (" WHERE user_id=?" if uid else "") + " ORDER BY id", (uid,) if uid else ())


def test_a_push_arrives_encrypted_in_the_recipient_s_language_with_a_vapid_token(student, service):
    uid = student.user["id"]
    b = subscribe(student, service)
    run("UPDATE users SET prefs=? WHERE id=?", (json.dumps({"lang": "en"}), uid))
    c = store.connect()
    try:
        comms.send_test(c, uid, "pytest")
        c.commit()
    finally:
        c.close()
    out = job()
    assert out.startswith("sent 1"), out
    [got] = service.seen
    assert got["host"] == "fcm.googleapis.com" and got["path"] == b.path
    msg = got["message"]
    from zeka.modules.comms import domain as cd           # MRG-SEC-6: a security notice's push carries its kind's name
    assert msg["title"] == S(cd.KINDS["security"], "en") != cd.KINDS["security"]
    assert msg["link"] == "/notifications" and msg["kind"] == "security" and msg["body"] == ""
    h = got["headers"]
    assert h["Content-Encoding"] == "aes128gcm" and h["Content-Type"] == "application/octet-stream"
    assert h["Urgency"] == "high" and 0 < int(h["TTL"]) <= 24 * 3600 and 0 < len(h["Topic"]) <= 32
    now = int(clock.now().timestamp())
    claims = webpush.vapid_verify(h["Authorization"], now, aud="https://fcm.googleapis.com")
    assert claims["exp"] - now <= 12 * 3600 and claims["sub"] and webpush.unb64u(claims["k"]) == comms.push_key()["public"]
    [r] = rows(uid)
    assert r["status"] == "sent" and r["payload"] is None and r["attempts"] == 1 and r["sent_at"] and r["last_status"] == 201
    assert q("SELECT last_ok_at FROM push_subscriptions")[0]["last_ok_at"]
    assert job() == "nothing due"


def test_two_pushes_of_one_message_are_encrypted_differently(student, service):
    subscribe(student, service)
    notify(student.user["id"], times=2)
    job()
    a, b = service.seen
    assert a["message"] == b["message"] and a["body"] != b["body"] and a["body"][:16] != b["body"][:16]


def test_no_score_reaches_the_lock_screen_even_when_the_notification_has_one(student, service):
    subscribe(student, service)
    notify(student.user["id"], "grade", "Yeni qiymət: Fizika", "Bal: 87 / 100")
    notify(student.user["id"], "deadline", "Son tarix sabah 09:00: Laboratoriya işi 3", "Fizika")
    job()
    grade, deadline = (s["message"] for s in service.seen)
    assert grade["body"] == "" and "87" not in json.dumps(grade) and grade["title"] == "Yeni qiymət: Fizika"
    assert deadline["body"] == "Fizika"


@pytest.mark.parametrize("status", [404, 410])
def test_a_subscription_the_push_service_no_longer_knows_is_removed(student, service, status):
    subscribe(student, service)
    notify(student.user["id"])
    service.status = status
    assert "gone 1" in job()
    assert not q("SELECT 1 FROM push_subscriptions") and not rows()


def test_a_busy_push_service_keeps_the_row_for_its_retry_after(student, service):
    subscribe(student, service)
    notify(student.user["id"])
    service.status, service.retry_after = 503, "120"
    t = clock.now()
    assert "waiting 1" in job(t)
    [r] = rows()
    assert r["status"] == "pending" and r["attempts"] == 1 and r["last_status"] == 503 and r["payload"]
    wait = (datetime.fromisoformat(r["next_at"]) - t).total_seconds()
    assert 115 <= wait <= 180, wait
    service.status, service.retry_after = 429, None                     # no Retry-After: one minute, then two
    assert job(t + timedelta(seconds=wait + 1)).startswith("sent 0")
    [r] = rows()
    assert r["attempts"] == 2 and r["status"] == "pending"
    service.status = 201
    assert job(t + timedelta(minutes=10)).startswith("sent 1")


def test_a_redirect_is_not_followed_and_the_row_waits(student, service):
    subscribe(student, service)
    notify(student.user["id"])
    service.status = 302
    job()
    [r] = rows()
    assert r["status"] == "pending" and r["last_status"] == 302 and len(service.seen) == 1


def test_a_request_the_push_service_refuses_fails_and_warns_the_operator(student, service):
    subscribe(student, service)
    notify(student.user["id"])
    service.status = 403
    assert "failed 1" in job()
    [r] = rows()
    assert r["status"] == "failed" and r["payload"] is None and r["last_status"] == 403
    c = store.connect()
    try:
        x = ops._push(c, clock.now())
    finally:
        c.close()
    assert x["ok"] is False and x["rejected"] == 1


def test_six_hundred_pushes_go_in_three_runs(student, service):
    for _ in range(3):
        subscribe(student, service)
    notify(student.user["id"], "assignment", times=200)
    assert len(rows()) == 600
    outs = [job() for _ in range(3)]
    assert all(o.startswith("sent 200") for o in outs), outs
    assert job() == "nothing due" and len(service.seen) == 600 and all(s["message"] for s in service.seen)


def test_a_row_that_cannot_be_encrypted_fails_alone(student, service):
    good = subscribe(student, service)
    subscribe(student, service)
    bad = q("SELECT id FROM push_subscriptions WHERE endpoint<>?", (good.endpoint,))[0]["id"]
    run("UPDATE push_subscriptions SET p256dh=? WHERE id=?", (webpush.b64u(b"\x04" + bytes(64)), bad))
    notify(student.user["id"])
    first = q("SELECT id FROM push_outbox WHERE subscription_id<>?", (bad,))[0]["id"]
    for _ in range(198):
        run("INSERT INTO push_outbox(subscription_id,user_id,kind,payload,urgency,topic,next_at,expires_at,created_at) "
            "SELECT subscription_id,user_id,kind,payload,urgency,topic,next_at,expires_at,created_at FROM push_outbox WHERE id=?", (first,))
    assert len(rows()) == 200
    out = job()
    assert out.startswith("sent 199") and "failed 1" in out, out
    [r] = q("SELECT * FROM push_outbox WHERE subscription_id=?", (bad,))
    assert r["status"] == "failed" and r["last_error"] == "encryption: WebPushError" and r["payload"] is None


def test_an_account_or_a_kind_turned_off_after_queueing_gets_nothing(student, service):
    subscribe(student, service)
    notify(student.user["id"])
    assert student.put("/api/me/notifications", {"push": {"grade": False}}).status == 200
    assert "dropped 1" in job()
    assert student.put("/api/me/notifications", {"push": {"grade": True}}).status == 200
    notify(student.user["id"])
    run("UPDATE users SET status='inactive' WHERE id=?", (student.user["id"],))
    try:
        assert "dropped 1" in job()
    finally:
        run("UPDATE users SET status='active' WHERE id=?", (student.user["id"],))
    assert not service.seen and {r["status"] for r in rows()} == {"dropped"}


def test_an_exam_in_progress_holds_the_push_until_it_ends(student, service):
    uid = student.user["id"]
    subscribe(student, service)
    run("INSERT INTO exam_attempts(exam_id,student_id,started_at,deadline_at,status) VALUES(990001,?,?,?,'in_progress')",
        (uid, store.iso(store.now()), store.iso(store.now() + timedelta(hours=1))))
    try:
        notify(uid)
        t = clock.now()                     # after the row: one queued in the next second is not due yet
        assert "held 1" in job(t) and not service.seen
        [r] = rows()
        assert r["status"] == "pending" and datetime.fromisoformat(r["next_at"]) > t
        run("UPDATE exam_attempts SET status='submitted' WHERE exam_id=990001")
        assert job(t + timedelta(minutes=6)).startswith("sent 1")
    finally:
        run("DELETE FROM exam_attempts WHERE exam_id=990001")


def test_quiet_hours_hold_a_push_until_they_end_or_drop_one_that_would_be_stale(student, service):
    uid = student.user["id"]
    subscribe(student, service)
    local = clock.now().astimezone(clock.zone())
    start, end = (local - timedelta(hours=1)).strftime("%H:%M"), (local + timedelta(hours=2)).strftime("%H:%M")
    assert student.put("/api/me/notifications", {"quiet": {"from": start, "to": end}}).status == 200
    notify(uid)
    notify(uid, push_until=store.now() + timedelta(hours=1))          # worth nothing after the quiet hours
    t = clock.now()
    out = job(t)
    assert "held 1" in out and "expired 1" in out and not service.seen, out
    held = [r for r in rows() if r["status"] == "pending"][0]
    ends = datetime.fromisoformat(held["next_at"]).astimezone(clock.zone())
    assert ends.strftime("%H:%M") == end and ends > t
    assert job(ends + timedelta(minutes=1)).startswith("sent 1")


def test_a_push_older_than_its_lifetime_is_dropped_unsent(student, service):
    subscribe(student, service)
    notify(student.user["id"])
    assert "expired 1" in job(clock.now() + timedelta(hours=25))
    assert not service.seen and rows()[0]["status"] == "expired"


def test_nothing_is_sent_while_the_channel_is_off_or_the_demo_is_open(student, service, monkeypatch):
    subscribe(student, service)
    notify(student.user["id"])
    c = store.connect()
    try:
        store.set_setting(c, "push", {"enabled": False})
        c.commit()
        assert job() == "push is off"
        monkeypatch.setenv("ZEKA_ALLOW_OPEN_DEMO", "1")
        store.set_setting(c, "push", {"enabled": True})
        c.commit()
        assert job() == "push is off"
    finally:
        store.set_setting(c, "push", {"enabled": True})
        c.commit()
        c.close()
    assert not service.seen and rows()[0]["status"] == "pending"


def test_in_prod_a_push_service_that_resolves_to_a_private_address_is_not_contacted(student, service, monkeypatch):
    subscribe(student, service)
    notify(student.user["id"])
    monkeypatch.setattr(comms.config, "prod", lambda: True)
    monkeypatch.setattr(comms.socket, "getaddrinfo", lambda host, port: [(2, 1, 6, "", ("10.0.0.7", 443))])
    job()
    [r] = rows()
    assert not service.seen and r["status"] == "pending" and r["last_error"] == "PermissionError"


def test_tls_is_verified():
    assert comms._TLS.verify_mode == ssl.CERT_REQUIRED and comms._TLS.check_hostname is True


class _Local(http.server.BaseHTTPRequestHandler):
    hits: list = []

    def do_POST(self):                         # noqa: N802
        self.hits.append(self.path)
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_address[1]}/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path == "/big":
            self.send_response(201)
            self.send_header("Content-Length", str(1 << 20))
            self.end_headers()
            try:
                self.wfile.write(b"x" * (1 << 20))
            except OSError:
                pass
        else:
            self.send_response(201)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


def test_post_follows_no_redirect_and_reads_at_most_four_kilobytes(monkeypatch):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Local)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(comms, "_connect", lambda host: http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5))
    _Local.hits = []
    try:
        conns: dict = {}
        assert comms._post("push.example", "/ok", {}, b"x", conns) == (201, None)
        assert "push.example" in conns, "an answer read whole keeps its connection"
        assert comms._post("push.example", "/redirect", {}, b"x", conns)[0] == 302
        started = time.monotonic()
        assert comms._post("push.example", "/big", {}, b"x", conns)[0] == 201
        assert time.monotonic() - started < 3 and "push.example" not in conns, "the rest is not read: the connection is closed"
        assert _Local.hits == ["/ok", "/redirect", "/big"], "the redirect was not followed"
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_push_stays_small_whatever_the_notification_s_length(student, service):
    """SA-33: a lock screen gets a short title and text; the encrypted body stays within 3 KB (one record, RFC 8291)."""
    subscribe(student, service)
    notify(student.user["id"], "announcement", "Elan: " + "ə" * 3000, "Mətn " * 2000)
    job()
    [s] = service.seen
    assert len(s["message"]["title"]) <= 120 and len(s["message"]["body"]) <= 300
    assert len(json.dumps(s["message"], ensure_ascii=False).encode()) <= 3072 and len(s["body"]) <= 3072 + 86 + 17
