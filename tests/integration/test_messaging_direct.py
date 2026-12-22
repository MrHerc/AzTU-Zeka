"""Messaging (Task 52, MSG-02..MSG-04): who teaches whom (classwork.service), opening a direct conversation, its
messages, edits, deletions, read marks and mute. The course of classfix.build_class; t05 is a teacher of no demo course
the students take, given a seminar of İT-25-1 here."""
import urllib.parse
from datetime import timedelta

import pytest

from zeka.legacy import store
from zeka.modules.classwork import service as classwork

from .classfix import unit
from .msgfix import API, build_class, conv, messaging_settings, q, run, send, sent, start, teacher, uid, view, without_demo


@pytest.fixture(scope="module")
def k(app_db):
    without_demo()
    k = build_class(app_db, "MSG-101")
    k["t05"] = teacher(app_db, "t05")
    unit(k["course"], "seminar", uid("t05"), [k["groups"][0]])           # t05 teaches İT-25-1 (aysel) here only
    return k


def today() -> str:
    return store.now().date().isoformat()


def user(name: str) -> dict:
    return q("SELECT * FROM users WHERE username=?", (name,))[0]


# ---------------------------------------------------------------- MSG-02: the S1 scope from both sides
def test_a_seminar_teacher_of_another_group_does_not_teach_the_student(k):
    c = store.connect()
    try:
        pairs = {(t["id"], t["course_id"]) for t in classwork.teachers_of(c, user("s002"))}
        assert (uid("elcin"), k["course"]) in pairs and (uid("rauf"), k["course"]) in pairs
        assert (uid("leyla"), k["course"]) not in pairs and (uid("t05"), k["course"]) not in pairs
        assert not classwork.teaches(c, user("t05"), uid("s002")) and classwork.teaches(c, user("t05"), uid("aysel"))
        found = classwork.students_of_teacher(c, user("t05"), "", 50)
        assert [s["id"] for s in found] == [uid("aysel")] and found[0]["courses"][0]["id"] == k["course"]
        assert classwork.teachers_of(c, user("rauf")) == []                      # only a student is taught
    finally:
        c.close()


def test_an_enrolment_from_tomorrow_or_one_that_ended_does_not_count(app_db, k):
    cid = run("INSERT INTO courses(code,name,teacher_id,credits,department_id,term_id,active) SELECT 'MSG-102','Tarixli',?,3,"
              "department_id,term_id,1 FROM courses WHERE id=1", (uid("t06"),))
    tomorrow = (store.now() + timedelta(days=1)).date().isoformat()
    run("INSERT INTO enrollments(user_id,course_id,begin_date) VALUES(?,?,?)", (uid("s003"), cid, tomorrow))
    c = store.connect()
    try:
        assert uid("t06") not in {t["id"] for t in classwork.teachers_of(c, user("s003"))}
        assert not classwork.teaches(c, user("t06"), uid("s003"))
        run("UPDATE enrollments SET begin_date=NULL, end_date=? WHERE user_id=? AND course_id=?", (today(), uid("s003"), cid))
        assert uid("t06") not in {t["id"] for t in classwork.teachers_of(c, user("s003"))}
        run("UPDATE enrollments SET end_date=NULL WHERE user_id=? AND course_id=?", (uid("s003"), cid))
        assert uid("t06") in {t["id"] for t in classwork.teachers_of(c, user("s003"))}
        assert classwork.teaches(c, user("t06"), uid("s003"))
    finally:
        c.close()
    run("DELETE FROM enrollments WHERE course_id=?", (cid,))


# ---------------------------------------------------------------- MSG-03: opening a conversation
def test_a_student_opens_one_conversation_with_their_own_teacher(k):
    s1, ta = k["s1"], k["t05"]
    r = start(s1, ta.user["id"])
    assert r.status == 201 and r.json["created"] is True
    again = start(s1, ta.user["id"])
    assert again.status == 200 and again.json == {"id": r.json["id"], "created": False}
    other_side = start(ta, s1.user["id"])
    assert other_side.status == 200 and other_side.json["id"] == r.json["id"]
    listed = s1.get(f"{API}/conversations").json
    assert r.json["id"] in [x["id"] for x in listed["items"]]
    assert not q("SELECT 1 FROM audit WHERE action LIKE '%messag%' OR entity LIKE 'messaging%'")     # MSA-07: no audit


def test_nobody_reaches_someone_they_do_not_teach_or_learn_from(app_db, k):
    s1, s2, ta = k["s1"], k["s2"], k["t05"]
    refused = [start(s1, s2.user["id"]), start(s1, uid("t07")), start(ta, s2.user["id"]), start(s1, 10 ** 9), start(s1, s1.user["id"])]
    assert {r.status for r in refused} == {404}
    assert len({r.text for r in refused}) == 1                            # one answer, whatever the reason (MSA-01)
    for bad in ({"user_id": "x"}, {"user_id": True}, {}, {"user_id": -1}):
        assert s1.post(f"{API}/conversations", bad).status == 400


def test_a_dean_s_office_reaches_its_faculty_s_teachers_only(app_db, k):
    office = app_db.client("office")
    assert start(office, uid("rauf")).status == 201
    fac = run("INSERT INTO faculties(code,name,active,created_at,updated_at) VALUES('MSGF','Başqa fakültə',1,?,?)",
              (store.iso(store.now()),) * 2)
    dep = run("INSERT INTO departments(faculty_id,code,name,active,created_at,updated_at) VALUES(?, 'MSG-K','Başqa kafedra',1,?,?)",
              (fac, store.iso(store.now()), store.iso(store.now())))
    run("UPDATE users SET department_id=? WHERE username='t11'", (dep,))
    assert start(office, uid("t11")).status == 404
    assert start(office, uid("aysel")).status == 404                    # a dean's office writes to no student here
    head = app_db.client("dept_head")                                    # kafedra: department 1 (rauf's)
    assert start(head, uid("rauf")).status in (200, 201) and start(head, uid("leyla")).status == 404
    assert start(k["lead"], uid("leyla")).status in (200, 201)          # two teachers of MSG-101
    assert start(k["t05"], uid("t11")).status == 404


def test_a_dean_s_office_and_a_department_head_write_in_the_conversation_they_opened(app_db, k):
    """MSG-R1: writing checks the pair with the other's department, as opening it does."""
    for who in ("office", "dept_head"):
        staff = app_db.client(who)
        cid = conv(staff, uid("rauf"))
        v = view(staff, cid).json
        assert v["can_write"] is True and v["why"] is None, v
        assert send(staff, cid, f"Salam ({who})").status == 201
        assert send(k["lead"], cid, "Salam").status == 201          # the lead teacher is rauf


def test_a_teacher_with_a_dean_s_office_grant_acts_in_the_session_s_role(app_db, k):
    """MSA-03: the grant counts in the session that acts in it only."""
    t05 = k["t05"]
    run("INSERT INTO role_grants(user_id, role, scope_type, scope_id, granted_at) VALUES(?, 'office', 'faculty', 1, ?)",
        (uid("t05"), store.iso(store.now())))
    try:
        assert start(t05, uid("t13")).status == 404
        assert t05.post("/api/me/role", {"role": "office"}).status == 200
        assert start(t05, uid("t13")).status == 201
        assert start(t05, uid("aysel")).status == 200                    # the conversation is there; writing is the role's
        cid = conv(t05, uid("aysel"))
        assert view(t05, cid).json["why"] == "not_taught"
        assert t05.post("/api/me/role", {"role": "teacher"}).status == 200
        assert view(t05, cid).json["can_write"] is True
    finally:
        run("DELETE FROM role_grants WHERE user_id=? AND role='office'", (uid("t05"),))


def test_when_students_may_not_start_one_they_still_answer(app_db, k):
    s3, lead = k["s3"], k["lead"]
    messaging_settings(student_dm=False)
    try:
        r = start(s3, uid("gunel"))                                     # gunel teaches s003 (İNG-1105)
        assert r.status == 403 and r.json["code"] == "dm_off"
        cid = conv(lead, s3.user["id"])
        assert start(s3, lead.user["id"]).status == 200
        sent(lead, cid, "Sabah dərsə gəlin")
        assert send(s3, cid, "Baş üstə").status == 201
    finally:
        messaging_settings(student_dm=True)


# ---------------------------------------------------------------- MSG-04: messages
def test_a_message_is_read_and_its_receipt_seen_by_its_author(k):
    s1, ta = k["s1"], k["t05"]
    cid = conv(s1, ta.user["id"])
    m = sent(s1, cid, "Sualım var: imtahanda kalkulyator olar?")
    assert m["mine"] and m["text"] == "Sualım var: imtahanda kalkulyator olar?" and not m["edited"]
    page = view(ta, cid).json
    assert page["messages"][-1]["id"] == m["id"] and not page["messages"][-1]["mine"] and page["can_write"]
    assert ta.get("/api/badges").json["messages"] >= 1
    assert ta.post(f"{API}/conversations/{cid}/read", {}).status == 200
    assert view(s1, cid).json["read_up_to"] >= m["id"]
    messaging_settings(read_receipts=False)
    try:
        assert view(s1, cid).json["read_up_to"] is None
    finally:
        messaging_settings(read_receipts=True)


def test_the_poll_gives_what_came_after_and_writes_nothing(k):
    s1, ta = k["s1"], k["t05"]
    cid = conv(s1, ta.user["id"])
    first = view(s1, cid).json
    empty = view(s1, cid, after=first["last_id"]).json
    assert empty["messages"] == [] and empty["rev"] == first["rev"]
    m = sent(ta, cid, "Olar, sadə kalkulyator.")
    new = view(s1, cid, after=first["last_id"]).json
    assert [x["id"] for x in new["messages"]] == [m["id"]] and new["last_id"] == m["id"]


def test_a_full_poll_goes_on_from_its_last_message(k):
    """MSG-R2: a poll that brings POLL_MAX messages names the last it gave, so the next poll and the read mark miss none."""
    s1, ta = k["s1"], k["t05"]
    cid = conv(s1, ta.user["id"])
    mark = view(s1, cid).json["last_id"]
    rows_ = [(cid, ta.user["id"], f"Mesaj {i}", store.iso(store.now())) for i in range(150)]
    c = store.connect()
    try:
        c.executemany("INSERT INTO conversation_messages(conversation_id, author_id, text, created_at) VALUES(?,?,?,?)", rows_)
        last = c.execute("SELECT MAX(id) FROM conversation_messages WHERE conversation_id=?", (cid,)).fetchone()[0]
        c.execute("UPDATE conversations SET last_id=? WHERE id=?", (last, cid))
        c.commit()
    finally:
        c.close()
    got: list[int] = []
    while True:
        r = view(s1, cid, after=mark).json
        assert not r["messages"] or r["last_id"] == r["messages"][-1]["id"]
        got += [m["id"] for m in r["messages"]]
        if r["last_id"] == mark:
            break
        mark = r["last_id"]
    assert len(got) == 150 and got[-1] == last


def test_after_the_enrolment_ends_the_conversation_is_read_and_not_written(k):
    s1, ta = k["s1"], k["t05"]
    cid = conv(s1, ta.user["id"])
    run("UPDATE enrollments SET end_date=? WHERE user_id=? AND course_id=?", (today(), s1.user["id"], k["course"]))
    try:
        page = view(s1, cid)
        assert page.status == 200 and page.json["messages"] and page.json["why"] == "not_taught" and not page.json["can_write"]
        for side in (s1, ta):
            r = send(side, cid, "Yenə yazıram")
            assert r.status == 403 and r.json["code"] == "not_taught"
    finally:
        run("UPDATE enrollments SET end_date=NULL WHERE user_id=? AND course_id=?", (s1.user["id"], k["course"]))


def test_editing_is_open_for_the_university_s_window_only(k):
    s1, ta = k["s1"], k["t05"]
    cid = conv(s1, ta.user["id"])
    m = sent(ta, cid, "Sabah 10:00-da")
    r = ta.put(f"{API}/messages/{m['id']}", {"text": "Sabah 11:00-da"})
    assert r.status == 200 and r.json["text"] == "Sabah 11:00-da" and r.json["edited"]
    assert "first_text" not in r.json and "first_text" not in str(view(s1, cid).json)
    assert q("SELECT first_text FROM conversation_messages WHERE id=?", (m["id"],))[0]["first_text"] == "Sabah 10:00-da"
    other = s1.put(f"{API}/messages/{m['id']}", {"text": "x"})
    assert other.status == 403 and other.json["code"] == "not_author"
    run("UPDATE conversation_messages SET created_at=? WHERE id=?", (store.iso(store.now() - timedelta(minutes=16)), m["id"]))
    late = ta.put(f"{API}/messages/{m['id']}", {"text": "Sabah 12:00-da"})
    assert late.status == 403 and late.json["code"] == "edit_window"


def test_a_deleted_message_leaves_its_place_and_no_answer_holds_its_text(k):
    s1, ta = k["s1"], k["t05"]
    cid = conv(s1, ta.user["id"])
    m = sent(s1, cid, "Yanlış yazdım: gizli-söz-7731")
    r = s1.delete(f"{API}/messages/{m['id']}")
    assert r.status == 200 and r.json["deleted"] and r.json["text"] is None
    for client in (s1, ta):
        body = view(client, cid).text + client.get(f"{API}/conversations").text + client.get(f"{API}/search?q=" + urllib.parse.quote("gizli-söz-7731")).text
        assert "gizli-söz-7731" not in body
    shown = [x for x in view(ta, cid).json["messages"] if x["id"] == m["id"]][0]
    assert shown["deleted"] and shown["text"] is None and shown["files"] == []
    assert q("SELECT text FROM conversation_messages WHERE id=?", (m["id"],))[0]["text"].endswith("gizli-söz-7731")   # report window
    assert ta.delete(f"{API}/messages/{m['id']}").json["code"] == "not_author"
    assert s1.put(f"{API}/messages/{m['id']}", {"text": "geri"}).json["code"] == "gone"


@pytest.mark.parametrize("text", ["", "   ", "x" * 4001, "a\x07b", "sağ\u202eol"])
def test_bad_text_is_a_translated_400(app_db, k, text):
    cid = conv(k["s1"], k["t05"].user["id"])
    az, en = send(k["s1"], cid, text), k["s1"].post(f"{API}/conversations/{cid}/messages", {"text": text}, lang="en")
    assert az.status == en.status == 400 and az.json["error"] != en.json["error"]


def test_mute_and_read_are_the_member_s_own_and_written_only_on_a_change(k):
    s1, ta = k["s1"], k["t05"]
    cid = conv(s1, ta.user["id"])
    sent(s1, cid, "Bir sual da")
    before = ta.get("/api/badges").json["messages"]
    assert ta.put(f"{API}/conversations/{cid}/mute", {"muted": True}).json == {"id": cid, "muted": True}
    assert ta.get("/api/badges").json["messages"] < before
    assert ta.put(f"{API}/conversations/{cid}/mute", {"muted": "yes"}).status == 400
    assert ta.put(f"{API}/conversations/{cid}/mute", {"muted": False}).status == 200
    ta.post(f"{API}/conversations/{cid}/read", {})
    events = q("SELECT COUNT(*) n FROM events")[0]["n"]
    assert ta.post(f"{API}/conversations/{cid}/read", {}).status == 200            # nothing moved: no event (MSA-50)
    assert q("SELECT COUNT(*) n FROM events")[0]["n"] == events
    assert ta.post(f"{API}/conversations/{cid}/read", {"up_to": "x"}).status == 400


def test_the_inbox_pages_by_the_latest_conversation(k):
    s1 = k["s1"]
    full = s1.get(f"{API}/conversations").json
    assert full["items"] and all(x["kind"] == "direct" for x in full["items"])
    last = full["items"][-1]
    nxt = s1.get(f"{API}/conversations?before_at={last['last_at']}&before_id={last['id']}").json
    assert not {x["id"] for x in nxt["items"]} & {x["id"] for x in full["items"]} and nxt["channels"] == []
    assert s1.get(f"{API}/conversations?before_at=x").status == 400


def test_a_student_s_unanswered_run_and_repeated_text_are_stopped(app_db, k):
    s3, lead = k["s3"], k["lead"]
    cid = conv(s3, lead.user["id"])
    sent(lead, cid, "Suallarınızı yazın")
    assert [send(s3, cid, f"Müəllim, sual {i}").status for i in range(5)] == [201] * 5
    r = send(s3, cid, "Müəllim, cavab verin")
    assert r.status == 403 and r.json["code"] == "wait_reply"
    sent(lead, cid, "Bu gün cavab verəcəm")
    assert send(s3, cid, "Sağ olun").status == 201
    for _ in range(3):
        assert send(lead, cid, "Xatırlatma").status == 201
    assert send(lead, cid, "Xatırlatma").status == 400
    assert send(lead, cid, "Başqa mətn").status == 201


def test_the_same_thanks_after_each_answer_is_not_a_repeat(k):
    """MSG-R5: only the same text in a row is refused, not the same thanks after each of the teacher's answers."""
    s2, tb = k["s2"], k["tb"]
    cid = conv(s2, tb.user["id"])
    statuses = []
    for i in range(4):
        sent(tb, cid, f"Cavab {i}")
        statuses.append(send(s2, cid, "Təşəkkür edirəm").status)
    assert statuses == [201] * 4


def test_a_retry_with_the_same_key_writes_one_message(k):
    s1, ta = k["s1"], k["t05"]
    cid = conv(s1, ta.user["id"])
    n = q("SELECT COUNT(*) n FROM conversation_messages WHERE conversation_id=?", (cid,))[0]["n"]
    told = "SELECT COUNT(*) n FROM notifications WHERE user_id=? AND kind='dm' AND link=?"
    t0 = q(told, (ta.user["id"], f"/messages/{cid}"))[0]["n"]
    a = send(s1, cid, "Bir dəfə", key="k-1")
    b = send(s1, cid, "Bir dəfə", key="k-1")
    assert (a.status, b.status) == (201, 200) and a.json["id"] == b.json["id"]
    assert q("SELECT COUNT(*) n FROM conversation_messages WHERE conversation_id=?", (cid,))[0]["n"] == n + 1
    assert q(told, (ta.user["id"], f"/messages/{cid}"))[0]["n"] == t0 + 1          # MSA-08: one notice too
    assert send(s1, cid, "x", key="bad key!").status == 400
