"""Messaging (Task 52, MSG-05): a class conversation. A teacher opens it for their own classes only (MSA-04), one per
class; its members are the class's students today and the teachers whose scope holds it; the teacher pauses it (only
teachers write) or archives it; a student writes only while a teacher still covers the class (MSA-05); a mention names a
member; no read receipt."""
import pytest

from zeka.legacy import store

from .classfix import enrol, unit
from .msgfix import API, build_class, channel, q, run, send, sent, teacher, uid, view, without_demo


@pytest.fixture(scope="module")
def k(app_db):
    without_demo()
    return build_class(app_db, "MSG-201")


def test_a_teacher_is_offered_and_opens_only_their_own_classes(k):
    lead, ta = k["lead"], k["ta"]
    g1, g2, _ = k["groups"]
    mine = [(o["course"]["id"], o["group_id"], o["subgroup"]) for o in ta.get(f"{API}/channels/options").json["items"]]
    assert (k["course"], g1, None) in mine and (k["course"], g2, None) not in mine and (k["course"], 0, None) not in mine
    assert (k["course"], 0, None) not in [(o["course"]["id"], o["group_id"], o["subgroup"]) for o in lead.get(f"{API}/channels/options").json["items"]]
    for other in ([(g2, None)], [(0, None)], [(g1, None), (g2, None)]):
        r = ta.post(f"{API}/channels", {"course_id": k["course"], "targets": [{"group_id": g, "subgroup": s} for g, s in other]})
        assert r.status == 404, other
    assert ta.post(f"{API}/channels", {"course_id": 1, "targets": [{"group_id": g1}]}).status == 404        # not leyla's course here
    assert ta.post(f"{API}/channels", {"course_id": k["course"], "targets": []}).status == 400
    cid = channel(ta, k["course"], (g1, None))
    assert lead.post(f"{API}/channels", {"course_id": k["course"], "targets": [{"group_id": g1}]}).status == 409
    assert channel(ta, k["course"], (g1, 1)) != cid                                    # a subgroup of leyla's group is hers too
    opened = {o["group_id"]: o["conversation_id"] for o in ta.get(f"{API}/channels/options").json["items"] if o["subgroup"] is None}
    assert opened[g1] == cid
    assert k["s1"].post(f"{API}/channels", {"course_id": k["course"], "targets": [{"group_id": g1}]}).status == 403


def class_of(k) -> int:
    g1 = k["groups"][0]
    found = q("SELECT conversation_id FROM conversation_targets WHERE course_id=? AND group_id=? AND subgroup IS NULL", (k["course"], g1))
    return found[0]["conversation_id"] if found else channel(k["ta"], k["course"], (g1, None))


def test_the_class_s_students_and_teachers_are_its_members_and_no_one_else(k):
    cid = class_of(k)
    s1, s2, lead, tb = k["s1"], k["s2"], k["lead"], k["tb"]
    assert view(s1, cid).status == 200 and view(lead, cid).status == 200
    assert view(s2, cid).status == 404 and view(tb, cid).status == 404
    page = view(s1, cid).json
    assert page["kind"] == "channel" and page["read_up_to"] is None and page["targets"][0]["group"] == "İT-25-1"
    roles = {m["id"]: m["role"] for m in s1.get(f"{API}/conversations/{cid}/members").json["items"]}
    assert roles[s1.user["id"]] == "student" and roles[k["ta"].user["id"]] == roles[lead.user["id"]] == "teacher"
    assert s2.user["id"] not in roles and tb.user["id"] not in roles
    assert cid in [x["id"] for x in s1.get(f"{API}/conversations").json["channels"]]
    assert cid not in [x["id"] for x in s2.get(f"{API}/conversations").json["channels"]]


def test_students_write_while_it_is_open_teachers_while_paused_and_nobody_once_archived(k):
    cid = class_of(k)
    s1, ta = k["s1"], k["ta"]
    assert send(s1, cid, "Laboratoriya saat neçədədir?").status == 201
    assert ta.put(f"{API}/conversations/{cid}/state", {"state": "paused"}).json["state"] == "paused"
    r = send(s1, cid, "Yenə sual")
    assert r.status == 403 and r.json["code"] == "paused"
    assert send(ta, cid, "Saat 10:00-da").status == 201
    assert s1.put(f"{API}/conversations/{cid}/state", {"state": "open"}).status == 403
    assert ta.put(f"{API}/conversations/{cid}/state", {"state": "x"}).status == 400
    assert ta.put(f"{API}/conversations/{cid}/state", {"state": "open"}).status == 200
    assert send(s1, cid, "Aydındır").status == 201


def test_a_mention_names_a_member_today(k):
    cid = class_of(k)
    s1, ta = k["s1"], k["ta"]
    m = sent(s1, cid, "Sual müəllimədir", mentions=[ta.user["id"]])
    assert m["mentions"] == [ta.user["id"]]
    assert send(s1, cid, "Başqa qrupdan", mentions=[k["s2"].user["id"]]).status == 400
    assert send(s1, cid, "Çox", mentions=[1, 2, 3, 4, 5, 6]).status == 400
    direct = q("SELECT id FROM conversations WHERE kind='direct' LIMIT 1")
    assert not direct or send(s1, direct[0]["id"], "x", mentions=[ta.user["id"]]).status in (400, 404)


def test_a_student_whose_enrolment_ends_leaves_at_the_next_request(k):
    cid = class_of(k)
    s1 = k["s1"]
    run("UPDATE enrollments SET end_date=? WHERE user_id=? AND course_id=?", (store.now().date().isoformat(), s1.user["id"], k["course"]))
    try:
        assert view(s1, cid).status == 404 and send(s1, cid, "Salam").status == 404
        assert cid not in [x["id"] for x in s1.get(f"{API}/conversations").json["channels"]]
    finally:
        run("UPDATE enrollments SET end_date=NULL WHERE user_id=? AND course_id=?", (s1.user["id"], k["course"]))


def test_without_a_teacher_who_covers_it_students_only_read(app_db, k):
    """MSA-05: the class's only teacher leaves; the students read, write again once a new teacher is assigned."""
    t = store.iso(store.now())
    course = run("INSERT INTO courses(code,name,teacher_id,credits,department_id,term_id,active,created_at,updated_at) "
                 "SELECT 'MSG-202','Tək müəllim',?,3,department_id,term_id,1,?,? FROM courses WHERE id=1", (uid("rauf"), t, t))
    g1 = k["groups"][0]
    u = unit(course, "seminar", uid("t09"), [g1])
    enrol(course, "aysel")
    t09 = teacher(app_db, "t09")
    cid = channel(t09, course, (g1, None))
    s1 = k["s1"]
    assert send(s1, cid, "Salam").status == 201
    run("UPDATE users SET status='disabled' WHERE username='t09'")
    try:
        r = send(s1, cid, "Kimsə var?")
        assert r.status == 403 and r.json["code"] == "paused" and view(s1, cid).status == 200
        run("UPDATE teaching_units SET teacher_id=? WHERE id=?", (uid("t10"), u))
        assert send(s1, cid, "Yeni müəllim, salam").status == 201
    finally:
        run("UPDATE users SET status='active' WHERE username='t09'")


def test_an_archived_conversation_is_read_only_for_everyone_and_stays_archived(k):
    g2 = k["groups"][1]
    tb = k["tb"]
    cid = channel(tb, k["course"], (g2, None))
    sent(k["s2"], cid, "Son sual")
    assert tb.put(f"{API}/conversations/{cid}/state", {"state": "archived"}).status == 200
    for client in (tb, k["s2"]):
        r = send(client, cid, "Arxivdə")
        assert r.status == 403 and r.json["code"] == "archived"
        assert view(client, cid).status == 200
    assert tb.put(f"{API}/conversations/{cid}/state", {"state": "open"}).status == 409
