"""The whole cycle of a term's grades (Task 49, I-28), each step through the application and each step in the grade ledger:
draft, publish, a published score changed with a reason, the statement submitted and closed, a correction by order, a
retake sheet, the term closed; then the nightly integrity check and ``manage.py integrity-check`` find nothing.

Term E2E-T (its own, so it can be closed) with course E2-101: the demo teacher's lecture for group E2-1 of the demo dean's
office's faculty (e2.a, e2.b, e2.c), two lessons marked. The academic office is «e2.ao», a person other than the dean's
office, the teacher and whoever enters the order."""
import base64
import json
from datetime import date, timedelta

import pytest

import manage
from zeka.legacy import store
from zeka.modules.integrity import check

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


def signed_in(app_db, key: str, username: str):
    logins = q("SELECT value FROM settings WHERE key='demo_logins'")[0]["value"]
    run("UPDATE settings SET value=json_set(value, ?, ?) WHERE key='demo_logins'", (f"$.{key}", username))
    try:
        return app_db.client(key)
    finally:
        run("UPDATE settings SET value=? WHERE key='demo_logins'", (logins,))


def kinds_since(seq: int) -> list[str]:
    return [e["kind"] for e in q("SELECT kind FROM grade_events WHERE seq>? ORDER BY seq", (seq,))]


def head() -> int:
    return q("SELECT MAX(seq) n FROM grade_events")[0]["n"]


@pytest.fixture(scope="module")
def world(app_db):
    admin, teacher, office = app_db.client("admin"), app_db.client("teacher"), app_db.client("office")
    today = store.now().date()
    demo = q("SELECT teaching_start FROM academic_terms t JOIN courses co ON co.term_id=t.id WHERE co.id=1")[0]["teaching_start"]
    start = date.fromisoformat(demo) - timedelta(days=7)          # begun before the demo term: never the current term
    term = admin.post("/api/directory/terms", {"code": "E2E-T", "name": "Tam dövr semestri", "teaching_start": start.isoformat(),
                                               "teaching_end": today.isoformat(), "exam_start": (today + timedelta(days=1)).isoformat(),
                                               "exam_end": (today + timedelta(days=10)).isoformat()})
    assert term.status == 200, term.text
    tid = term.json["id"]
    group = admin.post("/api/directory/groups", {"name": "E2-1", "year": 2025, "faculty_id": 1}).json["id"]
    cid = admin.post("/api/directory/courses", {"code": "E2-101", "name": "Tam dövr fənni", "credits": 5, "term_id": tid,
                                                "teacher_id": teacher.user["id"], "department_id": 1}).json["id"]
    lec = admin.post("/api/directory/units", {"course_id": cid, "kind": "lecture", "teacher_id": teacher.user["id"]}).json["id"]
    admin.put(f"/api/directory/units/{lec}/groups", {"group_ids": [group]})
    ids = {}
    for n in ("e2.a", "e2.b", "e2.c"):
        ids[n] = admin.post("/api/directory/users", {"username": n, "full_name": f"Dövr {n}", "role": "student", "group_id": group,
                                                     "student_no": n.upper()}).json["id"]
        admin.post(f"/api/directory/courses/{cid}/enrollments", {"user_id": ids[n]})
    lessons = []
    for k in (0, 1):                                       # today's and yesterday's: within the teacher's 48 hours
        d = (today - timedelta(days=k)).isoformat()
        lessons.append(run("INSERT INTO lessons(course_id,day,start,end,kind,unit_id,teacher_id,academic_hours,slot_day,slot_start) "
                           "VALUES(?,?,'00:00','00:30','Mühazirə',?,?,2,?,'00:00')", (cid, d, lec, teacher.user["id"], d)))
    admin.post("/api/directory/users", {"username": "e2.ao", "full_name": "Tədris hissəsi E2", "role": "academic_office"})
    student = app_db.client()
    assert student.post("/api/auth/demo", {"role": "student", "user": "e2.a"}).status == 200
    return {"course": cid, "term": tid, "group": group, "ids": ids, "lessons": lessons, "teacher": teacher, "office": office,
            "admin": admin, "ao": signed_in(app_db, "academic_office", "e2.ao"), "student": student}


def put(world, cells, reason=None):
    body = {"cells": [{"student_id": world["ids"][n], "component": k, "score": v} for n, k, v in cells], **({"reason": reason} if reason else {})}
    return world["teacher"].put(f"/api/journal/courses/{world['course']}/grades", body)


def cell(world, name, key):
    return q("SELECT * FROM grades WHERE user_id=? AND course_id=? AND component=?", (world["ids"][name], world["course"], key))[0]


def test_the_whole_cycle_is_in_the_ledger_and_the_integrity_check_finds_nothing(app_db, world, capsys):
    t, office, ao, cid, ids = world["teacher"], world["office"], world["ao"], world["course"], world["ids"]
    # attendance: one late, the rest present by the explicit count
    for lid in world["lessons"]:
        r = t.put(f"/api/journal/lessons/{lid}/attendance", {"marks": {str(ids["e2.c"]): "late"}, "all_present": 2})
        assert r.status == 200, r.text

    # draft: written, never shown to the student
    seq = head()
    exam = {"e2.a": 40, "e2.b": 8, "e2.c": 35}
    assert put(world, [(n, k, exam[n] if k == "İmtahan" else 4) for n in ids for k in KEYS]).status == 200
    assert set(kinds_since(seq)) == {"draft"} and cell(world, "e2.a", "Kollokvium 1")["status"] == "draft"
    mine = next(x for x in world["student"].get("/api/grades").json["courses"] if x["id"] == cid)
    assert not [i for i in mine["items"] if i["name"] in KEYS and i.get("score") is not None], "a draft is not the student's"

    # publish
    seq = head()
    assert t.post(f"/api/journal/courses/{cid}/grades/publish").status == 200
    assert {"publish", "final"} <= set(kinds_since(seq)) and cell(world, "e2.a", "Kollokvium 1")["status"] == "published"
    mine = next(x for x in world["student"].get("/api/grades").json["courses"] if x["id"] == cid)
    assert next(i for i in mine["items"] if i["name"] == "Kollokvium 1")["score"] == 4, "published: the student's now"

    # a published score changed: a reason, the event, the student told
    assert put(world, [("e2.a", "Kollokvium 1", 5)], reason="xxx").status == 400
    seq = head()
    assert put(world, [("e2.a", "Kollokvium 1", 5)], reason="Yoxlamada hesablama səhvi tapıldı").status == 200
    ev = [e for e in q("SELECT * FROM grade_events WHERE seq>? AND kind='change'", (seq,))]
    assert len(ev) == 1 and ev[0]["reason"] == "Yoxlamada hesablama səhvi tapıldı" and ev[0]["actor_id"] == t.user["id"]
    assert q("SELECT 1 FROM notifications WHERE user_id=? AND kind='grade_change'", (ids["e2.a"],))
    own = world["student"].get(f"/api/integrity/ledger?course={cid}").json
    changed = [x for x in own["items"] if x["kind"] == "change"]
    assert changed and changed[0]["reason"] and not {"ip", "session", "request_id"} & set(changed[0]), "the student's own, without context"

    # submit and close
    seq = head()
    r = t.post(f"/api/journal/courses/{cid}/groups/{world['group']}/submit", {"absent": []})
    assert r.status == 200, r.text
    sheet = r.json["statement"]["id"]
    r = office.post(f"/api/journal/statements/{sheet}/close")
    assert r.status == 200, r.text
    first_doc = r.json["statement"]["document_id"]
    assert {"submit", "close"} <= set(kinds_since(seq))
    assert put(world, [("e2.a", "Kollokvium 2", 5)], reason="Bağlanmadan sonra yazılır").json["code"] == "statement_closed"

    # a correction by an order of the registry: the teacher asks, the dean's office, then the academic office
    f = ao.post("/api/files", {"filename": "emr.pdf", "content_b64": base64.b64encode(store.demo_pdf(["EMR 12/Q"])).decode()}).json["id"]
    assert ao.post("/api/academic/orders", {"order_no": "12/Q", "order_date": store.now().date().isoformat(), "kind": "grade_correction",
                                            "subject": "Bal düzəlişi haqqında", "file_id": f}).status == 200
    r = t.post("/api/journal/corrections", {"statement_id": sheet, "student_id": ids["e2.c"], "component": "Kollokvium 2", "new": 5,
                                            "reason": "Apellyasiya komissiyasının qərarı", "order_no": "12/Q",
                                            "order_date": store.now().date().isoformat()})
    assert r.status == 200, r.text
    kid = r.json["id"]
    assert office.post(f"/api/journal/corrections/{kid}/approve").json["status"] == "office_ok"
    seq = head()
    r = ao.post(f"/api/journal/corrections/{kid}/approve")
    assert r.status == 200 and r.json["status"] == "applied", r.text
    assert {"unlock", "correct", "final", "lock"} <= set(kinds_since(seq)) and cell(world, "e2.c", "Kollokvium 2")["score"] == 5
    assert q("SELECT superseded_doc FROM documents WHERE id=?", (first_doc,))[0]["superseded_doc"], "the old QR document is replaced"

    # a retake sheet for the student who failed the exam
    eligible = {x["id"] for x in office.get(f"/api/journal/statements/{sheet}").json["eligible"]}
    assert eligible == {ids["e2.b"]}
    r = office.post(f"/api/journal/statements/{sheet}/retake", {"student_ids": [ids["e2.b"]]})
    assert r.status == 200 and r.json["statement"]["attempt_no"] == 2, r.text
    retake = r.json["statement"]["id"]
    assert put(world, [("e2.b", "İmtahan", 30)]).status == 200
    assert t.post(f"/api/journal/courses/{cid}/grades/publish").status == 200
    assert t.post(f"/api/journal/courses/{cid}/groups/{world['group']}/submit", {"absent": []}).status == 200
    assert office.post(f"/api/journal/statements/{retake}/close").status == 200
    assert q("SELECT passed FROM final_grades WHERE user_id=? AND course_id=?", (ids["e2.b"], cid))[0]["passed"] == 1

    # the term closed: nothing of it changes after
    seq = head()
    r = ao.post(f"/api/academic/terms/{world['term']}/close")
    assert r.status == 200, r.text
    assert kinds_since(seq) == ["term_close"]
    assert q("SELECT kind FROM integrity_roots ORDER BY id DESC LIMIT 1")[0]["kind"] == "term_close"
    r = t.put(f"/api/journal/lessons/{world['lessons'][0]}/attendance", {"marks": {str(ids["e2.a"]): "absent"}})
    assert r.status == 403

    # the nightly check and the command: clean
    c = store.connect()
    try:
        result = check.run(c)
    finally:
        c.close()
    assert result["status"] == "clean", json.dumps({k: v["findings"][:3] for k, v in result["checks"].items()}, ensure_ascii=False)
    capsys.readouterr()
    assert manage.main(["integrity-check", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "clean" and out["head_seq"] == head()
