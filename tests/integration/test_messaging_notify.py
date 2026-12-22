"""Messaging (Task 52, MSG-10, MSG-11): who is told of a message, and how.

MSA-20  a message's text never reaches a notification, an e-mail or a push; a push says the kind's name and the page only;
MSA-21  reading takes back the reader's own notice, never another member's (nor a fan-out under way);
MSA-22  one notice per unread conversation, in a class conversation too; a write to a class of 300 changes as many rows
        as one to a class of 5 (the job tells the members);
MSA-23  a mention reaches a member who muted the class conversation only when a teacher writes it; mentions collapse too;
MSA-24  the daily digest says numbers only, once a day, to an active account that asked for it.
"""
import json

import pytest

from zeka.core.i18n import localize
from zeka.legacy import store
from zeka.modules.comms import domain as comms_domain
from zeka.modules.comms import service as comms
from zeka.modules.messaging import service as messaging

from .classfix import enrol, unit
from .msgfix import API, build_class, channel, conv, messaging_settings, q, run, send, sent, student, uid, without_demo
from .pushfake import Browser

MARK = "Zqxvorbit"                    # a word of a message: never in a notice, an e-mail or a push


@pytest.fixture(scope="module")
def k(app_db):
    without_demo()
    k = build_class(app_db, "MSG-601")
    for name in ("aysel", "s002", "s003", "rauf", "leyla", "elcin"):
        run("UPDATE users SET email=?, prefs='{}' WHERE id=?", (f"{name}@aztu.test", uid(name)))
    for who in ("s1", "s2", "lead", "ta"):
        assert k[who].post("/api/push/subscribe", Browser().json()).status == 200
    return k


@pytest.fixture(autouse=True)
def relay(monkeypatch):
    monkeypatch.setenv("ZEKA_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("ZEKA_SMTP_TLS", "none")
    monkeypatch.setenv("ZEKA_SMTP_FROM", "zeka@aztu.test")


def job(fn):
    c = store.connect()
    try:
        return fn(c)
    finally:
        c.close()


def notes(who: int, link: str) -> list[dict]:
    return q("SELECT * FROM notifications WHERE user_id=? AND link=?", (who, link))


def pushes(who: int, kind: str) -> list[dict]:
    return q("SELECT * FROM push_outbox WHERE user_id=? AND kind=? AND status='pending'", (who, kind))


def clean_text():
    """MSA-20: the word of the messages is in no notice, e-mail or push."""
    like = f"%{MARK}%"
    assert q("SELECT COUNT(*) n FROM notifications WHERE title LIKE ? OR body LIKE ?", (like, like))[0]["n"] == 0
    assert q("SELECT COUNT(*) n FROM outbox WHERE params LIKE ?", (like,))[0]["n"] == 0
    assert q("SELECT COUNT(*) n FROM push_outbox WHERE payload LIKE ?", (like,))[0]["n"] == 0


def test_the_kinds_are_the_settings_own_and_never_carry_a_text():
    assert {"dm", "channel", "moderation"} <= set(comms_domain.KINDS)
    assert {"dm", "channel"} <= comms_domain.EMAIL_OFF
    assert not {"dm", "channel", "moderation"} & (comms_domain.PUSH_BODY | comms_domain.PUSH_TITLE)


def test_forty_unread_messages_are_one_notice_and_reading_takes_it_back(k):
    s1, lead = k["s1"], k["lead"]
    cid = conv(s1, lead.user["id"])
    link = messaging.link(cid)
    me = s1.user["id"]
    for i in range(40):
        sent(lead, cid, f"{MARK} sual {i}")
    assert len(notes(me, link)) == 1 and len(pushes(me, "dm")) == 1
    n = notes(me, link)[0]
    assert n["kind"] == "dm" and n["body"] == "" and lead.user["full_name"] in json.loads(n["title"])["az"]
    assert not q("SELECT 1 FROM outbox WHERE user_id=? AND kind='dm'", (me,))           # a message is never e-mailed
    events = q("SELECT COUNT(*) n FROM events")[0]["n"]
    assert s1.post(f"{API}/conversations/{cid}/read", {}).status == 200
    assert notes(me, link) == [] and pushes(me, "dm") == []
    assert s1.post(f"{API}/conversations/{cid}/read", {}).status == 200                  # nothing moves: nothing written
    assert q("SELECT COUNT(*) n FROM events")[0]["n"] == events + 1
    sent(lead, cid, f"{MARK} yenə")
    assert len(notes(me, link)) == 1                                                      # read, then told again
    assert notes(lead.user["id"], link) == []                                             # an author is not told of their own
    clean_text()


def test_a_reply_before_the_read_mark_leaves_nothing_unread(k):
    """MSG-R4: who answers has read what came before: no unread count, badge or notice stays behind."""
    s3, lead = k["s3"], k["lead"]
    cid = conv(s3, lead.user["id"])
    me = lead.user["id"]
    before = lead.get("/api/badges").json["messages"]
    sent(s3, cid, "Sualım var")
    assert len(notes(me, messaging.link(cid))) == 1
    sent(lead, cid, "Buyurun")                                                     # no /read in between
    row = q("SELECT unread FROM conversation_members WHERE conversation_id=? AND user_id=?", (cid, me))[0]
    assert row["unread"] == 0 and notes(me, messaging.link(cid)) == [] and pushes(me, "dm") == []
    assert lead.get("/api/badges").json["messages"] == before
    assert s3.post(f"{API}/conversations/{cid}/read", {}).status == 200        # the reply's notice to s3 taken back for the next test


def test_the_push_says_the_kind_and_the_page_in_every_language(k):
    s2, lead = k["s2"], k["lead"]
    cid = conv(s2, lead.user["id"])
    sent(s2, cid, f"{MARK} gizli mətn")
    row = pushes(lead.user["id"], "dm")[-1]
    payload = json.loads(row["payload"])
    assert payload["b"] == "" and payload["l"] == messaging.link(cid)
    for lang in ("az", "en", "ru"):
        shown = json.loads(comms._message(row, lang))
        assert shown["title"] == localize(comms_domain.KINDS["dm"], lang) and shown["body"] == ""
        assert MARK not in json.dumps(shown) and s2.user["full_name"] not in json.dumps(shown, ensure_ascii=False)
    clean_text()


def test_a_muted_conversation_tells_nothing(k):
    s3, lead = k["s3"], k["lead"]
    cid = conv(s3, lead.user["id"])
    assert s3.put(f"{API}/conversations/{cid}/mute", {"muted": True}).status == 200
    sent(lead, cid, "Susdurulmuş")
    assert notes(s3.user["id"], messaging.link(cid)) == []
    assert s3.get("/api/badges").json["messages"] == 0
    assert s3.put(f"{API}/conversations/{cid}/mute", {"muted": False}).status == 200
    sent(lead, cid, "Açıq")
    assert len(notes(s3.user["id"], messaging.link(cid))) == 1


def class_chat(k) -> int:
    g1 = k["groups"][0]
    found = q("SELECT conversation_id FROM conversation_targets WHERE course_id=? AND group_id=? AND subgroup IS NULL", (k["course"], g1))
    return found[0]["conversation_id"] if found else channel(k["ta"], k["course"], (g1, None))


def test_a_class_conversation_tells_each_member_once_and_a_reader_takes_back_only_their_own(k):
    s1, ta, lead = k["s1"], k["ta"], k["lead"]
    cid = class_chat(k)
    link = messaging.link(cid)
    before = q("SELECT COUNT(*) n FROM notifications")[0]["n"]
    for i in range(40):
        sent(ta, cid, f"{MARK} elan {i}")
    assert q("SELECT COUNT(*) n FROM notifications")[0]["n"] == before            # the request told nobody: the job does
    run("INSERT INTO notify_fanout(kind,title,body,link,recipients,email,push,created_at) VALUES('channel','\"x\"','\"\"',?,'[1]',0,1,?)",
        (link, store.iso(store.now())))                                           # someone else's fan-out of this page
    job(messaging.notify_channels)
    for who in (s1, lead):
        assert [n["kind"] for n in notes(who.user["id"], link)] == ["channel"], who.user["username"]
        assert len(pushes(who.user["id"], "channel")) == 1
    assert notes(ta.user["id"], link) == []
    assert q("SELECT COUNT(*) n FROM channel_notices")[0]["n"] == 0
    assert s1.post(f"{API}/conversations/{cid}/read", {}).status == 200
    assert notes(s1.user["id"], link) == [] and len(notes(lead.user["id"], link)) == 1       # MSA-21
    assert q("SELECT COUNT(*) n FROM notify_fanout WHERE link=?", (link,))[0]["n"] == 1
    run("DELETE FROM notify_fanout WHERE link=?", (link,))
    sent(ta, cid, "Daha bir")
    job(messaging.notify_channels)
    assert len(notes(s1.user["id"], link)) == 1 and len(notes(lead.user["id"], link)) == 1   # lead had not read: still one
    title = json.loads(notes(s1.user["id"], link)[0]["title"])
    assert "MSG-601" in title["az"] and "MSG-601" in title["en"]
    clean_text()


def test_a_mention_reaches_a_muted_member_only_from_a_teacher_and_collapses(app_db, k):
    s1, ta = k["s1"], k["ta"]
    cid = class_chat(k)
    link = messaging.link(cid)
    enrol(k["course"], "s004", group=k["groups"][0])
    s4 = student(app_db, "s004")
    me = s1.user["id"]
    s1.post(f"{API}/conversations/{cid}/read", {})
    assert s1.put(f"{API}/conversations/{cid}/mute", {"muted": True}).status == 200
    assert send(s4, cid, "Bax", mentions=[me, 2, 3, 4, 5, 6]).status == 400               # at most five
    for i in range(5):
        sent(s4, cid, f"Sinif yoldaşı {i}", mentions=[me])
    job(messaging.notify_channels)
    assert notes(me, link) == []                                                          # a student's mention: muted
    for i in range(20):
        sent(ta, cid, f"Müəllim {i}", mentions=[me])
    job(messaging.notify_channels)
    got = notes(me, link)
    assert len(got) == 1 and "qeyd" in json.loads(got[0]["title"])["az"]
    s1.put(f"{API}/conversations/{cid}/mute", {"muted": False})


TABLES = ("notifications", "push_outbox", "channel_reads", "channel_notices", "outbox")


def count() -> dict:
    return {x: q(f"SELECT COUNT(*) n FROM {x}")[0]["n"] for x in TABLES}  # nosec B608


def test_a_write_to_a_class_of_three_hundred_changes_what_one_to_five_does(app_db, k):
    t = store.iso(store.now())
    c = store.connect()
    try:
        ids = [c.execute("INSERT INTO users(username, full_name, role, status) VALUES(?, ?, 'student', 'active')",
                         (f"msg-crowd-{i}", f"Kütlə {i}")).lastrowid for i in range(300)]
        c.commit()
    finally:
        c.close()
    rauf, leyla = uid("rauf"), uid("leyla")
    sizes = {}
    for n, code in ((5, "MSG-605"), (300, "MSG-6300")):
        course = run("INSERT INTO courses(code,name,teacher_id,credits,department_id,term_id,active,created_at,updated_at) "
                     "SELECT ?, ?, ?, 5, department_id, term_id, 1, ?, ? FROM courses WHERE id=1", (code, code, rauf, t, t))
        g = k["groups"][1]
        unit(course, "seminar", leyla, [g])
        for sid in ids[:n]:
            run("INSERT INTO enrollments(user_id,course_id,group_id) VALUES(?,?,?)", (sid, course, g))
        cid = channel(k["ta"], course, (g, None))
        was = count()
        sent(k["ta"], cid, "Hamıya")
        now_ = count()
        sizes[n] = {x: now_[x] - was[x] for x in TABLES}
        job(messaging.notify_channels)
        assert len(q("SELECT 1 FROM notifications WHERE link=?", (messaging.link(cid),))) == n          # each student, not its author
    assert sizes[5] == sizes[300] == {"notifications": 0, "push_outbox": 0, "channel_reads": 1, "channel_notices": 1, "outbox": 0}


# ---------------------------------------------------------------- the digest (MSG-11, MSA-24)
def test_the_digest_goes_once_a_day_with_numbers_only_to_who_asked(app_db, k, monkeypatch):
    s2, lead = k["s2"], k["lead"]
    me = s2.user["id"]
    cid = conv(s2, lead.user["id"])
    s2.post(f"{API}/conversations/{cid}/read", {})
    mails = lambda: q("SELECT * FROM outbox WHERE user_id=? AND kind='dm'", (me,))  # noqa: E731
    sent(lead, cid, f"{MARK} rəhbərdən")
    job(messaging.digest)
    assert mails() == []                                                          # off until the person asks for it
    run("UPDATE users SET prefs=? WHERE id=?", (json.dumps({"email": {"dm": True}}), me))
    run("UPDATE users SET status='inactive' WHERE id=?", (me,))
    job(messaging.digest)
    assert mails() == []                                                          # an inactive account: none
    run("UPDATE users SET status='active' WHERE id=?", (me,))
    messaging_settings(enabled=False)
    job(messaging.digest)
    assert mails() == []
    messaging_settings(enabled=True)
    job(messaging.digest)
    job(messaging.digest)
    got = mails()
    assert len(got) == 1, got                                                     # twice the same day: one letter
    params = got[0]["params"]
    assert MARK not in params and lead.user["full_name"] not in params and "MSG-601" not in params
    assert json.loads(params)["link"] == "/messages"
    assert "1" in json.loads(params)["body"]["az"]
    s2.post(f"{API}/conversations/{cid}/read", {})
    run("DELETE FROM messaging_digests WHERE user_id=?", (me,))
    job(messaging.digest)
    assert len(mails()) == 1                                                      # nothing unread: no letter
