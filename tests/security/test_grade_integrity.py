"""Grade, attendance and exam integrity (Task 49): each attack the audit of 2026-12-06 confirmed, now refused and traced.

Demo course 1 (ELM-2105) is in the demo department head's department and taught by the demo teacher."""
import base64
import json
import sqlite3
from datetime import timedelta

import pytest

from tests.sylhelp import aligned
from zeka.legacy import store

COURSE = 1


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


@pytest.fixture(scope="module")
def course(app_db):
    old = q("SELECT id FROM lessons WHERE course_id=? AND day<? AND status='scheduled' ORDER BY day DESC LIMIT 1 OFFSET 3",
            (COURSE, store.now().date().isoformat()))[0]["id"]
    students = [s["id"] for s in app_db.client("teacher").get(f"/api/journal/lessons/{old}").json["students"]]
    return {"old": old, "students": students}


def traced(client, r, status: int) -> dict:
    """I-28: the attack's answer, and the audit row its request id names: who tried, in which role, the path and the answer,
    kept though the request's own transaction rolled back."""
    assert r.status == status, (r.status, r.text)
    rows = q("SELECT * FROM audit WHERE request_id=? AND action='refused'", (r.headers["X-Request-Id"],))
    assert [x["user_id"] for x in rows] == [client.user["id"]], rows
    assert f"→ {status}" in rows[0]["detail"] and rows[0]["role"] and rows[0]["ip"], rows[0]
    return rows[0]


def state(sid: int):
    return (q("SELECT component, score, status FROM grades WHERE user_id=? AND course_id=? ORDER BY component", (sid, COURSE)),
            q("SELECT lesson_id, status FROM attendance WHERE user_id=? ORDER BY lesson_id", (sid,)),
            q("SELECT COUNT(*) n FROM grade_events")[0]["n"])


# ---------------------------------------------------------------- V6, N3: the administrator is a technical role
WRITES = [
    ("PUT", "/api/journal/courses/{course}/grades", lambda w: {"cells": [{"student_id": w["students"][0], "component": "Kollokvium 1", "score": 9}],
                                                               "reason": "Administrator düzəlişi"}),
    ("PUT", "/api/journal/courses/{course}/grades", lambda w: {"cells": [{"student_id": w["students"][0], "component": "İmtahan", "score": 50}],
                                                               "reason": "Administrator düzəlişi"}),
    ("POST", "/api/journal/courses/{course}/grades/publish", lambda w: {}),
    ("PUT", "/api/journal/lessons/{old}/attendance", lambda w: {"marks": {str(w["students"][0]): "present"}, "reason": "Administrator düzəlişi"}),
    ("PUT", "/api/journal/openings/1", lambda w: {"unexcused_hours": 0, "reason": "Administrator düzəlişi"}),
    ("POST", "/api/journal/lessons/{old}/teacher", lambda w: {"teacher_id": 3, "reason": "Administrator düzəlişi"}),
    ("POST", "/api/journal/students/{student}/reconcile", lambda w: {}),
    ("POST", "/api/exams/1/roster/{student}/exception", lambda w: {"reason": "Administrator düzəlişi"}),
    ("POST", "/api/exams/1/statements/1/close", lambda w: {}),
    ("POST", "/api/exams/1/students/{student}/reopen", lambda w: {"minutes": 30, "reason": "Administrator düzəlişi"}),
    ("POST", "/api/exams/1/scores/{student}/regrade", lambda w: {"score": 50, "reason": "Administrator düzəlişi"}),
    ("POST", "/api/journal/courses/{course}/groups/1/submit", lambda w: {}),
    ("POST", "/api/journal/statements/1/close", lambda w: {}),
    ("POST", "/api/journal/statements/1/return", lambda w: {"note": "Administrator düzəlişi"}),
    ("POST", "/api/journal/statements/1/retake", lambda w: {"student_ids": [w["students"][0]]}),
    ("POST", "/api/journal/corrections", lambda w: {"statement_id": 1, "student_id": w["students"][0], "component": "İmtahan", "new": 50}),
    ("POST", "/api/journal/corrections/1/approve", lambda w: {}),
    ("POST", "/api/journal/corrections/apply", lambda w: {"ids": [1]}),
    ("POST", "/api/academic/orders", lambda w: {"order_no": "1", "order_date": "2026-11-01", "subject": "Administrator", "file_id": 1}),
    ("POST", "/api/academic/schemes/1/approve", lambda w: {}),
    ("POST", "/api/academic/terms/1/close", lambda w: {}),
]


@pytest.mark.parametrize("method, path, body", WRITES, ids=[f"{m} {p}" for m, p, _ in WRITES])
def test_the_administrator_writes_no_score_mark_opening_exception_or_close(app_db, course, method, path, body):
    admin = app_db.client("admin")
    sid = course["students"][0]
    before = state(sid)
    r = admin.request(method, path.format(course=COURSE, old=course["old"], student=sid), body(course))
    traced(admin, r, 403)
    assert state(sid) == before, "nothing written, not even a ledger event"


@pytest.mark.parametrize("path", ["/api/journal/courses/{course}/grades", "/api/journal/courses/{course}/grades/log",
                                  "/api/journal/courses/{course}/standing", "/api/journal/lessons/{old}", "/api/journal/debts",
                                  "/api/exam-statements"])
def test_the_administrator_still_reads_the_academic_record(app_db, course, path):
    r = app_db.client("admin").get(path.format(course=COURSE, old=course["old"]))
    assert r.status == 200, (path, r.text)
    if path.endswith("/grades"):
        assert not any(s["writable"] for s in r.json["students"]) and not r.json["corrector"]


# ---------------------------------------------------------------- SA-04: a department head corrects attendance, never a score
def test_a_department_head_corrects_attendance_with_an_event_but_never_writes_a_score(app_db, course):
    head = app_db.client("dept_head")
    sid = course["students"][1]
    table = head.get(f"/api/journal/courses/{COURSE}/grades").json
    assert table["corrector"] and not any(s["writable"] for s in table["students"]), "the head of a course it does not teach"
    before = state(sid)
    for comp, score in (("Kollokvium 1", 9), ("İmtahan", 50)):
        r = head.put(f"/api/journal/courses/{COURSE}/grades", {"cells": [{"student_id": sid, "component": comp, "score": score}],
                                                               "reason": "Kafedra müdirinin düzəlişi"})
        assert r.status == 403, r.text
    assert state(sid) == before
    mark = q("SELECT status FROM attendance WHERE lesson_id=? AND user_id=?", (course["old"], sid))
    new = "absent" if not mark or mark[0]["status"] != "absent" else "present"
    seq = before[2]
    r = head.put(f"/api/journal/lessons/{course['old']}/attendance", {"marks": {str(sid): new}, "reason": "Müəllimin yazılı müraciəti"})
    assert r.status == 200, r.text
    ev = q("SELECT * FROM grade_events WHERE seq>? ORDER BY seq", (seq,))
    assert [(e["kind"], e["lesson_id"], e["actor_role"], e["reason"]) for e in ev if e["kind"] == "attendance"] == \
        [("attendance", course["old"], "dept_head", "Müəllimin yazılı müraciəti")]


# ---------------------------------------------------------------- V9: a department head's or dean's office's grant names its scope
def _no_guards(sql, args=()):
    """Someone with the database file: the grant written behind the triggers (as rows from before migration 0496)."""
    c = store.connect()
    try:
        c.execute("BEGIN IMMEDIATE")
        guards = store.rows(c, "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name IN ('role_grants', 'users')")
        for g in guards:
            c.execute(f'DROP TRIGGER "{g["name"]}"')
        rid = c.execute(sql, args).lastrowid
        for g in guards:
            c.execute(g["sql"])
        c.commit()
        return rid
    finally:
        c.close()


def _drop(gid):
    c = store.connect()
    try:
        c.execute("DELETE FROM role_grants WHERE id=?", (gid,))
        c.commit()
    finally:
        c.close()


@pytest.mark.parametrize("role", ["dept_head", "office"])
def test_an_unscoped_department_head_or_dean_s_office_grant_is_refused_and_an_old_one_covers_nothing(app_db, course, role, capsys):
    import sqlite3

    import manage
    from zeka.modules.journal import service as journal
    admin = app_db.client("admin")
    leader = q("SELECT id FROM users WHERE username='rektorluq'")[0]["id"]      # no academic role of its own
    traced(admin, admin.post(f"/api/admin/users/{leader}/roles", {"role": role}), 400)
    assert not q("SELECT 1 FROM role_grants WHERE user_id=? AND role=?", (leader, role))
    c = store.connect()
    try:
        with pytest.raises(sqlite3.IntegrityError, match="names its scope"):
            c.execute("INSERT INTO role_grants(user_id, role, granted_at) VALUES(?, ?, 'x')", (leader, role))
    finally:
        c.close()
    gid = _no_guards("INSERT INTO role_grants(user_id, role, granted_at) VALUES(?, ?, 'x')", (leader, role))
    try:
        c = store.connect()
        try:
            assert not journal.head_covers(c, leader, COURSE, 1), "it once covered the whole university"
        finally:
            c.close()
        acting = app_db.client("leader")
        assert acting.post("/api/me/role", {"role": role}).status == 200
        if role == "dept_head":
            assert acting.get(f"/api/journal/lessons/{course['old']}").status == 404
            assert acting.put(f"/api/journal/lessons/{course['old']}/attendance", {"marks": {}, "reason": "Əhatəsiz qrant"}).status == 404
        else:
            assert acting.get(f"/api/journal/courses/{COURSE}/grades").json["students"] == [], "a dean's office of no faculty"
        capsys.readouterr()
        assert manage.main(["status"]) == 0
        assert "unscoped grants: 1" in capsys.readouterr().out
    finally:
        _drop(gid)


def test_the_academic_office_s_unscoped_grant_is_still_the_whole_university(app_db):
    registrar = app_db.client("office")
    assert registrar.post("/api/me/role", {"role": "academic_office"}).status == 200
    assert registrar.get(f"/api/journal/courses/{COURSE}/grades").status == 200


# ---------------------------------------------------------------- SA-02: no account holds the administrator's role with an academic one
@pytest.mark.parametrize("who, role", [("admin", "teacher"), ("admin", "dept_head"), ("admin", "office"), ("admin", "academic_office"),
                                       ("rauf", "admin"), ("kafedra", "admin"), ("nigar", "admin"), ("tedris", "admin")])
def test_the_administrator_s_role_never_joins_an_academic_one(app_db, who, role):
    import sqlite3
    other = app_db.client("admin")
    made = None
    if who == "admin":                     # a second administrator grants it: one never grants themselves
        target = q("SELECT id FROM users WHERE username='admin'")[0]["id"]
        made = _no_guards("INSERT INTO users(username, full_name, role, title, color) VALUES('admin2', 'İkinci Admin', 'admin', '', '#000')")
        logins = q("SELECT value FROM settings WHERE key='demo_logins'")[0]["value"]
        _no_guards("UPDATE settings SET value=json_set(value, '$.admin', 'admin2') WHERE key='demo_logins'")
        try:
            other = app_db.client("admin")
        finally:
            _no_guards("UPDATE settings SET value=? WHERE key='demo_logins'", (logins,))
        assert other.user["username"] == "admin2"
    else:
        target = q("SELECT id FROM users WHERE username=?", (who,))[0]["id"]
    try:
        scope = {"scope_type": "faculty", "scope_id": 1} if role in ("dept_head", "office") else {}
        r = other.post(f"/api/admin/users/{target}/roles", {"role": role, **scope})
        assert r.status == 409, r.text
        c = store.connect()
        try:
            with pytest.raises(sqlite3.IntegrityError, match="no academic role"):
                c.execute("INSERT INTO role_grants(user_id, role, scope_type, scope_id, granted_at) VALUES(?, ?, ?, ?, 'x')",
                          (target, role, scope.get("scope_type"), scope.get("scope_id")))
        finally:
            c.close()
    finally:
        if made:
            _no_guards("DELETE FROM sessions WHERE user_id=?", (made,))
            _no_guards("DELETE FROM users WHERE id=?", (made,))


def test_an_administrator_s_account_never_becomes_academic_by_its_primary_role(app_db):
    import sqlite3
    admin = app_db.client("admin")
    office = q("SELECT id, role FROM users WHERE username='nigar'")[0]                 # holds an academic_office grant
    r = admin.put(f"/api/directory/users/{office['id']}", {"role": "admin"})
    assert r.status == 409 and q("SELECT role FROM users WHERE id=?", (office["id"],))[0]["role"] == office["role"]
    c = store.connect()
    try:
        with pytest.raises(sqlite3.IntegrityError, match="no academic role"):
            c.execute("UPDATE users SET role='admin' WHERE id=?", (office["id"],))
    finally:
        c.close()


def test_an_old_mixed_account_does_not_act_in_its_academic_role(app_db, capsys):
    import manage
    rauf = q("SELECT id FROM users WHERE username='rauf'")[0]["id"]
    gid = _no_guards("INSERT INTO role_grants(user_id, role, granted_at) VALUES(?, 'admin', 'x')", (rauf,))
    try:
        teacher = app_db.client("teacher")
        r = teacher.get(f"/api/journal/courses/{COURSE}/grades")
        assert r.status == 403 and "administrator" in r.json["error"]
        assert teacher.put(f"/api/journal/courses/{COURSE}/grades", {"cells": []}).status == 403
        assert teacher.get("/api/bootstrap").status == 200, "it still signs in and switches"
        assert teacher.post("/api/me/role", {"role": "admin"}).status == 200
        assert teacher.get(f"/api/journal/courses/{COURSE}/grades").json["students"], "as the administrator: reads"
        capsys.readouterr()
        assert manage.main(["status"]) == 0
        assert "admin with academic role: 1" in capsys.readouterr().out
    finally:
        _drop(gid)


# ---------------------------------------------------------------- S1: a seminar teacher reads and grades its own group only
def _as(app_db, role, username):
    """A session of another account of a demo role (the demo login names one per role)."""
    logins = q("SELECT value FROM settings WHERE key='demo_logins'")[0]["value"]
    _no_guards(f"UPDATE settings SET value=json_set(value, '$.{role}', ?) WHERE key='demo_logins'", (username,))
    try:
        return app_db.client(role)
    finally:
        _no_guards("UPDATE settings SET value=? WHERE key='demo_logins'", (logins,))


@pytest.fixture(scope="module")
def seminar(app_db):
    """S1-101: the demo teacher's lecture for groups S1-A and S1-B and its course, Leyla's seminar for S1-B only."""
    admin, rauf = app_db.client("admin"), app_db.client("teacher")
    term = q("SELECT * FROM academic_terms WHERE active=1")[0]
    fid = admin.get("/api/directory/faculties").json["items"][0]["id"]
    ga = admin.post("/api/directory/groups", {"name": "S1-A", "year": 2025, "faculty_id": fid}).json["id"]
    gb = admin.post("/api/directory/groups", {"name": "S1-B", "year": 2025, "faculty_id": fid}).json["id"]
    leyla = q("SELECT id FROM users WHERE username='leyla'")[0]["id"]
    course = admin.post("/api/directory/courses", {"code": "S1-101", "name": "Əhatə sınağı", "credits": 5, "term_id": term["id"],
                                                   "teacher_id": rauf.user["id"]}).json["id"]
    lec = admin.post("/api/directory/units", {"course_id": course, "kind": "lecture", "teacher_id": rauf.user["id"]}).json["id"]
    sem = admin.post("/api/directory/units", {"course_id": course, "kind": "seminar", "teacher_id": leyla}).json["id"]
    admin.put(f"/api/directory/units/{lec}/groups", {"group_ids": [ga, gb]})
    admin.put(f"/api/directory/units/{sem}/groups", {"group_ids": [gb]})
    ids = {}
    for name, grp in (("s1.a", ga), ("s1.b", gb)):
        ids[name] = admin.post("/api/directory/users", {"username": name, "full_name": f"Əhatə {name}", "role": "student", "group_id": grp,
                                                        "student_no": name.upper()}).json["id"]
        admin.post(f"/api/directory/courses/{course}/enrollments", {"user_id": ids[name]})
    a = rauf.post(f"/api/courses/{course}/assignments", {"title": "Seminar hesabatı", "body": "Hesabatı yükləyin.", "due_at":
                  (store.now().replace(microsecond=0)).strftime("%Y-%m-%dT23:59"), "max_score": 5, "component": "Sərbəst iş 2",
                  "late_rule": "mark"}).json["id"]
    subs, files = {}, {}
    for name in ids:
        s = app_db.client()
        assert s.post("/api/auth/demo", {"role": "student", "user": name}).status == 200
        files[name] = s.request("POST", f"/api/classwork/files?name={name}.pdf", raw=store.demo_pdf([name]),        # Task 50's upload
                                headers={"Content-Type": "application/octet-stream"}).json["id"]
        assert s.post(f"/api/assignments/{a}/submit", {"text": name, "file_ids": [files[name]]}).status == 200
        subs[name] = q("SELECT id FROM submissions WHERE assignment_id=? AND student_id=?", (a, ids[name]))[0]["id"]
    rauf.put(f"/api/journal/courses/{course}/grades", {"cells": [{"student_id": i, "component": "Kollokvium 1", "score": 5} for i in ids.values()]})
    rauf.post(f"/api/journal/courses/{course}/grades/publish")
    rauf.put(f"/api/journal/courses/{course}/grades", {"cells": [{"student_id": i, "component": "Kollokvium 1", "score": 6} for i in ids.values()],
                                                       "reason": "Yoxlamada səhv tapıldı"})
    return {"course": course, "ids": ids, "assignment": a, "subs": subs, "files": files, "leyla": _as(app_db, "teacher", "leyla")}


def test_a_seminar_teacher_sees_and_grades_only_its_own_group(app_db, seminar):
    leyla, rauf, ids, course = seminar["leyla"], app_db.client("teacher"), seminar["ids"], seminar["course"]
    own, other = ids["s1.b"], ids["s1.a"]
    assert {s["id"] for s in leyla.get(f"/api/journal/courses/{course}/grades").json["students"]} == {own}
    assert {x["user_id"] for x in leyla.get(f"/api/journal/courses/{course}/grades/log").json} == {own}
    assert {x["student_id"] for x in leyla.get(f"/api/journal/courses/{course}/standing").json} == {own}
    assert {x["student_id"] for x in leyla.get(f"/api/assignments/{seminar['assignment']}/submissions").json} == {own}
    assert leyla.get(f"/api/submissions/{seminar['subs']['s1.a']}").status == 404
    assert leyla.get(f"/api/classwork/files/{seminar['files']['s1.a']}").status in (403, 404)
    traced(leyla, leyla.post(f"/api/submissions/{seminar['subs']['s1.a']}/grade", {"score": 5, "version_no": 1}), 404)
    assert leyla.get(f"/api/submissions/{seminar['subs']['s1.b']}").status == 200
    assert leyla.get(f"/api/classwork/files/{seminar['files']['s1.b']}").status == 200
    assert leyla.get(f"/api/files/{seminar['files']['s1.b']}").status == 404, "a work file only by its own route (Task 50, SA-01)"
    assert leyla.post(f"/api/submissions/{seminar['subs']['s1.b']}/grade", {"score": 4, "version_no": 1}).status == 200
    # the course's own teacher, who also gives the lecture to both groups, sees everyone
    assert {s["id"] for s in rauf.get(f"/api/journal/courses/{course}/grades").json["students"]} == {own, other}
    assert {x["student_id"] for x in rauf.get(f"/api/assignments/{seminar['assignment']}/submissions").json} == {own, other}
    assert rauf.get(f"/api/submissions/{seminar['subs']['s1.a']}").status == 200


def test_a_seminar_teacher_opens_no_other_group_s_statement(app_db, seminar):
    """S1 for the statements (Task 49, B2): the course's teacher submits group S1-A's statement; the seminar teacher of
    S1-B neither opens it nor asks a correction for its student."""
    leyla, rauf, ids, course = seminar["leyla"], app_db.client("teacher"), seminar["ids"], seminar["course"]
    ga = q("SELECT group_id FROM users WHERE id=?", (ids["s1.a"],))[0]["group_id"]
    r = rauf.post(f"/api/journal/courses/{course}/groups/{ga}/submit", {"absent": [ids["s1.a"]]})
    assert r.status == 200, r.text
    sid = r.json["statement"]["id"]
    assert rauf.get(f"/api/journal/statements/{sid}").status == 200
    assert leyla.get(f"/api/journal/statements/{sid}").status == 404
    assert leyla.post(f"/api/journal/courses/{course}/groups/{ga}/submit", {}).status == 404


# ================================================================ I-28: one attack per weakness of the audit of 2026-12-06
# V1-V9, S1 and N1-N10 (docs/plans/integrity/final-plan.md §1): each attack that once went through now answers 4xx, changes
# nothing and leaves a trace (``traced``: an audit row under the answer's request id); an act that stays allowed by design
# (N6) is an alert. The world, all written through the application: course AT-101 of the demo term (department 1, the demo
# department head's) with the demo teacher's lecture for groups AT-1 (the demo dean's office's faculty: at.a, at.b, at.c) and
# AT-2 (another faculty: at.d) and t00's seminar for AT-2 only; two lessons marked, an opening balance, published scores and
# AT-1's statement closed by the dean's office. Course AX-101: an online exam at.a and at.b sat, released. The academic
# office «at.ao», the other faculty's dean's office «at.of2».
KEYS = ["Sərbəst iş 1", "Sərbəst iş 2", "Laboratoriya / məşğələ", "Kollokvium 1", "Kollokvium 2", "İmtahan"]
REASON = "Yazılı işin yenidən yoxlanması"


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


def _exam(app_db, teacher, course: int, students: list[str]) -> int:
    for i in range(3):
        run("INSERT INTO questions(course_id,qtype,text,options,answer,unit,explanation,difficulty,topic,status,purpose,created_at) "
            "VALUES(?,'numeric',?,'[]',?,'','izah','Asan','Om','approved','exam','x')", (course, f"hücum sualı {i}", str(i)))
    eid = teacher.post(f"/api/courses/{course}/exams", {"title": "Hücum imtahanı", "day": store.now().date().isoformat(), "start": "00:01",
                                                        "end": "23:59", "duration_min": 60, "plan": [{"count": 3}]}).json["id"]
    assert teacher.post(f"/api/exams/{eid}/open").status == 200
    for n in students:
        s = app_db.client()
        assert s.post("/api/auth/demo", {"role": "student", "user": n}).status == 200
        assert s.post(f"/api/exams/{eid}/enter").status == 200
        for x in s.post(f"/api/exams/{eid}/start").json["questions"]:
            assert s.put(f"/api/exams/{eid}/answers/{x['id']}", {"value": "1"}).status == 200
        assert s.post(f"/api/exams/{eid}/submit").status == 200
    assert teacher.post(f"/api/exams/{eid}/close").status == 200
    assert teacher.post(f"/api/exams/{eid}/release").status == 200
    return eid


@pytest.fixture(scope="module")
def world(app_db):
    from zeka.modules.journal import service as journal
    admin, teacher, office = app_db.client("admin"), app_db.client("teacher"), app_db.client("office")
    term = q("SELECT t.* FROM academic_terms t JOIN courses co ON co.term_id=t.id WHERE co.id=?", (COURSE,))[0]
    other = admin.post("/api/directory/faculties", {"code": "ATF", "name": "Hücum fakültəsi"}).json["id"]
    g1 = admin.post("/api/directory/groups", {"name": "AT-1", "year": 2025, "faculty_id": 1}).json["id"]
    g2 = admin.post("/api/directory/groups", {"name": "AT-2", "year": 2025, "faculty_id": other}).json["id"]
    courses = {}
    for code in ("AT-101", "AX-101"):
        courses[code] = admin.post("/api/directory/courses", {"code": code, "name": f"Hücum {code}", "credits": 5, "term_id": term["id"],
                                                              "teacher_id": teacher.user["id"], "department_id": 1}).json["id"]
    cid = courses["AT-101"]
    lec = admin.post("/api/directory/units", {"course_id": cid, "kind": "lecture", "teacher_id": teacher.user["id"]}).json["id"]
    admin.put(f"/api/directory/units/{lec}/groups", {"group_ids": [g1, g2]})
    sem = admin.post("/api/directory/units", {"course_id": cid, "kind": "seminar", "teacher_id": uid("t00")}).json["id"]
    admin.put(f"/api/directory/units/{sem}/groups", {"group_ids": [g2]})
    ids = {}
    for name, grp in (("at.a", g1), ("at.b", g1), ("at.c", g1), ("at.d", g2)):
        ids[name] = admin.post("/api/directory/users", {"username": name, "full_name": f"Hücum {name}", "role": "student", "group_id": grp,
                                                        "student_no": name.upper()}).json["id"]
        for code in ("AT-101", "AX-101") if name in ("at.a", "at.b") else ("AT-101",):
            admin.post(f"/api/directory/courses/{courses[code]}/enrollments", {"user_id": ids[name]})
    lessons = []
    for k in (0, 1):                                       # today's and yesterday's: within the teacher's 48 hours
        d = (store.now().date() - timedelta(days=k)).isoformat()
        lessons.append(run("INSERT INTO lessons(course_id,day,start,end,kind,unit_id,teacher_id,academic_hours,slot_day,slot_start) "
                           "VALUES(?,?,'00:00','00:30','Mühazirə',?,?,2,?,'00:00')", (cid, d, lec, teacher.user["id"], d)))
    for lid in lessons:
        r = teacher.put(f"/api/journal/lessons/{lid}/attendance", {"marks": {str(ids["at.b"]): "late"}, "all_present": 3})
        assert r.status == 200, r.text
    c = store.connect()
    try:
        opening = journal.import_opening(c, None, {"student_id": ids["at.c"], "course_id": cid, "term_id": term["id"], "held_hours": 4,
                                                   "unexcused_hours": 0, "excused_hours": 0,
                                                   "as_of": (store.now().date() - timedelta(days=30)).isoformat()},
                                         admin.user["id"], "köhnə sistemdən", store.iso(store.now()))
        c.commit()
    finally:
        c.close()
    cells = [{"student_id": ids[n], "component": k, "score": (20 if n == "at.b" else 40) if k == "İmtahan" else 4}
             for n in ("at.a", "at.b", "at.c", "at.d") for k in KEYS]
    assert teacher.put(f"/api/journal/courses/{cid}/grades", {"cells": cells}).status == 200
    assert teacher.post(f"/api/journal/courses/{cid}/grades/publish").status == 200
    r = teacher.post(f"/api/journal/courses/{cid}/groups/{g1}/submit", {"absent": []})
    assert r.status == 200, r.text
    sheet = r.json["statement"]["id"]
    assert office.post(f"/api/journal/statements/{sheet}/close").status == 200
    eid = _exam(app_db, teacher, courses["AX-101"], ["at.a", "at.b"])
    admin.post("/api/directory/users", {"username": "at.ao", "full_name": "Hücum tədris hissəsi", "role": "academic_office"})
    of2 = admin.post("/api/directory/users", {"username": "at.of2", "full_name": "Hücum dekanlığı", "role": "office"}).json["id"]
    run("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_at) VALUES(?,'office','faculty',?,'x')", (of2, other))
    return {"course": cid, "exam_course": courses["AX-101"], "exam": eid, "ids": ids, "g1": g1, "g2": g2, "lessons": lessons, "term": term,
            "sheet": sheet, "opening": opening, "teacher": teacher, "office": office, "admin": admin,
            "ao": _as(app_db, "academic_office", "at.ao"), "office2": _as(app_db, "office", "at.of2"), "t00": _as(app_db, "teacher", "t00"),
            "leyla": _as(app_db, "teacher", "leyla")}


def cell(world, name, key, course=None):
    r = q("SELECT * FROM grades WHERE user_id=? AND course_id=? AND component=?", (world["ids"][name], course or world["course"], key))
    return r[0] if r else None


def final(world, name):
    return q("SELECT score, letter, passed FROM final_grades WHERE user_id=? AND course_id=?", (world["ids"][name], world["course"]))[0]


def order(world, no):
    ao = world["ao"]
    f = ao.post("/api/files", {"filename": "emr.pdf", "content_b64": base64.b64encode(store.demo_pdf(["EMR " + no])).decode()}).json["id"]
    r = ao.post("/api/academic/orders", {"order_no": no, "order_date": "2026-11-10", "kind": "grade_correction", "subject": "Bal düzəlişi",
                                         "file_id": f})
    assert r.status == 200, r.text
    return r.json["id"]


def ask(world, name, key, new, no, **kw):
    return world["teacher"].post("/api/journal/corrections", {"statement_id": world["sheet"], "student_id": world["ids"][name],
                                                              "component": key, "new": new, "reason": REASON, "order_no": no,
                                                              "order_date": "2026-11-10", **kw})


def test_v1_n4_an_online_exam_score_changes_on_the_exam_s_page_only_with_both_chains(app_db, world):
    t, sid, cid, eid = world["teacher"], world["ids"]["at.a"], world["exam_course"], world["exam"]
    key = q("SELECT component FROM grades WHERE user_id=? AND course_id=? AND exam_id=?", (sid, cid, eid))[0]["component"]
    before = cell(world, "at.a", key, cid)
    r = t.put(f"/api/journal/courses/{cid}/grades", {"cells": [{"student_id": sid, "component": key, "score": 30}], "reason": REASON})
    assert traced(t, r, 403)["detail"].endswith("exam_cell")
    assert cell(world, "at.a", key, cid) == before
    # N4: the teacher's lawful way, with a reason, written in the exam's chain and in the grade ledger
    r = t.post(f"/api/exams/{eid}/scores/{sid}/regrade", {"score": 30, "reason": REASON})
    assert r.status == 200, r.text
    assert q("SELECT kind FROM exam_events WHERE exam_id=? ORDER BY seq DESC LIMIT 1", (eid,))[0]["kind"] == "score.changed"
    ev = q("SELECT * FROM grade_events WHERE kind='regrade' AND user_id=? ORDER BY seq DESC LIMIT 1", (sid,))[0]
    assert (ev["reason"], ev["actor_id"], ev["request_id"]) == (REASON, t.user["id"], r.headers["X-Request-Id"])


def test_v1_a_regrade_keeps_to_the_teacher_s_own_groups_and_the_deadline(app_db, world):
    """Task 49 review: the exam page's regrade passes what a published change passes in the grade table: S1 (a unit's
    teacher, only its own groups' students), SA-15 (past the term's end plus 14 days it waits for a correction)."""
    admin, cid, eid, b = world["admin"], world["exam_course"], world["exam"], world["ids"]["at.b"]
    sem = admin.post("/api/directory/units", {"course_id": cid, "kind": "seminar", "teacher_id": uid("t00")}).json["id"]
    admin.put(f"/api/directory/units/{sem}/groups", {"group_ids": [world["g2"]]})
    t00, t = world["t00"], world["teacher"]
    traced(t00, t00.post(f"/api/exams/{eid}/scores/{b}/regrade", {"score": 25, "reason": REASON}), 404)
    end = world["term"]["exam_end"]
    run("UPDATE academic_terms SET exam_end=? WHERE id=?", ((store.now().date() - timedelta(days=15)).isoformat(), world["term"]["id"]))
    try:
        r = t.post(f"/api/exams/{eid}/scores/{b}/regrade", {"score": 25, "reason": REASON})
        assert traced(t, r, 403)["detail"].endswith("statement_overdue")
    finally:
        run("UPDATE academic_terms SET exam_end=? WHERE id=?", (end, world["term"]["id"]))


def test_s1_a_seminar_teacher_reads_no_other_group_s_exam_results_pairs_or_board(app_db, world):
    """Task 49 review (SEC-INT-3, S1, SA-18): t00's seminar of AX-101 has group AT-2 only, and at.a and at.b of AT-1 sat the
    exam: their scores, totals, answer pairs and addresses stay with the teachers who read AT-1."""
    admin, cid, eid, t00, t = world["admin"], world["exam_course"], world["exam"], world["t00"], world["teacher"]
    if not q("SELECT 1 FROM teaching_units WHERE course_id=? AND teacher_id=? AND active=1", (cid, uid("t00"))):
        sem = admin.post("/api/directory/units", {"course_id": cid, "kind": "seminar", "teacher_id": uid("t00")}).json["id"]
        admin.put(f"/api/directory/units/{sem}/groups", {"group_ids": [world["g2"]]})
    sat = {world["ids"]["at.a"], world["ids"]["at.b"]}
    assert t00.get(f"/api/journal/courses/{cid}/grades").json["students"] == [], "S1 in the journal"
    r = t00.get(f"/api/exams/{eid}/results")
    assert r.status == 200 and r.json["rows"] == []
    assert all(x["rows"] == [] for x in t00.get(f"/api/courses/{cid}/exam-results").json)
    r = t00.get(f"/api/exams/{eid}/analysis")
    assert r.status == 200 and r.json["pairs"] == [] and all(x["answered"] == 0 for x in r.json["questions"])
    r = t00.get(f"/api/exams/{eid}/board")
    assert r.status == 200 and r.json["students"] == [] and not {e["student_id"] for e in r.json["events"]} & sat
    traced(t00, t00.post(f"/api/exams/{eid}/students/{world['ids']['at.a']}/extend", {"minutes": 5, "reason": REASON}), 404)
    assert {x["student_id"] for x in t.get(f"/api/exams/{eid}/results").json["rows"]} == sat, "the course's own teacher reads them all"
    assert {x["student_id"] for x in t.get(f"/api/exams/{eid}/board").json["students"]} == sat
    assert t.get(f"/api/exams/{eid}/analysis").json["questions"][0]["answered"] == 2


def test_a_regrade_over_the_limit_is_an_alert_and_one_person_s_refusals_are_traced_a_bounded_number(app_db, world, rate_limits):
    """Task 49 review: the regrade's limit is checked before the exam's lock, so the refusal's alert is kept; a loop of
    refused writes leaves at most LIMITS["refusal_trace"] audit rows a minute (the audit is append-only)."""
    t, eid, b = world["teacher"], world["exam"], world["ids"]["at.b"]
    rate_limits["grade_change"].limit = 0
    r = t.post(f"/api/exams/{eid}/scores/{b}/regrade", {"score": 26, "reason": REASON})
    assert r.status == 429 and q("SELECT 1 FROM integrity_alerts WHERE rule='rate_limited' AND actor_id=?", (t.user["id"],))
    student = app_db.client("student")
    last = q("SELECT COALESCE(MAX(id), 0) n FROM audit")[0]["n"]
    for _ in range(35):
        assert student.post("/api/admin/import", {"kind": "users"}).status == 403
    assert len(q("SELECT 1 FROM audit WHERE action='refused' AND user_id=? AND id>?", (student.user["id"], last))) ==         rate_limits["refusal_trace"].limit


def test_v2_v3_after_the_close_no_component_paper_exam_mark_or_opening_changes(app_db, world):
    t, a, cid = world["teacher"], world["ids"]["at.a"], world["course"]
    before = q("SELECT * FROM grades WHERE user_id=? AND course_id=? ORDER BY component", (a, cid))
    assert cell(world, "at.a", "İmtahan")["exam_id"] is None, "V3: a paper exam's cell"
    for key in KEYS:
        r = t.put(f"/api/journal/courses/{cid}/grades", {"cells": [{"student_id": a, "component": key, "score": 5}], "reason": REASON})
        assert traced(t, r, 403)["detail"].endswith("statement_closed"), key
    r = t.put(f"/api/journal/lessons/{world['lessons'][0]}/attendance", {"marks": {str(a): "absent"}})
    traced(t, r, 403)
    head = app_db.client("dept_head")
    r = head.put(f"/api/journal/openings/{world['opening']}", {"held_hours": 4, "unexcused_hours": 2, "excused_hours": 0, "reason": REASON})
    traced(head, r, 403)
    c = store.connect()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            c.execute("UPDATE grades SET score=10 WHERE user_id=? AND course_id=?", (a, cid))
    finally:
        c.close()
    assert q("SELECT * FROM grades WHERE user_id=? AND course_id=? ORDER BY component", (a, cid)) == before


def test_v4_the_dean_s_office_alone_never_changes_a_closed_score(app_db, world):
    office, ao, sid = world["office"], world["ao"], world["ids"]["at.a"]
    assert office.put(f"/api/exams/{world['exam']}/scores/{sid}", {"score": 40, "reason": "apellyasiya", "order_no": "15/3"}).status == 404, \
        "the office's old route is gone"
    world["order"] = order(world, "41/H")
    r = ask(world, "at.a", "Kollokvium 1", 5, "41/H")
    assert r.status == 200, r.text
    kid = r.json["id"]
    assert office.post(f"/api/journal/corrections/{kid}/approve").json["status"] == "office_ok"
    assert cell(world, "at.a", "Kollokvium 1")["score"] == 4, "the dean's office's approval alone changes nothing"
    registrar = app_db.client("office")                         # the same person in its academic office grant
    assert registrar.post("/api/me/role", {"role": "academic_office"}).status == 200
    traced(registrar, registrar.post(f"/api/journal/corrections/{kid}/approve"), 403)
    assert cell(world, "at.a", "Kollokvium 1")["score"] == 4
    assert ao.post(f"/api/journal/corrections/{kid}/approve").json["status"] == "applied"
    assert cell(world, "at.a", "Kollokvium 1")["score"] == 5
    assert q("SELECT 1 FROM integrity_alerts WHERE rule='after_close' AND course_id=? AND actor_id=?", (world["course"], ao.user["id"]))


def test_v5_a_partial_grading_rule_is_refused_and_a_whole_one_waits_for_the_academic_office(app_db, world):
    admin = world["admin"]
    finals = q("SELECT user_id, course_id, score, letter, passed FROM final_grades ORDER BY user_id, course_id")
    traced(admin, admin.put("/api/admin/settings/grading", {"value": {"pass_mark": 51}}), 400)
    assert q("SELECT user_id, course_id, score, letter, passed FROM final_grades ORDER BY user_id, course_id") == finals
    grading = admin.get("/api/admin/settings").json["grading"]
    r = admin.put("/api/admin/settings/grading", {"value": {**grading, "pass_mark": 61, "scale": [["A", 91], ["B", 81], ["C", 71], ["D", 61]]}})
    assert r.status == 202 and admin.get("/api/admin/settings").json["grading"]["pass_mark"] == grading["pass_mark"], "a proposal"
    world["proposal"] = r.json["proposal"]["id"]
    traced(admin, admin.post(f"/api/academic/schemes/{world['proposal']}/approve"), 403)
    assert q("SELECT status FROM scheme_proposals WHERE id=?", (world["proposal"],))[0]["status"] == "pending"


def test_v7_scores_and_opening_balances_are_never_imported_from_the_screen(app_db, world, tmp_path):
    admin = world["admin"]
    seq = q("SELECT MAX(seq) n FROM grade_events")[0]["n"]
    csv = b"student_no,course_code,component,score\nAT.A,AT-101,Kollokvium 2,1\n"
    for kind in ("grades", "attendance-opening"):
        r = admin.post("/api/admin/import", {"kind": kind, "source": "old-sis", "filename": "x.csv", "content_b64": base64.b64encode(csv).decode(),
                                             "dry_run": False})
        traced(admin, r, 400)
    assert q("SELECT MAX(seq) n FROM grade_events")[0]["n"] == seq
    # Task 49 review: from the command line too, every kind that writes the record names who enters it (SA-05)
    import manage
    f = tmp_path / "a.csv"
    f.write_bytes(b"classSourcedId,userSourcedId,date,start,status\nK,S,2026-11-01,09:00,absent\n")
    for kind in ("attendance", "results"):
        assert manage.main(["import", "--kind", kind, "--source", "old-sis", "--file", str(f), "--as-of", "2026-11-01"]) == 2, kind


def test_v8_attendance_changes_only_the_students_named(app_db, course):
    head, lid = app_db.client("dept_head"), course["old"]
    fifteen = course["students"][2:17]
    r = head.put(f"/api/journal/lessons/{lid}/attendance", {"marks": {str(s): "absent" for s in fifteen}, "reason": "Müəllimin yazılı müraciəti"})
    assert r.status == 200, r.text
    marks = {x["user_id"]: x["status"] for x in q("SELECT user_id, status FROM attendance WHERE lesson_id=?", (lid,))}
    seq = q("SELECT MAX(seq) n FROM grade_events")[0]["n"]
    r = head.put(f"/api/journal/lessons/{lid}/attendance", {"marks": {str(fifteen[0]): "present"}, "reason": "Müəllimin yazılı müraciəti"})
    assert r.status == 200, r.text
    after = {x["user_id"]: x["status"] for x in q("SELECT user_id, status FROM attendance WHERE lesson_id=?", (lid,))}
    assert after == {**marks, fifteen[0]: "present"} and sum(after[s] == "absent" for s in fifteen) == 14, "the fourteen stay absent"
    ev = q("SELECT new FROM grade_events WHERE seq>? AND kind='attendance'", (seq,))
    assert [list(json.loads(e["new"])) for e in ev] == [[str(fifteen[0])]], "one mark changed, one mark in the ledger"
    traced(head, head.put(f"/api/journal/lessons/{lid}/attendance", {"marks": {}, "all_present": 99, "reason": "Hamı iştirak etdi deyə"}), 400)


def test_n1_a_syllabus_published_again_never_rewrites_a_closed_course_s_scheme(app_db, world):
    t, cid, ao = world["teacher"], world["course"], world["ao"]
    d = t.post(f"/api/syllabi/{cid}/draft").json["data"]
    d["outcomes"] = [{"id": "N1", "text": "Dövrəni təhlil edir və hesablayır", "bloom": "analyze"}]
    d["plan"] = [{"week": 1, "topic": "Giriş mövzusu", "outcomes": ["N1"], "activity": ""}]
    d["assessment"] = [{"name": "Davamiyyət", "kind": "attendance", "weight": 10}, {"name": "Layihə işi", "kind": "component", "weight": 40},
                       {"name": "İmtahan", "kind": "exam", "weight": 50}]
    aligned(d)                                       # the syllabus's gate (C2) passes: what is checked is the publication
    vid = t.put(f"/api/syllabi/{cid}", {"data": d}).json["latest"]["id"]
    assert t.post(f"/api/syllabi/{cid}/versions/{vid}/submit").status == 200
    assert app_db.client("dept_head").post(f"/api/syllabi/{cid}/versions/{vid}/approve").status == 200
    grading = q("SELECT grading FROM courses WHERE id=?", (cid,))[0]["grading"]
    finals = q("SELECT * FROM final_grades WHERE course_id=? ORDER BY user_id", (cid,))
    r = ao.post(f"/api/syllabi/{cid}/versions/{vid}/publish", {"override": True, "note": "Kafedranın qərarı №7"})
    assert traced(ao, r, 409)["detail"].endswith("statement_closed")
    assert q("SELECT grading FROM courses WHERE id=?", (cid,))[0]["grading"] == grading
    assert q("SELECT * FROM final_grades WHERE course_id=? ORDER BY user_id", (cid,)) == finals


def test_n3_neither_the_administrator_nor_the_academic_office_closes_returns_or_opens_a_retake(app_db, world):
    for who in (world["admin"], world["ao"]):
        for act, body in (("close", {}), ("return", {"note": "Qaytarılır"}), ("retake", {"student_ids": [world["ids"]["at.b"]]})):
            traced(who, who.post(f"/api/journal/statements/{world['sheet']}/{act}", body), 403)
    assert q("SELECT status FROM grade_statements WHERE id=?", (world["sheet"],))[0]["status"] == "closed"
    assert not q("SELECT 1 FROM grade_statements WHERE course_id=? AND attempt_no>1", (world["course"],))


def test_n5_a_retake_is_written_only_on_its_own_sheet(app_db, world):
    t, b, cid = world["teacher"], world["ids"]["at.b"], world["course"]
    traced(t, t.put(f"/api/journal/courses/{cid}/grades", {"cells": [{"student_id": b, "component": "İmtahan", "score": 45}],
                                                          "reason": REASON}), 403)
    r = world["office"].post(f"/api/journal/statements/{world['sheet']}/retake", {"student_ids": [b]})
    assert r.status == 200 and r.json["statement"]["attempt_no"] == 2, r.text
    assert t.put(f"/api/journal/courses/{cid}/grades", {"cells": [{"student_id": b, "component": "İmtahan", "score": 45}]}).status == 200
    assert (cell(world, "at.b", "İmtahan")["attempt_no"], cell(world, "at.b", "İmtahan")["status"]) == (2, "draft")
    r = t.put(f"/api/journal/courses/{cid}/grades", {"cells": [{"student_id": b, "component": "Kollokvium 1", "score": 9}], "reason": REASON})
    assert traced(t, r, 403)["detail"].endswith("statement_closed"), "the semester's components stay closed"
    assert q("SELECT 1 FROM grade_events WHERE kind='retake' AND course_id=?", (cid,))


def test_n6_a_course_given_to_another_teacher_after_its_term_began_is_an_alert(app_db, world):
    admin, cid = world["admin"], world["course"]
    try:
        assert admin.put(f"/api/directory/courses/{cid}", {"teacher_id": uid("t00")}).status == 200
        a = q("SELECT * FROM integrity_alerts WHERE rule='teacher_reassigned' AND course_id=?", (cid,))
        assert a and a[0]["actor_id"] == admin.user["id"] and a[0]["severity"] == "high"
    finally:
        assert admin.put(f"/api/directory/courses/{cid}", {"teacher_id": world["teacher"].user["id"]}).status == 200


def _import(admin, kind, header, rows_, filename="f.csv"):
    import csv
    import io
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(header)
    w.writerows(rows_)
    r = admin.post("/api/admin/import", {"kind": kind, "source": "sis", "filename": filename,
                                         "content_b64": base64.b64encode(out.getvalue().encode()).decode(), "dry_run": False})
    assert r.status == 200 and r.json["error_count"] == 0, r.text
    return r.json


def test_n6_an_import_that_gives_a_course_or_a_unit_to_another_teacher_is_an_alert_too(app_db, world):
    """Task 49 review (SEC-INT-5): the screen import is a second way to the same change; it raises the same alert."""
    admin = world["admin"]                         # the demo term, whose teaching began, under the source's own key
    run("INSERT INTO import_links(kind,source_system,source_id,row_id,source_hash,imported_at) VALUES('terms','sis','tp',?,'-','x')",
        (world["term"]["id"],))
    _import(admin, "users", ["sourcedId", "username", "givenName", "familyName", "role", "identifier", "group", "email"],
            [["ta", "sx.ta", "Ali", "Aliyev", "teacher", "", "", ""], ["tb", "sx.tb", "Bəy", "Bəyli", "teacher", "", "", ""]])
    ch = ["sourcedId", "title", "courseCode", "orgSourcedId", "termSourcedId", "credits", "teacherSourcedId"]
    _import(admin, "courses", ch, [["k9", "Sınaq fənni", "SX-900", "", "tp", "5", "ta"]])
    co = q("SELECT id FROM courses WHERE code='SX-900'")[0]["id"]
    seen = lambda: q("SELECT COALESCE(SUM(count), 0) n FROM integrity_alerts WHERE rule='teacher_reassigned' AND course_id=?",   # noqa: E731
                     (co,))[0]["n"]
    before = seen()
    assert before >= 1, "the term had begun: its first teacher is told too, as a unit's on the directory screen"
    _import(admin, "courses", ch, [["k9", "Sınaq fənni", "SX-900", "", "tp", "5", "tb"]], "c2.csv")
    assert q("SELECT teacher_id FROM courses WHERE id=?", (co,))[0]["teacher_id"] == uid("sx.tb")
    assert seen() == before + 1, "the course's teacher"
    _import(admin, "classes", ["sourcedId", "courseSourcedId", "kind", "subgroup", "groups"], [["cl9", "k9", "seminar", "", ""]])
    eh = ["sourcedId", "classSourcedId", "userSourcedId", "role", "beginDate", "endDate"]
    _import(admin, "enrollments", eh, [["e9", "cl9", "ta", "teacher", "", ""]])
    n = seen()
    _import(admin, "enrollments", eh, [["e9", "cl9", "tb", "teacher", "", ""]], "e2.csv")
    assert seen() == n + 1, "the unit's teacher"


def test_sa15_one_administrator_moves_no_date_of_a_scored_term_and_the_academic_office_s_move_after_its_end_is_an_alert(app_db, world):
    """Task 49 review (SEC-INT-4): the term's exam_end is SA-15's deadline: past it a published score waits for a correction."""
    from zeka.modules.integration import importer
    admin, ao, tid = world["admin"], world["ao"], world["term"]["id"]
    end = q("SELECT exam_end FROM academic_terms WHERE id=?", (tid,))[0]["exam_end"]
    r = admin.put(f"/api/directory/terms/{tid}", {"exam_end": "2099-12-31"})
    assert traced(admin, r, 403)["detail"].endswith("academic_record")
    past = (store.now().date() - timedelta(days=20)).isoformat()
    run("UPDATE academic_terms SET exam_end=? WHERE id=?", (past, tid))
    try:
        traced(admin, admin.put(f"/api/directory/terms/{tid}", {"exam_end": "2099-12-31"}), 403)
        run("INSERT INTO import_links(kind,source_system,source_id,row_id,source_hash,imported_at) VALUES('terms','kts','IMP-T2',?,'-','x')", (tid,))
        t = q("SELECT * FROM academic_terms WHERE id=?", (tid,))[0]
        data = ("sourcedId,title,identifier,startDate,endDate,examStartDate,examEndDate\n"
                f"IMP-T2,{t['name']},{t['code']},{t['teaching_start']},{t['teaching_end']},{t['exam_start']},2099-12-31\n").encode()
        c = store.connect()
        try:
            rep = importer.run(c, "terms", "kts", "t.csv", data, user_id=admin.user["id"], prefer_source=True, screen=True)
        finally:
            c.close()
        assert [x["fields"] for x in rep["conflicts"]] == [["exam_end"]] and "tədris hissəsi" in rep["conflicts"][0]["reason"]["az"], rep
        assert q("SELECT exam_end FROM academic_terms WHERE id=?", (tid,))[0]["exam_end"] == past, "no import moves it"
        n = len(q("SELECT 1 FROM integrity_alerts WHERE rule='after_close' AND detail LIKE ?", (f"term {tid} ·%",)))
        assert ao.put(f"/api/directory/terms/{tid}", {"exam_end": end}).status == 200, "the academic office moves it"
        assert len(q("SELECT 1 FROM integrity_alerts WHERE rule='after_close' AND detail LIKE ?", (f"term {tid} ·%",))) == n + 1
    finally:
        run("UPDATE academic_terms SET exam_end=? WHERE id=?", (end, tid))


def test_n8_an_appeal_counts_once_and_the_change_log_is_never_rewritten(app_db, world):
    a = world["ids"]["at.a"]
    appeal = run("INSERT INTO requests(type_code,student_id,data,status,created_at) VALUES('grade_appeal',?,'{}','submitted','x')", (a,))
    assert ask(world, "at.a", "Sərbəst iş 1", 5, "41/H", appeal_id=appeal).status == 200
    traced(world["teacher"], ask(world, "at.a", "Sərbəst iş 2", 5, "41/H", appeal_id=appeal), 400)
    c = store.connect()
    try:
        for sql in ("UPDATE grade_changes SET reason='apellyasiya' WHERE user_id=?", "DELETE FROM grade_changes WHERE user_id=?"):
            with pytest.raises(sqlite3.IntegrityError):
                c.execute(sql, (a,))
            c.rollback()
    finally:
        c.close()


def test_n9_a_cancelled_lesson_moves_no_closed_final_and_a_closed_term_s_lessons_do_not_change(app_db, world):
    admin, ao = world["admin"], world["ao"]
    before = final(world, "at.c")
    held = run("INSERT INTO lessons(course_id,day,start,end,kind,unit_id,teacher_id,academic_hours,slot_day,slot_start) "
               "SELECT course_id,date(day,'-2 days'),start,end,kind,unit_id,teacher_id,academic_hours,date(day,'-2 days'),slot_start "
               "FROM lessons WHERE id=?", (world["lessons"][1],))          # held, not marked: a lesson that can still be cancelled
    assert admin.post(f"/api/lessons/{held}/cancel", {"reason": "Sınaq üçün ləğv"}).status == 200
    assert final(world, "at.c") == before, "a closed row's final is the frozen one"
    nxt = q("SELECT * FROM academic_terms WHERE teaching_start>? ORDER BY teaching_start LIMIT 1", (world["term"]["teaching_start"],))[0]
    course = q("SELECT id FROM courses WHERE term_id=? LIMIT 1", (nxt["id"],))[0]["id"]
    lid = run("INSERT INTO lessons(course_id,day,start,end,kind,status) VALUES(?,?,'09:00','10:20','Mühazirə','scheduled')",
              (course, nxt["teaching_start"]))
    assert ao.post(f"/api/academic/terms/{nxt['id']}/close").status == 200
    r = admin.post(f"/api/lessons/{lid}/cancel", {"reason": "Bağlı semestr"})
    assert traced(admin, r, 403)["detail"].endswith("term_closed")
    assert q("SELECT status FROM lessons WHERE id=?", (lid,))[0]["status"] == "scheduled"


def test_a_department_head_lists_its_own_department_s_statements_only(app_db, world):
    """SA-18, SA-32: the list is filtered in SQL by the head's grants, each found by its index (0499)."""
    listed = app_db.client("dept_head").get("/api/journal/statements?status=closed").json["items"]
    assert any(x["id"] == world["sheet"] for x in listed), "a grant of department 1 covers AT-101"
    other = world["admin"].post("/api/directory/users", {"username": "at.head2", "full_name": "Başqa kafedra", "role": "dept_head",
                                                         "department_id": 2}).json["id"]
    run("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_at) VALUES(?,'dept_head','department',2,'x')", (other,))
    head2 = _as(app_db, "dept_head", "at.head2")
    assert not [x for x in head2.get("/api/journal/statements").json["items"] if x["course_id"] == world["course"]]
    assert head2.get(f"/api/journal/statements/{world['sheet']}").status == 404


# ---------------------------------------------------------------- SA-18: an id outside one's scope reads as one that does not exist
@pytest.fixture(scope="module")
def targets(app_db, world):
    """A request waiting for the dean's office, a scheme proposal and an alert of AT-101, besides the closed statement and its
    order: what the parametrised attacks aim at."""
    r = ask(world, "at.c", "Kollokvium 2", 3, "41/H")
    assert r.status == 200, r.text
    grading = world["admin"].get("/api/admin/settings").json["grading"]
    pid = run("INSERT INTO scheme_proposals(section,value,effective_term_id,status,proposed_by,proposed_at) VALUES('grading',?,?,'pending',?,'x')",
              (json.dumps(grading), world["term"]["id"], world["admin"].user["id"]))
    alert = q("SELECT id FROM integrity_alerts WHERE course_id=? ORDER BY id LIMIT 1", (world["course"],))[0]["id"]
    return {"sheet": world["sheet"], "kid": r.json["id"], "order": world["order"], "proposal": pid, "alert": alert,
            "course": world["course"], "student": world["ids"]["at.a"]}


AIMS = [  # (method, path, body): the path names its targets; the one aimed at is the last, replaced by an id that does not exist
    ("GET", "/api/journal/statements/{sheet}", None),
    ("POST", "/api/journal/statements/{sheet}/close", {}),
    ("POST", "/api/journal/statements/{sheet}/return", {"note": "Qaytarılır"}),
    ("POST", "/api/journal/statements/{sheet}/retake", {"student_ids": []}),
    ("POST", "/api/journal/corrections/{kid}/approve", {}),
    ("POST", "/api/journal/corrections/{kid}/reject", {"note": "Rədd edilir"}),
    ("POST", "/api/journal/corrections/{kid}/cancel", {}),
    ("GET", "/api/academic/orders/{order}/file", None),
    ("POST", "/api/academic/schemes/{proposal}/approve", {}),
    ("POST", "/api/academic/schemes/{proposal}/reject", {"note": "Rədd edilir"}),
    ("POST", "/api/integrity/alerts/{alert}/ack", {"note": "Baxıldı"}),
    ("GET", "/api/integrity/ledger?course={course}&student={student}", None),      # a student of a course the caller may read
]
WHO = ["office2", "leyla", "t00", "student", "admin"]


@pytest.mark.parametrize("who", WHO)
@pytest.mark.parametrize("method, path, body", AIMS, ids=[f"{m} {p.split('{')[0]}" for m, p, _ in AIMS])
def test_sa18_another_faculty_course_group_a_student_or_the_administrator_reach_nothing(app_db, world, targets, who, method, path, body):
    if who == "admin" and method == "GET":
        pytest.skip("the administrator reads the academic record (I-04)")
    client = app_db.client("student") if who == "student" else app_db.client("admin") if who == "admin" else world[who]
    before = (q("SELECT status FROM grade_statements WHERE id=?", (targets["sheet"],)), q("SELECT status FROM grade_corrections WHERE id=?", (targets["kid"],)),
              q("SELECT status FROM scheme_proposals WHERE id=?", (targets["proposal"],)), q("SELECT ack_at FROM integrity_alerts WHERE id=?", (targets["alert"],)))
    aimed = client.request(method, path.format(**targets), body)
    aim = path.rsplit("{", 1)[1].split("}")[0]
    missing = client.request(method, path.format(**{**targets, aim: 999999}), body)
    assert aimed.status in (403, 404), (who, path, aimed.status, aimed.text)
    assert (aimed.status, aimed.body) == (missing.status, missing.body), "out of scope answers as an id that does not exist"
    if method != "GET":
        traced(client, aimed, aimed.status)
    assert before == (q("SELECT status FROM grade_statements WHERE id=?", (targets["sheet"],)), q("SELECT status FROM grade_corrections WHERE id=?", (targets["kid"],)),
                      q("SELECT status FROM scheme_proposals WHERE id=?", (targets["proposal"],)), q("SELECT ack_at FROM integrity_alerts WHERE id=?", (targets["alert"],)))


def test_sa18_a_dean_s_office_reads_the_ledger_of_its_own_faculty_s_students_only(app_db, world):
    """Task 49 review (SEC-INT-6): AT-101 is the demo office's faculty's course; at.d of AT-2 is the other faculty's: the
    demo office reads none of at.d's events, the other faculty's office reads them (and only them)."""
    cid, d = world["course"], world["ids"]["at.d"]
    mine = world["office"].get(f"/api/integrity/ledger?course={cid}")
    assert mine.status == 200 and mine.json["items"] and d not in {x["user_id"] for x in mine.json["items"]}
    named = world["office"].get(f"/api/integrity/ledger?course={cid}&student={d}")
    missing = world["office"].get(f"/api/integrity/ledger?course={cid}&student=999999")
    assert named.status == missing.status == 404 and named.body == missing.body
    theirs = world["office2"].get(f"/api/integrity/ledger?course={cid}")
    assert theirs.status == 200 and {x["user_id"] for x in theirs.json["items"]} - {None} == {d}
    assert world["office2"].get(f"/api/integrity/ledger?course={cid}&student={d}").json["total"] >= 1


# ---------------------------------------------------------------- N2, N7, N10: one administrator, in prod
@pytest.fixture
def admins(app_db, monkeypatch):
    """Prod: two administrators signed in with their password and second factor (tests/integration/staff_accounts.py)."""
    from tests.integration.staff_accounts import patch_clock, secure, sign_in
    from zeka.core import config
    patch_clock(monkeypatch)
    monkeypatch.setattr(config, "MODE", "prod")
    monkeypatch.delenv("ZEKA_SMTP_HOST", raising=False)
    out = []
    for name in ("atk.alpha", "atk.beta"):
        secret = secure(name, "admin")
        out.append((sign_in(app_db, name, secret), secret))
    return out


def test_n2_one_administrator_neither_links_an_identity_to_a_staff_account_nor_changes_single_sign_on(app_db, admins):
    from tests.integration.staff_accounts import code
    (a, secret), _ = admins
    teacher = uid("rauf")
    traced(a, a.post(f"/api/admin/users/{teacher}/sso", {"sub": "admin-own-sub"}), 409)
    assert not q("SELECT 1 FROM sso_identities WHERE sub='admin-own-sub'")
    value = {"enabled": True, "issuer": "https://idp.example.org", "client_id": "zeka", "label": "AzTU"}
    traced(a, a.put("/api/admin/settings/sso", {"value": value, "code": code(secret)}), 409)
    assert not q("SELECT 1 FROM settings WHERE key='sso' AND value LIKE '%idp.example.org%'")


def test_n7_nobody_is_given_a_way_into_a_student_s_account_while_the_student_sits_an_exam(app_db, admins):
    (a, _), _ = admins
    student = uid("at.d")
    t = store.iso(store.now())
    exam = run("INSERT INTO exams(course_id, title, opens_at, closes_at, duration_min, plan, status, secret, created_by, created_at) "
               "VALUES(?, 'N7', ?, ?, 60, '{}', 'open', 'x', ?, ?)", (COURSE, t, t, a.user["id"], t))
    run("INSERT INTO exam_roster(exam_id, student_id, status, added_at) VALUES(?, ?, 'allowed', ?)", (exam, student, t))
    before = q("SELECT password_hash FROM users WHERE id=?", (student,))
    try:
        traced(a, a.post(f"/api/admin/users/{student}/temp-password"), 409)
        assert q("SELECT password_hash FROM users WHERE id=?", (student,)) == before
    finally:
        run("UPDATE exams SET status='closed' WHERE id=?", (exam,))


def test_n10_a_staff_account_imported_from_the_screen_gets_no_way_in_and_is_an_alert(app_db, admins):
    (a, _), _ = admins
    csv = "sourcedId,username,givenName,familyName,role,email\nT-88,atk.yeni,Yeni,Müəllim,teacher,atk.yeni@aztu.edu.az\n".encode()
    r = a.post("/api/admin/import", {"kind": "users", "source": "hr", "filename": "users.csv", "content_b64": base64.b64encode(csv).decode(),
                                     "dry_run": False, "prefer_source": True})
    assert r.status == 200, r.text
    made = q("SELECT id, password_hash, role FROM users WHERE username='atk.yeni'")[0]
    assert made["role"] == "teacher" and made["password_hash"] is None, "its first way in is the two administrators' request"
    assert q("SELECT 1 FROM integrity_alerts WHERE rule='staff_account' AND actor_id=? AND detail LIKE 'import%'", (a.user["id"],))
