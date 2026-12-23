"""Accounts with a password and a second factor for the prod-mode tests of Task 49, batch B3 (two administrators,
password links, step-up, limits, session signals). Codes are computed for the service's clock, as an app would."""
from __future__ import annotations

import types

from zeka.core import config, ledger
from zeka.legacy import store
from zeka.modules.identity import domain, service

GOOD = "uzun və yaxşı bir parol 2026"
NOW = [2_000_000_005.0]          # the identity service's clock (time.time()); moved on by the tests' fixture
OLD = "2026-01-01T09:00:00"      # a second factor added long ago: an act it confirms is no alert


def patch_clock(monkeypatch):
    NOW[0] += 3600
    monkeypatch.setattr(service, "time", types.SimpleNamespace(time=lambda: NOW[0]))
    monkeypatch.setattr(domain, "N", 2 ** 4)           # a cheap scrypt for the test passwords


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def run(sql, args=()):
    c = store.connect()
    try:
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid
    finally:
        c.close()


def uid(name: str) -> int:
    return q("SELECT id FROM users WHERE username=?", (name,))[0]["id"]


def demo_login(role: str) -> str:
    c = store.connect()
    try:
        return store.setting(c, "demo_logins")[role]
    finally:
        c.close()


def code(secret: str) -> str:
    """The code of the next 30-second step (a step is accepted once per account)."""
    NOW[0] += 30
    return domain.hotp(domain.totp_key(secret), int(NOW[0]) // 30)


def sealed(name: str, secret: str) -> str:
    """The secret as the database holds it (R1)."""
    return ledger.seal(secret, f"totp:{q('SELECT id FROM users WHERE username=?', (name,))[0]['id']}")


def secure(name: str, role: str | None = None, email: str | None = None) -> str:
    """The account (made when missing) gets the test password and a second factor added long ago; returns its secret."""
    secret = domain.new_totp_secret()
    if not q("SELECT 1 FROM users WHERE username=?", (name,)):
        run("INSERT INTO users(username, full_name, role, title, color, status, consent_at) VALUES(?,?,?,'','#333','active',?)",
            (name, f"Sınaq {name}", role or "admin", OLD))
    run("UPDATE users SET password_hash=?, must_change=0, failed_count=0, locked_until=NULL, status='active', totp_secret=?, totp_last=NULL, "
        "totp_enabled_at=?, stepup_failures=0, email=COALESCE(?, email) WHERE username=?",
        (domain.hash_password(GOOD), sealed(name, secret), OLD, email, name))
    return secret


def sign_in(app_db, name: str, secret: str, headers: dict | None = None):
    """A full prod session of the account (password, then the second factor)."""
    client = app_db.client()
    r = client.post("/api/auth/login", {"login": name, "password": GOOD}, headers=headers or {})
    assert r.status == 200 and r.json["user"]["scope"] == "mfa", r.json
    assert client.post("/api/auth/mfa/verify", {"code": code(secret)}, headers=headers or {}).status == 200
    client.user = r.json["user"]
    return client


def demo_session(app_db, role: str):
    """The demo login's full session of a role's demo account, kept when the test switches to prod."""
    mode, config.MODE = config.MODE, "demo"
    try:
        return app_db.client(role)
    finally:
        config.MODE = mode
