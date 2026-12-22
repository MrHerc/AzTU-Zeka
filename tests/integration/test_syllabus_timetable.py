"""«Cədvəlim» on the syllabus page (the owner's decision of 2026-12-04: the teacher records the hours that suit
them, the dean's office approves them, then the teacher writes the syllabus): the teacher's approved availability of the
course's term and the course's lessons of the term, by teaching week (7-day blocks from the first teaching day, the
weekly plan's weeks), so the weekly plan shows each week's dates. A reviewer whose scope covers the course reads the
head teacher's; a unit's teacher only their own; the dean's office's return note only its owner and the dean's office."""
from datetime import date, timedelta

from zeka.legacy import store
from zeka.modules.timetable import domain

T = "2026-11-01T09:00:00"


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


def test_the_teacher_sees_the_approved_times_and_the_course_lessons_by_teaching_week(app_db):
    teacher, office = app_db.client("teacher"), app_db.client("office")
    me = teacher.user["id"]
    co = q("SELECT id, term_id FROM courses WHERE teacher_id=? AND term_id IS NOT NULL ORDER BY id LIMIT 1", (me,))[0]
    path = f"/api/timetable/courses/{co['id']}/mine"
    r = teacher.get(path)
    assert r.status == 200, r.text
    mine = r.json
    assert mine["term"]["id"] == co["term_id"] and mine["availability"]["approved_at"] is None and mine["availability"]["cells"] == []
    assert mine["weeks"], "the demo course has lessons in its term"
    first = date.fromisoformat(mine["term"]["teaching_start"])
    for w in mine["weeks"]:                                             # week 1 holds the first teaching day and the 6 after it
        assert w["lessons"] and all((date.fromisoformat(x["day"]) - first).days // 7 + 1 == w["week"] for x in w["lessons"]), w
    held = q("SELECT COUNT(*) n FROM lessons WHERE course_id=? AND status<>'cancelled' AND day BETWEEN ? AND ?",
             (co["id"], mine["term"]["teaching_start"], mine["term"]["teaching_end"]))[0]["n"]
    assert sum(len(w["lessons"]) for w in mine["weeks"]) == held
    grid = f"/api/timetable/build/{co['term_id']}/teachers/{me}/availability"
    first_look = teacher.get(grid).json                    # review of 2026-12-04, row 3: a fresh demo's teacher writes at once
    assert first_look["editable"] is True and first_look["due"] >= "2026-11-19", first_look["due"]
    cells = [{"weekday": 6, "period": 1, "level": "unavailable"}]
    assert teacher.put(grid, {"cells": cells}).status == 200
    assert teacher.post(f"{grid}/confirm", {}).status == 200
    assert teacher.get(path).json["availability"]["waiting"] is True
    assert office.post(f"{grid}/decide", {"approve": True, "stamp": office.get(grid).json["stamp"]}).status == 200
    shown = teacher.get(path).json["availability"]
    assert shown["approved_at"] and shown["cells"] == [{"weekday": 6, "period": 1, "level": "unavailable", "weeks": "all", "note": None}]
    assert shown["days"] and shown["periods"] and len(shown["times"]) == shown["periods"]
    # review of 2026-12-04, row 4: saving the same grid again changes nothing, so the approval stays
    assert teacher.put(grid, {"cells": cells}).json["status"] == "saved"
    again = teacher.get(path).json["availability"]
    assert again["approved_at"] == shown["approved_at"] and not again["waiting"] and again["cells"] == shown["cells"]
    # S9: the department head covering the course reads the head teacher's approved times (C14: shown, never a block)
    head = app_db.client("dept_head")
    seen = head.get(path)
    assert seen.status == 200 and seen.json["availability"]["cells"] == shown["cells"] and seen.json["weeks"] == mine["weeks"]
    assert teacher.put(grid, {"cells": [{"weekday": 6, "period": 2, "level": "unavailable"}]}).json["status"] == "saved"
    assert teacher.get(path).json["availability"]["approved_at"] is None                 # a real change needs a new approval


def test_a_term_that_starts_on_a_tuesday_has_no_sixteenth_week(app_db):
    # the «16-cı həftə» of «Cədvəlim»: Monday weeks gave a 15-week term starting on a Tuesday a 16th week
    teacher = app_db.client("teacher")
    start = date(2027, 9, 14)                                           # a Tuesday
    assert start.isoweekday() == 2
    end = start + timedelta(days=15 * 7 - 1)
    tid = run("INSERT INTO academic_terms(code,name,teaching_start,teaching_end,exam_start,exam_end,active,created_at,updated_at) "
              "VALUES('2027-TP','Çərşənbə axşamı semestri',?,?,?,?,0,?,?)", (start.isoformat(), end.isoformat(),
                                                                          (end + timedelta(days=7)).isoformat(), (end + timedelta(days=30)).isoformat(), T, T))
    cid = run("INSERT INTO courses(code,name,teacher_id,credits,color,department_id,term_id,active,created_at,updated_at) "
              "VALUES('TW-1','Həftə sınağı',?,5,'#777',1,?,1,?,?)", (teacher.user["id"], tid, T, T))
    monday = start + timedelta(days=6)
    for k in range(15):
        d = (monday + timedelta(days=7 * k)).isoformat()
        run("INSERT INTO lessons(course_id,day,start,end,kind,teacher_id,academic_hours,slot_day,slot_start) VALUES(?,?,'09:00','10:20','Mühazirə',?,2,?,'09:00')",
            (cid, d, teacher.user["id"], d))
    weeks = [w["week"] for w in teacher.get(f"/api/timetable/courses/{cid}/mine").json["weeks"]]
    assert weeks == list(range(1, 16)), weeks
    assert domain.teaching_week(monday, start) == 1 and domain.week_no(monday, start) == 2


def test_who_reads_whose_times(app_db):
    # SA-10: a unit's teacher reads only their own times; a reviewer the head's, in scope; the return note its owner's
    teacher, admin = app_db.client("teacher"), app_db.client("admin")
    term = q("SELECT * FROM academic_terms WHERE active=1")[0]
    head_teacher = q("SELECT id FROM users WHERE role='teacher' AND id<>? AND status='active' ORDER BY id LIMIT 1", (teacher.user["id"],))[0]["id"]
    cid = admin.post("/api/directory/courses", {"code": "TW-2", "name": "Kimin vaxtları", "credits": 4, "term_id": term["id"],
                                                "teacher_id": head_teacher, "department_id": 1}).json["id"]
    admin.post("/api/directory/units", {"course_id": cid, "kind": "lab", "teacher_id": teacher.user["id"]})
    for who, cell in ((head_teacher, 3), (teacher.user["id"], 4)):
        run("INSERT OR REPLACE INTO tt_availability(term_id,subject_type,subject_id,weekday,period,level,updated_by,updated_at) "
            "VALUES(?,'teacher',?,1,?,'unavailable',?,?)", (term["id"], who, cell, who, T))
        run("INSERT OR REPLACE INTO tt_availability_status(term_id,teacher_id,approved_at,approved_by,return_note) VALUES(?,?,?,1,?)",
            (term["id"], who, T, f"Qeyd {who}"))
    path = f"/api/timetable/courses/{cid}/mine"
    own = teacher.get(path).json["availability"]
    mine = {(x["weekday"], x["period"]) for x in own["cells"]}
    assert (1, 4) in mine and (1, 3) not in mine and own["return_note"] == f"Qeyd {teacher.user['id']}", "the unit teacher's own"
    head = app_db.client("dept_head").get(path).json["availability"]
    assert [x["period"] for x in head["cells"]] == [3] and head["return_note"] is None, "the head teacher's, without the note"
    office = app_db.client("office").get(path).json["availability"]
    assert [x["period"] for x in office["cells"]] == [3] and office["return_note"] == f"Qeyd {head_teacher}"
    assert set(head) == {"approved_at", "waiting", "return_note", "cells", "days", "periods", "times"}, "no person's name, e-mail or id"
    assert app_db.client("leader").get(path).status == 403
    # another faculty's course: 404 for the dean's office, the department head and a faculty-scoped academic office
    fac = run("INSERT INTO faculties(code,name,active,created_at,updated_at) VALUES('TWF','Uzaq fakültə',1,?,?)", (T, T))
    dep = run("INSERT INTO departments(faculty_id,code,name,active,created_at,updated_at) VALUES(?,'TWD','Uzaq kafedra',1,?,?)", (fac, T, T))
    far = admin.post("/api/directory/courses", {"code": "TW-3", "name": "Uzaq fənn", "credits": 4, "term_id": term["id"],
                                                "teacher_id": head_teacher, "department_id": dep}).json["id"]
    for role in ("office", "dept_head"):
        assert app_db.client(role).get(f"/api/timetable/courses/{far}/mine").status == 404, role
    nigar = q("SELECT id FROM users WHERE username='nigar'")[0]["id"]
    run("UPDATE role_grants SET scope_type='faculty', scope_id=1 WHERE user_id=? AND role='academic_office'", (nigar,))
    try:
        scoped = app_db.client("office")
        assert scoped.post("/api/me/role", {"role": "academic_office"}).status == 200
        assert scoped.get(f"/api/timetable/courses/{far}/mine").status == 404 and scoped.get(path).status == 200
    finally:
        run("UPDATE role_grants SET scope_type=NULL, scope_id=NULL WHERE user_id=? AND role='academic_office'", (nigar,))


def test_only_the_course_s_teacher_reads_it(app_db):
    other = q("SELECT id FROM courses WHERE teacher_id<>(SELECT id FROM users WHERE username='rauf') ORDER BY id LIMIT 1")[0]["id"]
    assert app_db.client("teacher").get(f"/api/timetable/courses/{other}/mine").status == 403
    mine = q("SELECT id FROM courses WHERE teacher_id=(SELECT id FROM users WHERE username='rauf') ORDER BY id LIMIT 1")[0]["id"]
    assert app_db.client("student").get(f"/api/timetable/courses/{mine}/mine").status == 403
    assert app_db.client("teacher").get("/api/timetable/courses/999999/mine").status == 404
