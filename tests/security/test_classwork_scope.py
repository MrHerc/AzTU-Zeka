"""Task 50 (CW-07; SA-02, SA-03, SA-04): the learning scope of classwork. A seminar teacher reaches the students of their
own group only, on every classwork route; the course's lecturer reaches all of them; the teacher of a course without
units its whole class; a teacher of another course, or a department head without a unit, nothing. A missing id and
someone else's read the same bytes. The offices, the leadership and the administrator are refused by role before any
object is read. One audience (repo.audience) decides who an assignment is for everywhere."""
import json
import re
from pathlib import Path

import pytest

from tests.integration.classfix import assignment, build_class, enrol, q, run, student, uid, upload
from zeka.legacy import store
from zeka.modules.classwork import repo, service

MATRIX = json.loads((Path(__file__).parent / "matrix.json").read_text(encoding="utf-8"))
CLASSWORK = [k for k in MATRIX if any(p in k for p in ("/assignments", "/submissions", "/classwork/", "/api/me/work", "/api/classes", "/posts"))]


@pytest.fixture(scope="module")
def k(app_db):
    k = build_class(app_db)
    a = assignment(k["lead"], k["course"])
    f2 = upload(k["s2"], "hesabat.pdf", store.demo_pdf(["S2"])).json["id"]
    sub1 = k["s1"].post(f"/api/assignments/{a['id']}/submit", {"text": "birinci"}).json["id"]
    r = k["s2"].post(f"/api/assignments/{a['id']}/submit", {"text": "ikinci", "file_ids": [f2]})
    assert r.status == 200, r.text
    assert k["s2"].post(f"/api/assignments/{a['id']}/comments", {"body": "Sualım var"}).status == 200
    return {**k, "a": a["id"], "sub1": sub1, "sub2": r.json["id"], "f2": f2, "u1": uid("aysel"), "u2": uid("s002")}


def reach(t, k, sub, f, who) -> dict:
    """What a teacher reaches of one student's work: every classwork route that names it."""
    a = k["a"]
    return {"read": t.get(f"/api/submissions/{sub}").status, "file": t.get(f"/api/classwork/files/{f}").status if f else None,
            "thread": t.get(f"/api/assignments/{a}/comments?student={who}").status,
            "comment": t.post(f"/api/assignments/{a}/comments?student={who}", {"body": "Baxdım"}).status,
            "grade": t.post(f"/api/submissions/{sub}/grade", {"version_no": 1, "score": 1}).status,
            "listed": who in {s["student_id"] for s in t.get(f"/api/assignments/{a}/submissions").json}}


def test_a_seminar_teacher_reaches_only_their_own_group_on_every_route(k):
    ta, tb, lead = k["ta"], k["tb"], k["lead"]
    assert reach(ta, k, k["sub2"], k["f2"], k["u2"]) == {"read": 404, "file": 404, "thread": 404, "comment": 404, "grade": 404, "listed": False}
    assert reach(tb, k, k["sub1"], None, k["u1"]) == {"read": 404, "file": None, "thread": 404, "comment": 404, "grade": 404, "listed": False}
    assert not q("SELECT 1 FROM grades WHERE user_id=? AND course_id=?", (k["u2"], k["course"])), "nothing reached the journal"
    assert reach(ta, k, k["sub1"], None, k["u1"]) == {"read": 200, "file": None, "thread": 200, "comment": 200, "grade": 200, "listed": True}
    assert reach(tb, k, k["sub2"], k["f2"], k["u2"]) == {"read": 200, "file": 200, "thread": 200, "comment": 200, "grade": 200, "listed": True}
    assert ta.get(f"/api/assignments/{k['a']}").json["students"] == 1, "the counts are the teacher's own students"
    assert [x["submitted"] for x in ta.get(f"/api/courses/{k['course']}/assignments").json if x["id"] == k["a"]] == [1]
    assert lead.get(f"/api/assignments/{k['a']}").json["students"] == 3, "the lecture covers the three groups"
    assert lead.get(f"/api/assignments/{k['a']}").json["targets"] == [], "a lecturer's assignment is the whole course's"
    assert {s["student_id"] for s in lead.get(f"/api/assignments/{k['a']}/submissions").json} == {k["u1"], k["u2"]}


def test_the_teacher_routes_of_batch_c_reach_only_the_teacher_s_own_group(k):
    """SA-02 on «Siniflərim»: the status page and who has not handed in, the review queue, the class page, the cards, an
    extension, a score with and without a submission, a return and a revision of another group's student are 404 or
    leave the student out."""
    ta, a, g2 = k["ta"], k["a"], k["groups"][1]
    journal = q("SELECT component, score, status FROM grades WHERE user_id=? AND course_id=?", (k["u2"], k["course"]))
    work = q("SELECT score, returned_at, revision_at FROM submissions WHERE id=?", (k["sub2"],))
    assert k["u2"] not in {r["student_id"] for r in ta.get(f"/api/assignments/{a}/status").json["rows"]}
    assert ta.get(f"/api/assignments/{a}/status?group={g2}").json["rows"] == []
    assert k["u2"] not in {x["student_id"] for x in ta.get("/api/classes/review").json["items"]}
    assert ta.get(f"/api/classes/{k['course']}/{g2}").status == 404
    assert [c["group_id"] for c in ta.get("/api/classes").json["cards"] if c["course_id"] == k["course"]] == [k["groups"][0]]
    assert ta.post(f"/api/assignments/{a}/extend", {"student_id": k["u2"], "due_at": "2099-01-01T10:00"}).status == 404
    assert ta.post(f"/api/assignments/{a}/extend", {"group_id": g2, "due_at": "2099-01-01T10:00"}).status == 404
    assert ta.post(f"/api/assignments/{a}/students/{k['u2']}/grade", {"version_no": 1, "score": 1}).status == 404
    assert ta.post(f"/api/assignments/{a}/grades", {"grades": [{"student_id": k["u2"], "score": 1, "version_no": 1}]}).status == 404
    assert ta.post(f"/api/submissions/{k['sub2']}/return").status == 404
    assert ta.post(f"/api/submissions/{k['sub2']}/revision", {"version_no": 1, "note": "Yenidən"}).status == 404
    assert ta.post(f"/api/assignments/{a}/return", {"student_ids": [k["u2"]]}).json == {"returned": 0}
    assert ta.post(f"/api/assignments/{a}/remind", {"student_ids": [k["u2"]]}).status == 404, "«Xatırlat» (CW-32)"
    assert ta.post(f"/api/assignments/{a}/remind", {"student_ids": [k["u1"], k["u2"]]}).status == 404, "the whole request"
    assert q("SELECT component, score, status FROM grades WHERE user_id=? AND course_id=?", (k["u2"], k["course"])) == journal
    assert q("SELECT score, returned_at, revision_at FROM submissions WHERE id=?", (k["sub2"],)) == work


def test_a_seminar_teacher_s_assignment_goes_to_their_own_group(k):
    a = assignment(k["ta"], k["course"], title="Seminar tapşırığı")
    assert [(t["group_id"], t["subgroup"]) for t in a["targets"]] == [(k["groups"][0], None)] and a["students"] == 1
    assert k["s1"].get(f"/api/assignments/{a['id']}").status == 200
    assert k["s2"].get(f"/api/assignments/{a['id']}").status == 404
    assert k["s2"].post(f"/api/assignments/{a['id']}/submit", {"text": "x"}).status == 404
    assert a["id"] not in {x["id"] for x in k["s2"].get("/api/me/work").json["items"]}
    assert a["id"] not in {x["id"] for x in k["s2"].get(f"/api/courses/{k['course']}/assignments").json}


def test_a_missing_id_and_someone_else_s_read_the_same(k):
    """SA-03: status and body byte for byte."""
    ta, s1, s3 = k["ta"], k["s1"], k["s3"]
    own_group = assignment(k["ta"], k["course"], title="Yalnız İT-25-1")["id"]
    pairs = [(ta, f"/api/submissions/{k['sub2']}", "/api/submissions/987654"),
             (ta, f"/api/classwork/files/{k['f2']}", "/api/classwork/files/987654"),
             (ta, f"/api/assignments/{k['a']}/comments?student={k['u2']}", f"/api/assignments/{k['a']}/comments?student=987654"),
             (s1, f"/api/submissions/{k['sub2']}", "/api/submissions/987654"),
             (s1, f"/api/classwork/files/{k['f2']}", "/api/classwork/files/987654"),
             (s3, f"/api/assignments/{own_group}", "/api/assignments/987654"),
             (s3, f"/api/assignments/{own_group}/comments", "/api/assignments/987654/comments")]
    for who, theirs, missing in pairs:
        a, b = who.get(theirs), who.get(missing)
        assert (a.status, a.body) == (b.status, b.body) and a.status == 404, theirs
    for path in (f"/api/assignments/{own_group}/submit", "/api/assignments/987654/submit"):
        r = s3.post(path, {"text": "x"})
        assert (r.status, r.json) == (404, {"error": "Tapşırıq tapılmadı"}), path


def test_a_missing_id_and_someone_else_s_answer_the_same_on_the_teacher_routes(k):
    """SA-03 on batch C's routes: another group's work, class or course answers like no such id."""
    ta, s3 = k["ta"], k["s3"]
    g2 = k["groups"][1]
    other = q("SELECT id FROM courses WHERE id NOT IN (SELECT course_id FROM enrollments WHERE user_id=?) ORDER BY id LIMIT 1",
              (uid("s003"),))[0]["id"]
    pairs = [(ta, "POST", f"/api/submissions/{k['sub2']}/return", "/api/submissions/987654/return", {}),
             (ta, "POST", f"/api/submissions/{k['sub2']}/revision", "/api/submissions/987654/revision", {"version_no": 1, "note": "x"}),
             (ta, "POST", f"/api/assignments/{k['a']}/students/{k['u2']}/grade", f"/api/assignments/{k['a']}/students/987654/grade",
              {"version_no": 1, "score": 1}),
             (ta, "GET", f"/api/classes/{k['course']}/{g2}", f"/api/classes/{k['course']}/987654", None),
             (ta, "POST", f"/api/assignments/{k['a']}/remind", "/api/assignments/987654/remind", {"student_ids": [k["u2"]]}),
             (s3, "GET", f"/api/courses/{other}/posts", "/api/courses/987654/posts", None),
             # batch E: a course the teacher does not teach reads like no such course (CW-41, CW-42)
             (ta, "GET", f"/api/courses/{other}/weeks", "/api/courses/987654/weeks", None),
             (ta, "GET", f"/api/courses/{other}/assignments/sources", "/api/courses/987654/assignments/sources", None),
             (ta, "POST", f"/api/courses/{other}/assignments/copy", "/api/courses/987654/assignments/copy",
              {"source_id": k["a"], "due_at": "2030-01-01T10:00"})]
    for who, method, theirs, missing, body in pairs:
        a, b = who.request(method, theirs, body), who.request(method, missing, body)
        assert (a.status, a.body) == (b.status, b.body) and a.status == 404, theirs


@pytest.mark.parametrize("role", ["office", "leader", "admin"])
def test_the_offices_the_leadership_and_the_administrator_are_refused_by_role(app_db, k, role):
    """SA-04: before any object is read, so an existing and a missing id answer alike."""
    s = app_db.client(role)
    assert CLASSWORK and all(len(MATRIX[x]["access"]) <= 3 for x in CLASSWORK)
    for key in CLASSWORK:
        method, path = key.split(" ", 1)
        for oid in (k["a"], 987654):
            p = re.sub(r"\{\w+:int\}", str(oid if "/courses/" not in path and "/classes/" not in path else k["course"]), path)
            r = s.request(method, p, {} if method in ("POST", "PUT") else None)
            assert r.status == 403, (role, key, r.status)


def test_a_department_head_without_a_unit_and_a_teacher_of_another_course_reach_nothing(app_db, k):
    head = app_db.client("dept_head")
    assert head.get(f"/api/courses/{k['course']}/assignments").status == 404
    assert head.get(f"/api/assignments/{k['a']}").status == 404
    assert head.get(f"/api/submissions/{k['sub1']}").status == 404
    other = q("SELECT id FROM courses WHERE id NOT IN (SELECT course_id FROM teaching_units WHERE teacher_id=?) AND teacher_id<>? "
              "ORDER BY id LIMIT 1", (k["ta"].user["id"], k["ta"].user["id"]))[0]["id"]
    assert k["ta"].post(f"/api/courses/{other}/assignments", {}).status == 404
    assert k["ta"].get(f"/api/courses/{other}/assignments").status == 404


def test_the_teacher_of_a_course_without_units_has_the_whole_class(app_db, k):
    t = store.iso(store.now())
    cid = run("INSERT INTO courses(code,name,teacher_id,credits,active,created_at,updated_at) VALUES('CW-NU','Vahidsiz',?,3,1,?,?)",
              (uid("rauf"), t, t))
    for name in ("aysel", "s002"):
        enrol(cid, name)
    a = assignment(k["lead"], cid)
    assert a["targets"] == [] and a["students"] == 2
    assert k["ta"].get(f"/api/assignments/{a['id']}").status == 404


def test_classwork_never_asks_learning_who_teaches():
    """SA-02: every object read in classwork goes through service.scope and repo.audience."""
    src = Path(service.__file__).parent
    assert not [p.name for p in src.glob("*.py") if "may_teach" in p.read_text(encoding="utf-8")]


def test_the_audience_is_one_set_in_every_place_that_reads_it(app_db, k):
    """§1.4: submitting, "My work", the deadline reminder, the teacher's count and the comment thread see the same students:
    an active account with an enrolment in force today, in the assignment's target; never an ended or a future enrolment,
    a disabled account or another group."""
    t = store.iso(store.now())
    today = store.now().date().isoformat()
    cid = run("INSERT INTO courses(code,name,teacher_id,credits,active,created_at,updated_at) VALUES('CW-AUD','Auditoriya',?,3,1,?,?)",
              (uid("rauf"), t, t))
    names = {"aysel": {}, "s002": {"end": today}, "s004": {"begin": "2099-01-01"}, "s007": {}, "s003": {}}
    for name, d in names.items():
        enrol(cid, name, d.get("begin"), d.get("end"))
    run("UPDATE users SET status='disabled' WHERE username='s007'")
    try:
        g1 = k["groups"][0]
        everyone = assignment(k["lead"], cid, title="Hamıya")["id"]
        first = assignment(k["lead"], cid, title="Yalnız İT-25-1")["id"]
        run("INSERT INTO assignment_targets(assignment_id, group_id) VALUES(?,?)", (first, g1))
        expected = {everyone: {uid("aysel"), uid("s003")}, first: {uid("aysel")}}
        c = store.connect()
        try:
            lead = store.row(c, "SELECT * FROM users WHERE username='rauf'")
            for aid, want in expected.items():
                a = repo.assignment(c, aid)
                people = [store.row(c, "SELECT * FROM users WHERE username=?", (n,)) for n in names]
                submit = {p["id"] for p in people if service._for_student(c, p, aid)}
                work = {p["id"] for p in people if aid in {w["id"] for w in repo.work_of(c, p["id"], today)}}
                remind = {s["id"] for s in service.owing(a, repo.students_of(c, [cid], today), repo.targets_of(c, [aid])[aid],
                                                         repo.work_of_assignments(c, [aid]))}
                thread = {p["id"] for p in people if service._thread_of(c, lead, aid, p["id"])}
                count = service.teacher_view(c, lead, aid)["students"]
                assert submit == work == remind == thread == want and count == len(want), (aid, submit, work, remind, thread, count)
        finally:
            c.close()
        assert student(app_db, "s002").post(f"/api/assignments/{everyone}/submit", {"text": "x"}).status == 404, "ended today"
    finally:
        run("UPDATE users SET status='active' WHERE username='s007'")
