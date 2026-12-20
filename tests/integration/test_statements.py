"""Grade statements, retake sheets, corrections, schemes and the term's close (Task 49, batch B2: I-11 to I-16).

Course VD-101 of the demo term: the demo teacher's lecture for groups VD-1 (the demo dean's office's faculty: vd.a, vd.b,
vd.c) and VD-2 (another faculty: vd.d); six lessons held, vd.b absent from one. The tests build on each other in order:
submit, return, close, the locks, a student enrolled after the close, a retake sheet, corrections, schemes, the term."""
import base64
import json
import sqlite3
from datetime import timedelta

import pytest

from zeka.core import clock, config
from zeka.core.web import HTTPError
from zeka.legacy import store
from zeka.modules.integration import importer
from zeka.modules.journal import service as journal

KEYS = ["Sərbəst iş 1", "Sərbəst iş 2", "Laboratoriya / məşğələ", "Kollokvium 1", "Kollokvium 2", "İmtahan"]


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


def behind(sql, args=(), table="grades"):
    """Someone with the database file: a write with the table's triggers dropped and made again around it."""
    c = store.connect()
    try:
        c.execute("BEGIN IMMEDIATE")
        guards = store.rows(c, "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name=?", (table,))
        for g in guards:
            c.execute(f'DROP TRIGGER "{g["name"]}"')
        c.execute(sql, args)
        for g in guards:
            c.execute(g["sql"])
        c.commit()
    finally:
        c.close()


def signed_in(app_db, key: str, username: str):
    """A session of another account through a demo login key (the demo names one account per key)."""
    logins = q("SELECT value FROM settings WHERE key='demo_logins'")[0]["value"]
    run("UPDATE settings SET value=json_set(value, ?, ?) WHERE key='demo_logins'", (f"$.{key}", username))
    try:
        return app_db.client(key)
    finally:
        run("UPDATE settings SET value=? WHERE key='demo_logins'", (logins,))


@pytest.fixture(scope="module")
def world(app_db):
    return build_world(app_db)


def build_world(app_db):
    """The module's course, groups, students and lessons (test_statements_review.py builds its own the same way)."""
    admin, teacher, office = app_db.client("admin"), app_db.client("teacher"), app_db.client("office")
    term = q("SELECT * FROM academic_terms WHERE active=1")[0]
    fac = q("SELECT scope_id FROM role_grants WHERE user_id=? AND role='office' AND scope_type='faculty' LIMIT 1",
            (office.user["id"],))[0]["scope_id"]
    other = admin.post("/api/directory/faculties", {"code": "VDF", "name": "Vedomost fakültəsi"}).json["id"]
    dep = q("SELECT id FROM departments WHERE faculty_id=? LIMIT 1", (fac,))[0]["id"]
    ga = admin.post("/api/directory/groups", {"name": "VD-1", "year": 2025, "faculty_id": fac}).json["id"]
    gb = admin.post("/api/directory/groups", {"name": "VD-2", "year": 2025, "faculty_id": other}).json["id"]
    course = admin.post("/api/directory/courses", {"code": "VD-101", "name": "Vedomost sınağı", "credits": 5, "term_id": term["id"],
                                                   "teacher_id": teacher.user["id"], "department_id": dep}).json["id"]
    lec = admin.post("/api/directory/units", {"course_id": course, "kind": "lecture", "teacher_id": teacher.user["id"]}).json["id"]
    admin.put(f"/api/directory/units/{lec}/groups", {"group_ids": [ga, gb]})
    ids = {}
    for name, grp in (("vd.a", ga), ("vd.b", ga), ("vd.c", ga), ("vd.d", gb)):
        ids[name] = admin.post("/api/directory/users", {"username": name, "full_name": f"Vedomost {name}", "role": "student", "group_id": grp,
                                                        "student_no": name.upper()}).json["id"]
        admin.post(f"/api/directory/courses/{course}/enrollments", {"user_id": ids[name]})
    today = store.now().date()
    lessons = []
    for k in range(1, 7):                                   # six held lectures of 2 hours; the sixth has no marks at all
        d = (today - timedelta(days=k)).isoformat()
        lid = run("INSERT INTO lessons(course_id,day,start,end,kind,unit_id,teacher_id,academic_hours,slot_day,slot_start) "
                  "VALUES(?,?,'00:00','00:30','Mühazirə',?,?,2,?,'00:00')", (course, d, lec, teacher.user["id"], d))
        lessons.append(lid)
        if k < 6:
            for n in ("vd.a", "vd.b", "vd.c", "vd.d"):
                run("INSERT INTO attendance(lesson_id,user_id,status) VALUES(?,?,?)", (lid, ids[n], "absent" if n == "vd.b" and k == 2 else "present"))
    ao = admin.post("/api/directory/users", {"username": "vd.ao", "full_name": "Tədris hissəsi VD", "role": "academic_office"}).json["id"]
    of2 = admin.post("/api/directory/users", {"username": "vd.of2", "full_name": "Dekanlıq VD-2", "role": "office"}).json["id"]
    run("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_at) VALUES(?,'office','faculty',?,'x')", (of2, other))
    return {"course": course, "ids": ids, "ga": ga, "gb": gb, "lessons": lessons, "term": term, "teacher": teacher, "office": office,
            "admin": admin, "ao": signed_in(app_db, "office", "vd.ao"), "office2": signed_in(app_db, "office", "vd.of2"),
            "ao_id": ao}


def put(world, cells, reason=None, client=None):
    body = {"cells": [{"student_id": world["ids"][s], "component": k, "score": v} for s, k, v in cells]}
    if reason:
        body["reason"] = reason
    return (client or world["teacher"]).put(f"/api/journal/courses/{world['course']}/grades", body)


def submit(world, group="ga", absent=()):
    return world["teacher"].post(f"/api/journal/courses/{world['course']}/groups/{world[group]}/submit",
                                 {"absent": [world["ids"][n] for n in absent]})


def cell(world, name, key):
    r = q("SELECT * FROM grades WHERE user_id=? AND course_id=? AND component=?", (world["ids"][name], world["course"], key))
    return r[0] if r else None


def final(world, name):
    r = q("SELECT score, letter, passed FROM final_grades WHERE user_id=? AND course_id=?", (world["ids"][name], world["course"]))
    return r[0] if r else None


# ---------------------------------------------------------------- I-11: submit, return, close
def test_a_statement_is_submitted_only_without_drafts_and_with_every_exam_result(app_db, world):
    t = world["teacher"]
    assert put(world, [("vd.a", "Kollokvium 1", 8), ("vd.a", "İmtahan", 40), ("vd.b", "İmtahan", 30)]).status == 200
    r = submit(world, absent=["vd.c"])
    assert r.status == 409 and {x["problem"] for x in r.json["students"]} == {"draft"}
    assert t.post(f"/api/journal/courses/{world['course']}/grades/publish").status == 200
    r = submit(world)
    assert r.status == 409 and r.json["students"] == [{"student_id": world["ids"]["vd.c"], "full_name": "Vedomost vd.c", "problem": "no_result"}]
    assert submit(world, absent=["vd.a"]).status == 400, "a student with an exam score is not absent"
    assert submit(world, absent=["vd.d"]).status == 400, "another group's student"
    r = submit(world, absent=["vd.c"])
    assert r.status == 200 and r.json["statement"]["status"] == "submitted", r.text
    world["sheet"] = r.json["statement"]["id"]
    assert q("SELECT kind FROM grade_events ORDER BY seq DESC LIMIT 1")[0]["kind"] == "submit"
    r = put(world, [("vd.a", "Kollokvium 2", 6)])
    assert r.status == 403 and r.json["code"] == "statement_submitted"
    assert put(world, [("vd.d", "Kollokvium 2", 6)]).status == 200, "the other group's statement is still open"
    assert submit(world, absent=["vd.c"]).status == 409, "already submitted"


def test_the_dean_s_office_returns_it_with_a_note_and_the_teacher_submits_again(app_db, world):
    office, sid = world["office"], world["sheet"]
    assert office.post(f"/api/journal/statements/{sid}/return", {"note": ""}).status == 400
    r = office.post(f"/api/journal/statements/{sid}/return", {"note": "Kollokvium 2 boşdur"})
    assert r.status == 200 and r.json["statement"]["status"] == "open" and r.json["statement"]["returned_note"] == "Kollokvium 2 boşdur"
    assert put(world, [("vd.a", "Kollokvium 2", 6)]).status == 200
    assert world["teacher"].post(f"/api/journal/courses/{world['course']}/grades/publish").status == 200
    assert submit(world, absent=["vd.c"]).status == 200


def test_only_the_faculty_s_dean_s_office_closes_and_another_one_sees_nothing(app_db, world):
    sid = world["sheet"]
    assert world["ao"].post(f"/api/journal/statements/{sid}/close").status == 403, "never the academic office"
    assert world["admin"].post(f"/api/journal/statements/{sid}/close").status == 403, "never the administrator"
    other = world["office2"].post(f"/api/journal/statements/{sid}/close")
    missing = world["office2"].post("/api/journal/statements/999999/close")
    assert other.status == missing.status == 404 and other.body == missing.body, "SA-18: out of scope reads as not found"
    assert world["office2"].get(f"/api/journal/statements/{sid}").status == 404
    r = world["office"].post(f"/api/journal/statements/{sid}/close")
    assert r.status == 200, r.text
    assert r.json["statement"]["status"] == "closed" and r.json["statement"]["document_id"]
    assert world["office"].post(f"/api/journal/statements/{sid}/close").status == 409
    rows = {x["user_id"]: x for x in r.json["rows"]}
    ids = world["ids"]
    assert (rows[ids["vd.a"]]["result"], rows[ids["vd.b"]]["result"], rows[ids["vd.c"]]["result"]) == ("passed", "pass_mark", "absent")
    locks = q("SELECT user_id, component FROM grade_locks WHERE course_id=?", (world["course"],))
    assert len(locks) == 3 * (len(KEYS) + 2) and {x["user_id"] for x in locks} == {ids["vd.a"], ids["vd.b"], ids["vd.c"]}
    doc = q("SELECT * FROM documents WHERE id=?", (r.json["statement"]["document_id"],))[0]
    assert doc["kind"] == "exam_statement" and json.loads(doc["data"])["ledger"]["seq"] > 0
    assert "Sənəd etibarlıdır" in app_db.client().get(f"/verify/{doc['verify_code']}").text
    roots = q("SELECT kind FROM integrity_roots ORDER BY id DESC LIMIT 1")
    assert roots and roots[0]["kind"] == "close", "SA-07: a closing act's own root"
    listing = world["office"].get("/api/journal/statements").json
    assert any(x["id"] == sid and x["status"] == "closed" for x in listing["items"]) and listing["page"] == 1
    assert not any(x["course_id"] == world["course"] and x["group_id"] == world["gb"] for x in listing["items"]), "its own faculty only"


def test_after_the_close_no_score_mark_opening_or_direct_write_changes_a_closed_cell(app_db, world, department_head):
    """V2, V3: every component, the exam cell, the attendance and the opening balance; the database itself too."""
    for key, v in (("Sərbəst iş 1", 4), ("Kollokvium 1", 9), ("İmtahan", 45)):
        r = put(world, [("vd.a", key, v)], reason="Bağlanmadan sonra yazılır")
        assert r.status == 403 and r.json["code"] == "statement_closed", key
    lid = world["lessons"][0]
    r = world["teacher"].put(f"/api/journal/lessons/{lid}/attendance", {"marks": {str(world["ids"]["vd.a"]): "absent"}})
    assert r.status == 403 and r.json["code"] == "statement_closed"
    assert world["teacher"].put(f"/api/journal/lessons/{lid}/attendance", {"marks": {str(world["ids"]["vd.d"]): "late"}}).status == 200
    head = department_head(world["course"])
    r = head.put(f"/api/journal/lessons/{world['lessons'][1]}/attendance", {"marks": {str(world["ids"]["vd.b"]): "present"},
                                                                            "reason": "Müəllimin müraciəti"})
    assert r.status == 403 and r.json["code"] == "statement_closed"
    oid = run("INSERT INTO attendance_opening(student_id,course_id,term_id,held_hours,unexcused_hours,excused_hours,as_of,created_at,updated_at) "
              "VALUES(?,?,?,10,0,0,'2026-09-30','x','x')", (world["ids"]["vd.d"], world["course"], world["term"]["id"]))
    behind("UPDATE attendance_opening SET student_id=? WHERE id=?", (world["ids"]["vd.a"], oid), "attendance_opening")
    assert head.put(f"/api/journal/openings/{oid}", {"held_hours": 10, "unexcused_hours": 2, "excused_hours": 0,
                                                     "reason": "Köhnə jurnal yoxlandı"}).status == 403
    a, course = world["ids"]["vd.a"], world["course"]
    c = store.connect()
    try:
        for sql, args in (("UPDATE grades SET score=10 WHERE user_id=? AND course_id=? AND component='Kollokvium 1'", (a, course)),
                          ("UPDATE final_grades SET score=99 WHERE user_id=? AND course_id=?", (a, course)),
                          ("DELETE FROM final_grades WHERE user_id=? AND course_id=?", (a, course)),
                          ("UPDATE attendance SET status='absent' WHERE user_id=? AND lesson_id=?", (a, lid)),
                          ("INSERT INTO attendance(lesson_id,user_id,status) VALUES(?,?,'absent')", (world["lessons"][5], a)),
                          ("UPDATE attendance_opening SET unexcused_hours=5 WHERE id=?", (oid,)),
                          ("DELETE FROM grade_locks WHERE user_id=? AND course_id=?", (a, course)),
                          ("UPDATE grade_locks SET statement_id=0 WHERE user_id=?", (a,)),
                          ("DELETE FROM grade_statement_rows WHERE user_id=?", (a,)),
                          ("UPDATE grade_statements SET status='open' WHERE id=?", (world["sheet"],))):
            with pytest.raises(sqlite3.IntegrityError):
                c.execute(sql, args)
            c.rollback()
    finally:
        c.close()


def test_a_closed_row_s_final_moves_with_no_cancelled_lesson_or_changed_setting(app_db, world):
    before = final(world, "vd.b")
    r = world["admin"].post(f"/api/lessons/{world['lessons'][5]}/cancel", {"reason": "Sınaq üçün ləğv"})
    assert r.status == 200, r.text
    keep = world["admin"].get("/api/admin/settings").json["journal"]
    assert world["admin"].put("/api/admin/settings/journal", {"value": keep}).status == 200     # refreshes every final grade
    assert final(world, "vd.b") == before


# ---------------------------------------------------------------- SA-14, I-12: a student enrolled after the close, a retake sheet
def test_a_student_enrolled_after_the_close_is_written_only_on_a_later_sheet(app_db, world):
    admin, office = world["admin"], world["office"]
    world["ids"]["vd.e"] = admin.post("/api/directory/users", {"username": "vd.e", "full_name": "Vedomost vd.e", "role": "student",
                                                               "group_id": world["ga"], "student_no": "VD.E"}).json["id"]
    admin.post(f"/api/directory/courses/{world['course']}/enrollments", {"user_id": world["ids"]["vd.e"]})
    r = put(world, [("vd.e", "Kollokvium 1", 7)])
    assert r.status == 403 and r.json["code"] == "statement_closed"
    r = office.post(f"/api/journal/statements/{world['sheet']}/retake", {"student_ids": [world["ids"]["vd.e"]]})
    assert r.status == 200 and r.json["statement"]["attempt_no"] == 2, r.text
    assert put(world, [("vd.e", "Kollokvium 1", 7), ("vd.e", "İmtahan", 45)]).status == 200
    assert world["teacher"].post(f"/api/journal/courses/{world['course']}/grades/publish").status == 200
    assert submit(world).status == 200
    late = r.json["statement"]["id"]
    assert office.post(f"/api/journal/statements/{late}/close").status == 200
    assert len(q("SELECT 1 FROM grade_locks WHERE user_id=? AND course_id=?", (world["ids"]["vd.e"], world["course"]))) == len(KEYS) + 2


def test_a_retake_sheet_reopens_only_the_exam_cell_and_the_final_of_its_students(app_db, world):
    office, sheet = world["office"], world["sheet"]
    eligible = {x["id"]: x["result"] for x in office.get(f"/api/journal/statements/{sheet}").json["eligible"]}
    assert eligible == {world["ids"]["vd.b"]: "pass_mark", world["ids"]["vd.c"]: "absent"}
    assert office.post(f"/api/journal/statements/{sheet}/retake", {"student_ids": [world["ids"]["vd.a"]]}).status == 400, "passed"
    first_doc = q("SELECT document_id FROM grade_statements WHERE id=?", (sheet,))[0]["document_id"]
    r = office.post(f"/api/journal/statements/{sheet}/retake", {"student_ids": [world["ids"]["vd.b"], world["ids"]["vd.c"]]})
    assert r.status == 200 and r.json["statement"]["attempt_no"] == 3
    assert put(world, [("vd.b", "Kollokvium 1", 9)], reason="Təkrar imtahanda yazılır").status == 403, "the semester stays locked"
    assert put(world, [("vd.b", "İmtahan", 48), ("vd.c", "İmtahan", 35)]).status == 200
    exam = cell(world, "vd.b", "İmtahan")
    assert (exam["status"], exam["attempt_no"], exam["exam_id"]) == ("draft", 3, None), "the new attempt's own draft"
    assert world["teacher"].post(f"/api/journal/courses/{world['course']}/grades/publish").status == 200
    assert final(world, "vd.b")["passed"] == 1
    assert submit(world).status == 200
    r = office.post(f"/api/journal/statements/{r.json['statement']['id']}/close")
    assert r.status == 200 and r.json["statement"]["document_id"] != first_doc
    assert q("SELECT superseded_doc FROM documents WHERE id=?", (first_doc,))[0]["superseded_doc"] is None, "attempt 1's document stays"
    assert put(world, [("vd.b", "İmtahan", 40)], reason="Bağlanmadan sonra yazılır").status == 403


# ---------------------------------------------------------------- I-14: the registry of orders and the corrections
def order(world, no="77/K", day="2026-11-10", client=None):
    client = client or world["ao"]
    up = client.post("/api/files", {"filename": "emr.pdf", "content_b64": base64.b64encode(store.demo_pdf(["EMR " + no])).decode()})
    assert up.status == 200, up.text
    f = up.json["id"]
    return client.post("/api/academic/orders", {"order_no": no, "order_date": day, "kind": "grade_correction",
                                                "subject": "Bal düzəlişi", "file_id": f})


def ask(world, name="vd.a", key="Kollokvium 1", new=9, no="77/K", day="2026-11-10", client=None, **kw):
    return (client or world["teacher"]).post("/api/journal/corrections", {"statement_id": world["sheet"], "student_id": world["ids"][name],
                                                                         "component": key, "new": new, "reason": "Yazılı işin yenidən yoxlanması",
                                                                         "order_no": no, "order_date": day, **kw})


def test_the_registry_takes_an_order_with_its_own_scanned_file_once(app_db, world):
    ao = world["ao"]
    assert world["office"].post("/api/academic/orders", {}).status == 403, "the registry is the academic office's"
    theirs = world["teacher"].post("/api/files", {"filename": "x.pdf", "content_b64": base64.b64encode(store.demo_pdf(["X"])).decode()}).json["id"]
    assert ao.post("/api/academic/orders", {"order_no": "1/A", "order_date": "2026-11-10", "subject": "Bal", "file_id": theirs}).status == 400
    assert order(world, day="2099-01-01").status == 400, "a date to come"
    r = order(world)
    assert r.status == 200, r.text
    world["order"] = r.json["id"]
    assert order(world).status == 409


def test_a_correction_needs_the_dean_s_office_and_then_the_academic_office_with_a_registered_order(app_db, world):
    t, office, ao = world["teacher"], world["office"], world["ao"]
    assert ask(world, no="404/X").status == 400, "not in the registry"
    assert ask(world, reason="xxx").status == 400
    assert ask(world, key="Davamiyyət").status == 400
    r = ask(world)
    assert r.status == 200 and r.json["status"] == "requested", r.text
    kid = r.json["id"]
    assert ask(world).status == 409, "one open request per cell"
    assert world["office2"].post(f"/api/journal/corrections/{kid}/approve").status == 404
    assert t.post(f"/api/journal/corrections/{kid}/approve").status == 403
    assert ao.post(f"/api/journal/corrections/{kid}/approve").status == 409, "the dean's office first"
    r = office.post(f"/api/journal/corrections/{kid}/approve")
    assert r.status == 200 and r.json["status"] == "office_ok"
    assert office.post(f"/api/journal/corrections/{kid}/approve").status == 403, "who approved a step does not approve the next"
    registrar = app_db.client("office")
    assert registrar.post("/api/me/role", {"role": "academic_office"}).status == 200
    assert registrar.post(f"/api/journal/corrections/{kid}/approve").status == 403, "SA-16: the same person approves once"
    old_doc = q("SELECT document_id FROM grade_statements WHERE id=?", (world["sheet"],))[0]["document_id"]
    before = final(world, "vd.a")
    r = ao.post(f"/api/journal/corrections/{kid}/approve")
    assert r.status == 200 and r.json["status"] == "applied", r.text
    g = cell(world, "vd.a", "Kollokvium 1")
    assert (g["score"], g["source"], g["status"]) == (9.0, "correction", "published")
    assert final(world, "vd.a")["score"] == before["score"] + 1
    assert len(q("SELECT 1 FROM grade_locks WHERE user_id=? AND course_id=? AND component IN ('Kollokvium 1','final')",
                 (world["ids"]["vd.a"], world["course"]))) == 2, "locked again"
    kinds = [e["kind"] for e in q("SELECT kind FROM grade_events ORDER BY seq DESC LIMIT 8")]
    assert {"unlock", "correct", "final", "lock"} <= set(kinds)
    old = q("SELECT * FROM documents WHERE id=?", (old_doc,))[0]
    new = q("SELECT * FROM documents WHERE id=?", (old["superseded_doc"],))[0]
    page = app_db.client().get(f"/verify/{old['verify_code']}").text
    assert "Sənəd əvəz olunub" in page and new["reg_no"] in page and new["verify_code"] not in page, "SA-19"
    assert any(x["full_name"] == "Vedomost vd.a" and x["semester"] == before["score"] + 1 - 40 for x in json.loads(new["data"])["rows"])
    note = q("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 1", (world["ids"]["vd.a"],))[0]
    assert "VD-101" in note["title"] and "9" not in note["title"] + note["body"], "SA-28: no score in the notice"
    assert q("SELECT rev FROM grade_statement_rows WHERE statement_id=? AND user_id=? ORDER BY rev DESC LIMIT 1",
             (world["sheet"], world["ids"]["vd.a"]))[0]["rev"] == 2


def test_two_approvals_at_once_apply_once_and_a_changed_score_makes_the_request_stale(app_db, world):
    import threading
    office, ao = world["office"], world["ao"]
    kid = ask(world, key="Kollokvium 2", new=7).json["id"]
    assert office.post(f"/api/journal/corrections/{kid}/approve").status == 200
    other = signed_in(app_db, "office", "vd.ao")
    codes: list = [None, None]

    def go(i, client):
        codes[i] = client.post(f"/api/journal/corrections/{kid}/approve").status
    threads = [threading.Thread(target=go, args=(i, x)) for i, x in enumerate((ao, other))]
    for x in threads:
        x.start()
    for x in threads:
        x.join(30)
    assert sorted(codes) == [200, 409]
    assert len(q("SELECT 1 FROM grade_events WHERE kind='correct' AND ref LIKE ?", (f"correction#{kid}:%",))) == 1
    kid = ask(world, key="Sərbəst iş 1", new=4).json["id"]
    assert office.post(f"/api/journal/corrections/{kid}/approve").status == 200
    behind("INSERT INTO grades(user_id,course_id,component,score,max,status) VALUES(?,?,'Sərbəst iş 1',3,5,'published')",
           (world["ids"]["vd.a"], world["course"]))
    r = ao.post(f"/api/journal/corrections/{kid}/approve")
    assert r.status == 409 and q("SELECT status FROM grade_corrections WHERE id=?", (kid,))[0]["status"] == "stale"


def test_an_unapproved_request_expires_after_thirty_days(app_db, world, monkeypatch):
    kid = ask(world, key="Laboratoriya / məşğələ", new=5).json["id"]
    waiting = q("SELECT COUNT(*) n FROM grade_corrections WHERE status IN ('requested','office_ok')")[0]["n"]   # the demo's too
    later = clock.now() + timedelta(days=31)
    monkeypatch.setattr(clock, "now", lambda: later)
    c = store.connect()
    try:
        assert journal.expire_corrections(c) == f"expired {waiting}"
        c.commit()
    finally:
        c.close()
    assert q("SELECT status FROM grade_corrections WHERE id=?", (kid,))[0]["status"] == "expired"


def test_an_order_s_file_is_read_by_its_parties_only_and_an_appeal_counts_once(app_db, world):
    oid = world["order"]
    for client, status in ((world["ao"], 200), (world["teacher"], 200), (world["office"], 200), (world["office2"], 404),
                           (app_db.client("student"), 404)):
        assert client.get(f"/api/academic/orders/{oid}/file").status == status
    appeal = run("INSERT INTO requests(type_code,student_id,data,status,created_at) VALUES('grade_appeal',?,'{}','submitted','x')",
                 (world["ids"]["vd.a"],))
    kid = ask(world, key="Kollokvium 1", new=10, appeal_id=appeal).json["id"]
    world["office"].post(f"/api/journal/corrections/{kid}/approve")
    assert world["ao"].post(f"/api/journal/corrections/{kid}/approve").status == 200
    assert ask(world, key="Kollokvium 2", new=8, appeal_id=appeal).status == 400, "an appeal counts once"


def test_an_order_behind_more_than_five_corrections_is_an_alert(app_db, world):
    for _ in range(6):
        run("INSERT INTO grade_corrections(statement_id,user_id,component,old,new,reason,order_id,status,requested_by,requested_at,expires_at) "
            "VALUES(?,?,'x',1,2,'r',?,'cancelled',?,'x','x')", (world["sheet"], world["ids"]["vd.c"], world["order"], world["teacher"].user["id"]))
    assert ask(world, name="vd.c", key="Kollokvium 2", new=3).status == 200
    assert q("SELECT 1 FROM integrity_alerts WHERE rule='order_reuse'")


# ---------------------------------------------------------------- I-15: schemes and the term
def test_a_partial_setting_is_refused_and_a_whole_one_is_a_proposal_for_a_term_without_scores(app_db, world):
    admin, ao = world["admin"], world["ao"]
    finals = q("SELECT user_id, course_id, score, letter, passed FROM final_grades WHERE course_id IS NOT NULL ORDER BY user_id, course_id")
    assert admin.put("/api/admin/settings/grading", {"value": {"pass_mark": 51}}).status == 400, "V5"
    grading = admin.get("/api/admin/settings").json["grading"]
    changed = {**grading, "pass_mark": 61, "scale": [[x[0], max(x[1], 61)] for x in grading["scale"] if x[1] >= 61] or [["E", 61]]}
    changed["scale"] = [["A", 91], ["B", 81], ["C", 71], ["D", 61]]
    assert admin.put("/api/admin/settings/grading", {"value": changed, "effective_term_id": world["term"]["id"]}).status == 409, \
        "a term with published scores"
    r = admin.put("/api/admin/settings/grading", {"value": changed})
    assert r.status == 202, r.text
    pid = r.json["proposal"]["id"]
    assert admin.get("/api/admin/settings").json["grading"]["pass_mark"] == grading["pass_mark"], "not in force yet"
    assert admin.post(f"/api/academic/schemes/{pid}/approve").status == 403
    own = run("INSERT INTO scheme_proposals(section,value,effective_term_id,status,proposed_by,proposed_at) VALUES('grading',?,?,'pending',?,'x')",
              (json.dumps(changed), r.json["proposal"]["effective_term_id"], world["ao_id"]))
    assert ao.post(f"/api/academic/schemes/{own}/approve").status == 403, "not one's own proposal"
    r = ao.post(f"/api/academic/schemes/{pid}/approve")
    assert r.status == 200 and r.json["status"] == "approved", r.text
    assert admin.get("/api/admin/settings").json["grading"]["pass_mark"] == 61
    keep = admin.get("/api/admin/settings").json["journal"]
    assert admin.put("/api/admin/settings/journal", {"value": keep}).status == 200      # every final grade computed again
    after = q("SELECT user_id, course_id, score, letter, passed FROM final_grades WHERE course_id IS NOT NULL ORDER BY user_id, course_id")
    assert after == finals, "a term with scores keeps the rules it froze"
    assert q("SELECT kind FROM grade_events WHERE kind='scheme' AND ref=?", (f"proposal#{pid}",))


def test_a_syllabus_published_again_never_changes_a_course_with_a_closed_statement(app_db, world):
    c = store.connect()
    try:
        with pytest.raises(HTTPError) as ex:
            journal.rescheme(c, world["course"])
        assert ex.value.status == 409
    finally:
        c.rollback()
        c.close()


def test_the_term_closes_once_every_statement_is_and_nothing_of_it_changes_after(app_db, world):
    ao = world["ao"]
    r = ao.post(f"/api/academic/terms/{world['term']['id']}/close")
    assert r.status == 409 and r.json["statements"], "open statements are listed"
    assert world["office"].post(f"/api/academic/terms/{world['term']['id']}/close").status == 403
    nxt = q("SELECT * FROM academic_terms WHERE teaching_start>? ORDER BY teaching_start LIMIT 1", (world["term"]["teaching_start"],))[0]
    course = q("SELECT id FROM courses WHERE term_id=? LIMIT 1", (nxt["id"],))[0]["id"]
    lid = run("INSERT INTO lessons(course_id,day,start,end,kind,status) VALUES(?,?,'09:00','10:20','Mühazirə','scheduled')",
              (course, nxt["teaching_start"]))
    r = ao.post(f"/api/academic/terms/{nxt['id']}/close")
    assert r.status == 200, r.text
    assert ao.post(f"/api/academic/terms/{nxt['id']}/close").status == 409
    r = world["admin"].post(f"/api/lessons/{lid}/cancel", {"reason": "Bağlı semestr"})
    assert r.status == 403 and r.json["code"] == "term_closed"
    assert world["admin"].put(f"/api/directory/terms/{nxt['id']}", {"exam_end": "2099-01-01"}).status == 400, "nor its dates"
    run("INSERT INTO enrollments(user_id,course_id) VALUES(?,?)", (world["ids"]["vd.d"], course))
    c = store.connect()
    try:
        with pytest.raises(HTTPError) as ex:
            journal.put_exam_score(c, world["teacher"].user["id"], course, world["ids"]["vd.d"], 40.0, 1, 1, "imtahan")
        assert ex.value.code == "term_closed"
    finally:
        c.rollback()
        c.close()
    assert q("SELECT kind FROM integrity_roots ORDER BY id DESC LIMIT 1")[0]["kind"] == "term_close"


# ---------------------------------------------------------------- I-16: a published score's change is told; imports
def test_a_changed_published_score_is_told_once_an_hour_with_a_count_and_no_score(app_db, world, monkeypatch):
    monkeypatch.setenv("ZEKA_SMTP_HOST", "127.0.0.1")
    sid = world["ids"]["vd.d"]
    assert put(world, [("vd.d", "Kollokvium 1", 5)]).status == 200
    assert world["teacher"].post(f"/api/journal/courses/{world['course']}/grades/publish").status == 200
    run("DELETE FROM outbox")
    run("UPDATE users SET email='vd.d@aztu.test' WHERE id=?", (sid,))
    assert put(world, [("vd.d", "Kollokvium 1", 6)], reason="aaaaaaaaaaa").status == 400
    assert put(world, [("vd.d", "Kollokvium 1", 6)], reason="Yazılı işdə səhv tapıldı").status == 200
    assert put(world, [("vd.d", "Kollokvium 1", 7)], reason="Yazılı işdə ikinci səhv").status == 200
    notes = q("SELECT * FROM notifications WHERE user_id=? AND kind='grade_change'", (sid,))
    assert len(notes) == 1 and "2" in json.loads(notes[0]["body"])["az"]
    text = notes[0]["title"] + notes[0]["body"]
    assert "7" not in text and "səhv" not in text and "Vedomost" not in text
    mails = q("SELECT * FROM outbox WHERE address='vd.d@aztu.test'")
    assert len(mails) == 1 and "səhv" not in mails[0]["params"]


def import_grades(world, rows, by=None, **kw):
    data = ("courseSourcedId,userSourcedId,component,score,max\n" + "".join(f"VD,{u},{k},{v},10\n" for u, k, v in rows)).encode()
    c = store.connect()
    try:
        return importer.run(c, "grades", "kts", "vd.csv", data, user_id=by or world["ao_id"], **kw)
    finally:
        c.close()


def test_an_import_skips_a_locked_cell_and_overwrites_a_published_score_only_when_told(app_db, world):
    for kind, src, rid in (("courses", "VD", world["course"]), ("users", "VDA", world["ids"]["vd.a"]), ("users", "VDD", world["ids"]["vd.d"])):
        run("INSERT INTO import_links(kind,source_system,source_id,row_id,source_hash,imported_at) VALUES(?,?,?,?,'-','x')", (kind, "kts", src, rid))
    rep = import_grades(world, [("VDA", "Laboratoriya / məşğələ", 4), ("VDD", "Kollokvium 1", 8)], prefer_source=True)
    assert rep["locked"] == 1 and len(rep["conflicts"]) == 1 and rep["updated"] == rep["inserted"] == 0, (rep["errors"], rep["conflicts"])
    assert "allow-overwrite" in rep["conflicts"][0]["reason"]["az"]
    assert cell(world, "vd.d", "Kollokvium 1")["score"] == 7.0 and cell(world, "vd.a", "Laboratoriya / məşğələ") is None
    with pytest.raises(Exception, match="--reason"):
        import_grades(world, [("VDD", "Kollokvium 1", 8)], prefer_source=True, allow_overwrite=True, reason="yox")
    rep = import_grades(world, [("VDD", "Kollokvium 1", 8)], prefer_source=True, allow_overwrite=True, reason="Köhnə sistemdəki düzgün bal",
                        os_user="ops@host")
    assert rep["written"] and cell(world, "vd.d", "Kollokvium 1")["score"] == 8.0
    ev = q("SELECT * FROM grade_events WHERE kind='import' ORDER BY seq DESC LIMIT 1")[0]
    assert ev["actor_id"] == world["ao_id"] and "os:ops@host" in ev["reason"] and "Köhnə sistemdəki" in ev["reason"]
    assert q("SELECT 1 FROM integrity_alerts WHERE rule='import_overwrite'") and q("SELECT 1 FROM integrity_alerts WHERE rule='import_write'")


def test_the_command_line_import_names_who_enters_it_and_never_the_administrator(app_db, world, tmp_path, capsys):
    import manage
    f = tmp_path / "g.csv"
    f.write_text("courseSourcedId,userSourcedId,component,score,max,asOf\nVD,VDD,Kollokvium 2,5,10,2026-11-01\n")
    assert manage.run_import("grades", "kts", f, False, False, "2026-11-01") == 2
    admin = q("SELECT username FROM users WHERE id=?", (world["admin"].user["id"],))[0]["username"]
    assert manage.run_import("grades", "kts", f, False, False, "2026-11-01", by=admin) == 2
    assert "administrator" in capsys.readouterr().err
    assert cell(world, "vd.d", "Kollokvium 2") is None or cell(world, "vd.d", "Kollokvium 2")["score"] != 5.0


# ---------------------------------------------------------------- SA-24: four acts take the code in their own body
def test_closing_a_term_in_prod_takes_the_code_even_within_the_step_up_window(app_db, world, monkeypatch):
    from zeka.modules.identity import service as identity
    ao = world["ao"]
    run("UPDATE users SET totp_enabled_at=?, totp_secret='JBSWY3DPEHPK3PXP' WHERE id=?", (store.iso(store.now()), world["ao_id"]))
    run("UPDATE sessions SET stepup_at=? WHERE user_id=?", (store.iso(store.now()), world["ao_id"]))
    monkeypatch.setattr(config, "MODE", "prod")
    monkeypatch.setattr(identity, "step_up", lambda c, u, sid, code, t=None: ("ok", "totp") if code == "123456" else ("wrong", None))
    r = ao.post(f"/api/academic/terms/{world['term']['id']}/close", {})
    assert r.status == 403 and r.json["code"] == "code_required"
    r = ao.post(f"/api/academic/terms/{world['term']['id']}/close", {"code": "123456"})
    assert r.status == 409, "past the code: the term still has open statements"


# ---------------------------------------------------------------- SA-14, SA-15, SA-09, SA-16: more of the same rules
@pytest.fixture(scope="module")
def solo(app_db, world):
    """SO-101 (no teaching units: the course's teacher writes every student): so.a and so.b of group SO-1 in the demo
    dean's office's faculty, so.n with no group at all (SA-14); one held lesson, everyone present."""
    admin, teacher = world["admin"], world["teacher"]
    fac = q("SELECT faculty_id FROM study_groups WHERE id=?", (world["ga"],))[0]["faculty_id"]
    dep = q("SELECT department_id FROM courses WHERE id=?", (world["course"],))[0]["department_id"]
    grp = admin.post("/api/directory/groups", {"name": "SO-1", "year": 2025, "faculty_id": fac}).json["id"]
    course = admin.post("/api/directory/courses", {"code": "SO-101", "name": "Fərdi vərəq sınağı", "credits": 5, "term_id": world["term"]["id"],
                                                   "teacher_id": teacher.user["id"], "department_id": dep}).json["id"]
    ids = {}
    for name, g in (("so.a", grp), ("so.b", grp), ("so.n", None)):
        ids[name] = admin.post("/api/directory/users", {"username": name, "full_name": f"Fərdi {name}", "role": "student", "student_no": name.upper(),
                                                        **({"group_id": g} if g else {})}).json["id"]
        admin.post(f"/api/directory/courses/{course}/enrollments", {"user_id": ids[name]})
    day = (store.now().date() - timedelta(days=1)).isoformat()
    lid = run("INSERT INTO lessons(course_id,day,start,end,kind,teacher_id,academic_hours) VALUES(?,?,'00:00','00:30','Mühazirə',?,2)",
              (course, day, teacher.user["id"]))
    for uid in ids.values():
        run("INSERT INTO attendance(lesson_id,user_id,status) VALUES(?,?,'present')", (lid, uid))
    return {"course": course, "ids": ids, "group": grp}


def sput(world, solo, cells, reason=None, client=None):
    body = {"cells": [{"student_id": solo["ids"][s], "component": k, "score": v} for s, k, v in cells], **({"reason": reason} if reason else {})}
    return (client or world["teacher"]).put(f"/api/journal/courses/{solo['course']}/grades", body)


def test_a_student_with_no_group_is_on_the_course_s_group_0_statement(app_db, world, solo):
    t = world["teacher"]
    assert sput(world, solo, [("so.a", "İmtahan", 30), ("so.b", "İmtahan", 35), ("so.n", "İmtahan", 40)]).status == 200
    assert t.post(f"/api/journal/courses/{solo['course']}/grades/publish").status == 200
    r = t.post(f"/api/journal/courses/{solo['course']}/groups/0/submit", {})
    assert r.status == 200 and [x["user_id"] for x in r.json["rows"]] == [solo["ids"]["so.n"]], r.text
    sid = r.json["statement"]["id"]
    assert world["office2"].post(f"/api/journal/statements/{sid}/close").status == 404, "another faculty's dean's office"
    assert world["office"].post(f"/api/journal/statements/{sid}/close").status == 200, "the course's faculty's dean's office"
    r = sput(world, solo, [("so.n", "İmtahan", 41)], reason="Bağlanmadan sonra yazılır")
    assert r.status == 403 and r.json["code"] == "statement_closed"
    solo["group0"] = sid


def test_after_the_term_ends_plus_fourteen_days_a_published_score_waits_for_a_correction(app_db, world, solo, monkeypatch):
    """SA-15; and the reminders: the dean's office after 14 days, the academic office after 30, each once."""
    from zeka.legacy import periodic
    end = q("SELECT exam_end FROM academic_terms WHERE id=?", (world["term"]["id"],))[0]["exam_end"]
    real, base = clock.now, clock.now()
    late = base.replace(year=int(end[:4]), month=int(end[5:7]), day=int(end[8:10])) + timedelta(days=15)
    monkeypatch.setattr(clock, "now", lambda: late + (real() - base))
    sessions(store.iso(store.now()))                   # the module's sessions live on that day (a new sign-in would end them)
    t = world["teacher"]
    r = sput(world, solo, [("so.a", "İmtahan", 31)], reason="Yazılı işdə səhv tapıldı", client=t)
    assert r.status == 403 and r.json["code"] == "statement_overdue"
    told = lambda: q("SELECT COALESCE(SUM(count), 0) n FROM integrity_alerts WHERE rule='after_close' AND course_id=?",   # noqa: E731
                     (solo["course"],))[0]["n"]
    seen = told()
    assert sput(world, solo, [("so.a", "Kollokvium 2", 5)], client=t).status == 200, "an empty cell's first score"
    assert t.post(f"/api/journal/courses/{solo['course']}/grades/publish").status == 200
    assert told() > seen, "allowed, and told"
    c = store.connect()
    try:
        notes = lambda: q("SELECT COUNT(*) n FROM notifications WHERE kind='statement' AND link='/office/statements'")[0]["n"]   # noqa: E731
        before = notes()
        assert periodic.statements_remind(c).startswith("reminders ")
        c.commit()
        offices = notes() - before
        assert offices >= 1, "the dean's office hears of its open statements"
        periodic.statements_remind(c)
        c.commit()
        assert notes() - before == offices, "once"
        later = late + timedelta(days=16)
        monkeypatch.setattr(clock, "now", lambda: later)
        periodic.statements_remind(c)
        c.commit()
        assert notes() - before > offices, "then the academic office"
    finally:
        c.close()
    monkeypatch.setattr(clock, "now", lambda: late + (real() - base))
    sessions(store.iso(store.now()))
    assert t.post(f"/api/journal/courses/{solo['course']}/groups/{solo['group']}/submit", {}).status == 200, "a submission is never late"
    monkeypatch.undo()
    sessions(store.iso(store.now()))


def sessions(at: str):
    run("UPDATE sessions SET created_at=?, last_seen=?", (at, at))


def test_a_failed_application_changes_nothing(app_db, world, solo, monkeypatch):
    from zeka.modules.journal import corrections, statements
    no = "88/F"
    assert order(world, no=no).status == 200
    r = world["teacher"].post("/api/journal/corrections", {"statement_id": solo["group0"], "student_id": solo["ids"]["so.n"], "component": "İmtahan",
                                                           "new": 45, "reason": "Yazılı işin yenidən yoxlanması", "order_no": no, "order_date": "2026-11-10"})
    assert r.status == 200, r.text
    kid = r.json["id"]
    assert world["office"].post(f"/api/journal/corrections/{kid}/approve").status == 200
    sid, cid = solo["ids"]["so.n"], solo["course"]
    before = (q("SELECT score FROM grades WHERE user_id=? AND course_id=? AND component='İmtahan'", (sid, cid)),
              q("SELECT component FROM grade_locks WHERE user_id=? AND course_id=? ORDER BY component", (sid, cid)),
              q("SELECT COUNT(*) n FROM grade_events")[0]["n"], q("SELECT score FROM final_grades WHERE user_id=? AND course_id=?", (sid, cid)))

    def boom(*a, **k):
        raise RuntimeError("the printer caught fire")
    monkeypatch.setattr(statements, "issue", boom)
    c = store.connect()
    try:
        ao = store.row(c, "SELECT * FROM users WHERE id=?", (world["ao_id"],))
        with pytest.raises(RuntimeError):
            corrections.approve(c, ao, kid)
        c.rollback()
    finally:
        c.close()
    after = (q("SELECT score FROM grades WHERE user_id=? AND course_id=? AND component='İmtahan'", (sid, cid)),
             q("SELECT component FROM grade_locks WHERE user_id=? AND course_id=? ORDER BY component", (sid, cid)),
             q("SELECT COUNT(*) n FROM grade_events")[0]["n"], q("SELECT score FROM final_grades WHERE user_id=? AND course_id=?", (sid, cid)))
    assert after == before and q("SELECT status FROM grade_corrections WHERE id=?", (kid,))[0]["status"] == "office_ok"


def test_a_syllabus_published_again_over_scores_moves_the_finals_with_events_and_alerts(app_db, world, solo):
    """N1 before any statement is closed: the course's frozen scheme is replaced, each final that moved is an event and an
    alert (SO-101's own group SO-1 is submitted, not closed; its group 0 is closed, so a course of its own here)."""
    admin, t = world["admin"], world["teacher"]
    course = admin.post("/api/directory/courses", {"code": "RS-101", "name": "Sxem sınağı", "credits": 5, "term_id": world["term"]["id"],
                                                   "teacher_id": t.user["id"]}).json["id"]
    uid = solo["ids"]["so.b"]
    admin.post(f"/api/directory/courses/{course}/enrollments", {"user_id": uid})
    lid = run("INSERT INTO lessons(course_id,day,start,end,kind,teacher_id,academic_hours) VALUES(?,?,'00:00','00:30','Mühazirə',?,2)",
              (course, (store.now().date() - timedelta(days=1)).isoformat(), t.user["id"]))
    run("INSERT INTO attendance(lesson_id,user_id,status) VALUES(?,?,'present')", (lid, uid))
    t.put(f"/api/journal/courses/{course}/grades", {"cells": [{"student_id": uid, "component": "İmtahan", "score": 45}]})
    assert t.post(f"/api/journal/courses/{course}/grades/publish").status == 200
    old = q("SELECT score FROM final_grades WHERE user_id=? AND course_id=?", (uid, course))[0]["score"]
    seq = q("SELECT MAX(seq) n FROM grade_events")[0]["n"]
    c = store.connect()
    try:
        co = store.row(c, "SELECT * FROM courses WHERE id=?", (course,))
        g = journal.course_grading(c, co)
        c.execute("UPDATE courses SET grading=? WHERE id=?", (json.dumps({"components": g["components"], "exam": {**g["exam"], "max": 40}}), course))
        journal.rescheme(c, course)
        c.commit()
    finally:
        c.close()
    assert q("SELECT score FROM final_grades WHERE user_id=? AND course_id=?", (uid, course))[0]["score"] == old - 5
    kinds = [e["kind"] for e in q("SELECT kind FROM grade_events WHERE seq>? AND course_id=?", (seq, course))]
    assert "scheme" in kinds and "final" in kinds
    assert q("SELECT 1 FROM integrity_alerts WHERE rule='scheme_change' AND course_id=?", (course,))


@pytest.mark.parametrize("sql", [
    "DELETE FROM academic_orders",
    "UPDATE academic_orders SET subject='başqa' WHERE id IN (SELECT order_id FROM grade_corrections)",
    "DELETE FROM grade_corrections",
    "UPDATE grade_corrections SET status='requested' WHERE status='applied'",
    "DELETE FROM grading_snapshots",
    "UPDATE grading_snapshots SET scheme='{}' WHERE course_id=0",
    "DELETE FROM scheme_proposals",
    "UPDATE scheme_proposals SET status='pending' WHERE status='approved'",
    "UPDATE academic_terms SET closed_at=NULL WHERE closed_at IS NOT NULL",
    "DELETE FROM grade_statements",
    "DELETE FROM grade_statement_students",
    "UPDATE documents SET superseded_doc=NULL WHERE superseded_doc IS NOT NULL",
])
def test_the_record_s_tables_refuse_a_direct_rewrite(app_db, world, sql):
    """SA-09: what the flows above wrote cannot be removed or rewritten behind them."""
    c = store.connect()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            c.execute(sql)
    finally:
        c.rollback()
        c.close()
