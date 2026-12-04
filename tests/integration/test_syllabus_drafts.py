"""The assistant's first syllabus drafts (2026-12-04): queued by a Forma №3 import or the overview's button, saved by the
job syllabus.drafts for the head teacher, once per course."""
from __future__ import annotations

import json

from zeka.legacy import store
from zeka.modules.syllabus import service


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def work():
    c = store.connect()
    try:
        return service.drafts_work(c)
    finally:
        c.close()


def test_a_course_with_units_and_no_syllabus_gets_one_draft_for_its_head(app_db):
    admin, teacher, office = app_db.client("admin"), app_db.client("teacher"), app_db.client("academic_office")
    term = q("SELECT * FROM academic_terms WHERE active=1")[0]
    cid = admin.post("/api/directory/courses", {"code": "SD-101", "name": "Layihə sınağı", "credits": 5, "term_id": term["id"],
                                                "teacher_id": teacher.user["id"]}).json["id"]
    c = store.connect()
    c.execute("UPDATE courses SET description=? WHERE id=?", ("Elektrik dövrələri, Kirxhof qanunları, keçid prosesləri", cid))
    c.commit()                                       # the registry's description is the draft's only content here
    c.close()
    for kind, hours in (("lecture", 30), ("seminar", 15), ("lab", 15)):
        uid = admin.post("/api/directory/units", {"course_id": cid, "kind": kind, "teacher_id": teacher.user["id"]}).json["id"]
        c = store.connect()
        c.execute("UPDATE teaching_units SET hours=?, students=25 WHERE id=?", (hours, uid))   # as the Forma №3 import writes them
        c.commit()
        c.close()
    c = store.connect()
    try:
        assert service.queue_drafts(c, [cid, cid]) == 1 and service.queue_drafts(c, [cid]) == 0, "queued once"
        c.commit()
    finally:
        c.close()
    for _ in range(40):                              # other queued demo courses go first, five per run
        work()
        if q("SELECT 1 FROM syllabus_versions WHERE course_id=?", (cid,)):
            break
    v = q("SELECT * FROM syllabus_versions WHERE course_id=?", (cid,))
    assert len(v) == 1 and v[0]["author_id"] == teacher.user["id"] and v[0]["status"] == "draft"
    assert json.loads(v[0]["source"]) == service.DRAFT_SOURCE
    assert json.loads(v[0]["data"])["workload"], "the hours come from the units"
    notes = q("SELECT * FROM notifications WHERE user_id=? AND link=?", (teacher.user["id"], f"/teacher/syllabus?course={cid}"))
    assert len(notes) == 1 and "Sillabus layihəsi hazırdır" in notes[0]["title"]
    # the overview's button: the course has a syllabus now, so it is never queued again, and the call is audited
    r = office.post("/api/syllabi/drafts", {"term": term["id"]})
    assert r.status == 200 and isinstance(r.json["queued"], int)
    for _ in range(40):
        if work() == "drafts 0":
            break
    assert len(q("SELECT 1 FROM syllabus_versions WHERE course_id=?", (cid,))) == 1, "never a second draft"
    assert len(q("SELECT 1 FROM notifications WHERE user_id=? AND link=?", (teacher.user["id"], f"/teacher/syllabus?course={cid}"))) == 1
    assert q("SELECT 1 FROM audit WHERE action='syllabus_drafts_queued'")
    assert office.post("/api/syllabi/drafts", {"term": 999999}).status == 404
    assert office.post("/api/syllabi/drafts", {"term": "x"}).status == 400
    for role in ("teacher", "student", "admin", "leader"):
        assert app_db.client(role).post("/api/syllabi/drafts", {"term": term["id"]}).status == 403, role


def test_a_course_with_nothing_to_draft_from_gets_no_invented_draft_and_its_head_is_told_once(app_db):
    admin, teacher = app_db.client("admin"), app_db.client("teacher")
    term = q("SELECT * FROM academic_terms WHERE active=1")[0]
    cid = admin.post("/api/directory/courses", {"code": "SD-102", "name": "Boş fənn", "credits": 3, "term_id": term["id"],
                                                "teacher_id": teacher.user["id"]}).json["id"]
    uid = admin.post("/api/directory/units", {"course_id": cid, "kind": "lecture", "teacher_id": teacher.user["id"]}).json["id"]
    c = store.connect()
    try:
        c.execute("UPDATE teaching_units SET hours=30, students=25 WHERE id=?", (uid,))
        assert service.queue_drafts(c, [cid]) == 1
        c.commit()
    finally:
        c.close()
    for _ in range(40):
        work()
        if q("SELECT 1 FROM audit WHERE action='syllabus_draft_needs_content' AND entity LIKE ?", ("%SD-102%",)):
            break
    assert not q("SELECT 1 FROM syllabus_versions WHERE course_id=?", (cid,)), "no outcome is invented for an empty course"
    told = q("SELECT 1 FROM notifications WHERE user_id=? AND link=?", (teacher.user["id"], f"/teacher/syllabus?course={cid}"))
    assert len(told) == 1
