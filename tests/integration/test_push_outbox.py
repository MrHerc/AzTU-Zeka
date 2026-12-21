"""The push outbox (Task 50, CW-03; security amendments SA-33, SA-41).

``store.notify`` writes one ``push_outbox`` row per subscription of each recipient, in the caller's transaction, only
for a person who has a subscription, is active and has not turned the kind off; ``email=`` / ``push=`` leave a channel
out. The new kinds keep their defaults: a new assignment is not e-mailed, a grade is; a choice made before stays. A push
holds a title, a link inside the portal and a short text only for the kinds whose text is public: never a score.
"""
import json
from datetime import datetime, timedelta

import pytest

from tests.integration.pushfake import Browser, q, run
from zeka.legacy import store

pytestmark = pytest.mark.usefixtures("app_db")


@pytest.fixture(autouse=True)
def _clean(app_db):
    run("DELETE FROM push_outbox")
    run("DELETE FROM push_subscriptions")
    run("DELETE FROM outbox")


@pytest.fixture
def student(app_db):
    s = app_db.client("student")
    run("UPDATE users SET prefs='{}', email='student@aztu.test' WHERE id=?", (s.user["id"],))
    return s


@pytest.fixture
def relay(monkeypatch):
    monkeypatch.setenv("ZEKA_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("ZEKA_SMTP_TLS", "none")
    monkeypatch.setenv("ZEKA_SMTP_FROM", "zeka@aztu.test")


def notify(uid, kind, title="Fizika: Laboratoriya işi 3", body="", link="/student/courses/1", **kw):
    c = store.connect()
    try:
        store.notify(c, uid, kind, title, body, link, **kw)
        c.commit()
    finally:
        c.close()


def pushes(uid):
    return q("SELECT * FROM push_outbox WHERE user_id=? ORDER BY id", (uid,))


def test_nothing_is_queued_for_a_person_without_a_subscription(student):
    notify(student.user["id"], "grade")
    assert not pushes(student.user["id"])
    assert q("SELECT 1 FROM notifications WHERE user_id=? AND kind='grade'", (student.user["id"],)), "the portal still has it"


def test_one_row_per_subscription_in_the_caller_s_transaction(student):
    for _ in range(2):
        assert student.post("/api/push/subscribe", Browser().json()).status == 200
    run("DELETE FROM push_outbox")
    c = store.connect()
    try:
        store.notify(c, student.user["id"], "deadline", "Son tarix sabah 09:00: Laboratoriya işi 3", "Fizika", "/student/work/7")
        c.rollback()                                                   # the action failed: no push either
        assert not pushes(student.user["id"])
        store.notify(c, student.user["id"], "deadline", "Son tarix sabah 09:00: Laboratoriya işi 3", "Fizika", "/student/work/7")
        c.commit()
    finally:
        c.close()
    got = pushes(student.user["id"])
    assert len(got) == 2 and {r["status"] for r in got} == {"pending"}
    assert {r["urgency"] for r in got} == {"high"} and got[0]["topic"] and got[0]["topic"] == got[1]["topic"]
    p = json.loads(got[0]["payload"])
    assert p == {"t": "Son tarix sabah 09:00: Laboratoriya işi 3", "b": "Fizika", "l": "/student/work/7"}


def test_a_kind_the_person_turned_off_and_a_kind_off_by_default_are_not_pushed(student):
    student.post("/api/push/subscribe", Browser().json())
    run("DELETE FROM push_outbox")
    assert student.put("/api/me/notifications", {"push": {"grade": False}}).status == 200
    notify(student.user["id"], "grade")
    notify(student.user["id"], "news")                    # off on both channels unless chosen
    assert not pushes(student.user["id"])
    notify(student.user["id"], "assignment")
    assert [r["kind"] for r in pushes(student.user["id"])] == ["assignment"]


def test_an_inactive_account_gets_no_push(student):
    student.post("/api/push/subscribe", Browser().json())
    run("DELETE FROM push_outbox")
    run("UPDATE users SET status='inactive' WHERE id=?", (student.user["id"],))
    try:
        notify(student.user["id"], "grade")
    finally:
        run("UPDATE users SET status='active' WHERE id=?", (student.user["id"],))
    assert not pushes(student.user["id"])


def test_the_channels_can_be_left_out_per_call(student, relay):
    student.post("/api/push/subscribe", Browser().json())
    run("DELETE FROM push_outbox")
    notify(student.user["id"], "grade", push=False)
    assert not pushes(student.user["id"]) and q("SELECT 1 FROM outbox WHERE user_id=?", (student.user["id"],))
    run("DELETE FROM outbox")
    notify(student.user["id"], "grade", email=False)
    assert pushes(student.user["id"]) and not q("SELECT 1 FROM outbox WHERE user_id=?", (student.user["id"],))


def test_a_seeded_notification_is_never_pushed(student):
    student.post("/api/push/subscribe", Browser().json())
    run("DELETE FROM push_outbox")
    notify(student.user["id"], "grade", when=store.now() - timedelta(days=1))
    assert not pushes(student.user["id"])


def test_the_new_kinds_keep_their_e_mail_defaults_and_an_earlier_choice_stays(student, relay):
    uid = student.user["id"]
    notify(uid, "assignment")
    notify(uid, "comment")
    notify(uid, "announcement")
    assert not q("SELECT 1 FROM outbox WHERE user_id=?", (uid,)), "in the portal and by push only"
    notify(uid, "grade")
    notify(uid, "deadline")
    assert [r["kind"] for r in q("SELECT kind FROM outbox WHERE user_id=? ORDER BY id", (uid,))] == ["grade", "deadline"]
    run("DELETE FROM outbox")
    run("UPDATE users SET prefs=? WHERE id=?", (json.dumps({"email": {"assignment": True}}), uid))     # chosen before Task 50
    notify(uid, "assignment")
    assert q("SELECT 1 FROM outbox WHERE user_id=? AND kind='assignment'", (uid,))
    kinds = {k["kind"]: k for k in student.get("/api/me/notifications").json["kinds"]}
    assert kinds["assignment"]["email"] is True and kinds["assignment"]["push"] is True
    assert kinds["grade"]["email"] is True and kinds["news"]["push"] is False and kinds["comment"]["email"] is False


def test_a_score_or_a_private_text_never_enters_the_push(student):
    student.post("/api/push/subscribe", Browser().json())
    run("DELETE FROM push_outbox")
    for kind in ("grade", "comment", "security", "request"):
        notify(student.user["id"], kind, "Yeni qiymət: Fizika", "Bal: 87 · Rəy: yaxşı iş")
    for r in pushes(student.user["id"]):
        assert "87" not in r["payload"] and "Rəy" not in r["payload"], r["kind"]
        assert json.loads(r["payload"])["b"] == ""


def test_a_link_to_another_site_is_left_out_everywhere(student):
    student.post("/api/push/subscribe", Browser().json())
    run("DELETE FROM push_outbox")
    run("DELETE FROM notifications WHERE user_id=?", (student.user["id"],))
    for link in ("//evil.example/x", "https://evil.example/", "/\\evil.example", "javascript:alert(1)", "/ok\nSet-Cookie: x"):
        notify(student.user["id"], "grade", link=link)
    assert {r["link"] for r in q("SELECT link FROM notifications WHERE user_id=? AND kind='grade'", (student.user["id"],))} == {""}
    assert {json.loads(r["payload"])["l"] for r in pushes(student.user["id"])} == {"/"}


def test_a_push_lives_a_day_at_most_and_not_past_its_deadline(student):
    student.post("/api/push/subscribe", Browser().json())
    run("DELETE FROM push_outbox")
    notify(student.user["id"], "assignment")
    notify(student.user["id"], "deadline", push_until=store.now() + timedelta(hours=2))
    notify(student.user["id"], "deadline", push_until=store.now() - timedelta(minutes=1))       # already past: nothing
    a, d = pushes(student.user["id"])
    life = lambda r: (datetime.fromisoformat(r["expires_at"]) - datetime.fromisoformat(r["created_at"])).total_seconds()   # noqa: E731
    assert life(a) == 24 * 3600 and abs(life(d) - 2 * 3600) < 5


@pytest.mark.parametrize("body", [
    {"quiet": {"from": "25:00", "to": "08:00"}}, {"quiet": {"from": "22:00", "to": "8:00"}}, {"quiet": {"from": "22:00", "to": "22:00"}},
    {"quiet": {"from": "22:00"}}, {"quiet": "22:00-08:00"}, {"push": {"x": True}}, {"push": {"grade": 1}}, {"push": {"grade": "yes"}},
    {"push": ["grade"]}, {"email": {"grade": None}}, {"lang": "en"}, {}])
def test_settings_take_known_kinds_booleans_and_strict_quiet_hours_only(student, body):
    before = q("SELECT prefs FROM users WHERE id=?", (student.user["id"],))[0]["prefs"]
    r = student.put("/api/me/notifications", body)
    assert r.status == 400, (body, r.text)
    assert q("SELECT prefs FROM users WHERE id=?", (student.user["id"],))[0]["prefs"] == before


def test_quiet_hours_and_push_choices_are_saved_and_shown(student):
    assert student.get("/api/me/notifications").json["quiet"] == {"from": "22:00", "to": "08:00"}
    r = student.put("/api/me/notifications", {"quiet": {"from": "23:30", "to": "07:00"}, "push": {"deadline": False}})
    assert r.status == 200 and r.json["quiet"] == {"from": "23:30", "to": "07:00"}
    assert next(k for k in r.json["kinds"] if k["kind"] == "deadline")["push"] is False
    assert student.put("/api/me/notifications", {"quiet": None}).json["quiet"] is None
    assert student.put("/api/me/notifications", {"email": {"grade": False}}).status == 200
    prefs = json.loads(q("SELECT prefs FROM users WHERE id=?", (student.user["id"],))[0]["prefs"])
    assert prefs["quiet"] == "off" and prefs["push"] == {"deadline": False} and prefs["email"] == {"grade": False}


def test_a_kind_whose_title_may_name_a_student_pushes_only_its_name(student):
    """MRG-SEC-6 (SA-28, SA-33): store.notify pushes by default, and a legacy title can name a student with a fact about
    them («{student}: qayıb üzrlü hesab edildi» to a teacher); outside the kinds written for a lock screen the push's
    title is the kind's name and its text is empty. The portal's notice keeps its own title."""
    from zeka.modules.comms import domain
    student.post("/api/push/subscribe", Browser().json())
    run("DELETE FROM push_outbox")
    uid = student.user["id"]
    for kind in ("attendance", "exam", "request", "radar_unknown_kind"):
        notify(uid, kind, "Əliyev Kamran: qayıb üzrlü hesab edildi", "Əliyev Kamran")
    got = {r["kind"]: json.loads(r["payload"]) for r in pushes(uid)}
    assert set(got) == {"attendance", "exam", "request", "radar_unknown_kind"}
    for kind, p in got.items():
        assert "Əliyev" not in json.dumps(p, ensure_ascii=False) and p["b"] == "", kind
    assert got["attendance"]["t"]["az"] == "Davamiyyət" and got["radar_unknown_kind"]["t"] == "Zəka"
    assert q("SELECT 1 FROM notifications WHERE user_id=? AND kind='attendance' AND title LIKE '%Əliyev%'", (uid,)), "the portal's own"
    assert domain.PUSH_BODY <= domain.PUSH_TITLE and not {"attendance", "exam", "request", "message", "security"} & domain.PUSH_TITLE


def test_no_lock_screen_title_names_a_person():
    """MRG-SEC-6: a notice of a kind in PUSH_TITLE is never written with a person's name in its title or text."""
    import ast
    from pathlib import Path

    from zeka.modules.comms import domain
    root = Path(store.__file__).resolve().parents[1]
    bad = []
    for f in root.rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not isinstance(n, ast.Call) or getattr(n.func, "attr", getattr(n.func, "id", "")) not in ("notify", "notify_many", "_tell"):
                continue
            kinds = [i for i, a in enumerate(n.args) if isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value in domain.PUSH_TITLE]
            if kinds:
                text = " ".join(ast.unparse(a) for a in n.args[kinds[0] + 1:kinds[0] + 3])       # the title and the text
                if "full_name" in text or "author" in text:
                    bad.append(f"{f.relative_to(root)}:{n.lineno}")
    assert not bad, bad
