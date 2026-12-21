"""The push channel's VAPID key (Task 50, CW-05; security amendments SA-35, SA-60, SA-62).

``data/vapid.json`` is made once, at the first start, readable by the server's account only; ``ZEKA_VAPID_PRIVATE``
wins over it. When the key's fingerprint differs from the recorded one, every subscription goes (browsers subscribe again
with the new key). A key that cannot be read turns push off and is an ops warning: the portal starts all the same. The
key never enters the database, a response, an error or the output of manage.py. Each test works in its own data
directory and puts the suite's key state back.
"""
import json
import os

import pytest

import manage
from tests.integration.pushfake import Browser, PushService, q, run
from zeka.core import clock, ops, webpush
from zeka.legacy import store
from zeka.modules.comms import service as comms

POSIX = pytest.mark.skipif(os.name != "posix", reason="file modes")


@pytest.fixture
def keydir(app_db, tmp_path, monkeypatch):
    """A data directory of the test's own and the database's key record as it was; both restored afterwards."""
    c = store.connect()
    saved = store.setting(c, "push_key")
    c.close()
    run("DELETE FROM settings WHERE key='push_key'")       # as on a database that never had a key
    monkeypatch.setattr(store, "DATA", tmp_path / "data")
    monkeypatch.delenv("ZEKA_VAPID_PRIVATE", raising=False)
    comms._KEY.clear()
    comms._TOKENS.clear()
    yield tmp_path / "data"
    comms._KEY.clear()
    comms._TOKENS.clear()
    monkeypatch.undo()
    c = store.connect()
    try:
        store.set_setting(c, "push_key", saved)
        c.commit()
    finally:
        c.close()
    run("DELETE FROM push_outbox")
    run("DELETE FROM push_subscriptions")


def ensure() -> str:
    c = store.connect()
    try:
        return comms.ensure_key(c)
    finally:
        c.close()


def add_subscription(app_db):
    s = app_db.client("student")
    assert s.post("/api/push/subscribe", Browser().json()).status == 200
    return s


def secret_forms(d: int) -> list[str]:
    raw = d.to_bytes(32, "big")
    return [webpush.b64u(raw), raw.hex(), str(d)]


def test_the_first_start_makes_the_key_and_the_next_one_keeps_it(keydir):
    assert ensure() == "ok"
    f = keydir / "vapid.json"
    first = f.read_bytes()
    doc = json.loads(first)
    assert set(doc) == {"private", "public", "created_at"} and len(webpush.unb64u(doc["private"])) == 32
    fp = comms.push_key()["fp"]
    comms._KEY.clear()
    assert ensure() == "ok" and f.read_bytes() == first and comms.push_key()["fp"] == fp
    c = store.connect()
    try:
        rec = store.setting(c, "push_key")
    finally:
        c.close()
    assert rec["ok"] is True and rec["fp"] == fp and doc["private"] not in json.dumps(rec)


@POSIX
def test_the_key_file_and_its_directory_are_private(keydir):
    ensure()
    assert (keydir / "vapid.json").stat().st_mode & 0o777 == 0o600
    assert keydir.stat().st_mode & 0o777 == 0o700


def test_a_new_key_removes_every_subscription_and_is_audited(app_db, keydir):
    ensure()
    add_subscription(app_db)
    old = comms.push_key()
    c = store.connect()
    try:
        said = comms.rotate_key(c)
    finally:
        c.close()
    assert said == "changed: 1 subscription(s) removed" and not q("SELECT 1 FROM push_subscriptions")
    new = comms.push_key()
    assert new["fp"] != old["fp"]
    [a] = q("SELECT detail FROM audit WHERE action='push_key_changed' ORDER BY id DESC LIMIT 1")
    assert old["fp"][:16] in a["detail"] and new["fp"][:16] in a["detail"]
    # a token signed with the old key is not one of the new key's
    header = webpush.vapid_header(old["d"], "https://fcm.googleapis.com/fcm/send/x", "mailto:ops@aztu.test", int(clock.now().timestamp()) + 3600)
    assert webpush.unb64u(webpush.vapid_verify(header, int(clock.now().timestamp()))["k"]) != new["public"]


def test_the_environment_s_key_wins_and_cannot_be_rotated_here(keydir, monkeypatch):
    d = webpush.generate_key()
    monkeypatch.setenv("ZEKA_VAPID_PRIVATE", webpush.b64u(d.to_bytes(32, "big")))
    assert ensure() == "ok"
    k = comms.push_key()
    assert k["source"] == "env" and k["public"] == webpush.public_key(d) and not (keydir / "vapid.json").exists()
    c = store.connect()
    try:
        assert comms.rotate_key(c) is None
    finally:
        c.close()


@pytest.mark.parametrize("content", ["{", "[]", '{"private": 5}', '{"private": "AAAA"}', "LONG"])
def test_a_key_that_cannot_be_read_turns_push_off_and_says_why_without_the_key(app_db, keydir, content):
    keydir.mkdir(parents=True)
    d = webpush.generate_key()
    if content == "LONG":                                  # the right bytes and one more: refused, and never quoted
        content = json.dumps({"private": webpush.b64u(d.to_bytes(32, "big") + b"\x01")})
    (keydir / "vapid.json").write_text(content)
    assert ensure() == "unreadable"
    assert comms.push_key() is None
    c = store.connect()
    try:
        assert comms.available(c) is False
        assert comms.send_push(c).startswith("push is off: no VAPID key")
        rec = store.setting(c, "push_key")
        x = ops._push(c, clock.now())
    finally:
        c.close()
    assert rec["ok"] is False and rec["error"] in ("JSONDecodeError", "WebPushError", "TypeError", "ValueError")
    assert x["ok"] is False and x["key_ok"] is False
    admin = app_db.client("admin")
    st = admin.get("/api/admin/push").json
    assert st["key_ok"] is False and st["key_error"] == rec["error"]
    s = app_db.client("student")
    assert s.get("/api/push/key").status == 503 and s.post("/api/push/subscribe", Browser().json()).status == 503
    everything = json.dumps([rec, st, q("SELECT detail FROM audit ORDER BY id DESC LIMIT 20")])
    assert not any(f in everything for f in secret_forms(d))


def test_the_portal_starts_with_a_broken_key(keydir):
    keydir.mkdir(parents=True)
    (keydir / "vapid.json").write_text("not json")
    store.init()                                         # what run.py does before it serves
    assert comms.push_key() is None and (keydir / "vapid.json").read_text() == "not json", "a broken key is never replaced"


def test_manage_push_test_sends_a_fixed_text_now_and_is_audited(app_db, keydir, monkeypatch, capsys):
    ensure()
    s = add_subscription(app_db)
    svc = PushService()
    monkeypatch.setattr(comms, "_post", svc)
    username = q("SELECT username FROM users WHERE id=?", (s.user["id"],))[0]["username"]
    assert manage.main(["push-test", "--user", username]) == 0
    out = capsys.readouterr().out
    assert "queued for 1 browser" in out and "sent 1" in out
    assert len(svc.seen) == 1 and q("SELECT 1 FROM audit WHERE action='push_test'")
    run("DELETE FROM push_subscriptions")
    assert manage.main(["push-test", "--user", username]) == 1
    assert manage.main(["push-test", "--user", "no-such-user"]) == 2


def test_manage_push_key_names_the_fingerprint_never_the_key(app_db, keydir, capsys, monkeypatch):
    ensure()
    d = comms.push_key()["d"]
    assert manage.main(["push-key"]) == 0
    assert manage.main(["push-key", "--rotate"]) == 0
    out = capsys.readouterr()
    assert "fingerprint:" in out.out and "rotated:" in out.out
    new = comms.push_key()["d"]
    assert not any(f in out.out + out.err for f in secret_forms(d) + secret_forms(new))
    monkeypatch.setenv("ZEKA_VAPID_PRIVATE", webpush.b64u(new.to_bytes(32, "big")))
    assert manage.main(["push-key", "--rotate"]) == 2
    assert "ZEKA_VAPID_PRIVATE" in capsys.readouterr().err


def test_a_reset_demo_database_has_no_subscription(app_db):
    """SA-39: run.py --reset starts the demo afresh: no browser of the old demo gets its pushes."""
    add_subscription(app_db)
    assert q("SELECT 1 FROM push_subscriptions")
    store.init(reset=True)
    assert not q("SELECT 1 FROM push_subscriptions") and not q("SELECT 1 FROM push_outbox")
