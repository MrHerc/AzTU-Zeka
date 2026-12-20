"""Password self-service by an e-mail link (Task 49, I-18; security amendment SA-25).

The request answers the same for every login and writes the same; the job makes the token, keeps its hash only and
e-mails a link built from the public address with the token in the URL fragment; the link works once, for 30 minutes;
a staff member confirms with the second factor; success ends every session and tells the owner."""
import types

import pytest

from zeka.core import security
from zeka.legacy import store
from zeka.modules.identity import domain, recovery

from .staff_accounts import GOOD, code, demo_login, patch_clock, q, run, secure, sign_in, uid

NEW = "təzə və uzun bir parol 2027"


@pytest.fixture(autouse=True)
def setup(app_db, monkeypatch):
    patch_clock(monkeypatch)
    monkeypatch.setenv("ZEKA_SMTP_HOST", "smtp.example.org")
    run("UPDATE password_resets SET status='void' WHERE status IN ('queued','sending','sent')")


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(recovery.mail, "connect", lambda cfg: types.SimpleNamespace(quit=lambda: None, close=lambda: None))
    monkeypatch.setattr(recovery.mail, "send", lambda conn, cfg, to, subject, text, lang="az": out.append((to, subject, text)))
    return out


def job():
    c = store.connect()
    try:
        return recovery.send_links(c)
    finally:
        c.close()


def student_account(email="aysel@student.aztu.edu.az"):
    name = demo_login("student")
    run("UPDATE users SET email=?, email_changed_at=NULL, status='active' WHERE username=?", (email, name))
    return name


def forgot(app_db, login, headers=None):
    return app_db.client().post("/api/auth/forgot", {"login": login}, headers=headers or {})


def token_of(text: str) -> str:
    return text.split("/#/reset/")[1].split()[0]


def test_the_answer_and_the_work_are_the_same_for_every_login(app_db, rate_limits, sent):
    name = student_account()
    count = "SELECT COUNT(*) n FROM password_resets"
    before = q(count)[0]["n"]
    known, unknown = forgot(app_db, name), forgot(app_db, "hec-kim-deyil")
    assert known.status == unknown.status == 200 and known.json == unknown.json
    assert q(count)[0]["n"] == before + 2, "one row each: an unknown login's has no account"
    assert q("SELECT user_id FROM password_resets ORDER BY id DESC LIMIT 1")[0]["user_id"] is None
    assert job().startswith("sent 1, dropped 1")
    for _ in range(2):
        assert forgot(app_db, name).json == known.json
    limited = forgot(app_db, name)                                  # the fourth of the hour for this account
    assert limited.status == 200 and limited.json == known.json and q(count)[0]["n"] == before + 4, "limited silently"


def test_the_link_is_built_from_the_public_address_and_only_its_hash_is_kept(app_db, sent):
    name = student_account()
    assert forgot(app_db, name, headers={"Host": "evil.example"}).status == 200
    assert job().startswith("sent 1")
    to, subject, text = sent[-1]
    assert to == "aysel@student.aztu.edu.az" and "evil.example" not in text and f"{app_db.url}/#/reset/" in text, \
        "SA-25: never the request's Host; the token in the fragment, never in a path a log or a Referer carries"
    token = token_of(text)
    assert len(token) >= 43, "256 bits"
    row = q("SELECT * FROM password_resets WHERE user_id=? AND status='sent'", (uid(name),))[0]
    assert row["token_hash"] == domain.token_hash(token) and token not in str(row)
    assert not q("SELECT 1 FROM audit WHERE detail LIKE ?", (f"%{token}%",)) and not q("SELECT 1 FROM outbox WHERE params LIKE ?", (f"%{token}%",))


def test_a_link_works_once_and_ends_every_session(app_db, sent):
    name = student_account()
    signed = app_db.client("student")
    forgot(app_db, name)
    job()
    token = token_of(sent[-1][2])
    assert app_db.client().post("/api/auth/reset", {"token": token, "password": "qısa"}).status == 400, "the policy holds"
    r = app_db.client().post("/api/auth/reset", {"token": token, "password": NEW})
    assert r.status == 200 and "Set-Cookie" not in r.headers, "nobody is signed in by it"
    assert signed.get("/api/me").status == 401, "every session ends"
    assert q("SELECT 1 FROM notifications WHERE user_id=? AND kind='security' AND title LIKE '%Parolunuz dəyişdi%'", (uid(name),))
    assert app_db.client().post("/api/auth/reset", {"token": token, "password": NEW + "!"}).status == 400, "once"
    assert app_db.client().post("/api/auth/login", {"login": name, "password": NEW}).status == 200


def test_a_newer_link_voids_the_older_and_a_link_lasts_thirty_minutes(app_db, sent):
    name = student_account()
    forgot(app_db, name)
    job()
    first = token_of(sent[-1][2])
    forgot(app_db, name)
    job()
    second = token_of(sent[-1][2])
    assert app_db.client().post("/api/auth/reset", {"token": first, "password": NEW}).status == 400
    run("UPDATE password_resets SET expires_at='2000-01-01T00:00:00' WHERE token_hash=?", (domain.token_hash(second),))
    assert app_db.client().post("/api/auth/reset", {"token": second, "password": NEW}).status == 400
    assert q("SELECT expires_at FROM password_resets WHERE user_id=? ORDER BY id DESC LIMIT 1", (uid(name),)) and \
        domain.RESET_TTL == {"self": 1800, "admin": 86400}


def test_an_address_set_today_gets_no_link(app_db, sent):
    name = student_account("yeni@student.aztu.edu.az")
    run("UPDATE users SET email_changed_at=? WHERE username=?", (store.iso(store.now()), name))
    forgot(app_db, name)
    assert job().startswith("sent 0") and not sent, "SA-01: a day before a link goes to a new address"


def test_a_staff_member_confirms_with_the_second_factor_and_five_wrong_codes_spend_the_link(app_db, sent):
    name = demo_login("teacher")
    secret = secure(name, email="muellim@aztu.edu.az")
    run("UPDATE users SET email_changed_at=NULL WHERE username=?", (name,))
    forgot(app_db, name)
    job()
    token = token_of(sent[-1][2])
    r = app_db.client().post("/api/auth/reset", {"token": token, "password": NEW, "code": "000000"})
    assert r.status == 401 and r.json["code"] == "code_required"
    ok = app_db.client().post("/api/auth/reset", {"token": token, "password": NEW, "code": code(secret)})
    assert ok.status == 200, "a wrong code does not spend the link"
    forgot(app_db, name)
    job()
    token = token_of(sent[-1][2])
    for _ in range(4):
        assert app_db.client().post("/api/auth/reset", {"token": token, "password": GOOD, "code": "111111"}).status == 401
    spent = app_db.client().post("/api/auth/reset", {"token": token, "password": GOOD, "code": "111111"})
    assert spent.status == 400 and q("SELECT 1 FROM integrity_alerts WHERE rule='reset_burned' AND subject_id=?", (uid(name),))
    assert app_db.client().post("/api/auth/reset", {"token": token, "password": GOOD, "code": code(secret)}).status == 400


def test_a_staff_account_without_a_second_factor_is_sent_to_the_administrators(app_db, sent):
    name = demo_login("teacher")
    run("UPDATE users SET totp_secret=NULL, totp_enabled_at=NULL, email='muellim@aztu.edu.az', email_changed_at=NULL WHERE username=?", (name,))
    forgot(app_db, name)
    assert job().startswith("sent 1")
    assert "/#/reset/" not in sent[-1][2] and "iki administrator" in sent[-1][2]
    assert not q("SELECT 1 FROM password_resets WHERE user_id=? AND status='sent'", (uid(name),)), "no link to use"


def test_anyone_s_self_service_request_never_ends_the_link_two_administrators_approved(app_db, sent):
    """Task 49 review: a staff member whose second factor was reset has only the administrators' link; a «forgot» typed by
    anyone with the username (no factor: no link of its own is made) must not void it, nor a self link of a factor holder."""
    name = demo_login("teacher")
    run("UPDATE users SET totp_secret=NULL, totp_enabled_at=NULL, email='muellim@aztu.edu.az', email_changed_at=NULL WHERE username=?", (name,))
    t = store.iso(store.now())
    admin_link = run("INSERT INTO password_resets(user_id,kind,status,created_at,expires_at,token_hash) VALUES(?,'admin','sent',?,?,?)",
                     (uid(name), t, store.iso(store.now() + __import__("datetime").timedelta(hours=24)), "a" * 64))
    forgot(app_db, name)
    assert job().startswith("sent 1")
    assert q("SELECT status FROM password_resets WHERE id=?", (admin_link,))[0]["status"] == "sent"


def test_another_site_cannot_ask_or_use_a_link(app_db):
    bad = {"Origin": "http://evil.example"}
    assert app_db.client().post("/api/auth/forgot", {"login": "x"}, headers=bad).status == 403
    assert app_db.client().post("/api/auth/reset", {"token": "x" * 43, "password": NEW}, headers=bad).status == 403


def test_without_e_mail_nothing_is_sent_and_the_status_says_so(app_db, monkeypatch, sent, capsys):
    import manage
    monkeypatch.delenv("ZEKA_SMTP_HOST")
    name = student_account()
    forgot(app_db, name)
    assert "e-mail is off" in job() and not sent
    capsys.readouterr()
    assert manage.main(["status"]) == 0
    assert "e-mail: off  (WARNING" in capsys.readouterr().out


def test_a_session_of_the_staff_member_ends_with_the_new_password(app_db, sent):
    name = demo_login("office")
    secret = secure(name, email="dekanliq@aztu.edu.az")
    run("UPDATE users SET email_changed_at=NULL WHERE username=?", (name,))
    signed = sign_in(app_db, name, secret)
    forgot(app_db, name)
    job()
    token = token_of(sent[-1][2])
    assert app_db.client().post("/api/auth/reset", {"token": token, "password": NEW, "code": code(secret)}).status == 200
    assert signed.get("/api/me").status == 401
    assert security.LIMITS["forgot_account"].limit and recovery.BATCH
