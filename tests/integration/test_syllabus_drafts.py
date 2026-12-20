"""The assistant's first syllabus drafts (2026-12-04): queued by a Forma №3 import or the overview's button, saved by the
job syllabus.drafts for the head teacher, once per course. The syllabus program's batch 1 (S10, SA-11): a course whose
code had a syllabus published in an earlier term starts from a copy of it (C5), chosen by that rule alone; the draft is
computed with no transaction open and saved in a short write that checks the course again."""
from __future__ import annotations

import json

import pytest

from zeka.legacy import r_academy, store
from zeka.modules.syllabus import domain, service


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

    def batch():                                     # the overview's button again, the course still empty
        c = store.connect()
        try:
            assert service.queue_drafts(c, [cid]) == 1
            c.commit()
        finally:
            c.close()
        for _ in range(40):
            work()
            c = store.connect()
            try:
                if cid not in service._queued(c):
                    break
            finally:
                c.close()
        return q("SELECT read_at FROM notifications WHERE user_id=? AND link=? ORDER BY id", (teacher.user["id"], f"/teacher/syllabus?course={cid}"))
    assert len(batch()) == 1, "an unread notice is not repeated (nor e-mailed again)"
    c = store.connect()
    c.execute("UPDATE notifications SET read_at=? WHERE user_id=? AND link=?", (T, teacher.user["id"], f"/teacher/syllabus?course={cid}"))
    c.commit()
    c.close()
    assert [n["read_at"] for n in batch()] == [T, None], "once read, a later batch reminds the head"


# ---------------------------------------------------------------- S10 and SA-11: the source of a batch draft
T = "2026-11-01T09:00:00"
OLD = {"description": "Köhnə semestrin təsviri",
       "outcomes": [{"id": "N1", "text": "Köhnə semestrin nəticəsi: dövrəni hesablayır", "bloom": "apply"}],
       "plan": [{"week": 1, "topic": "Giriş mövzusu", "outcomes": ["N1"], "activity": ""},
                {"week": 2, "topic": domain.NO_TOPIC, "outcomes": [], "activity": ""}],
       "assessment": [{"name": "Davamiyyət", "kind": "attendance", "weight": 10, "outcomes": []},
                      {"name": "Layihə işi", "kind": "component", "weight": 40, "outcomes": ["N1"]},
                      {"name": "Yekun imtahan", "kind": "exam", "weight": 50, "outcomes": ["N1"]}],
       "rules": {"attendance_limit": 20, "ai_policy": "limited", "late_policy": "Köhnə qayda", "ai_note": ""},
       "prerequisites": [], "literature": [{"title": "Elektrotexnika", "kind": "main"}],
       "workload": {"lecture": 30, "seminar": 30, "lab": 0, "independent": 60}}


def run(sql, args=()):
    c = store.connect()
    try:
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid
    finally:
        c.close()


def term(code, start):
    y = int(start[:4])
    return run("INSERT INTO academic_terms(code,name,teaching_start,teaching_end,exam_start,exam_end,active,created_at,updated_at) "
               "VALUES(?,?,?,?,?,?,0,?,?)", (code, f"{code} semestri", start, f"{y}-12-28", f"{y + 1}-01-05", f"{y + 1}-01-30", T, T))


def course(code, term_id, teacher, dep=1, units=()):
    cid = run("INSERT INTO courses(code,name,teacher_id,credits,color,department_id,term_id,active,created_at,updated_at) "
              "VALUES(?,?,?,5,'#777',?,?,1,?,?)", (code, f"Fənn {code}", teacher, dep, term_id, T, T))
    for kind, hours in units:
        run("INSERT INTO teaching_units(course_id,kind,teacher_id,active,created_at,updated_at,hours,students) VALUES(?,?,?,1,?,?,?,20)",
            (cid, kind, teacher, T, T, hours))
    return cid


def published(cid, d, tags=None, version=1):
    return run("INSERT INTO syllabus_versions(course_id,version,status,data,author_id,created_at,decided_at,tags) "
               "VALUES(?,?,'published',?,NULL,?,?,?)", (cid, version, json.dumps(d, ensure_ascii=False), T, T,
                                                       json.dumps(tags) if tags is not None else None))


def queued(*cids):
    c = store.connect()
    try:
        n = service.queue_drafts(c, list(cids))
        c.commit()
        return n
    finally:
        c.close()


def drain(cid):
    """Run the job until the course has left the queue (other queued courses go first, five per run)."""
    for _ in range(80):
        work()
        if cid not in json.loads(q("SELECT value FROM settings WHERE key=?", (service.DRAFT_QUEUE,))[0]["value"]):
            return
    raise AssertionError("the course stayed in the queue")


@pytest.fixture
def generator(monkeypatch):
    """The assistant's draft, recording whether a transaction was open when it ran (S10: never)."""
    calls: list[bool] = []
    real = r_academy.build_syllabus

    def spy(c, co, *a):
        calls.append(c.in_transaction)
        return real(c, co, *a)
    monkeypatch.setattr(r_academy, "build_syllabus", spy)
    return calls


def bloom_item():
    return q("SELECT i.id FROM framework_items i JOIN frameworks f ON f.id=i.framework_id WHERE f.key='bloom' ORDER BY i.id LIMIT 1")[0]["id"]


def test_a_batch_draft_copies_the_same_course_s_syllabus_published_in_an_earlier_term(app_db, generator):
    me = app_db.client("teacher").user["id"]
    other = q("SELECT id FROM users WHERE role='teacher' AND id<>? AND status='active' ORDER BY id LIMIT 1", (me,))[0]["id"]
    now = q("SELECT id FROM academic_terms WHERE active=1")[0]["id"]
    bloom = bloom_item()
    src = course("SD-201", term("SD-2025", "2025-09-15"), other)
    published(src, OLD | {"description": "Birinci dərc"})
    published(src, OLD, tags={"N1": [bloom]}, version=2)
    future = course("SD-201", term("SD-2030", "2030-09-15"), other)
    published(future, OLD | {"outcomes": [{"id": "N1", "text": "Gələcək semestrin nəticəsi: dövrəni hesablayır", "bloom": "apply"}]})
    cid = course("SD-201", now, me, units=(("lecture", 45), ("lab", 15)))
    assert queued(cid) == 1
    drain(cid)
    v = q("SELECT * FROM syllabus_versions WHERE course_id=?", (cid,))
    assert len(v) == 1 and v[0]["author_id"] == me and v[0]["status"] == "draft"
    assert json.loads(v[0]["source"]) == {"kind": "copy", "course_id": src, "code": "SD-201", "name": "Fənn SD-201",
                                          "term": "SD-2025 semestri", "version": 2}, "the latest publication of the earlier term, never a later term's"
    d = json.loads(v[0]["data"])
    assert d["outcomes"][0]["text"] == "Köhnə semestrin nəticəsi: dövrəni hesablayır" and d["rules"]["late_policy"] == "Köhnə qayda"
    assert d["workload"] == {"lecture": 45.0, "seminar": 0.0, "lab": 15.0, "independent": 60.0}, "the hours of this course's Forma №3"
    assert q("SELECT outcome, item_id FROM outcome_items WHERE course_id=?", (cid,)) == [{"outcome": "N1", "item_id": bloom}], "its frozen tags"
    assert generator == [], "a copy runs no assistant"
    st = app_db.client("teacher").get(f"/api/syllabi/{cid}").json
    assert st["checks"]["blocked"] is True and [x["where"] for x in st["checks"]["items"] if x["id"] == "placeholder"] == ["plan.1.topic"], \
        "a copy is saved with its blocks and they show"
    told = q("SELECT body FROM notifications WHERE user_id=? AND link=?", (me, f"/teacher/syllabus?course={cid}"))
    assert len(told) == 1 and "əvvəlki semestrin dərc olunmuş sillabusundan köçürüldü" in told[0]["body"]
    assert q("SELECT 1 FROM audit WHERE action='syllabus_drafted' AND user_id IS NULL AND detail LIKE ?", ("SD-201 · v1 · SD-201 v2%",))


def test_the_assistant_s_draft_is_computed_outside_the_write_lock_and_saved_once(app_db, generator):
    me = app_db.client("teacher").user["id"]
    now = q("SELECT id FROM academic_terms WHERE active=1")[0]["id"]
    cid = course("SD-301", now, me, units=(("lecture", 30),))
    run("UPDATE courses SET description=? WHERE id=?", ("Elektrik dövrələri, Kirxhof qanunları, keçid prosesləri", cid))
    c = store.connect()
    try:                                                 # the same course twice in the queue, as two runners might leave it
        store.set_setting(c, service.DRAFT_QUEUE, [cid, cid])
        c.commit()
    finally:
        c.close()
    drain(cid)
    assert generator and not any(generator), "the assistant runs with no transaction open"
    v = q("SELECT source FROM syllabus_versions WHERE course_id=?", (cid,))
    assert len(v) == 1 and json.loads(v[0]["source"]) == service.DRAFT_SOURCE
    told = q("SELECT body FROM notifications WHERE user_id=? AND link=?", (me, f"/teacher/syllabus?course={cid}"))
    assert len(told) == 1 and "köməkçi nəticələr, plan və qiymətləndirmə ilə ilk layihəni hazırladı" in told[0]["body"]


def test_a_source_s_unpublished_map_stays_its_own_and_a_head_queues_only_its_scope(app_db):
    me = app_db.client("teacher").user["id"]
    other = q("SELECT id FROM users WHERE role='teacher' AND id<>? AND status='active' ORDER BY id LIMIT 1", (me,))[0]["id"]
    now = q("SELECT id FROM academic_terms WHERE active=1")[0]
    src = course("SD-401", term("SD-2024", "2024-09-15"), other)
    published(src, OLD)                                  # published before tags were frozen: no tags of its own
    run("INSERT INTO outcome_items(course_id,outcome,item_id,mapped_by,mapped_at) VALUES(?,?,?,?,?)", (src, "N1", bloom_item(), other, T))
    cid = course("SD-401", now["id"], me, units=(("lecture", 30),))
    assert queued(cid) == 1
    drain(cid)
    assert json.loads(q("SELECT source FROM syllabus_versions WHERE course_id=?", (cid,))[0]["source"])["kind"] == "copy"
    assert q("SELECT 1 FROM outcome_items WHERE course_id=?", (cid,)) == [], "the head does not read the source's working map"
    # a department head queues the courses its scope covers, never another faculty's
    fac = run("INSERT INTO faculties(code,name,active,created_at,updated_at) VALUES('SDF','Uzaq fakültə',1,?,?)", (T, T))
    dep = run("INSERT INTO departments(faculty_id,code,name,active,created_at,updated_at) VALUES(?,'SDD','Uzaq kafedra',1,?,?)", (fac, T, T))
    head = app_db.client("dept_head")
    own_dep = q("SELECT department_id FROM users WHERE id=?", (head.user["id"],))[0]["department_id"]
    near, far = course("SD-501", now["id"], me, dep=own_dep), course("SD-502", now["id"], other, dep=dep)
    r = head.post("/api/syllabi/drafts", {"term": now["id"]})
    waiting = q("SELECT value FROM settings WHERE key=?", (service.DRAFT_QUEUE,))[0]["value"]
    assert r.status == 200 and r.json["queued"] >= 1 and near in json.loads(waiting) and far not in json.loads(waiting), waiting
    assert app_db.client("office").post("/api/syllabi/drafts", {"term": now["id"]}).status == 403, "the dean's office starts none (C11)"


def test_a_raised_minimum_never_drops_a_batch_draft_and_a_refused_one_is_told(app_db, monkeypatch):
    """SYL-R1: a university minimum (C4) does not refuse a batch draft: the assistant's draft and an earlier term's copy
    with fewer sources are saved, and the gate names the shortfall at submission (S10). A draft the rules still refuse
    is audited and its head told, once while the notice is unread, never dropped silently."""
    admin, teacher = app_db.client("admin"), app_db.client("teacher")
    me = teacher.user["id"]
    other = q("SELECT id FROM users WHERE role='teacher' AND id<>? AND status='active' ORDER BY id LIMIT 1", (me,))[0]["id"]
    now = q("SELECT id FROM academic_terms WHERE active=1")[0]["id"]
    assert admin.put("/api/admin/settings/syllabus", {"value": {"hours_per_credit": 30, "min_outcomes": 1, "min_literature": 1}}).status == 200
    try:
        cid = course("SD-601", now, me, units=(("lecture", 30), ("seminar", 15)))
        run("UPDATE courses SET description=? WHERE id=?", ("Elektrik dövrələri, Kirxhof qanunları, keçid prosesləri", cid))
        assert queued(cid) == 1
        drain(cid)
        v = q("SELECT * FROM syllabus_versions WHERE course_id=?", (cid,))
        assert len(v) == 1 and json.loads(v[0]["source"]) == service.DRAFT_SOURCE, "saved, not dropped"
        assert json.loads(v[0]["data"])["outcomes"] and not json.loads(v[0]["data"])["literature"]
        assert q("SELECT 1 FROM audit WHERE action='syllabus_drafted' AND detail LIKE 'SD-601 · v1 · %'")
        r = teacher.post(f"/api/syllabi/{cid}/versions/{v[0]['id']}/submit")
        assert r.status == 409 and [x["where"] for x in r.json["items"] if x["id"] == "rule"] == ["literature"], r.json
        # an earlier term's syllabus without sources is still copied (C5)
        src = course("SD-602", term("SD-2023", "2023-09-15"), other)
        published(src, OLD | {"literature": []})
        cid2 = course("SD-602", now, me, units=(("lecture", 30),))
        assert queued(cid2) == 1
        drain(cid2)
        assert json.loads(q("SELECT source FROM syllabus_versions WHERE course_id=?", (cid2,))[0]["source"])["kind"] == "copy"
        # a draft the rules refuse: audited and told, never twice while unread
        cid3 = course("SD-603", now, me, units=(("lecture", 30),))
        real = service.draft
        monkeypatch.setattr(service, "draft", lambda c, u, i: (real(c, u, i) or {}) | {"outcomes": [{"id": "N1", "text": "qısa", "bloom": "apply"}]})
        for _ in range(2):
            assert queued(cid3) == 1
            drain(cid3)
        assert not q("SELECT 1 FROM syllabus_versions WHERE course_id=?", (cid3,))
        assert len(q("SELECT 1 FROM audit WHERE action='syllabus_draft_refused' AND detail LIKE 'SD-603 · %'")) == 2
        told = q("SELECT title, body FROM notifications WHERE user_id=? AND link=?", (me, f"/teacher/syllabus?course={cid3}"))
        assert len(told) == 1 and "Sillabus layihəsi hazırlanmadı" in told[0]["title"] and "10" in told[0]["body"], told
    finally:
        assert admin.put("/api/admin/settings/syllabus", {"value": {"hours_per_credit": 30, "min_outcomes": 1, "min_literature": 0}}).status == 200
