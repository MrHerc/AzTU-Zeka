"""«Cədvəlim» on the teacher's syllabus page (the owner's decision of 2026-12-04: the teacher records the hours that suit
them, the dean's office approves them, then the teacher writes the syllabus): the teacher's approved availability of the
course's term and the course's lessons of the term, week by week, so the weekly plan shows each week's dates."""
from datetime import date, timedelta

from zeka.legacy import store


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def test_the_teacher_sees_the_approved_times_and_the_course_lessons_week_by_week(app_db):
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
    start = first - timedelta(days=first.isoweekday() - 1)              # week 1 is the week of the first teaching day
    for w in mine["weeks"]:
        assert w["lessons"] and all((date.fromisoformat(x["day"]) - start).days // 7 + 1 == w["week"] for x in w["lessons"]), w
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
    assert office.post(f"{grid}/decide", {"approve": True}).status == 200
    shown = teacher.get(path).json["availability"]
    assert shown["approved_at"] and shown["cells"] == [{"weekday": 6, "period": 1, "level": "unavailable", "weeks": "all", "note": None}]
    assert shown["days"] and shown["periods"] and len(shown["times"]) == shown["periods"]
    # review of 2026-12-04, row 4: saving the same grid again changes nothing, so the approval stays
    assert teacher.put(grid, {"cells": cells}).json["status"] == "saved"
    again = teacher.get(path).json["availability"]
    assert again["approved_at"] == shown["approved_at"] and not again["waiting"] and again["cells"] == shown["cells"]
    assert teacher.put(grid, {"cells": [{"weekday": 6, "period": 2, "level": "unavailable"}]}).json["status"] == "saved"
    assert teacher.get(path).json["availability"]["approved_at"] is None                 # a real change needs a new approval


def test_only_the_course_s_teacher_reads_it(app_db):
    other = q("SELECT id FROM courses WHERE teacher_id<>(SELECT id FROM users WHERE username='rauf') ORDER BY id LIMIT 1")[0]["id"]
    assert app_db.client("teacher").get(f"/api/timetable/courses/{other}/mine").status == 403
    mine = q("SELECT id FROM courses WHERE teacher_id=(SELECT id FROM users WHERE username='rauf') ORDER BY id LIMIT 1")[0]["id"]
    assert app_db.client("student").get(f"/api/timetable/courses/{mine}/mine").status == 403
    assert app_db.client("teacher").get("/api/timetable/courses/999999/mine").status == 404
