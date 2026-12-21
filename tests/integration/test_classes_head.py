"""Task 50 (CW-45; SA-04): a department head's read-only view of the department's classes. Counts only: no student, no
text, no file, no score, no feedback, no similarity hint; another department's course is 404 like no course at all; the
head (without a teaching unit) writes and reads no work; every other role is refused at the route."""
import json

import pytest

from tests.integration.classfix import assignment, build_class, q, run, upload, uid
from zeka.legacy import store
from zeka.modules.classwork import service as classwork
from zeka.modules.journal import service as journal

FORBIDDEN = ("text", "files", "feedback", "flags", "score", "rubric_marks", "full_name", "student_id", "submission_id")


@pytest.fixture(scope="module")
def k(app_db):
    k = build_class(app_db, "CW-451")
    k["head"] = app_db.client("dept_head")
    t = store.iso(store.now())
    k["other"] = run("INSERT INTO courses(code,name,teacher_id,credits,department_id,term_id,active,created_at,updated_at) "
                     "SELECT 'CW-452', 'Başqa kafedranın fənni', teacher_id, 5, 2, term_id, 1, ?, ? FROM courses WHERE id=1", (t, t))
    run("INSERT INTO enrollments(user_id, course_id) VALUES(?, ?)", (uid("aysel"), k["other"]))
    return k


def keys(x) -> set:
    if isinstance(x, dict):
        return set(x) | {k for v in x.values() for k in keys(v)}
    if isinstance(x, list):
        return {k for v in x for k in keys(v)}
    return set()


def test_the_head_sees_the_department_s_courses_as_numbers(k):
    lead, s1, s2, head = k["lead"], k["s1"], k["s2"], k["head"]
    a = assignment(lead, k["course"], title="Kafedra sayır")
    assignment(lead, k["course"], title="Qaralama sayılmır", draft=True)
    w1 = s1.post(f"/api/assignments/{a['id']}/submit", {"text": "gizli cavab mətni"}).json
    fid = upload(s2, "hesabat.pdf", b"%PDF-1.4\n" + b"z" * 100).json["id"]
    s2.post(f"/api/assignments/{a['id']}/submit", {"file_ids": [fid]})
    lead.post(f"/api/submissions/{w1['id']}/grade", {"version_no": 1, "score": 2, "feedback": "gizli rəy"})
    r = head.get("/api/classes/department")
    assert r.status == 200
    card = next(x for x in r.json["courses"] if x["course_id"] == k["course"])
    assert (card["students"], card["assignments"], card["ungraded"], card["unreturned"], card["missing"]) == (3, 1, 1, 1, 0)
    assert all(x["course_id"] != k["other"] for x in r.json["courses"]), "another department's course"
    for cid in (x["course_id"] for x in r.json["courses"]):
        dep = q("SELECT department_id FROM courses WHERE id=?", (cid,))[0]["department_id"]
        c = store.connect()
        try:
            assert journal.head_covers(c, head.user["id"], cid, dep), "the journal's rule says the same"
        finally:
            c.close()
    one = head.get(f"/api/classes/department/{k['course']}")
    assert one.status == 200 and [x["title"] for x in one.json["assignments"]] == ["Kafedra sayır"]
    x = one.json["assignments"][0]
    assert (x["students"], x["submitted"], x["graded"], x["assigned"]) == (3, 1, 1, 1)
    for body in (r, one):
        assert not keys(body.json) & set(FORBIDDEN), keys(body.json) & set(FORBIDDEN)
        for secret in ("gizli cavab mətni", "gizli rəy", "hesabat.pdf", k["s1"].user["full_name"], k["s2"].user["full_name"]):
            assert secret not in body.text, secret
    # the view is not an audited read of anyone's work: it holds none
    assert head.get(f"/api/classes/department/{k['other']}").json == head.get("/api/classes/department/987654").json
    assert head.get(f"/api/classes/department/{k['other']}").status == 404


def test_the_head_reads_and_writes_no_work(k):
    head, lead, s1 = k["head"], k["lead"], k["s1"]
    a = assignment(lead, k["course"], title="Müdir yazmır")
    w = s1.post(f"/api/assignments/{a['id']}/submit", {"text": "cavab"}).json
    for method, path, body in (("GET", f"/api/assignments/{a['id']}", None), ("GET", f"/api/submissions/{w['id']}", None),
                               ("GET", f"/api/assignments/{a['id']}/status", None), ("GET", f"/api/assignments/{a['id']}/submissions", None),
                               ("GET", f"/api/assignments/{a['id']}/comments?student={uid('aysel')}", None),
                               ("POST", f"/api/courses/{k['course']}/assignments", {"title": "x", "body": "x", "due_at": "2030-01-01T10:00",
                                                                                    "max_score": 1, "component": "Sərbəst iş 2"}),
                               ("POST", f"/api/submissions/{w['id']}/grade", {"version_no": 1, "score": 1}),
                               ("PUT", f"/api/assignments/{a['id']}", {"title": "y"}), ("POST", f"/api/assignments/{a['id']}/publish", None)):
        r = head.request(method, path, body)
        assert r.status in (403, 404), (method, path, r.status)
    assert "cavab" not in json.dumps(head.get("/api/classes/department").json)


@pytest.mark.parametrize("role", ["teacher", "student", "admin", "office", "academic_office", "leader"])
def test_every_other_role_is_refused(app_db, k, role):
    s = app_db.client(role)
    assert s.get("/api/classes/department").status == 403
    assert s.get(f"/api/classes/department/{k['course']}").status == 403


def test_a_course_grant_adds_that_course(k):
    head = k["head"]
    run("INSERT INTO role_grants(user_id, role, scope_type, scope_id, granted_by, granted_at) VALUES(?, 'dept_head', 'course', ?, 1, ?)",
        (head.user["id"], k["other"], store.iso(store.now())))
    try:
        assert any(x["course_id"] == k["other"] for x in head.get("/api/classes/department").json["courses"])
        assert head.get(f"/api/classes/department/{k['other']}").status == 200
        c = store.connect()
        try:
            assert k["other"] in classwork.head_courses(c, {**head.user, "role": "dept_head"})
        finally:
            c.close()
    finally:
        run("DELETE FROM role_grants WHERE user_id=? AND scope_type='course' AND scope_id=?", (head.user["id"], k["other"]))
