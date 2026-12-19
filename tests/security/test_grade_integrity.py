"""Grade, attendance and exam integrity (Task 49): each attack the audit of 2026-12-06 confirmed, now refused and traced.

Demo course 1 (ELM-2105) is in the demo department head's department and taught by the demo teacher."""
import base64

import pytest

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
    assert r.status == 403, (path, r.status, r.text)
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
    assert admin.post(f"/api/admin/users/{leader}/roles", {"role": role}).status == 400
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
        files[name] = s.post("/api/files", {"filename": f"{name}.pdf", "content_b64": base64.b64encode(store.demo_pdf([name])).decode()}).json["id"]
        assert s.post(f"/api/assignments/{a}/submit", {"text": name, "file_id": files[name]}).status == 200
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
    assert leyla.get(f"/api/files/{seminar['files']['s1.a']}").status in (403, 404)
    assert leyla.post(f"/api/submissions/{seminar['subs']['s1.a']}/grade", {"score": 5}).status == 404
    assert leyla.get(f"/api/submissions/{seminar['subs']['s1.b']}").status == 200
    assert leyla.get(f"/api/files/{seminar['files']['s1.b']}").status == 200
    assert leyla.post(f"/api/submissions/{seminar['subs']['s1.b']}/grade", {"score": 4}).status == 200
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
