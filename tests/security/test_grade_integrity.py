"""Grade, attendance and exam integrity (Task 49): each attack the audit of 2026-12-06 confirmed, now refused and traced.

Demo course 1 (ELM-2105) is in the demo department head's department and taught by the demo teacher."""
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
    ("PUT", "/api/exams/1/scores/{student}", lambda w: {"score": 50, "reason": "Administrator düzəlişi", "basis": "order", "order": "1"}),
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
