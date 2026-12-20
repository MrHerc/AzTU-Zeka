"""Two administrators for a staff account (Task 49, I-17; security amendments SA-01, SA-02, SA-03, SA-24; N2, N7, N10).

In prod one administrator does not give a staff account a way in or change what it may do: the direct route answers 409
second_admin_required, a request is opened, and a different active administrator approves it with the second
factor's code. The demo keeps one administrator (it asks no second factor either)."""
import json
import threading
import types
from datetime import timedelta

import pytest

from zeka.core import config
from zeka.legacy import store
from zeka.modules.identity import domain, recovery, requests

from .staff_accounts import code, demo_login, patch_clock, q, run, secure, sign_in, uid

REASON = "Müəllim parolunu unudub, ərizə ilə müraciət etdi"


@pytest.fixture(autouse=True)
def setup(app_db, monkeypatch):
    patch_clock(monkeypatch)
    monkeypatch.setattr(config, "MODE", "prod")
    monkeypatch.delenv("ZEKA_SMTP_HOST", raising=False)
    run("UPDATE admin_requests SET status='cancelled' WHERE status='pending'")


@pytest.fixture
def admins(app_db):
    """Three administrators signed in with their second factor: (client, secret) each."""
    out = []
    for name in ("adm.alpha", "adm.beta", "adm.gamma"):
        secret = secure(name, "admin")
        out.append((sign_in(app_db, name, secret), secret))
    return out


@pytest.fixture
def mail_on(monkeypatch):
    """E-mail configured; what the job sends is kept here instead of leaving."""
    monkeypatch.setenv("ZEKA_SMTP_HOST", "smtp.example.org")
    sent = []
    monkeypatch.setattr(recovery.mail, "connect", lambda cfg: types.SimpleNamespace(quit=lambda: None, close=lambda: None))
    monkeypatch.setattr(recovery.mail, "send", lambda conn, cfg, to, subject, text, lang="az": sent.append((to, subject, text)))
    return sent


def ask(client, kind, user_id, payload=None, reason=REASON):
    return client.post("/api/admin/requests", {"kind": kind, "user_id": user_id, "payload": payload or {}, "reason": reason})


def approve(client, secret, rid):
    return client.post(f"/api/admin/requests/{rid}/approve", {"code": code(secret)})


def test_a_staff_member_s_temporary_password_is_a_request_another_administrator_approves(app_db, admins, mail_on):
    (a, a_secret), (b, b_secret), _ = admins
    teacher = uid(demo_login("teacher"))
    run("UPDATE users SET email='muellim@aztu.edu.az', email_changed_at=NULL WHERE id=?", (teacher,))
    before = q("SELECT password_hash FROM users WHERE id=?", (teacher,))[0]["password_hash"]
    r = a.post(f"/api/admin/users/{teacher}/temp-password")
    assert r.status == 409 and r.json["code"] == "second_admin_required"
    assert r.json["requests"] == [{"kind": "temp_password", "user_id": teacher, "payload": {}}]
    assert q("SELECT password_hash FROM users WHERE id=?", (teacher,))[0]["password_hash"] == before, "nothing written"
    assert ask(a, "temp_password", teacher, reason="xxx").status == 400, "a reason of ten characters"
    opened = ask(a, "temp_password", teacher)
    assert opened.status == 200 and opened.json["status"] == "pending"
    rid = opened.json["id"]
    assert opened.json["delivery"]["link"] is True and opened.json["delivery"]["email"] == "muellim@aztu.edu.az"
    assert ask(a, "temp_password", teacher).status == 409, "one open request of a kind per account"
    assert q("SELECT 1 FROM notifications WHERE user_id=? AND kind='security' AND link='/profile'", (teacher,)), "the owner hears of it"
    assert approve(a, a_secret, rid).status == 403, "the requester never approves"
    assert b.post(f"/api/admin/requests/{rid}/approve", {}).json["code"] == "step_up_required"
    assert b.post("/api/auth/step-up", {"code": code(b_secret)}).status == 200
    assert b.post(f"/api/admin/requests/{rid}/approve", {}).json["code"] == "code_required", "SA-24: the code in the request itself"
    done = approve(b, b_secret, rid)
    assert done.status == 200 and done.json["result"] == "link" and "password" not in done.json, "nobody sees the password"
    row = q("SELECT * FROM users WHERE id=?", (teacher,))[0]
    assert row["password_hash"] is None and not q("SELECT 1 FROM sessions WHERE user_id=?", (teacher,))
    assert q("SELECT status, decided_by, result FROM admin_requests WHERE id=?", (rid,))[0] == {"status": "approved", "decided_by": b.user["id"],
                                                                                              "result": "link"}
    assert q("SELECT 1 FROM integrity_alerts WHERE rule='temp_password' AND actor_id=?", (b.user["id"],))
    c = store.connect()
    try:
        assert recovery.send_links(c).startswith("sent 1")
    finally:
        c.close()
    to, _, text = mail_on[-1]
    assert to == "muellim@aztu.edu.az" and f"{app_db.url}/#/reset/" in text and "24" in text
    token = text.split("/#/reset/")[1].split()[0]
    link = q("SELECT * FROM password_resets WHERE user_id=? AND status='sent'", (teacher,))[0]
    assert link["kind"] == "admin" and link["token_hash"] == domain.token_hash(token) and link["request_id"] == rid
    assert app_db.client().post("/api/auth/reset", {"token": token, "password": "yeni çox uzun parol 2026"}).status == 200, \
        "a link two administrators approved needs no second factor"
    assert app_db.client().post("/api/auth/login", {"login": demo_login("teacher"), "password": "yeni çox uzun parol 2026"}).status == 200


def done_notices(uid_: int) -> int:
    return q("SELECT COUNT(*) n FROM notifications WHERE user_id=? AND kind='security' AND title LIKE '%icra edildi%'", (uid_,))[0]["n"]


def test_with_no_address_the_approver_sees_the_password_once_and_the_alert_is_high(app_db, admins):
    (a, _), (b, b_secret), _ = admins
    teacher = uid(demo_login("teacher"))
    rid = ask(a, "temp_password", teacher).json["id"]
    told = done_notices(teacher)
    done = approve(b, b_secret, rid)                                   # e-mail is off: no link can go
    assert done.status == 200 and done.json["result"] == "shown" and len(done.json["password"]) == 23
    assert done_notices(teacher) == told + 1, "WALK-INT-4: the owner hears once"
    assert q("SELECT must_change FROM users WHERE id=?", (teacher,))[0]["must_change"] == 1
    assert q("SELECT severity FROM integrity_alerts WHERE rule='temp_password_shown' AND actor_id=?", (b.user["id"],))[0]["severity"] == "high"
    assert app_db.client().post("/api/auth/login", {"login": demo_login("teacher"), "password": done.json["password"]}).status == 200
    office = uid(demo_login("office"))                                # holds the academic office's grant: told of alerts
    rid = ask(a, "temp_password", office).json["id"]
    assert approve(b, b_secret, rid).status == 200
    assert q("SELECT severity FROM integrity_alerts WHERE rule='oversight_account' AND actor_id=?", (b.user["id"],))[0]["severity"] == "critical", \
        "SA-27: leadership and the security contact hear of it"


def test_an_address_set_this_week_gets_no_link_and_the_approver_sees_who_set_it(app_db, admins, mail_on):
    (a, _), (b, b_secret), _ = admins
    teacher = uid(demo_login("teacher"))
    run("UPDATE users SET email='yeni@aztu.edu.az', email_changed_at=?, email_changed_by=? WHERE id=?",
        (store.iso(store.now() - timedelta(days=2)), a.user["id"], teacher))
    opened = ask(a, "temp_password", teacher).json
    assert opened["delivery"]["link"] is False and opened["delivery"]["changed_by"] == "Sınaq adm.alpha", "SA-03"
    assert approve(b, b_secret, opened["id"]).json["result"] == "shown"


def test_the_account_the_request_is_about_never_approves_it(app_db, admins):
    (a, _), (b, b_secret), (g, g_secret) = admins
    rid = ask(a, "mfa_reset", b.user["id"]).json["id"]
    r = approve(b, b_secret, rid)
    assert r.status == 403, "SA-03: with two administrators the target would approve its own reset"
    told = done_notices(b.user["id"])
    assert approve(g, g_secret, rid).status == 200
    assert done_notices(b.user["id"]) == told + 1, "WALK-INT-4: the owner hears once"
    assert q("SELECT totp_secret FROM users WHERE id=?", (b.user["id"],))[0]["totp_secret"] is None
    assert ask(a, "temp_password", a.user["id"]).status == 403, "nobody asks for their own account"


def test_a_change_of_the_account_after_the_request_refuses_the_approval(app_db, admins):
    (a, _), (b, b_secret), _ = admins
    teacher = uid(demo_login("teacher"))
    rid = ask(a, "temp_password", teacher).json["id"]
    run("UPDATE users SET email='baskasi@example.org' WHERE id=?", (teacher,))
    r = approve(b, b_secret, rid)
    assert r.status == 409 and r.json["code"] == "stale"
    assert q("SELECT status FROM admin_requests WHERE id=?", (rid,))[0]["status"] == "pending"


def test_two_approvals_at_once_carry_it_out_once(app_db, admins):
    (a, _), (b, b_secret), (g, g_secret) = admins
    secure(demo_login("office"))
    office = uid(demo_login("office"))
    rid = ask(a, "mfa_reset", office).json["id"]
    codes = {"b": code(b_secret), "g": code(g_secret)}
    out = {}

    def go(name, client):
        out[name] = client.post(f"/api/admin/requests/{rid}/approve", {"code": codes[name]}).status
    threads = [threading.Thread(target=go, args=x) for x in (("b", b), ("g", g))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(out.values()) == [200, 409], out
    assert q("SELECT COUNT(*) n FROM audit WHERE action='mfa_reset' AND detail LIKE ?", (f"{demo_login('office')} · %",))[0]["n"] >= 1
    assert q("SELECT COUNT(*) n FROM audit WHERE action='admin_request_approved' AND detail LIKE ?", (f"#{rid} · %",))[0]["n"] == 1


def test_fewer_than_two_active_administrators_leave_no_one_to_approve(app_db, admins, capsys):
    import manage
    (a, _), _, _ = admins
    others = [x["id"] for x in q("SELECT id FROM users WHERE role='admin' AND status='active' AND id<>?", (a.user["id"],))]
    run(f"UPDATE users SET status='disabled' WHERE id IN ({','.join('?' * len(others))})", tuple(others))
    try:
        r = ask(a, "temp_password", uid(demo_login("teacher")))
        assert r.status == 409 and "İkinci aktiv administrator" in r.json["error"]
        capsys.readouterr()
        assert manage.main(["status"]) == 0
        out = capsys.readouterr().out
        assert "active admins: 1" in out and "WARNING" in out and "e-mail: off" in out
    finally:
        run(f"UPDATE users SET status='active' WHERE id IN ({','.join('?' * len(others))})", tuple(others))


def test_a_staff_account_s_role_address_and_department_change_by_two_administrators(app_db, admins, mail_on):
    (a, _), (b, b_secret), _ = admins
    teacher = uid(demo_login("teacher"))
    run("UPDATE users SET email='kohne@aztu.edu.az' WHERE id=?", (teacher,))
    r = a.put(f"/api/directory/users/{teacher}", {"email": "yeni.unvan@aztu.edu.az", "full_name": "Müəllim Yeni"})
    assert r.status == 409 and r.json["requests"] == [{"kind": "email_change", "user_id": teacher, "payload": {"email": "yeni.unvan@aztu.edu.az"}}]
    assert q("SELECT email FROM users WHERE id=?", (teacher,))[0]["email"] == "kohne@aztu.edu.az", "SA-01: nothing written"
    for body, kind in (({"role": "academic_office"}, "role_change"), ({"department_id": 2}, "dept_change")):
        assert a.put(f"/api/directory/users/{teacher}", body).json["requests"][0]["kind"] == kind
    rid = ask(a, "email_change", teacher, {"email": "yeni.unvan@aztu.edu.az"}).json["id"]
    seq = q("SELECT COALESCE(MAX(id), 0) n FROM outbox")[0]["n"]
    assert approve(b, b_secret, rid).status == 200
    row = q("SELECT email, email_changed_at, email_changed_by FROM users WHERE id=?", (teacher,))[0]
    assert row["email"] == "yeni.unvan@aztu.edu.az" and row["email_changed_at"] and row["email_changed_by"] == b.user["id"]
    assert q("SELECT 1 FROM outbox WHERE address='kohne@aztu.edu.az' AND user_id IS NULL AND id>?", (seq,)), "the old address hears of it"
    student = uid(demo_login("student"))
    made = a.put(f"/api/directory/users/{student}", {"role": "teacher", "group_id": None, "student_no": None})
    assert made.status == 409 and made.json["requests"][0]["kind"] == "role_change", "making an account staff too"


def test_every_staff_role_grant_and_a_reactivation_take_two_administrators(app_db, admins):
    (a, a_secret), (b, b_secret), _ = admins
    teacher = uid(demo_login("teacher"))
    grant = {"role": "office", "scope_type": "faculty", "scope_id": 1}
    r = a.post(f"/api/admin/users/{teacher}/roles", {**grant, "code": code(a_secret)})      # a step-up route: the code in the body
    assert r.status == 409 and r.json["requests"] == [{"kind": "role_grant", "user_id": teacher, "payload": grant}], "SA-02"
    rid = ask(a, "role_grant", teacher, grant).json["id"]
    assert approve(b, b_secret, rid).status == 200
    assert q("SELECT granted_by FROM role_grants WHERE user_id=? AND role='office'", (teacher,))[0]["granted_by"] == b.user["id"]
    run("DELETE FROM role_grants WHERE user_id=? AND role='office'", (teacher,))
    assert a.post(f"/api/directory/users/{teacher}/deactivate").status == 200, "taking a way in away is one administrator's"
    back = a.post(f"/api/directory/users/{teacher}/activate")
    assert back.status == 409 and back.json["requests"][0]["kind"] == "reactivate"
    rid = ask(a, "reactivate", teacher).json["id"]
    assert approve(b, b_secret, rid).status == 200
    assert q("SELECT status FROM users WHERE id=?", (teacher,))[0]["status"] == "active"


def test_taking_a_role_away_is_one_administrator_s_and_an_alert(app_db, admins):
    """SEC-INT-7 (SA-27): revoking the university-wide academic office's grant (the account told of alerts) is critical;
    another staff role's revocation is the staff account alert (an hour's alerts of a rule and actor are one counted row)."""
    (a, a_secret), _, _ = admins
    office = uid(demo_login("office"))
    teacher = uid(demo_login("teacher"))
    count = lambda rule: q("SELECT COALESCE(SUM(count), 0) n FROM integrity_alerts WHERE rule=? AND actor_id=?", (rule, a.user["id"]))[0]["n"]   # noqa: E731
    before = {r: count(r) for r in ("oversight_account", "staff_account")}
    wide = q("SELECT id FROM role_grants WHERE user_id=? AND role='academic_office' AND scope_id IS NULL", (office,))[0]["id"]
    r = a.request("DELETE", f"/api/admin/users/{office}/roles/{wide}", {"code": code(a_secret)})
    assert r.status == 200, r.text
    assert count("oversight_account") == before["oversight_account"] + 1
    assert q("SELECT severity FROM integrity_alerts WHERE rule='oversight_account' AND actor_id=?", (a.user["id"],))[0]["severity"] == "critical"
    run("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_at) VALUES(?,'dept_head','department',1,'x')", (teacher,))
    dept = q("SELECT id FROM role_grants WHERE user_id=? AND role='dept_head'", (teacher,))[0]["id"]
    assert a.request("DELETE", f"/api/admin/users/{teacher}/roles/{dept}", {"code": code(a_secret)}).status == 200
    assert count("staff_account") == before["staff_account"] + 1
    run("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_at) VALUES(?,'academic_office',NULL,NULL,'x')", (office,))


def test_the_single_sign_on_settings_and_an_identity_on_a_staff_account(app_db, admins):
    (a, a_secret), (b, b_secret), _ = admins
    value = {"enabled": True, "issuer": "https://idp.aztu.edu.az", "client_id": "zeka", "label": "AzTU"}
    r = a.put("/api/admin/settings/sso", {"value": value, "code": code(a_secret)})      # a step-up route: the code in the body
    assert r.status == 409 and r.json["requests"][0]["kind"] == "sso_settings", "N2: the provider decides every SSO account"
    rid = ask(a, "sso_settings", None, {"value": value}).json["id"]
    assert approve(b, b_secret, rid).status == 200
    assert q("SELECT value FROM settings WHERE key='sso'")[0]["value"].count("idp.aztu.edu.az") == 1
    teacher = uid(demo_login("teacher"))
    linked = a.post(f"/api/admin/users/{teacher}/sso", {"sub": "admin-own-sub"})
    assert linked.status == 409 and linked.json["requests"] == [{"kind": "sso_link", "user_id": teacher, "payload": {"sub": "admin-own-sub"}}]
    assert not q("SELECT 1 FROM sso_identities WHERE sub='admin-own-sub'")
    rid = ask(a, "sso_link", teacher, {"sub": "admin-own-sub"}).json["id"]
    assert approve(b, b_secret, rid).status == 200
    assert q("SELECT user_id, linked_by FROM sso_identities WHERE sub='admin-own-sub'")[0] == {"user_id": teacher, "linked_by": "admin"}
    run("DELETE FROM sso_identities WHERE sub='admin-own-sub'")
    run("DELETE FROM settings WHERE key='sso'")


def test_a_student_s_way_in_stays_one_administrator_s_but_never_during_an_exam(app_db, admins, rate_limits):
    (a, _), _, _ = admins
    student = uid(demo_login("student"))
    r = a.post(f"/api/admin/users/{student}/temp-password")
    assert r.status == 200 and len(r.json["password"]) == 23
    assert q("SELECT 1 FROM notifications WHERE user_id=? AND kind='security'", (student,)), "the owner always hears of it"
    t = store.iso(store.now())
    exam = run("INSERT INTO exams(course_id, title, opens_at, closes_at, duration_min, plan, status, secret, created_by, created_at) "
               "VALUES(1, 'N7', ?, ?, 60, '{}', 'open', 'x', ?, ?)", (t, t, a.user["id"], t))
    run("INSERT INTO exam_roster(exam_id, student_id, status, added_at) VALUES(?, ?, 'allowed', ?)", (exam, student, store.iso(store.now())))
    try:
        refused = a.post(f"/api/admin/users/{student}/temp-password")
        assert refused.status == 409 and "imtahan" in refused.json["error"], "N7: nobody sits the exam in the student's name"
        assert a.put(f"/api/directory/users/{student}", {"email": "basqa@example.org"}).status == 409
    finally:
        run("UPDATE exams SET status='closed' WHERE id=?", (exam,))          # an import waits while an exam is open
    for _ in range(10):
        assert a.post(f"/api/admin/users/{student}/temp-password").status == 200
    assert q("SELECT severity FROM integrity_alerts WHERE rule='student_accounts' AND actor_id=?", (a.user["id"],)), "more than ten an hour"


def test_a_new_staff_account_and_a_screen_import_of_one(app_db, admins):
    (a, a_secret), _, _ = admins
    counted = "SELECT COALESCE(SUM(count), 0) n FROM integrity_alerts WHERE rule='staff_account' AND actor_id=?"
    before = q(counted, (a.user["id"],))[0]["n"]
    made = a.post("/api/directory/users", {"username": "yeni.isci", "full_name": "Yeni İşçi", "role": "teacher", "email": "yeni.isci@aztu.edu.az"})
    assert made.status == 200
    row = q("SELECT password_hash, email_changed_at FROM users WHERE id=?", (made.json["id"],))[0]
    assert row["password_hash"] is None and row["email_changed_at"], "no way in yet; a fresh address gets no link for a week"
    assert q(counted, (a.user["id"],))[0]["n"] == before + 1, "N10: a new staff account is an alert"
    csv = "sourcedId,username,givenName,familyName,role,email\nT-77,yeni.isci,Yeni,İşçi,teacher,basqa@example.org\n".encode()
    import base64
    r = a.post("/api/admin/import", {"kind": "users", "source": "hr", "filename": "users.csv", "content_b64": base64.b64encode(csv).decode(),
                                     "dry_run": False, "prefer_source": True})
    assert r.status == 200, r.json
    assert any("iki administrator" in str(x["reason"]) for x in r.json["conflicts"]), r.json
    assert q("SELECT email FROM users WHERE id=?", (made.json["id"],))[0]["email"] == "yeni.isci@aztu.edu.az", "SA-01 through the import too"


def test_a_refusal_an_expiry_and_a_cancellation_are_kept(app_db, admins, monkeypatch):
    (a, _), (b, _), _ = admins
    secure(demo_login("teacher"))
    teacher = uid(demo_login("teacher"))
    assert ask(a, "mfa_reset", 10 ** 6).status == 404
    rid = ask(a, "mfa_reset", teacher).json["id"]
    assert b.post(f"/api/admin/requests/{rid}/reject", {}).status == 400, "a refusal says why"
    assert b.post(f"/api/admin/requests/{rid}/reject", {"note": "Ərizə yoxdur"}).status == 200
    assert q("SELECT 1 FROM integrity_alerts WHERE rule='admin_request_refused' AND actor_id=?", (a.user["id"],))
    rid = ask(a, "mfa_reset", teacher).json["id"]
    assert b.post(f"/api/admin/requests/{rid}/cancel").status == 403, "only its requester cancels it"
    assert a.post(f"/api/admin/requests/{rid}/cancel").status == 200
    rid = ask(a, "mfa_reset", teacher).json["id"]
    later = store.now() + timedelta(days=1, minutes=1)
    monkeypatch.setattr(requests, "now", lambda: later)            # a day later (the request's time can never be rewritten)
    c = store.connect()
    try:
        assert requests.expire(c) == "expired 1"
        c.commit()
    finally:
        c.close()
    monkeypatch.undo()
    assert q("SELECT status FROM admin_requests WHERE id=?", (rid,))[0]["status"] == "expired"
    try:
        run("DELETE FROM admin_requests WHERE id=?", (rid,))
        raise AssertionError("a request is never deleted")
    except Exception as ex:                                       # noqa: BLE001
        assert "kept" in str(ex)
    listed = a.get("/api/admin/requests?status=expired").json
    assert listed["items"][0]["id"] == rid and listed["admins"] >= 2


def test_the_demo_keeps_one_administrator(app_db):
    config.MODE = "demo"
    admin = app_db.client("admin")
    teacher = uid(demo_login("teacher"))
    assert admin.post(f"/api/admin/users/{teacher}/temp-password").status == 200
    assert json.loads(q("SELECT value FROM settings WHERE key='demo_logins'")[0]["value"])["admin"]
