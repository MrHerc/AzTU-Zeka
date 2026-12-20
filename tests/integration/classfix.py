"""Shared set-up of the classwork tests (Task 50): a course of three groups whose lecture is the demo teacher's (rauf) and
whose seminars two other teachers hold, one group each (leyla: İT-25-1, elçin: İT-25-2); İT-25-3's students have the
lecture only. The demo data has no course with more than one teacher, so the tests build one."""
from __future__ import annotations

import urllib.parse
from datetime import timedelta

from zeka.legacy import store


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def run(sql, args=()) -> int:
    c = store.connect()
    try:
        rid = c.execute(sql, args).lastrowid
        c.commit()
        return rid
    finally:
        c.close()


def uid(username: str) -> int:
    return q("SELECT id FROM users WHERE username=?", (username,))[0]["id"]


def due(days: float = 3) -> str:
    return (store.now() + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")


def teacher(app_db, username: str):
    """A session of one of the demo's other teachers (the demo login signs in one teacher)."""
    c = store.connect()
    try:
        logins = store.setting(c, "demo_logins")
        store.set_setting(c, "demo_logins", {**logins, "teacher": username})
        c.commit()
        s = app_db.client("teacher")
    finally:
        store.set_setting(c, "demo_logins", logins)
        c.commit()
        c.close()
    assert s.user["username"] == username
    return s


def student(app_db, username: str):
    s = app_db.client()
    r = s.post("/api/auth/demo", {"role": "student", "user": username})
    assert r.status == 200, r.text
    s.user = r.json["user"]
    return s


def upload(client, name: str, data: bytes, ctype: str = "application/octet-stream"):
    return client.request("POST", "/api/classwork/files?name=" + urllib.parse.quote(name), raw=data, headers={"Content-Type": ctype})


def unit(course: int, kind: str, teacher_id: int, groups: list[int], subgroup: int | None = None) -> int:
    t = store.iso(store.now())
    u = run("INSERT INTO teaching_units(course_id,kind,teacher_id,subgroup,active,created_at,updated_at) VALUES(?,?,?,?,1,?,?)",
            (course, kind, teacher_id, subgroup, t, t))
    for g in groups:
        run("INSERT INTO teaching_unit_groups(unit_id, group_id) VALUES(?,?)", (u, g))
    return u


def enrol(course: int, username: str, begin: str | None = None, end: str | None = None, group: int | None = None, subgroup=None):
    run("INSERT INTO enrollments(user_id,course_id,group_id,subgroup,begin_date,end_date) VALUES(?,?,?,?,?,?)",
        (uid(username), course, group, subgroup, begin, end))


def build_class(app_db, code: str = "CW-101") -> dict:
    """The course, its units and three students (aysel: İT-25-1, s002: İT-25-2, s003: KM-25-1), each a session."""
    lead, ta, tb = uid("rauf"), uid("leyla"), uid("elcin")
    t = store.iso(store.now())
    cid = run("INSERT INTO courses(code,name,teacher_id,credits,department_id,term_id,active,created_at,updated_at) "
              "SELECT ?, ?, ?, 5, department_id, term_id, 1, ?, ? FROM courses WHERE id=1", (code, f"Sinif {code}", lead, t, t))
    groups = {g["name"]: g["id"] for g in q("SELECT id, name FROM study_groups")}
    g1, g2, g3 = groups["İT-25-1"], groups["İT-25-2"], groups["KM-25-1"]
    unit(cid, "lecture", lead, [g1, g2, g3])
    unit(cid, "seminar", ta, [g1])
    unit(cid, "seminar", tb, [g2])
    for name in ("aysel", "s002", "s003"):
        enrol(cid, name)
    return {"course": cid, "groups": (g1, g2, g3), "lead": app_db.client("teacher"), "ta": teacher(app_db, "leyla"),
            "tb": teacher(app_db, "elcin"), "s1": student(app_db, "aysel"), "s2": student(app_db, "s002"), "s3": student(app_db, "s003")}


def assignment(client, course: int, **kw) -> dict:
    body = {"title": "Om qanunu üzrə hesabat", "body": "Üç məsələni həll edin.", "due_at": due(3), "max_score": 3,
            "component": "Sərbəst iş 2", "late_rule": "mark", **kw}
    r = client.post(f"/api/courses/{course}/assignments", body)
    assert r.status == 200, r.text
    return r.json


TYPED_RUBRIC = {"criteria": [{"title": "Tam", "text": "Bəli", "levels": [{"title": "Tam", "points": 2}, {"title": "Qismən", "points": 1},
                                                                          {"title": "Yoxdur", "points": 0}]},
                             {"title": "Referat", "levels": [{"title": "Yaxşı", "points": 1}, {"title": "Yoxdur", "points": 0}]}]}


def typed_work(lead, s, course: int, group: int) -> int:
    """CR-ACC-1: an assignment whose title, text, rubric, work, feedback and comments are spelled like catalogue keys,
    handed in, graded by its levels (the second of each criterion) and returned: the browser tests read them in az/en/ru."""
    a = assignment(lead, course, title="Referat", body="Bəli", rubric=TYPED_RUBRIC, due_at=due(9), targets=[{"group_id": group}])["id"]
    sid = s.post(f"/api/assignments/{a}/submit", {"text": "Tam"}).json["id"]
    assert s.post(f"/api/assignments/{a}/comments", {"body": "Bəli"}).status == 200
    assert lead.post(f"/api/assignments/{a}/comments?student={s.user['id']}", {"body": "Əla"}).status == 200
    assert lead.post(f"/api/submissions/{sid}/grade", {"version_no": 1, "rubric_marks": [1, 1], "feedback": "Əla"}).status == 200
    assert lead.post(f"/api/submissions/{sid}/return").status == 200
    return a
