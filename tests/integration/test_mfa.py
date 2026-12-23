"""Second factor for staff (tasks/todo.md, Task 12): enrolment first, then a code at every sign-in.

Codes are computed from the account's secret at the real time, exactly as an authenticator app would.
"""
import re
import types

import pytest

from zeka.core import ledger, security
from zeka.legacy import store
from zeka.modules.identity import domain, service

GOOD = "müəllimin uzun və yaxşı parolu"


NOW = [1_900_000_005.0]          # the service's clock (time.time()); codes are computed for it, as an app would


@pytest.fixture(autouse=True)
def setup(app_db, monkeypatch):
    NOW[0] += 3600
    monkeypatch.setattr(service, "time", types.SimpleNamespace(time=lambda: NOW[0]))
    monkeypatch.setattr(domain, "N", 2 ** 4)
    monkeypatch.setattr(security.CFG, "proxy_hops", 1)
    c = store.connect()
    try:
        c.execute("DELETE FROM login_blocks")
        c.execute("DELETE FROM recovery_codes")
        c.execute("UPDATE users SET password_hash=NULL, must_change=0, failed_count=0, locked_until=NULL, status='active', "
                  "totp_secret=NULL, totp_last=NULL, totp_enabled_at=NULL")
        c.commit()
    finally:
        c.close()


def account(role):
    c = store.connect()
    try:
        name = store.setting(c, "demo_logins")[role]
        c.execute("UPDATE users SET password_hash=? WHERE username=?", (domain.hash_password(GOOD), name))
        c.commit()
        return name
    finally:
        c.close()


def secret_of(name):
    c = store.connect()
    try:
        u = store.row(c, "SELECT id, totp_secret FROM users WHERE username=?", (name,))
        return ledger.unseal(u["totp_secret"], f"totp:{u['id']}")
    finally:
        c.close()


def code(secret, shift=0):
    return domain.hotp(domain.totp_key(secret), int(NOW[0]) // 30 + shift)


def sign_in(app_db, name, ip="10.2.0.1"):
    client = app_db.client()
    r = client.post("/api/auth/login", {"login": name, "password": GOOD}, headers={"X-Forwarded-For": ip})
    assert r.status == 200, r.json
    return client, r


def sid_of(r):
    return re.search(r"zeka_sid=([^;]+)", r.headers["Set-Cookie"]).group(1)


def enrolled(app_db, role="teacher"):
    """A staff account with its second factor; returns (name, secret, recovery codes)."""
    name = account(role)
    client, r = sign_in(app_db, name)
    assert r.json["user"]["scope"] == "mfa_enroll"
    secret = client.post("/api/auth/mfa/enroll").json["secret"]
    done = client.post("/api/auth/mfa/confirm", {"code": code(secret)})
    assert done.status == 200
    return name, secret, done.json["recovery_codes"]


def wait_for_next_step():
    NOW[0] += 30


def test_staff_without_a_second_factor_reach_only_the_enrolment(app_db):
    name = account("teacher")
    client, r = sign_in(app_db, name)
    assert r.json["user"]["scope"] == "mfa_enroll"
    assert client.get("/api/teacher/home").status == 403
    assert client.get("/api/bootstrap").json["user"]["scope"] == "mfa_enroll"
    enrol = client.post("/api/auth/mfa/enroll")
    assert enrol.status == 200 and enrol.json["uri"].startswith("otpauth://totp/") and "<svg" in enrol.json["qr"]
    assert client.post("/api/auth/mfa/confirm", {"code": "000000"}).status == 401
    done = client.post("/api/auth/mfa/confirm", {"code": code(enrol.json["secret"])})
    assert done.status == 200 and len(done.json["recovery_codes"]) == 10 and done.json["user"]["scope"] == "full"
    assert client.get("/api/teacher/home").status == 200
    assert client.post("/api/auth/mfa/enroll", {"password": GOOD}).status == 409


def test_a_signed_in_staff_member_needs_the_code_and_gets_a_new_session_id(app_db):
    name, secret, _ = enrolled(app_db)
    client, r = sign_in(app_db, name)
    assert r.json["user"]["scope"] == "mfa"
    assert client.get("/api/teacher/home").status == 403
    before = sid_of(r)
    wait_for_next_step()                                    # the step used at enrolment is spent
    ok = client.post("/api/auth/mfa/verify", {"code": code(secret)})
    assert ok.status == 200 and sid_of(ok) != before
    assert client.get("/api/teacher/home").status == 200
    assert app_db.client().get("/api/me", headers={"Cookie": f"zeka_sid={before}"}).status == 401


def test_a_code_is_accepted_only_once_in_its_window(app_db):
    name, secret, _ = enrolled(app_db)
    wait_for_next_step()
    now = code(secret)
    first, _ = sign_in(app_db, name)
    assert first.post("/api/auth/mfa/verify", {"code": now}).status == 200
    second, _ = sign_in(app_db, name, ip="10.2.0.2")
    replay = second.post("/api/auth/mfa/verify", {"code": now})
    assert replay.status == 401 and "Qalan" in replay.json["error"]


def test_a_recovery_code_works_once(app_db):
    name, _, codes = enrolled(app_db, "office")
    client, _ = sign_in(app_db, name)
    r = client.post("/api/auth/mfa/verify", {"code": codes[0].upper()})
    assert r.status == 200 and r.json["recovery_left"] == 9
    again, _ = sign_in(app_db, name, ip="10.2.0.3")
    assert again.post("/api/auth/mfa/verify", {"code": codes[0]}).status == 401


def test_five_wrong_codes_cancel_the_pending_sign_in(app_db):
    name, secret, _ = enrolled(app_db, "leader")
    client, _ = sign_in(app_db, name, ip="10.2.0.9")
    for left in (4, 3, 2, 1):
        r = client.post("/api/auth/mfa/verify", {"code": "000000"})
        assert r.status == 401 and str(left) in r.json["error"]
    r = client.post("/api/auth/mfa/verify", {"code": "000000"})
    assert r.status == 401 and "Max-Age=0" in r.headers["Set-Cookie"]
    wait_for_next_step()
    assert client.post("/api/auth/mfa/verify", {"code": code(secret)}).status == 401     # even the right code: start again
    fresh, r = sign_in(app_db, name, ip="10.2.0.10")
    assert fresh.post("/api/auth/mfa/verify", {"code": code(secret)}).status == 200


def test_wrong_codes_count_with_wrong_passwords_for_that_address(app_db):
    name, secret, _ = enrolled(app_db, "admin")
    for _round in range(2):                                 # 2 pending sign-ins x 5 wrong codes = 10 failures
        client, _ = sign_in(app_db, name, ip="10.3.0.1")
        for _ in range(5):                                  # the proxy sends the client's address with every request
            client.post("/api/auth/mfa/verify", {"code": "000000"}, headers={"X-Forwarded-For": "10.3.0.1"})
    blocked = app_db.client().post("/api/auth/login", {"login": name, "password": GOOD}, headers={"X-Forwarded-For": "10.3.0.1"})
    assert blocked.status == 429 and "Retry-After" in blocked.headers


def test_a_student_may_turn_the_second_factor_on_and_off(app_db):
    name = account("student")
    client, r = sign_in(app_db, name)
    assert r.json["user"]["scope"] == "full"                # optional for students
    secret = client.post("/api/auth/mfa/enroll", {"password": GOOD}).json["secret"]       # a full session gives its password (SA-21)
    assert client.post("/api/auth/mfa/confirm", {"code": code(secret)}).status == 200
    other, r = sign_in(app_db, name, ip="10.2.0.4")
    assert r.json["user"]["scope"] == "mfa"
    wait_for_next_step()
    assert client.post("/api/auth/mfa/disable", {"code": code(secret)}).status == 200
    assert sign_in(app_db, name, ip="10.2.0.5")[1].json["user"]["scope"] == "full"


def test_staff_cannot_turn_it_off_but_an_admin_can_reset_a_lost_device(app_db):
    name, secret, _ = enrolled(app_db, "teacher")
    wait_for_next_step()
    client, _ = sign_in(app_db, name)
    client.post("/api/auth/mfa/verify", {"code": code(secret)})
    assert client.post("/api/auth/mfa/disable", {"code": code(secret, 1)}).status == 403
    admin = app_db.client("admin")
    c = store.connect()
    uid = store.row(c, "SELECT id FROM users WHERE username=?", (name,))["id"]
    c.close()
    assert admin.post(f"/api/admin/users/{uid}/mfa-reset", {"reason": ""}).status == 400
    assert admin.post(f"/api/admin/users/{uid}/mfa-reset", {"reason": "Telefon itib, şəxsən yoxlanıldı"}).status == 200
    assert client.get("/api/me").status == 401                                  # its sessions ended
    assert sign_in(app_db, name)[1].json["user"]["scope"] == "mfa_enroll"
    assert secret_of(name) is None


def test_with_a_second_factor_eight_characters_are_enough(app_db):
    name = account("student")
    client, _ = sign_in(app_db, name)
    assert client.post("/api/auth/password", {"current": GOOD, "new": "dörd söz"}).status == 400     # 8 alone is short
    secret = client.post("/api/auth/mfa/enroll", {"password": GOOD}).json["secret"]
    client.post("/api/auth/mfa/confirm", {"code": code(secret)})
    assert client.post("/api/auth/password", {"current": GOOD, "new": "dörd söz"}).status == 200


# ---------------------------------------------------------------- step-up (Task 49, I-09; SA-20, SA-21, SA-22)
def _uid(name):
    c = store.connect()
    try:
        return store.row(c, "SELECT id FROM users WHERE username=?", (name,))["id"]
    finally:
        c.close()


def _q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def _run(sql, args=()):
    c = store.connect()
    try:
        c.execute(sql, args)
        c.commit()
    finally:
        c.close()


def full_admin(app_db, ip="10.2.0.1"):
    """An administrator signed in with the password and the second factor: (client, name, secret, recovery codes)."""
    name, secret, codes = enrolled(app_db, "admin")
    wait_for_next_step()
    client, _ = sign_in(app_db, name, ip)
    assert client.post("/api/auth/mfa/verify", {"code": code(secret)}).status == 200
    _run("UPDATE users SET stepup_failures=0 WHERE username=?", (name,))
    return client, name, secret, codes


def _demo_login(role: str) -> str:
    c = store.connect()
    try:
        return store.setting(c, "demo_logins")[role]
    finally:
        c.close()


@pytest.fixture
def prod(monkeypatch):
    from zeka.core import config
    monkeypatch.setattr(config, "MODE", "prod")


def test_a_step_up_route_in_prod_waits_for_the_code_and_then_holds_five_minutes(app_db, prod):
    from datetime import timedelta
    client, name, secret, codes = full_admin(app_db)
    teacher = _uid(_demo_login("teacher"))
    _run("DELETE FROM role_grants WHERE user_id=? AND role='proctor'", (teacher,))
    _run("INSERT INTO role_grants(user_id, role, granted_at) VALUES(?, 'proctor', 'x')", (teacher,))
    gid = _q("SELECT id FROM role_grants WHERE user_id=? AND role='proctor'", (teacher,))[0]["id"]
    path = f"/api/admin/users/{teacher}/roles/{gid}"
    r = client.delete(path)
    assert r.status == 403 and r.json["code"] == "step_up_required"
    assert _q("SELECT 1 FROM role_grants WHERE id=?", (gid,)), "nothing written"
    assert _q("SELECT 1 FROM audit WHERE action='step_up_asked' AND detail=?", (path,))
    wait_for_next_step()
    assert client.post("/api/auth/step-up", {"code": "000000"}).status == 401
    ok = client.post("/api/auth/step-up", {"code": code(secret)})
    assert ok.status == 200 and ok.json["valid_for"] == 300
    assert client.post("/api/auth/step-up", {"code": code(secret)}).status == 401, "a code is accepted once"
    sessions = client.get("/api/admin/settings").json["sessions"]
    assert client.put("/api/admin/settings/sessions", {"value": sessions}).status == 200
    granted = client.post(f"/api/admin/users/{teacher}/roles", {"role": "academic_office"})
    assert granted.status == 409 and granted.json["code"] == "second_admin_required", "Task 49 (I-17): a staff role is a request"
    _run("UPDATE sessions SET stepup_at=? WHERE stepup_at IS NOT NULL", (store.iso(store.now() - timedelta(minutes=6)),))
    assert client.delete(path).json["code"] == "step_up_required", "five minutes, no more"
    assert client.post("/api/auth/step-up", {"code": codes[0]}).json["recovery_left"] == 9, "a recovery code counts and is spent"
    assert client.delete(path).status == 200
    _run("UPDATE sessions SET anomaly_at=? WHERE stepup_at IS NOT NULL", (store.iso(store.now() + timedelta(seconds=1)),))
    assert client.put("/api/admin/settings/sessions", {"value": sessions}).json["code"] == "step_up_required", "a newer network change"


def test_a_staff_session_without_its_own_second_factor_is_asked_to_enrol(app_db, prod):
    from zeka.core import config
    config.MODE = "demo"                          # the demo login gives a full session with no second factor
    admin = app_db.client("admin")
    config.MODE = "prod"
    r = admin.post(f"/api/admin/users/{_uid('rauf')}/roles", {"role": "proctor"})
    assert r.status == 403 and r.json["code"] == "step_up_enroll"
    assert admin.post("/api/auth/step-up", {"code": "123456"}).json.get("code") == "step_up_enroll"


def test_demo_mode_asks_no_step_up(app_db):
    admin = app_db.client("admin")
    r = admin.post(f"/api/admin/users/{_uid('rauf')}/roles", {"role": "proctor"})
    assert r.status in (200, 409)


def test_a_half_finished_session_cannot_step_up(app_db, prod):
    held = "SELECT COUNT(*) n FROM sessions WHERE stepup_at IS NOT NULL"            # earlier tests' sessions count too
    before = _q(held)[0]["n"]
    name, secret, _ = enrolled(app_db, "admin")
    wait_for_next_step()
    pending, r = sign_in(app_db, name)
    assert r.json["user"]["scope"] == "mfa"
    assert pending.post("/api/auth/step-up", {"code": code(secret)}).status == 403
    teacher = account("teacher")
    enrol, r = sign_in(app_db, teacher)
    assert r.json["user"]["scope"] == "mfa_enroll"
    assert enrol.post("/api/auth/step-up", {"code": "123456"}).status == 403
    wait_for_next_step()
    client, _ = sign_in(app_db, name)
    assert client.post("/api/auth/mfa/verify", {"code": code(secret)}).status == 200
    _run("UPDATE users SET must_change=1 WHERE username=?", (name,))
    wait_for_next_step()
    assert client.post("/api/auth/step-up", {"code": code(secret)}).status == 403
    _run("UPDATE users SET must_change=0 WHERE username=?", (name,))
    assert _q(held)[0]["n"] == before, "no half-finished session holds a confirmation"


def test_a_role_switch_ends_the_confirmation(app_db, prod):
    client, name, secret, _ = full_admin(app_db)
    wait_for_next_step()
    held = "SELECT COUNT(*) n FROM sessions WHERE user_id=? AND stepup_at IS NOT NULL"     # earlier tests' sessions count too
    before = _q(held, (_uid(name),))[0]["n"]
    assert client.post("/api/auth/step-up", {"code": code(secret)}).status == 200
    assert _q(held, (_uid(name),))[0]["n"] == before + 1
    _run("INSERT INTO role_grants(user_id, role, granted_at) VALUES(?, 'leader', 'x')", (_uid(name),))
    try:
        assert client.post("/api/me/role", {"role": "leader"}).status == 200
        assert _q(held, (_uid(name),))[0]["n"] == before, "this session's confirmation is gone"
    finally:
        _run("DELETE FROM role_grants WHERE user_id=? AND role='leader'", (_uid(name),))


def test_five_tries_in_five_minutes_per_account_and_the_tenth_wrong_code_ends_the_session(app_db, prod, rate_limits):
    a, name, secret, _ = full_admin(app_db, "10.2.0.1")
    wait_for_next_step()
    b, _ = sign_in(app_db, name, "10.2.0.9")
    assert b.post("/api/auth/mfa/verify", {"code": code(secret)}).status == 200
    for client in (a, b, a, b, a):
        assert client.post("/api/auth/step-up", {"code": "000000"}).status == 401
    r = b.post("/api/auth/step-up", {"code": "000000"})
    assert r.status == 429 and r.headers.get("Retry-After"), "two sessions of one account share the count"
    rate_limits["step_up"].reset()
    rate_limits["step_up"].limit = 10 ** 9
    seq = _q("SELECT COALESCE(MAX(id), 0) n FROM notifications")[0]["n"]
    for _ in range(4):
        assert a.post("/api/auth/step-up", {"code": "000000"}).status == 401          # 9 wrong in a row now
    last = a.post("/api/auth/step-up", {"code": "000000"})
    assert last.status == 401 and last.json["code"] == "session_ended"
    assert a.get("/api/me").status == 401 and b.get("/api/me").status == 200, "this session ends"
    uid = _uid(name)
    assert _q("SELECT 1 FROM notifications WHERE user_id=? AND kind='security' AND id>?", (uid, seq)), "the owner hears of it"
    assert _q("SELECT 1 FROM integrity_alerts WHERE rule='step_up_locked' AND actor_id=?", (uid,))
    assert _q("SELECT stepup_failures FROM users WHERE id=?", (uid,))[0]["stepup_failures"] == 0


def test_a_full_session_adds_a_second_factor_only_with_its_password(app_db):
    name = account("student")
    client, _ = sign_in(app_db, name)
    assert client.post("/api/auth/mfa/enroll").status == 403, "SA-21: no password, no new factor"
    assert client.post("/api/auth/mfa/enroll", {"password": "başqa bir uzun parol"}).status == 403
    assert secret_of(name) is None
    seq = _q("SELECT COALESCE(MAX(id), 0) n FROM notifications")[0]["n"]
    secret = client.post("/api/auth/mfa/enroll", {"password": GOOD}).json["secret"]
    assert client.post("/api/auth/mfa/confirm", {"code": code(secret)}).status == 200
    assert _q("SELECT 1 FROM notifications WHERE user_id=? AND kind='security' AND id>?", (_uid(name), seq)), "the owner hears of it"
    sso_only = _demo_login("leader")
    leader = app_db.client("leader")                       # a demo session: no password, as an account of the provider only
    assert leader.post("/api/auth/mfa/enroll", {"password": GOOD}).status == 403
    assert secret_of(sso_only) is None


def test_an_act_confirmed_with_a_factor_added_today_is_an_alert(app_db, prod):
    client, name, secret, _ = full_admin(app_db)
    wait_for_next_step()
    assert client.post("/api/auth/step-up", {"code": code(secret)}).status == 200
    assert _q("SELECT 1 FROM integrity_alerts WHERE rule='new_factor_action' AND actor_id=?", (_uid(name),))
