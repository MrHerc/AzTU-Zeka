"""SA-3 and S5 (the syllabus program, batch 1): one scope rule for a syllabus. A department head, the dean's office and
the academic office read a course's syllabus, its versions, their difference, its outcome map and «Cədvəlim», and take
their steps, only within their scope (``builder.covers`` over the course's department, faculty and id); outside it every
one of those is 404, as a course that does not exist. Leadership and the administrator read everything and write
nothing. Outside the scope the dean's office and the academic office still read the published version (SEC-8D5-1),
never a draft. For a department head the rule gives what the journal's rule gives, for every grant of the demo."""
import json

import pytest

from zeka.legacy import store
from zeka.modules.journal import repo as journal_repo
from zeka.modules.syllabus import service

T = "2026-11-01T09:00:00"
DATA = {"description": "Gizli qaralama mətni", "outcomes": [{"id": "N1", "text": "Dövrəni təhlil edir və hesablayır", "bloom": "analyze"}],
        "plan": [{"week": 1, "topic": "Giriş mövzusu", "outcomes": ["N1"], "activity": ""}],
        "assessment": [{"name": "Davamiyyət", "kind": "attendance", "weight": 10, "outcomes": []},
                       {"name": "Layihə işi", "kind": "component", "weight": 40, "outcomes": ["N1"]},
                       {"name": "Yekun imtahan", "kind": "exam", "weight": 50, "outcomes": ["N1"]}],
        "rules": {"attendance_limit": 20, "ai_policy": "limited", "late_policy": "", "ai_note": ""},
        "prerequisites": [], "literature": [{"title": "Elektrotexnika", "kind": "main"}],
        "workload": {"lecture": 30, "seminar": 30, "lab": 0, "independent": 60}}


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


def course(code, dep, teacher):
    term = q("SELECT id FROM academic_terms WHERE active=1")[0]["id"]
    return run("INSERT INTO courses(code,name,teacher_id,credits,color,department_id,term_id,active,created_at,updated_at) "
               "VALUES(?,?,?,5,'#777',?,?,1,?,?)", (code, f"Əhatə {code}", teacher, dep, term, T, T))


def version(cid, n, status, description=None):
    d = DATA | ({"description": description} if description else {})
    return run("INSERT INTO syllabus_versions(course_id,version,status,data,author_id,created_at,decided_at,tags) VALUES(?,?,?,?,NULL,?,?,'{}')",
               (cid, n, status, json.dumps(d, ensure_ascii=False), T, T))


@pytest.fixture(scope="module")
def world(app_db):
    """Course A in the demo department (faculty 1); B and C in a department of another faculty. A and B: v1 published,
    v2 approved; C a draft only. The dean's office's academic office grant is narrowed to faculty 1 for this module."""
    teacher = q("SELECT id FROM users WHERE role='teacher' AND username<>'rauf' AND status='active' ORDER BY id LIMIT 1")[0]["id"]
    fac = run("INSERT INTO faculties(code,name,active,created_at,updated_at) VALUES('SCF','Başqa fakültə',1,?,?)", (T, T))
    dep = run("INSERT INTO departments(faculty_id,code,name,active,created_at,updated_at) VALUES(?,'SCD','Başqa kafedra',1,?,?)", (fac, T, T))
    a, b, c = course("SC-A", 1, teacher), course("SC-B", dep, teacher), course("SC-C", dep, teacher)
    out = {"A": (a, version(a, 1, "published", "Dərc olunmuş A"), version(a, 2, "approved", "Təsdiqlənmiş A")),
           "B": (b, version(b, 1, "published", "Dərc olunmuş B"), version(b, 2, "approved", "Gizli qaralama B")),
           "C": (c, version(c, 1, "draft", "Gizli qaralama C"), None)}
    nigar = q("SELECT id FROM users WHERE username='nigar'")[0]["id"]
    run("UPDATE role_grants SET scope_type='faculty', scope_id=1 WHERE user_id=? AND role='academic_office'", (nigar,))
    scoped = app_db.client("office")
    assert scoped.post("/api/me/role", {"role": "academic_office"}).status == 200
    clients = {"dept_head": app_db.client("dept_head"), "office": app_db.client("office"), "academic_office": scoped,
               "leader": app_db.client("leader"), "admin": app_db.client("admin")}
    yield {"courses": out, "clients": clients}
    run("UPDATE role_grants SET scope_type=NULL, scope_id=NULL WHERE user_id=? AND role='academic_office'", (nigar,))


def reads(cid, v1, v2):
    return {"state": f"/api/syllabi/{cid}", "version": f"/api/syllabi/{cid}/versions/{v1}", "diff": f"/api/syllabi/{cid}/diff?a={v1}&b={v2 or v1}",
            "frameworks": f"/api/syllabi/{cid}/frameworks", "mine": f"/api/timetable/courses/{cid}/mine", "notes": f"/api/syllabi/{cid}/notes"}


SCOPED = ("dept_head", "office", "academic_office")


@pytest.mark.parametrize("role", (*SCOPED, "leader", "admin"))
@pytest.mark.parametrize("where", ("A", "B"))
def test_reading_a_syllabus_follows_the_scope(world, role, where):
    cid, v1, v2 = world["courses"][where]
    client = world["clients"][role]
    for name, path in reads(cid, v1, v2).items():
        got = client.get(path).status
        if name == "mine" and role in ("leader", "admin"):
            want = 403                                   # «Cədvəlim» is the teachers' and their reviewers'
        elif role in SCOPED and where == "B":
            want = 404
        else:
            want = 200
        assert got == want, (role, where, name, got)


@pytest.mark.parametrize("role,action,code_in,code_out", [
    ("dept_head", "approve", None, 404), ("academic_office", "publish", None, 404), ("academic_office", "return", None, 404),
    ("office", "approve", 403, 403), ("office", "publish", 403, 403), ("leader", "publish", 403, 403), ("admin", "approve", 403, 403),
    ("leader", "return", 403, 403), ("admin", "return", 403, 403)])
def test_a_step_out_of_scope_is_404_and_a_reader_s_step_403(world, role, action, code_in, code_out):
    b, _, approved_b = world["courses"]["B"]
    client = world["clients"][role]
    assert client.post(f"/api/syllabi/{b}/versions/{approved_b}/{action}", {"note": "Əhatədən kənar"}).status == code_out
    if code_in is not None:
        a, _, approved_a = world["courses"]["A"]
        assert client.post(f"/api/syllabi/{a}/versions/{approved_a}/{action}", {"note": "Oxucu"}).status == code_in
    assert q("SELECT status FROM syllabus_versions WHERE id=?", (approved_b,))[0]["status"] == "approved"


@pytest.mark.parametrize("role", (*SCOPED, "leader", "admin"))
def test_a_note_follows_the_scope(world, role):
    # batch 2 (S4, SA-9): the three reviewers write within their scope, 404 outside; leadership and the administrator never
    client = world["clients"][role]
    for where in ("A", "B"):
        cid, v1, _ = world["courses"][where]
        got = client.post(f"/api/syllabi/{cid}/notes", {"version": v1, "section": "plan", "text": "Əhatə yoxlaması"}).status
        want = 403 if role in ("leader", "admin") else 404 if where == "B" else 200
        assert got == want, (role, where, got)
    assert not q("SELECT 1 FROM syllabus_notes WHERE course_id=?", (world["courses"]["B"][0],))


def test_the_queue_holds_only_the_scope_s_versions(world):
    _, _, approved_a = world["courses"]["A"]
    _, _, approved_b = world["courses"]["B"]
    ids = {x["id"] for x in world["clients"]["academic_office"].get("/api/syllabi/queue").json["items"]}
    assert approved_a in ids and approved_b not in ids, ids


def test_out_of_scope_the_published_version_is_read_and_a_draft_never(world):
    office = world["clients"]["academic_office"]
    b, _, _ = world["courses"]["B"]
    c, _, _ = world["courses"]["C"]
    page = office.get(f"/syllabus/{b}")
    assert page.status == 200 and "Dərc olunmuş B" in page.text and "Gizli qaralama" not in page.text
    assert "Gizli qaralama" not in office.get(f"/syllabus/{b}?v={world['courses']['B'][2]}").text, "?v= only within the scope"
    assert office.get(f"/syllabus/{c}").status == 404
    assert office.get(f"/api/courses/{b}/syllabus").json["published"]["data"]["description"] == "Dərc olunmuş B"
    assert office.get(f"/api/courses/{c}/syllabus").json["published"] is None
    assert world["clients"]["dept_head"].get(f"/api/syllabi/{c}").status == 404


def test_the_overview_of_a_department_head_is_its_scope(world):
    head = world["clients"]["dept_head"].get("/api/syllabi/overview?q=SC-")
    assert head.status == 200 and [x["code"] for x in head.json["items"]] == ["SC-A"], head.json["items"]
    every = world["clients"]["leader"].get("/api/syllabi/overview?q=SC-").json["items"]
    assert sorted(x["code"] for x in every) == ["SC-A", "SC-B", "SC-C"]


VARIANTS = {"no grant: its department": [], "the department": [("department", 1)], "the faculty": [("faculty", 1)],
            "a course": [("course", None)], "no scope": [(None, None)], "another department": [("department", 2)]}


@pytest.mark.parametrize("variant", VARIANTS)
def test_a_department_head_s_scope_is_the_journal_s(world, variant):
    """S5: ``builder.covers`` over ``repo.course_scope`` answers as ``journal.repo.dept_head_covers`` for every course. A
    grant without a scope is one from before migration 0496 (Task 49, V9: no new one is written): it covers nothing."""
    head = q("SELECT * FROM users WHERE username='kafedra'")[0]
    courses = q("SELECT id, department_id FROM courses ORDER BY id")
    saved = q("SELECT 1 FROM role_grants WHERE user_id=? AND role='dept_head'", (head["id"],))
    c = store.connect()
    try:
        c.execute("DELETE FROM role_grants WHERE user_id=? AND role='dept_head'", (head["id"],))
        for kind, sid in VARIANTS[variant]:
            if kind is None:                   # written before 0496's guard; the rollback below brings the guard back
                c.execute("DROP TRIGGER role_grants_scope_insert")
            c.execute("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_at) VALUES(?,'dept_head',?,?,?)",
                      (head["id"], kind, sid if kind != "course" else courses[0]["id"], T))
        user = {**head, "role": "dept_head"}
        differ = [co["id"] for co in courses
                  if journal_repo.dept_head_covers(c, head["id"], co["id"], co["department_id"]) != service.covers(c, user, co["id"])]
        assert differ == [], differ
        assert any(service.covers(c, user, co["id"]) for co in courses) is (variant != "no scope"), "only an unscoped grant covers nothing"
    finally:
        c.rollback()
        c.close()
    assert len(q("SELECT 1 FROM role_grants WHERE user_id=? AND role='dept_head'", (head["id"],))) == len(saved)
    assert q("SELECT 1 FROM sqlite_master WHERE type='trigger' AND name='role_grants_scope_insert'"), "the guard is back"
