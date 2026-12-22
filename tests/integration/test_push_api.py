"""Push subscriptions (Task 50, CW-02; security amendments SA-03, SA-30, SA-31, SA-39, SA-60).

A browser subscribes with an https endpoint of a known push service and an uncompressed P-256 key; at most five per
person (the oldest goes); an endpoint another person brings moves to them; nothing answers with an endpoint or a key.
Signing out of a session removes what it subscribed; a changed or reset password, signing out everywhere and a
deactivated account remove them all. The open demo, a session waiting for its second factor and an exam session cannot
subscribe; the administrator can turn the channel off.
"""
import json
from pathlib import Path

import pytest

from tests.integration.pushfake import Browser, q, run
from zeka.core import webpush
from zeka.legacy import store
from zeka.modules.comms import service as comms

STRONG = "Yasil-Xezer-Sahil-2026!"


@pytest.fixture(autouse=True)
def _no_subscriptions(app_db):
    run("DELETE FROM push_outbox")
    run("DELETE FROM push_subscriptions")


@pytest.fixture
def student(app_db):
    return app_db.client("student")


def subs(uid=None):
    return q("SELECT * FROM push_subscriptions" + (" WHERE user_id=?" if uid else ""), (uid,) if uid else ())


def test_the_key_route_gives_the_public_key_only(student, anon):
    key = comms.push_key()
    got = student.get("/api/push/key")
    assert got.status == 200 and webpush.unb64u(got.json["key"]) == key["public"]
    assert anon.get("/api/push/key").status == 401
    assert webpush.b64u(key["d"].to_bytes(32, "big")) not in got.text


def test_a_browser_subscribes_and_its_device_is_listed_without_endpoint_or_keys(student):
    b = Browser()
    r = student.post("/api/push/subscribe", b.json(), headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/131.0 Mobile Safari/537.36"})
    assert r.status == 200 and r.json["new"] is True, r.text
    me = student.get("/api/me/push")
    assert me.status == 200
    [d] = me.json["devices"]
    assert d["device"] == "Chrome · Android" and d["service"] == "Google" and d["current"] is True
    for text in (me.text, r.text, student.get("/api/me/notifications").text):
        assert b.endpoint not in text and webpush.b64u(b.auth) not in text and webpush.b64u(b.public) not in text
    assert not {"endpoint", "p256dh", "auth"} & set(d)
    # the same browser again is a quiet refresh: no new device, no notification
    before = q("SELECT COUNT(*) n FROM notifications WHERE user_id=? AND kind='security'", (student.user["id"],))[0]["n"]
    again = student.post("/api/push/subscribe", b.json())
    assert again.json == {"id": r.json["id"], "new": False}
    assert q("SELECT COUNT(*) n FROM notifications WHERE user_id=? AND kind='security'", (student.user["id"],))[0]["n"] == before


def test_a_new_device_tells_its_owner_and_is_audited(student):
    student.post("/api/push/subscribe", Browser("updates.push.services.mozilla.com").json(), headers={"User-Agent": "Firefox/133.0 (Windows NT 10.0)"})
    note = q("SELECT title, body, link FROM notifications WHERE user_id=? AND kind='security' ORDER BY id DESC LIMIT 1", (student.user["id"],))[0]
    assert "Yeni cihaz" in note["title"] and "Firefox" in note["body"] and "Mozilla" in note["body"] and note["link"] == "/profile/notifications"
    assert q("SELECT 1 FROM audit WHERE user_id=? AND action='push_subscribe'", (student.user["id"],))


@pytest.mark.parametrize("endpoint", [
    "http://fcm.googleapis.com/fcm/send/x", "https://fcm.googleapis.com@evil.tld/", "https://fcm.googleapis.com.evil.tld/",
    "https://evilfcm.googleapis.com/", "https://fcm.googleapis.com:8443/", "https://fcm.googleapis.com./", "https://FCM.googleapis.com\\@evil/",
    "https://127.0.0.1/", "https://[::1]/", "https://xn--80ak6aa92e.push.apple.com/x", "https://evil.example/x",
    "https://fcm.googleapis.com/" + "a" * 3000, 7, None])
def test_an_endpoint_that_is_not_a_known_push_service_is_refused(student, endpoint):
    body = {**Browser().json(), "endpoint": endpoint}
    r = student.post("/api/push/subscribe", body, lang="en")
    assert r.status in (400, 413), r.text
    assert not subs(student.user["id"])


def test_keys_that_are_not_a_point_on_the_curve_and_a_16_byte_secret_are_refused(student):
    b = Browser()
    good = b.json()["keys"]
    for keys in ({**good, "p256dh": webpush.b64u(b.public[:-1] + bytes([b.public[-1] ^ 1]))}, {**good, "p256dh": webpush.b64u(bytes(33))},
                 {**good, "auth": webpush.b64u(bytes(15))}, {"p256dh": good["p256dh"]}, "keys", None):
        r = student.post("/api/push/subscribe", {"endpoint": b.endpoint, "keys": keys})
        assert r.status == 400, (keys, r.text)
    assert not subs(student.user["id"])


def test_a_body_over_four_kilobytes_is_refused(student):
    body = {**Browser().json(), "pad": "x" * 5000}
    assert student.post("/api/push/subscribe", body).status == 413


def test_a_sixth_device_removes_the_oldest(student):
    ids = [student.post("/api/push/subscribe", Browser().json()).json["id"] for _ in range(6)]
    assert sorted(s["id"] for s in subs(student.user["id"])) == sorted(ids[1:])


def test_an_endpoint_another_person_brings_moves_to_them(app_db, student):
    b = Browser()
    first = student.post("/api/push/subscribe", b.json()).json["id"]
    c = store.connect()
    try:
        store.notify(c, student.user["id"], "grade", "Qiymət: Fizika")        # queued for the first owner
        c.commit()
    finally:
        c.close()
    assert q("SELECT COUNT(*) n FROM push_outbox WHERE subscription_id=?", (first,))[0]["n"] == 1
    other = app_db.client()
    name = q("SELECT username FROM users WHERE role='student' AND id<>? ORDER BY id LIMIT 1", (student.user["id"],))[0]["username"]
    assert other.post("/api/auth/demo", {"role": "student", "user": name}).status == 200
    moved = other.post("/api/push/subscribe", b.json())
    assert moved.json == {"id": first, "new": True}
    [row] = subs()
    assert row["user_id"] != student.user["id"] and not subs(student.user["id"])
    assert not q("SELECT 1 FROM push_outbox WHERE subscription_id=?", (first,)), "nothing queued for the first owner goes"


def test_someone_else_s_subscription_and_a_missing_one_get_the_same_404(app_db, student):
    mine = student.post("/api/push/subscribe", Browser().json()).json["id"]
    teacher = app_db.client("teacher")
    missing = teacher.delete("/api/push/subscriptions/999999")
    foreign = teacher.delete(f"/api/push/subscriptions/{mine}")
    assert missing.status == foreign.status == 404 and missing.body == foreign.body
    assert subs(student.user["id"])
    assert student.delete(f"/api/push/subscriptions/{mine}").status == 200 and not subs(student.user["id"])


def test_the_open_demo_cannot_subscribe(student, monkeypatch):
    monkeypatch.setenv("ZEKA_ALLOW_OPEN_DEMO", "1")
    r = student.post("/api/push/subscribe", Browser().json(), lang="en")
    assert r.status == 403 and "demo" in r.json["error"].lower()
    assert student.get("/api/push/key").status == 503
    assert student.get("/api/me/push").json["open_demo"] is True
    assert not subs(student.user["id"])


def _session_scope(uid, scope):
    run("UPDATE sessions SET scope=? WHERE user_id=?", (scope, uid))


@pytest.mark.parametrize("scope", ["mfa", "exam:1"])
def test_a_session_without_its_second_factor_or_an_exam_session_cannot_subscribe(app_db, scope):
    s = app_db.client("student")
    _session_scope(s.user["id"], scope)
    try:
        assert s.post("/api/push/subscribe", Browser().json()).status == 403
        assert s.get("/api/me/push").status == 403
    finally:
        _session_scope(s.user["id"], "full")
    assert not subs(s.user["id"])


def test_an_eleventh_new_device_within_an_hour_is_429(student, rate_limits):
    got = [student.post("/api/push/subscribe", Browser().json()).status for _ in range(11)]
    assert got == [200] * 10 + [429]


def test_signing_out_removes_the_subscription_this_session_made(app_db):
    s = app_db.client("student")
    kept = app_db.client("student")
    kept.post("/api/push/subscribe", Browser().json())       # another session of the same person: a sign-in ends the other one
    s = app_db.client("student")
    s.post("/api/push/subscribe", Browser().json())
    before = len(subs(s.user["id"]))
    assert s.post("/api/auth/logout").status == 200
    assert len(subs(s.user["id"])) == before - 1


def test_a_changed_password_removes_every_subscription_and_nothing_more_is_queued(app_db):
    s = app_db.client("student")
    s.post("/api/push/subscribe", Browser().json())
    other = Browser()
    s.post("/api/push/subscribe", other.json())
    assert len(subs(s.user["id"])) == 2
    run("UPDATE users SET password_hash=NULL WHERE id=?", (s.user["id"],))
    r = s.post("/api/auth/password", {"current": "", "new": STRONG})
    assert r.status == 200, r.text
    assert not subs(s.user["id"])
    c = store.connect()
    try:
        store.notify(c, s.user["id"], "grade", "Qiymət: Fizika")
        c.commit()
    finally:
        c.close()
    assert not q("SELECT 1 FROM push_outbox WHERE user_id=? AND status='pending'", (s.user["id"],))
    assert q("SELECT 1 FROM audit WHERE user_id=? AND action='push_dropped' AND detail LIKE '%password_changed%'", (s.user["id"],))


def test_signing_out_everywhere_and_an_administrator_s_reset_remove_them(app_db):
    s = app_db.client("student")
    s.post("/api/push/subscribe", Browser().json())
    assert s.post("/api/me/sessions/end-others").status == 200 and not subs(s.user["id"])
    s.post("/api/push/subscribe", Browser().json())
    admin = app_db.client("admin")
    assert admin.post(f"/api/admin/users/{s.user['id']}/temp-password").status == 200
    assert not subs(s.user["id"])
    run("UPDATE users SET must_change=0 WHERE id=?", (s.user["id"],))


def test_a_deactivated_account_loses_its_subscriptions(app_db):
    s = app_db.client("student")
    s.post("/api/push/subscribe", Browser().json())
    admin = app_db.client("admin")
    assert admin.post(f"/api/directory/users/{s.user['id']}/deactivate").status == 200
    assert not subs(s.user["id"])
    assert admin.post(f"/api/directory/users/{s.user['id']}/activate").status == 200


def test_another_person_signing_in_on_the_browser_stops_the_first_person_s_pushes(app_db):
    s = app_db.client("student")
    s.post("/api/push/subscribe", Browser().json())
    assert subs(s.user["id"])
    assert s.post("/api/auth/demo", {"role": "teacher"}).status == 200          # same browser (cookie), another person
    assert not subs(s.user["id"])


def test_the_administrator_turns_the_channel_off_and_it_is_audited(app_db):
    admin, s = app_db.client("admin"), app_db.client("student")
    st = admin.get("/api/admin/push").json
    assert st["enabled"] is True and st["key_ok"] is True and len(st["fingerprint"]) == 16
    assert s.get("/api/admin/push").status == 403 and s.put("/api/admin/push", {"enabled": False}).status == 403
    assert admin.put("/api/admin/push", {"enabled": "no"}).status == 400
    try:
        assert admin.put("/api/admin/push", {"enabled": False}).json["enabled"] is False
        assert s.post("/api/push/subscribe", Browser().json()).status == 503
        assert s.get("/api/push/key").status == 503
        assert q("SELECT 1 FROM audit WHERE action='push_disabled'")
    finally:
        assert admin.put("/api/admin/push", {"enabled": True}).json["enabled"] is True
    assert s.post("/api/push/subscribe", Browser().json()).status == 200


def test_no_response_ever_carries_the_private_key(app_db):
    """SA-35: every GET route an administrator can call without an id, and the push routes of a student."""
    key = comms.push_key()
    secret = [webpush.b64u(key["d"].to_bytes(32, "big")), key["d"].to_bytes(32, "big").hex(), str(key["d"])]
    admin, student = app_db.client("admin"), app_db.client("student")
    matrix = json.loads((Path(__file__).resolve().parents[1] / "security" / "matrix.json").read_text(encoding="utf-8"))
    paths = sorted(k.split(" ", 1)[1] for k, v in matrix.items() if k.startswith("GET /api/") and "{" not in k
                   and (v["access"] == "any" or isinstance(v["access"], list) and "admin" in v["access"]) and not v["slow"])
    assert "/api/admin/push" in paths and len(paths) > 40
    for path in paths:
        text = admin.get(path).text
        assert not any(x in text for x in secret), path
    for path in ("/api/me/push", "/api/push/key", "/api/me/notifications"):
        assert not any(x in student.get(path).text for x in secret), path
    assert not q("SELECT 1 FROM settings WHERE value LIKE ?", (f"%{secret[0]}%",))
    assert not any(secret[0] in json.dumps(r) for r in q("SELECT detail FROM audit"))


def test_one_s_own_export_names_the_device_and_dates_never_the_address_or_keys(student):
    """SA-38: a subscription's address and keys are a live capability; the queue's text is not exported either."""
    b = Browser()
    student.post("/api/push/subscribe", b.json(), headers={"User-Agent": "Firefox/133.0 (Windows NT 10.0)"})
    c = store.connect()
    try:
        store.notify(c, student.user["id"], "deadline", "Son tarix sabah 09:00: Laboratoriya işi 3", "Fizika", "/student/work/7")
        c.commit()
    finally:
        c.close()
    r = student.get("/api/me/export")
    assert r.status == 200
    t = r.json["tables"]
    [s] = t["push_subscriptions"]
    assert s["host"] == "fcm.googleapis.com" and "Firefox" in s["agent"] and s["created_at"]
    assert not {"endpoint", "p256dh", "auth", "session_id"} & set(s)
    assert t["push_outbox"] and not any({"payload", "topic"} & set(x) for x in t["push_outbox"])
    assert b.endpoint not in r.text and webpush.b64u(b.auth) not in r.text and "Laboratoriya işi 3" not in json.dumps(t["push_outbox"])
