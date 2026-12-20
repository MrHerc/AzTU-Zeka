"""Who acts, from where, in which session and role, under which request id (Task 49, I-08; SA-26), and the minimal alert
recorder (I-10; SA-27): one row per rule, actor, course and hour, told once to the university-wide academic office."""
import http.client
import re
import threading
from datetime import timedelta

import pytest

from zeka.core import jobs, reqctx
from zeka.core.web import Router, make_server
from zeka.legacy import store
from zeka.modules.integrity import service as integrity

HEX32 = re.compile(r"^[0-9a-f]{32}$")


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


# ---------------------------------------------------------------- the dispatcher: a fresh context per request (SA-26)
def test_a_keep_alive_connection_s_next_request_never_inherits_the_last_one_s_context(tmp_path):
    seen = []
    router = Router()

    @router("GET", "/api/ctx", auth=False)
    def ctx(req):
        seen.append(dict(reqctx.get()))
        return {"ok": True}

    def before(req, roles, auth):
        if req.headers.get("X-Signed-In"):                 # stands in for a session cookie
            reqctx.update(actor_id=7, role="teacher", session="a1b2c3d4")

    srv = make_server(0, router, tmp_path, before, lambda req, ok: None, log=lambda m: None)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
        ids = []
        for headers in ({"X-Signed-In": "1"}, {"X-Request-Id": "forged\\nline"}):
            conn.request("GET", "/api/ctx", headers=headers)
            r = conn.getresponse()
            r.read()
            assert r.status == 200 and r.getheader("Connection") != "close"
            ids.append(r.getheader("X-Request-Id"))
        conn.close()
    finally:
        srv.shutdown()
        srv.server_close()
    assert seen[0]["session"] == "a1b2c3d4" and seen[0]["actor_id"] == 7 and seen[0]["ip"] == "127.0.0.1"
    assert seen[1]["session"] is None and seen[1]["actor_id"] is None and seen[1]["role"] == "system", "nothing of the last request"
    assert all(HEX32.match(x) for x in ids) and ids[0] != ids[1] and [s["request_id"] for s in seen] == ids
    assert "forged" not in ids[1], "the client's request id is never taken"
    assert reqctx.get() == reqctx.SYSTEM, "the test's own thread is untouched"


def test_an_audit_row_names_the_address_the_session_the_role_and_the_request(app_db):
    teacher = app_db.client("teacher")
    r = teacher.post("/api/me/sessions/end-others", headers={"X-Request-Id": "not-mine"})
    assert r.status == 200
    row = q("SELECT * FROM audit WHERE action='sessions_ended' ORDER BY id DESC LIMIT 1")[0]
    assert row["request_id"] == r.headers["X-Request-Id"] and HEX32.match(row["request_id"])
    assert (row["ip"], row["role"], len(row["session"] or "")) == ("127.0.0.1", "teacher", 8)
    sid = q("SELECT id_hash FROM sessions WHERE user_id=? ORDER BY id DESC LIMIT 1", (teacher.user["id"],))[0]["id_hash"]
    assert sid.startswith(row["session"]), "the first 8 characters of the session's hash, never the session id"


def test_a_command_and_a_job_write_as_the_system(app_db, tmp_path, monkeypatch):
    import manage
    code = q("SELECT code FROM faculties ORDER BY id LIMIT 1")[0]["code"]
    assert manage.main(["activation-codes", "--faculty", code, "--out", str(tmp_path / "codes.csv")]) == 0
    row = q("SELECT * FROM audit WHERE action='activation_codes' ORDER BY id DESC LIMIT 1")[0]
    assert (row["role"], row["request_id"], row["ip"], row["session"]) == ("system", "cli:activation-codes", None, None)

    def job(c):
        store.audit(c, None, "job_probe", "system", "")
    monkeypatch.setitem(jobs.REGISTRY, "probe.audit", jobs.Job("probe.audit", timedelta(minutes=1), job))
    c = store.connect()
    try:
        assert jobs.run_due(c, "test", names=["probe.audit"]) == [("probe.audit", "ok")]
    finally:
        c.close()
    row = q("SELECT * FROM audit WHERE action='job_probe' ORDER BY id DESC LIMIT 1")[0]
    assert (row["role"], row["request_id"]) == ("system", "job:probe.audit")
    assert reqctx.get() == reqctx.SYSTEM


# ---------------------------------------------------------------- the alert recorder (I-10, SA-27)
@pytest.fixture
def office_ids():
    return {r["id"] for r in q("SELECT id FROM users WHERE role='academic_office' AND status='active' UNION SELECT g.user_id FROM role_grants g "
                               "WHERE g.role='academic_office' AND g.scope_type IS NULL")}


def _alert(**kw):
    c = store.connect()
    try:
        out = integrity.alert(c, **kw)
        c.commit()
        return out
    finally:
        c.close()


def test_the_same_alert_twice_in_an_hour_is_one_row_counted_and_told_once(app_db, office_ids):
    before = q("SELECT COUNT(*) n FROM notifications WHERE kind='integrity'")[0]["n"]
    first = _alert(rule="out_of_scope", severity="high", actor_id=12, course_id=1, detail="sınaq")
    again = _alert(rule="out_of_scope", severity="high", actor_id=12, course_id=1, detail="sınaq")
    assert first and again is None
    rows = q("SELECT * FROM integrity_alerts WHERE id=?", (first,))
    assert rows[0]["count"] == 2 and rows[0]["severity"] == "high"
    told = q("SELECT user_id, title, body FROM notifications WHERE kind='integrity' ORDER BY id DESC LIMIT ?",
             (q("SELECT COUNT(*) n FROM notifications WHERE kind='integrity'")[0]["n"] - before,))
    assert {t["user_id"] for t in told} == office_ids and len(told) == len(office_ids), "once each, the office only"
    assert all("sınaq" not in (t["title"] + (t["body"] or "")) and "ELM-2105" in t["body"] for t in told), \
        "the rule and the course's code, never the detail (SA-28)"
    other = _alert(rule="out_of_scope", severity="high", actor_id=12, course_id=2)
    assert other and other != first, "another course is another row"


def test_an_alert_about_the_academic_office_or_a_critical_one_also_reaches_leadership_never_the_admin(app_db, office_ids):
    leaders = {r["id"] for r in q("SELECT id FROM users WHERE role='leader'")}
    admins = {r["id"] for r in q("SELECT id FROM users WHERE role='admin'")}
    actor = sorted(office_ids)[0]
    start = q("SELECT COALESCE(MAX(id), 0) n FROM notifications")[0]["n"]
    _alert(rule="new_factor_action", severity="high", actor_id=actor, course_id=3)
    told = {r["user_id"] for r in q("SELECT user_id FROM notifications WHERE kind='integrity' AND id>?", (start,))}
    assert actor not in told and leaders <= told and not told & admins, "the actor is not the one who hears of it"
    admin = sorted(admins)[0]                       # an administrator with leadership's role too (allowed) is still not told
    c = store.connect()
    c.execute("INSERT INTO role_grants(user_id, role, granted_at) VALUES(?, 'leader', 'x')", (admin,))
    c.commit()
    c.close()
    try:
        start = q("SELECT COALESCE(MAX(id), 0) n FROM notifications")[0]["n"]
        _alert(rule="oversight_account", severity="critical", actor_id=None, course_id=None)
        told = {r["user_id"] for r in q("SELECT user_id FROM notifications WHERE kind='integrity' AND id>?", (start,))}
        assert office_ids | leaders <= told and not told & admins
    finally:
        c = store.connect()
        c.execute("DELETE FROM role_grants WHERE user_id=? AND role='leader'", (admin,))
        c.commit()
        c.close()


def test_an_alert_is_never_deleted_nor_rewritten_and_is_acknowledged_once(app_db):
    import sqlite3
    aid = _alert(rule="out_of_scope", severity="high", actor_id=12, course_id=4)
    c = store.connect()
    try:
        for bad in ("DELETE FROM integrity_alerts WHERE id=?", "UPDATE integrity_alerts SET detail='x' WHERE id=?",
                    "UPDATE integrity_alerts SET count=0 WHERE id=?", "UPDATE integrity_alerts SET severity='info' WHERE id=?"):
            with pytest.raises(sqlite3.IntegrityError):
                c.execute(bad, (aid,))
        c.execute("UPDATE integrity_alerts SET ack_by=10, ack_at='2026-11-19T10:00:00', ack_note='Yoxlandı' WHERE id=?", (aid,))
        with pytest.raises(sqlite3.IntegrityError):
            c.execute("UPDATE integrity_alerts SET ack_note='Başqa qeyd' WHERE id=?", (aid,))
        c.rollback()
    finally:
        c.close()
    with pytest.raises(ValueError):
        _alert(rule="no_such_rule", severity="high")


def test_with_no_academic_office_to_tell_leadership_and_the_security_contact_hear_of_it(app_db, monkeypatch):
    """SA-27: an alert never goes nowhere; the administrator is never the one told."""
    monkeypatch.setenv("ZEKA_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("ZEKA_SMTP_TLS", "none")
    monkeypatch.setenv("ZEKA_SECURITY_CONTACT", "mailto:security@aztu.example")
    held = q("SELECT id, role FROM role_grants WHERE role='academic_office'")
    office = q("SELECT id FROM users WHERE role='academic_office'")
    c = store.connect()
    try:
        c.execute("BEGIN IMMEDIATE")
        c.execute("UPDATE users SET status='inactive' WHERE role='academic_office' OR id IN (SELECT user_id FROM role_grants WHERE role='academic_office')")
        start = c.execute("SELECT COALESCE(MAX(id), 0) FROM notifications").fetchone()[0]
        mail = c.execute("SELECT COALESCE(MAX(id), 0) FROM outbox").fetchone()[0]
        integrity.alert(c, "out_of_scope", "high", actor_id=12, course_id=5)
        told = {r[0] for r in c.execute("SELECT user_id FROM notifications WHERE kind='integrity' AND id>?", (start,))}
        to = [r[0] for r in c.execute("SELECT address FROM outbox WHERE id>?", (mail,))]
        c.rollback()
    finally:
        c.close()
    leaders = {r["id"] for r in q("SELECT id FROM users WHERE role='leader'")}
    assert held or office, "the demo has an academic office to switch off"
    assert told == leaders and 12 not in told and "security@aztu.example" in to
