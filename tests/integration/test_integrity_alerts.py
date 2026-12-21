"""The integrity alerts (Task 49, I-23; SA-18, SA-27, SA-28, SA-29): the rules decided from the grade ledger's events as
they are written (bulk, night, fail to pass, an administrator, someone outside the course) and from the directory (a
teacher replaced mid-term); the academic office's screen (the list, the acknowledgement with its note, never one's own),
the e-mail cap with its summary, the escalation to leadership, the check's findings never told to an administrator, and
the grade ledger read in each caller's scope.

Course IA-101 of the demo term: the demo teacher's lecture for groups IA-1 (seven students) and IA-2 (two), whose seminar
ia.t2 teaches; ia.t3 teaches nothing. One lecture was held yesterday."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from zeka.core import clock, reqctx
from zeka.legacy import store
from zeka.modules.integrity import repo as integrity_repo
from zeka.modules.integrity import service as integrity
from zeka.modules.journal import service as journal

COMPS = ["Sərbəst iş 1", "Sərbəst iş 2", "Kollokvium 1"]
EXAM = "İmtahan"
REASON = "Yazı işi yenidən yoxlanıldı, bal düzəldildi"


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


def alerts(rule, course=None):
    return q("SELECT * FROM integrity_alerts WHERE rule=? AND (? IS NULL OR course_id=?) ORDER BY id", (rule, course, course))


@pytest.fixture(scope="module")
def world(app_db):
    admin, teacher, office = app_db.client("admin"), app_db.client("teacher"), app_db.client("office")
    term = q("SELECT * FROM academic_terms WHERE active=1")[0]
    fac = q("SELECT scope_id FROM role_grants WHERE user_id=? AND role='office' AND scope_type='faculty' LIMIT 1", (office.user["id"],))[0]["scope_id"]
    dep = q("SELECT id FROM departments WHERE faculty_id=? LIMIT 1", (fac,))[0]["id"]
    g1 = admin.post("/api/directory/groups", {"name": "IA-1", "year": 2025, "faculty_id": fac}).json["id"]
    g2 = admin.post("/api/directory/groups", {"name": "IA-2", "year": 2025, "faculty_id": fac}).json["id"]
    course = admin.post("/api/directory/courses", {"code": "IA-101", "name": "Bütövlük sınağı", "credits": 5, "term_id": term["id"],
                                                   "teacher_id": teacher.user["id"], "department_id": dep}).json["id"]
    lec = admin.post("/api/directory/units", {"course_id": course, "kind": "lecture", "teacher_id": teacher.user["id"]}).json["id"]
    admin.put(f"/api/directory/units/{lec}/groups", {"group_ids": [g1, g2]})
    t2 = admin.post("/api/directory/users", {"username": "ia.t2", "full_name": "Seminar müəllimi IA", "role": "teacher"}).json["id"]
    t3 = admin.post("/api/directory/users", {"username": "ia.t3", "full_name": "Kənar müəllim IA", "role": "teacher"}).json["id"]
    sem = admin.post("/api/directory/units", {"course_id": course, "kind": "seminar", "teacher_id": t2}).json["id"]
    admin.put(f"/api/directory/units/{sem}/groups", {"group_ids": [g2]})
    ids = {}
    for n in range(1, 10):
        name = f"ia.s{n}"
        ids[name] = admin.post("/api/directory/users", {"username": name, "full_name": f"Bütövlük {name}", "role": "student",
                                                        "group_id": g1 if n <= 7 else g2, "student_no": name.upper()}).json["id"]
        admin.post(f"/api/directory/courses/{course}/enrollments", {"user_id": ids[name]})
    d = (store.now().date() - timedelta(days=1)).isoformat()
    run("INSERT INTO lessons(course_id,day,start,end,kind,unit_id,teacher_id,academic_hours,slot_day,slot_start) "
        "VALUES(?,?,'00:00','00:30','Mühazirə',?,?,2,?,'00:00')", (course, d, lec, teacher.user["id"], d))
    cells = [{"student_id": ids[f"ia.s{n}"], "component": k, "score": 2} for n in range(1, 10) for k in COMPS]
    cells += [{"student_id": ids[f"ia.s{n}"], "component": EXAM, "score": 20} for n in range(1, 10)]
    assert teacher.put(f"/api/journal/courses/{course}/grades", {"cells": cells}).status == 200
    assert teacher.post(f"/api/journal/courses/{course}/grades/publish").status == 200
    return {"course": course, "ids": ids, "teacher": teacher, "admin": admin, "office": office, "t2": t2, "t3": t3, "lec": lec,
            "sem": sem, "term": term, "seminar": signed_in(app_db, "teacher", "ia.t2"), "other": signed_in(app_db, "teacher", "ia.t3")}


def change(world, cells, client=None):
    body = {"cells": [{"student_id": world["ids"][s], "component": k, "score": v} for s, k, v in cells], "reason": REASON}
    return (client or world["teacher"]).put(f"/api/journal/courses/{world['course']}/grades", body)


# ---------------------------------------------------------------- the rules decided from the ledger's events
def test_twenty_published_scores_changed_in_one_request_is_a_bulk_alert(app_db, world):
    assert alerts("bulk", world["course"]) == []
    cells = [(f"ia.s{n}", k, 3) for n in range(1, 8) for k in COMPS][:20]
    assert change(world, cells).status == 200
    a = alerts("bulk", world["course"])
    assert len(a) == 1 and a[0]["actor_id"] == world["teacher"].user["id"] and a[0]["severity"] == "high", a
    assert alerts("off_hours", world["course"]) == [], "10:00 is a working hour"


def test_a_published_change_at_night_is_an_off_hours_alert(app_db, world, monkeypatch):
    night = datetime(2026, 11, 19, 19, 30, tzinfo=timezone.utc)                # 23:30 in Baku
    real = clock.now
    started = real()
    monkeypatch.setattr(clock, "now", lambda: night + (real() - started))
    t = app_db.client("teacher")                       # a session of the night (the morning's is idle for thirteen hours)
    assert change(world, [("ia.s1", COMPS[0], 4)], t).status == 200
    a = alerts("off_hours", world["course"])
    assert len(a) == 1 and a[0]["hour"] == "2026-11-19T23" and "23:00" in a[0]["detail"], a
    assert change(world, [("ia.s1", COMPS[1], 5)], t).status == 200
    assert alerts("off_hours", world["course"])[0]["count"] == 2, "the same hour counts, no second row"


def test_a_final_grade_turned_from_fail_to_pass_is_an_alert(app_db, world):
    f = q("SELECT passed FROM final_grades WHERE user_id=? AND course_id=?", (world["ids"]["ia.s8"], world["course"]))
    assert f and f[0]["passed"] == 0, "10 attendance + 6 + 20 exam: a fail"
    assert change(world, [("ia.s8", EXAM, 45)]).status == 200
    assert q("SELECT passed FROM final_grades WHERE user_id=? AND course_id=?", (world["ids"]["ia.s8"], world["course"]))[0]["passed"] == 1
    a = alerts("f_to_pass", world["course"])
    assert len(a) == 1 and a[0]["subject_id"] == world["ids"]["ia.s8"] and a[0]["actor_id"] == world["teacher"].user["id"]


def _as(actor: int, role: str):
    return reqctx.start(actor_id=actor, role=role, request_id="t" * 32)


def test_a_score_an_administrator_writes_by_any_path_is_a_critical_alert(app_db, world):
    admin_id = world["admin"].user["id"]
    c = store.connect()
    token = _as(admin_id, "admin")
    try:
        journal.import_grade(c, None, {"user_id": world["ids"]["ia.s9"], "course_id": world["course"], "component": COMPS[2], "score": 9.0,
                                       "max": 10}, admin_id, "bypass", None, store.iso(store.now()))
        c.commit()
    finally:
        reqctx.reset(token)
        c.close()
    a = alerts("admin_actor", world["course"])
    assert len(a) == 1 and a[0]["severity"] == "critical" and a[0]["actor_id"] == admin_id
    told = {r["user_id"] for r in q("SELECT user_id FROM notifications WHERE kind='integrity' AND body LIKE '%IA-101%'")}
    c = store.connect()
    try:
        leaders = set(integrity_repo.holders(c, "leader", unscoped=False))
    finally:
        c.close()
    assert leaders <= told and admin_id not in told, "a critical alert reaches leadership, never the administrator"


def test_a_score_written_by_a_teacher_outside_the_course_is_an_out_of_scope_alert(app_db, world):
    c = store.connect()
    token = _as(world["t3"], "teacher")
    try:
        journal.put_exam_score(c, world["t3"], world["course"], world["ids"]["ia.s9"], 30.0, 0, 1, "bypass")
        c.commit()
    finally:
        reqctx.reset(token)
        c.close()
    a = alerts("out_of_scope", world["course"])
    assert len(a) == 1 and a[0]["actor_id"] == world["t3"] and a[0]["detail"].startswith("exam")
    assert not [x for x in alerts("out_of_scope", world["course"]) if x["actor_id"] in (world["teacher"].user["id"], world["t2"])], \
        "the course's own teachers are in scope"


def test_a_teacher_replaced_after_the_term_began_is_an_alert_and_before_it_is_not(app_db, world):
    admin = world["admin"]
    before = alerts("teacher_reassigned", world["course"])
    assert len(before) == 1 and before[0]["count"] == 2, "the lecture's and the seminar's teachers, named in the middle of the term"
    assert admin.put(f"/api/directory/units/{world['sem']}", {"teacher_id": world["t3"]}).status == 200
    a = alerts("teacher_reassigned", world["course"])
    assert len(a) == 1 and a[0]["count"] == 3, "the same hour: counted on the first row"
    assert "unit" in a[0]["detail"] and a[0]["actor_id"] == admin.user["id"]
    assert admin.put(f"/api/directory/units/{world['sem']}", {"teacher_id": world["t2"]}).status == 200
    nxt = q("SELECT co.id FROM courses co JOIN academic_terms t ON t.id=co.term_id WHERE t.teaching_start>? ORDER BY co.id LIMIT 1",
            (store.now().date().isoformat(),))[0]["id"]
    assert admin.put(f"/api/directory/courses/{nxt}", {"teacher_id": world["t3"]}).status == 200
    assert alerts("teacher_reassigned", nxt) == [], "a term not begun yet: planning, not an alert"


# ---------------------------------------------------------------- the screen
def test_the_academic_office_lists_the_open_alerts_most_severe_first(app_db, world, registrar, leader, admin, teacher):
    r = registrar.get("/api/integrity/alerts")
    assert r.status == 200 and {"items", "total", "page", "pages"} <= set(r.json)
    sev = [x["severity"] for x in r.json["items"]]
    assert sev == sorted(sev) and sev[0] == "critical", "critical, high, info"
    item = next(x for x in r.json["items"] if x["rule"] == "bulk")
    assert item["course_code"] == "IA-101" and item["text"] and item["actor"]
    assert [x["rule"] for x in registrar.get("/api/integrity/alerts?rule=bulk").json["items"]] == ["bulk"]
    assert registrar.get("/api/integrity/alerts?rule=nope").status == 400 and registrar.get("/api/integrity/alerts?page=0").status == 400
    assert leader.get("/api/integrity/alerts").status == 200 and admin.get("/api/integrity/alerts").status == 200
    assert teacher.get("/api/integrity/alerts").status == 403


def test_an_alert_is_acknowledged_once_with_a_note_and_never_by_its_own_actor(app_db, world, registrar, leader, admin):
    aid = alerts("bulk", world["course"])[0]["id"]
    assert registrar.post(f"/api/integrity/alerts/{aid}/ack", {"note": "ok"}).status == 400, "the note says what was done"
    assert leader.post(f"/api/integrity/alerts/{aid}/ack", {"note": "Müəllimlə danışıldı, əsaslıdır"}).status == 403
    assert admin.post(f"/api/integrity/alerts/{aid}/ack", {"note": "Müəllimlə danışıldı, əsaslıdır"}).status == 403
    r = registrar.post(f"/api/integrity/alerts/{aid}/ack", {"note": "Müəllimlə danışıldı, yazı işləri yenidən yoxlanılıb"})
    assert r.status == 200 and r.json["ack_by"] == registrar.user["id"] and r.json["ack_at"]
    assert registrar.post(f"/api/integrity/alerts/{aid}/ack", {"note": "Yenidən qəbul cəhdi edildi"}).status == 409
    assert aid not in [x["id"] for x in registrar.get("/api/integrity/alerts").json["items"]]
    assert aid in [x["id"] for x in registrar.get("/api/integrity/alerts?state=done").json["items"]]
    c = store.connect()
    try:
        own = integrity.alert(c, "scheme_change", actor_id=registrar.user["id"], detail="öz əməli")
        c.commit()
    finally:
        c.close()
    assert registrar.post(f"/api/integrity/alerts/{own}/ack", {"note": "Öz əməlimi qəbul etməyə çalışıram"}).status == 403, "SA-27"
    assert registrar.post("/api/integrity/alerts/999999/ack", {"note": "Mövcud olmayan xəbərdarlıq"}).status == 404


def test_an_alert_names_the_rule_and_the_course_only(app_db, world, registrar):
    n = q("SELECT title, body FROM notifications WHERE user_id=? AND kind='integrity' AND body LIKE '%IA-101%'", (registrar.user["id"],))
    assert n
    for x in n:
        text = x["title"] + x["body"]
        assert not any(name in text for name in world["ids"]) and REASON not in text and "45" not in text, x


def test_ten_alert_e_mails_an_hour_a_person_then_one_summary_and_a_critical_one_always(app_db, world, registrar, monkeypatch):
    monkeypatch.setenv("ZEKA_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("ZEKA_SECURITY_CONTACT", "mailto:security@example.org")
    hour = datetime(2026, 11, 21, 6, 5, tzinfo=timezone.utc)                   # 10:05 in Baku, a day of its own
    monkeypatch.setattr(clock, "now", lambda: hour)
    uid = registrar.user["id"]
    run("UPDATE users SET email='tedris.ofisi@example.org' WHERE id=? AND email IS NULL", (uid,))

    def mails():
        return q("SELECT params FROM outbox WHERE user_id=? AND kind='integrity' AND created_at>=?", (uid, hour.isoformat(timespec="seconds")))
    c = store.connect()
    try:
        for actor in range(1, 31):
            integrity.alert(c, "staff_account", actor_id=900000 + actor, detail="kütləvi")
        integrity.alert(c, "check_chain", detail="sınaq")
        c.commit()
    finally:
        c.close()
    got = mails()
    assert len(got) == 11 and sum("Qiymət dəftərinin zənciri" in m["params"] for m in got) == 1, "ten of thirty, and the critical one"
    monkeypatch.setattr(clock, "now", lambda: hour + timedelta(hours=1))
    c = store.connect()
    try:
        out = integrity.escalate(c)
        c.commit()
        assert integrity.escalate(c).endswith("summaries 0"), "a summary is sent once"
        c.commit()
    finally:
        c.close()
    assert "summaries" in out and len(mails()) == 12
    summary = json.loads(mails()[-1]["params"])
    assert "20" in json.dumps(summary["title"], ensure_ascii=False), summary
    contact = q("SELECT COUNT(*) n FROM outbox WHERE address='security@example.org' AND created_at>=?", (hour.isoformat(timespec="seconds"),))
    assert contact[0]["n"] >= 1, "the critical one reached the security contact"


def test_a_high_alert_nobody_acknowledged_in_three_days_goes_to_leadership_once(app_db, world, leader, monkeypatch):
    then = datetime(2026, 11, 10, 6, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(clock, "now", lambda: then)
    c = store.connect()
    try:
        aid = integrity.alert(c, "rate_limited", actor_id=world["t3"], course_id=world["course"], detail="köhnə")
        c.commit()
    finally:
        c.close()
    monkeypatch.setattr(clock, "now", lambda: then + timedelta(days=3, minutes=1))
    c = store.connect()
    try:
        integrity.escalate(c)
        integrity.escalate(c)
        c.commit()
    finally:
        c.close()
    assert q("SELECT escalated_at FROM integrity_alerts WHERE id=?", (aid,))[0]["escalated_at"]
    n = q("SELECT COUNT(*) n FROM notifications WHERE user_id=? AND kind='integrity' AND title LIKE '%cavabsız%'", (leader.user["id"],))
    assert n[0]["n"] == 1


def test_a_check_finding_reaches_the_office_leadership_and_the_contact_never_an_administrator(app_db, world, monkeypatch):
    monkeypatch.setenv("ZEKA_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("ZEKA_SECURITY_CONTACT", "security@example.org")
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 11, 22, 23, 0, tzinfo=timezone.utc))
    part = {"status": "findings", "findings": [{"problem": "mac", "seq": 5}], "findings_total": 1, "note": None}
    ok = {"status": "ok", "findings": [], "findings_total": 0, "note": None}
    result = {"started_at": "x", "finished_at": "y", "status": "findings", "head_seq": 9, "restore": [],
              "checks": {"chain": part, **{k: ok for k in ("roots", "state", "finals", "exams", "documents", "backup")}}}
    c = store.connect()
    try:
        rid = integrity.record_check(c, result)
        c.commit()
        admins = set(integrity_repo.admins_among(c, [r["id"] for r in store.rows(c, "SELECT id FROM users")]))
        office = set(integrity_repo.holders(c, "academic_office"))
        leaders = set(integrity_repo.holders(c, "leader", unscoped=False))
    finally:
        c.close()
    a = alerts("check_chain")[-1]
    assert a["severity"] == "critical" and f"run #{rid}" in a["detail"]
    told = {r["user_id"] for r in q("SELECT user_id FROM notifications WHERE kind='integrity' AND created_at>=? AND title LIKE '%zənciri%'",
                                    ("2026-11-23T03:00",))}
    assert office <= told and leaders <= told and not told & admins
    assert q("SELECT COUNT(*) n FROM outbox WHERE address='security@example.org' AND created_at>=?", ("2026-11-22T23:00",))[0]["n"] >= 1


# ---------------------------------------------------------------- the ledger in each caller's scope (SA-11, SA-18)
def test_the_university_wide_office_reads_the_whole_ledger_with_its_context(app_db, world, registrar):
    r = registrar.get("/api/integrity/ledger")
    assert r.status == 200 and r.json["total"] == q("SELECT MAX(seq) n FROM grade_events")[0]["n"] and len(r.json["items"]) == 50
    assert {"session", "request_id", "ip", "actor_role"} <= set(r.json["items"][0])
    seqs = [x["seq"] for x in r.json["items"]]
    assert seqs == sorted(seqs, reverse=True)
    mine = registrar.get(f"/api/integrity/ledger?course={world['course']}&kind=change&student={world['ids']['ia.s1']}").json
    assert mine["total"] >= 2 and {x["kind"] for x in mine["items"]} == {"change"}
    assert mine["items"][0]["reason"] == REASON and isinstance(mine["items"][0]["new"], dict)
    assert any(x["ip"] for x in mine["items"]), "the address comes from the audit log by the request id"
    assert registrar.get("/api/integrity/ledger?kind=nope").status == 400 and registrar.get("/api/integrity/ledger?from=2026-13-01").status == 400


def test_a_teacher_reads_the_ledger_of_their_course_a_seminar_teacher_only_their_group(app_db, world):
    t, s, o, cid = world["teacher"], world["seminar"], world["other"], world["course"]
    assert t.get("/api/integrity/ledger").status == 400, "a teacher names the course"
    full = t.get(f"/api/integrity/ledger?course={cid}").json
    assert full["total"] > 0 and not {"session", "request_id", "ip"} & set(full["items"][0])
    sem = s.get(f"/api/integrity/ledger?course={cid}").json
    group = {world["ids"]["ia.s8"], world["ids"]["ia.s9"]}
    assert sem["total"] > 0 and {x["user_id"] for x in sem["items"]} <= group, "S1: only the seminar's own students"
    a = s.get(f"/api/integrity/ledger?course={cid}&student={world['ids']['ia.s1']}")
    missing = s.get(f"/api/integrity/ledger?course={cid}&student=999999")
    assert a.status == missing.status == 404 and a.body == missing.body
    x, y = o.get(f"/api/integrity/ledger?course={cid}"), o.get("/api/integrity/ledger?course=999999")
    assert x.status == y.status == 404 and x.body == y.body, "another teacher's course reads as one that does not exist"


def test_a_dean_s_office_reads_its_faculty_s_course_and_a_student_only_their_published_values(app_db, world, office):
    assert office.get(f"/api/integrity/ledger?course={world['course']}").status == 200
    other = q("SELECT co.id FROM courses co JOIN departments d ON d.id=co.department_id WHERE d.faculty_id NOT IN "
              "(SELECT scope_id FROM role_grants WHERE user_id=? AND role='office') LIMIT 1", (office.user["id"],))
    if other:
        assert office.get(f"/api/integrity/ledger?course={other[0]['id']}").status == 404
    s = app_db.client()
    assert s.post("/api/auth/demo", {"role": "student", "user": "ia.s1"}).status == 200
    assert world["teacher"].put(f"/api/journal/courses/{world['course']}/grades",
                                {"cells": [{"student_id": world["ids"]["ia.s1"], "component": "Kollokvium 2", "score": 7}]}).status == 200
    r = s.get("/api/integrity/ledger")
    assert r.status == 200 and r.json["total"] > 0
    assert {x["user_id"] for x in r.json["items"]} == {world["ids"]["ia.s1"]}
    assert not [x for x in r.json["items"] if x["kind"] == "draft" or (isinstance(x["new"], dict) and x["new"].get("status") == "draft")]
    assert not {"session", "request_id", "ip"} & set(r.json["items"][0]) and r.json["items"][0]["actor"]
    other_student, nothing = s.get(f"/api/integrity/ledger?student={world['ids']['ia.s2']}"), s.get("/api/integrity/ledger?student=999999")
    assert other_student.status == nothing.status == 404 and other_student.body == nothing.body


def test_reading_one_student_s_ledger_is_audited(app_db, world, registrar):
    before = q("SELECT COUNT(*) n FROM audit WHERE action='read_ledger' AND user_id=?", (registrar.user["id"],))[0]["n"]
    assert registrar.get(f"/api/integrity/ledger?student={world['ids']['ia.s3']}").status == 200
    assert q("SELECT COUNT(*) n FROM audit WHERE action='read_ledger' AND user_id=?", (registrar.user["id"],))[0]["n"] == before + 1


def test_a_faculty_s_academic_office_reads_its_faculty_s_ledger_and_never_the_university_s_alerts(app_db, world, admin):
    """The alerts, the runs and the roots are told to the university-wide office only: a faculty-scoped one neither reads
    nor acknowledges them (SA-18, SA-27); it reads the ledger of its faculty's courses."""
    fac = q("SELECT d.faculty_id f FROM courses co JOIN departments d ON d.id=co.department_id WHERE co.id=?", (world["course"],))[0]["f"]
    uid = admin.post("/api/directory/users", {"username": "ia.ao", "full_name": "Fakültə tədris hissəsi IA", "role": "teacher"}).json["id"]
    run("INSERT INTO role_grants(user_id, role, scope_type, scope_id, granted_at) VALUES(?, 'academic_office', 'faculty', ?, ?)",
        (uid, fac, store.iso(store.now())))
    ao = signed_in(app_db, "teacher", "ia.ao")
    assert ao.post("/api/me/role", {"role": "academic_office"}).status == 200
    aid = alerts("bulk", world["course"])[0]["id"]
    for path in ("/api/integrity/alerts", "/api/integrity/runs", "/api/integrity/runs/1", "/api/integrity/roots"):
        assert ao.get(path).status == 403, path
    assert ao.post(f"/api/integrity/alerts/{aid}/ack", {"note": "Fakültədən qəbul etməyə cəhd"}).status == 403
    assert not q("SELECT 1 FROM integrity_alerts WHERE ack_by=?", (uid,))
    assert ao.get(f"/api/integrity/ledger?course={world['course']}").status == 200
    other = q("SELECT co.id FROM courses co JOIN departments d ON d.id=co.department_id WHERE d.faculty_id<>? LIMIT 1", (fac,))
    if other:
        assert ao.get(f"/api/integrity/ledger?course={other[0]['id']}").status == 404


def test_the_same_act_after_its_alert_was_acknowledged_is_a_new_open_alert(app_db, world, registrar, monkeypatch):
    """SA-27: an acknowledged alert is not counted on; the act again in the same hour opens a new one that is told."""
    t = clock.now()
    monkeypatch.setattr(clock, "now", lambda: t)                       # one hour of the suite's day, held still
    hour = store.now().strftime("%Y-%m-%dT%H")
    c = store.connect()
    try:
        first = integrity.alert(c, "teacher_reassigned", actor_id=world["t3"], course_id=world["course"], detail="bir")
        assert integrity.alert(c, "teacher_reassigned", actor_id=world["t3"], course_id=world["course"], detail="iki") is None, "counted"
        c.commit()
    finally:
        c.close()
    assert registrar.post(f"/api/integrity/alerts/{first}/ack", {"note": "Kafedra ilə yoxlanıldı, əsaslıdır"}).status == 200
    c = store.connect()
    try:
        again = integrity.alert(c, "teacher_reassigned", actor_id=world["t3"], course_id=world["course"], detail="üç")
        c.commit()
    finally:
        c.close()
    rows_ = {r["id"]: r for r in alerts("teacher_reassigned", world["course"]) if r["hour"] == hour}
    assert again and again != first and rows_[first]["count"] == 2 and rows_[again]["ack_at"] is None
    assert again in [x["id"] for x in registrar.get("/api/integrity/alerts?rule=teacher_reassigned").json["items"]]
