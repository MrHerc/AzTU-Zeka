"""The joint acceptance's findings (2026-12-22), one test each on the demo data: the journal's publication and its notices
(DAY-2, 3, 5, 11, 14, 17), what a role sees and may act on (STAFF-5, 7, 9, 15, 18), an edit form never gets a translation
of what it sends back (LANG-1, 8, 14, 18), an exam closes the forum and the clubs (SEC-1), and an erased person's name
leaves other people's notices (SEC-2). The prod side is test_acceptance_prod.py, the browser's test_acceptance_pages.py."""
import json

import pytest

from tests.integration.classfix import assignment, build_class, q, run, student, teacher, uid
from zeka.legacy import store
from zeka.modules.directory import repo as directory_repo
from zeka.modules.directory import service as directory
from zeka.modules.identity import repo as identity_repo

COMP = "Sərbəst iş 1"


@pytest.fixture(scope="module")
def k(app_db):
    return build_class(app_db, "ACC-1")


@pytest.fixture(scope="module")
def registrar(app_db):
    s = app_db.client("office")
    assert s.post("/api/me/role", {"role": "academic_office"}).status == 200
    return s


def notices(user_id: int, kind: str | None = None) -> list[dict]:
    return [n for n in q("SELECT * FROM notifications WHERE user_id=? ORDER BY id", (user_id,)) if kind in (None, n["kind"])]


# ---------------------------------------------------------------- the journal
def test_a_first_published_score_is_told_once_and_a_correction_says_changed(k):
    """DAY-5: the planner leaves score warnings to the journal's notice, which a first publication never sent."""
    lead, me, course = k["lead"], uid("aysel"), k["course"]
    before = len(notices(me, "grade"))
    put = lambda score, reason=None: lead.put(f"/api/journal/courses/{course}/grades", {  # noqa: E731
        "cells": [{"student_id": me, "component": "Kollokvium 1", "score": score}], "reason": reason})
    assert put(4).status == 200 and len(notices(me, "grade")) == before, "a draft tells nobody"
    assert lead.post(f"/api/journal/courses/{course}/grades/publish").status == 200
    told = notices(me, "grade")
    assert len(told) == before + 1 and "ACC-1 fənnində balınız dərc olundu" in told[-1]["title"]
    assert told[-1]["link"] == f"/student/grades?course={course}" and "4" not in told[-1]["body"]
    assert lead.post(f"/api/journal/courses/{course}/grades/publish").status == 200 and len(notices(me, "grade")) == before + 1
    assert put(5, "Hesablama səhvi").status == 200
    assert len(notices(me, "grade")) == before + 1 and "dəyişdi" in notices(me, "grade_change")[-1]["title"]


def test_the_student_reads_the_journal_s_own_semester_total(k):
    """DAY-3: 35.25 was 35,2 for the student."""
    lead, me, course = k["lead"], uid("aysel"), k["course"]
    assert lead.put(f"/api/journal/courses/{course}/grades", {"cells": [{"student_id": me, "component": "Kollokvium 2", "score": 3.25}],
                                                              "reason": "Yoxlama"}).status == 200
    assert lead.post(f"/api/journal/courses/{course}/grades/publish").status == 200
    table = lead.get(f"/api/journal/courses/{course}/grades").json
    total = next(s for s in table["students"] if s["id"] == me)["result"]["semester"]
    mine = next(x for x in k["s1"].get("/api/grades").json["courses"] if x["id"] == course)["semester"]
    assert mine == total == round(total, 2) and (total * 100) % 10 == 5, (mine, total)


def test_a_retracted_document_s_notices_leave_the_students(app_db):
    """DAY-4: «Yeni tədris materialı» opened a bare 404 page; the course's teacher can still open it."""
    doc = q("SELECT d.id, d.course_id, v.id vid, u.id tid, u.username FROM content_docs d JOIN content_versions v ON v.doc_id=d.id AND v.status='published' "
            "JOIN courses co ON co.id=d.course_id JOIN users u ON u.id=co.teacher_id")[0]
    link, me = f"/teaching-doc/{doc['id']}", app_db.client("student").user["id"]
    c = store.connect()
    try:
        store.notify(c, [me, doc["tid"]], "content", "Yeni tədris materialı", "", link, email=False, push=False)
        c.commit()
    finally:
        c.close()
    r = teacher(app_db, doc["username"]).post(f"/api/teaching-docs/{doc['id']}/versions/{doc['vid']}/retract", {"note": "Mətndə səhv var"})
    assert r.status == 200, r.text
    assert not [n for n in notices(me, "content") if n["link"] == link] and [n for n in notices(doc["tid"], "content") if n["link"] == link]


@pytest.mark.parametrize("asked", ("Qayıblarım neçədir?", "Davamiyyətim necədir?"))
def test_a_question_about_absences_is_answered_about_absences(app_db, asked):
    """DAY-14: it listed an overdue work and said nothing of absences."""
    r = app_db.client("student").post("/api/planner/ask", {"question": asked})
    assert r.status == 200, r.text
    assert "/student/attendance" in r.text and "vaxtı keçib" not in r.text, r.text


def test_the_seeded_notices_name_no_number_the_page_contradicts(app_db):
    """STAFF-16: «7 göstərici hədəfə çatıb» over a page with one, «2 müraciət» over a tile of one."""
    seeded = q("SELECT title, body FROM notifications WHERE kind IN ('sla', 'report') AND link IN ('/office', '/leader')")
    assert len(seeded) >= 2 and not [n for n in seeded if any(ch.isdigit() for ch in n["title"] + n["body"])], seeded


def test_a_past_term_s_final_names_its_course_in_the_ledger(registrar):
    """DAY-11: a transcript row has no course row; «yekun qiymət — 95» named no subject."""
    rows = registrar.get(f"/api/integrity/ledger?student={uid('aysel')}&kind=baseline").json["items"]
    past = [x for x in rows if x["component"] == "final" and not x["course_code"]]
    assert past and all(x["course_name"] for x in past), rows[:3]


def test_a_student_is_offered_only_the_kinds_a_student_gets(app_db):
    """DAY-17."""
    mine = {x["kind"] for x in app_db.client("student").get("/api/me/notifications").json["kinds"]}
    theirs = {x["kind"] for x in app_db.client("office").get("/api/me/notifications").json["kinds"]}
    assert {"grade", "assignment"} <= mine and not mine & {"question", "radar", "academy"} and {"question", "radar"} <= theirs


# ---------------------------------------------------------------- roles
def test_a_page_of_another_role_of_the_person_says_which(app_db):
    """STAFF-7, LANG-5: a notice goes to the person, a session acts in one role."""
    s = app_db.client("office", lang="en")
    r = s.get("/api/syllabi/queue")
    assert (r.status, r.json["code"], r.json["role"]) == (403, "other_role", "academic_office") and "Academic office" in r.json["error"]
    r = app_db.client("student").get("/api/syllabi/queue")
    assert r.status == 403 and r.json.get("code") != "other_role", "a role not held is not named"


def test_the_requests_badge_counts_what_waits_for_the_acting_role(app_db):
    """STAFF-9: it counted for the leadership and the administrator, who act on no step, and never for the department
    head and the academic office, who do."""
    c = store.connect()
    try:
        kind = {json.loads(t["step_roles"])[0]: t["code"] for t in store.rows(c, "SELECT code, step_roles FROM request_types ORDER BY code DESC")}
    finally:
        c.close()
    t, me = store.iso(store.now()), uid("aysel")
    course = q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"]
    office, registrar, head = app_db.client("office"), app_db.client("office"), app_db.client("dept_head")
    assert registrar.post("/api/me/role", {"role": "academic_office"}).status == 200
    who = {"office": office, "academic_office": registrar, "dept_head": head}
    for role, s in who.items():
        before = s.get("/api/badges").json["office"]
        if role not in kind:
            continue
        run("INSERT INTO requests(type_code,student_id,data,status,step,created_at,updated_at,due_at) VALUES(?,?,?,'submitted',0,?,?,?)",
            (kind[role], me, json.dumps({"course": course}), t, t, t))
        assert s.get("/api/badges").json["office"] == before + 1, role
    assert len(kind) >= 2, kind
    for role in ("leader", "admin", "student", "teacher"):
        assert "office" not in app_db.client(role).get("/api/badges").json, role


def test_the_badge_of_a_faculty_s_academic_office_agrees_with_the_action_s_own_scope(app_db):
    """RB-7: one query for any number of students, with the answer ``covers`` gives."""
    from zeka.legacy import common
    c = store.connect()
    try:
        fid = store.row(c, "SELECT faculty_id FROM study_groups g JOIN users u ON u.group_id=g.id WHERE u.username='aysel'")["faculty_id"]
        other = c.execute("INSERT INTO faculties(code,name,active,created_at,updated_at) VALUES('RB7','Başqa',1,'2026-11-19','2026-11-19')").lastrowid
        gid = c.execute("INSERT INTO study_groups(name,year,faculty_id) VALUES('RB7-1',2025,?)", (other,)).lastrowid
        moved = [r["id"] for r in store.rows(c, "SELECT id FROM users WHERE role='student' AND username<>'aysel' LIMIT 5")]
        c.executemany("UPDATE users SET group_id=? WHERE id=?", [(gid, x) for x in moved])
        code = store.row(c, "SELECT code FROM request_types WHERE json_extract(step_roles,'$[0]')='academic_office'")["code"]
        for x in [uid("aysel"), *moved]:
            c.execute("INSERT INTO requests(type_code,student_id,data,status,step,created_at,updated_at,due_at) VALUES(?,?,'{}','submitted',0,'x','x','x')", (code, x))
        u = {"id": uid("leyla"), "role": "academic_office", "primary_role": "teacher"}
        for scope in (fid, other):
            c.execute("DELETE FROM role_grants WHERE user_id=?", (u["id"],))
            c.execute("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_at) VALUES(?,'academic_office','faculty',?,'x')", (u["id"], scope))
            open_ = store.rows(c, "SELECT r.student_id, r.step, t.step_roles FROM requests r JOIN request_types t ON t.code=r.type_code "
                                  "WHERE r.status IN ('submitted','in_progress')")
            mine = [r for r in open_ if (x := json.loads(r["step_roles"]))[min(r["step"], len(x) - 1)] == "academic_office"]
            seen = []
            c.set_trace_callback(seen.append)
            n = common.waiting(c, u)
            c.set_trace_callback(None)
            assert n == sum(common.covers(c, u, "academic_office", r["student_id"], {}) for r in mine) > 0
            assert len(seen) <= 3, seen
    finally:
        c.rollback()
        c.close()


def test_who_approves_a_step_is_not_told_of_it_as_a_new_request(app_db):
    """STAFF-15: both steps of this type are the dean's office's."""
    c = store.connect()
    try:
        code = next(t["code"] for t in store.rows(c, "SELECT code, step_roles FROM request_types WHERE enabled=1")
                    if json.loads(t["step_roles"])[:2] == ["office", "office"])
    finally:
        c.close()
    office, t = app_db.client("office"), store.iso(store.now())
    rid = run("INSERT INTO requests(type_code,student_id,data,status,step,created_at,updated_at,due_at) VALUES(?,?,'{}','submitted',0,?,?,?)",
              (code, uid("aysel"), t, t, t))
    before = len(notices(office.user["id"]))
    r = office.post(f"/api/requests/{rid}/action", {"action": "approve"})
    assert r.status == 200, r.text
    assert len(notices(office.user["id"])) == before


def test_a_scope_is_named_and_an_office_without_one_is_told_so(app_db):
    """STAFF-5: the grant and the second administrator's request showed a database number."""
    admin, u = app_db.client("admin"), uid("leyla")
    f = q("SELECT id, name FROM faculties ORDER BY id")[0]
    assert admin.post(f"/api/admin/users/{u}/roles", {"role": "office", "scope_type": "faculty", "scope_id": f["id"]}).status == 200
    grant = next(x for x in admin.get(f"/api/admin/users/{u}/roles").json if x["role"] == "office")
    try:
        assert grant["scope_name"] == f["name"]
        assert app_db.client("office").get("/api/office/summary").json["no_scope"] is False
        run("UPDATE role_grants SET role='office', scope_type='course' WHERE user_id=? AND role='office'", (u,))
        s = teacher(app_db, "leyla")
        assert s.post("/api/me/role", {"role": "office"}).status == 200
        assert s.get("/api/office/summary").json["no_scope"] is True
    finally:
        run("DELETE FROM role_grants WHERE id=?", (grant["id"],))


def test_two_terms_offerings_of_a_course_are_told_apart_in_a_grant(app_db):
    """RF-5, RS-3: the grants list and the second administrator's request named both «Elektrik dövrələrinin nəzəriyyəsi»."""
    admin, u = app_db.client("admin"), uid("leyla")
    co = q("SELECT c.id, c.code, c.name, t.code term FROM courses c JOIN academic_terms t ON t.id=c.term_id WHERE c.code='ELM-2105'")[0]
    other = q("SELECT id, code FROM academic_terms WHERE code<>?", (co["term"],))[0]
    twin = run("INSERT INTO courses(code,name,term_id,credits,active) VALUES(?,?,?,5,1)", (co["code"], co["name"], other["id"]))
    try:
        for x in (co["id"], twin):
            assert admin.post(f"/api/admin/users/{u}/roles", {"role": "dept_head", "scope_type": "course", "scope_id": x}).status == 200
        names = {x["scope_id"]: x["scope_name"] for x in admin.get(f"/api/admin/users/{u}/roles").json if x["scope_type"] == "course"}
        assert names == {co["id"]: f"{co['code']} · {co['term']} · {co['name']}", twin: f"{co['code']} · {other['code']} · {co['name']}"}
    finally:
        run("DELETE FROM role_grants WHERE user_id=?", (u,))
        run("DELETE FROM courses WHERE id=?", (twin,))


def test_a_refused_field_of_the_registry_is_named_as_on_the_form(app_db):
    """STAFF-18: «credits» on a page whose field is «Kredit»."""
    r = app_db.client("admin").post("/api/directory/courses", {"code": "ACC-9", "name": "Sınaq", "credits": 999})
    assert r.status == 400 and "«Kredit" in r.json["error"] and "credits" not in r.json["error"], r.text


# ---------------------------------------------------------------- an edit form sends back what is stored
def unchanged(sql: str, act) -> None:
    before = q(sql)
    assert before
    act()
    assert q(sql) == before


@pytest.mark.parametrize("lang", ("en", "ru"))
def test_saving_a_form_in_another_language_changes_no_stored_text(app_db, registrar, k, lang):
    """LANG-1: the answers were translated, and Save wrote the translation over the university's Azerbaijani data."""
    admin, office = app_db.client("admin", lang=lang), app_db.client("office", lang=lang)

    def university():
        v = admin.get("/api/admin/settings").json["university"]
        r = admin.put("/api/admin/settings/university", {"value": {x: y for x, y in v.items() if x in PROFILE}})
        assert r.status == 200 and r.json["university"] == v, r.text
    from zeka.modules.tenant.service import PROFILE
    c = store.connect()
    try:
        before = store.setting(c, "university")
        university()
        assert store.setting(c, "university") == before
    finally:
        c.close()
    grading = admin.get("/api/admin/settings").json["grading"]
    assert [x["name"] for x in grading["components"]] == [x["name"] for x in app_db.client("admin").get("/api/admin/settings").json["grading"]["components"]]

    for entity, sql in (("faculties", "SELECT id, name FROM faculties"), ("courses", "SELECT id, name FROM courses"),
                        ("terms", "SELECT id, name FROM academic_terms"), ("departments", "SELECT id, name FROM departments")):
        for x in admin.get(f"/api/directory/{entity}").json["items"][:3]:
            unchanged(sql, lambda e=entity, x=x: admin.put(f"/api/directory/{e}/{x['id']}", {"name": x["name"]}))
            assert admin.put(f"/api/directory/{entity}/{x['id']}", {"name": x["name"]}).status == 200

    reg = app_db.client("office", lang=lang)
    assert reg.post("/api/me/role", {"role": "academic_office"}).status == 200
    row_ = next(x for x in reg.get("/api/timetable").json["rows"] if x["unit_id"] and x["room_id"])

    def timetable():
        body = {f: row_[f] for f in ("weekday", "start", "end", "room", "weeks", "academic_hours")}
        r = reg.put(f"/api/timetable/{row_['id']}", body)
        assert r.status == 200 and r.json["room"] == row_["room"], r.text
    unchanged("SELECT id, room, room_id FROM timetable", timetable)

    x = next(n for n in office.get("/api/news/manage").json["items"] if not n["event_start"])
    r = {}

    def news():
        r["r"] = office.put(f"/api/news/{x['id']}", {**{f: x[f] for f in ("kind", "title", "summary", "body", "audience", "pinned", "important")},
                                                     "tags": ",".join(x["tags"]), **x["cover"], "draft": x["status"] == "draft"})
    unchanged("SELECT id, title, summary, body, tags FROM news", news)
    assert r["r"].status == 200, r["r"].text

    kb = reg.get("/api/kb").json[0]
    a = reg.get(f"/api/kb/{kb['id']}").json["article"]
    stored = q("SELECT * FROM campus_kb WHERE id=?", (kb["id"],))[0]
    assert {f: a[f] for f in stored if isinstance(stored[f], str) and f in a and f not in ("tags", "keywords")} == \
        {f: stored[f] for f in stored if isinstance(stored[f], str) and f in a and f not in ("tags", "keywords")}

    bank = app_db.client("teacher", lang=lang).get(f"/api/questions?course_id={q('SELECT id FROM courses WHERE code=?', ('ELM-2105',))[0]['id']}").json
    texts = {x["id"]: x["text"] for x in q("SELECT id, text FROM questions")}
    assert bank and all(x["text"] == texts[x["id"]] for x in bank)


def test_a_question_s_level_and_difficulty_are_translated(app_db):
    """LANG-8: «Anlama», «Asan» and «Çətin» had no translation, «Orta» was the average score."""
    cid = q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"]
    for lang, words in (("az", {"Asan", "Orta çətinlik", "Çətin"}), ("en", {"Easy", "Medium", "Hard"}), ("ru", {"Лёгкий", "Средний", "Трудный"})):
        bank = app_db.client("teacher", lang=lang).get(f"/api/questions?course_id={cid}").json
        assert {x["difficulty"] for x in bank} <= words and len({x["difficulty"] for x in bank}) >= 2, lang
        assert lang == "az" or not {x["bloom"] for x in bank} & {"Anlama", "Tətbiq", "Xatırlama", "Təhlil"}, lang


def test_registry_names_follow_the_page_s_language(app_db):
    """LANG-14: the syllabus overview and the course page kept Azerbaijani names, the statements page translated them."""
    s = app_db.client("office", lang="en")
    assert s.post("/api/me/role", {"role": "academic_office"}).status == 200
    got = s.get("/api/syllabi/overview").json
    assert "semester" in got["term"]["name"] and "Theory of electric circuits" in {x["name"] for x in got["items"]}, got["term"]
    cid = q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"]
    assert s.get(f"/api/syllabi/{cid}").json["course"]["name"] == "Theory of electric circuits"
    picker = {x["code"]: x["name"] for x in s.get("/api/directory/courses?active=1").json["items"]}
    assert picker["ELM-2105"] == "Theory of electric circuits", "the journal's course picker"
    fixes = s.get("/api/journal/corrections").json["items"]
    assert fixes and "İmtahan" not in {x["component"] for x in fixes}


def test_the_radar_trend_has_one_point_a_day(app_db):
    """LANG-18: the snapshot of the day and the live week both carried today's date."""
    run("INSERT OR REPLACE INTO risk_snapshots(course_id, week_start, high, watch, ok) VALUES(0, ?, 1, 1, 1)", (store.now().date().isoformat(),))
    for who in ("teacher", "leader"):
        weeks = [x["week_start"] for x in app_db.client(who).get("/api/radar").json["trend"]]
        assert len(weeks) == len(set(weeks)) >= 2, (who, weeks)


# ---------------------------------------------------------------- security
def _club(a: int, b: int) -> int:
    t = store.iso(store.now())
    club = run("INSERT INTO clubs(name,description,leader_id,status,created_at) VALUES('Sınaq klubu','',?,'approved',?)", (a, t))
    for u, role in ((a, "leader"), (b, "member")):
        run("INSERT INTO club_members(club_id,user_id,role,status,conduct_at,created_at) VALUES(?,?,?,'member',?,?)", (club, u, role, t, t))
    return run("INSERT INTO club_channels(club_id,name,kind,created_at) VALUES(?,'Ümumi','chat',?)", (club, t))


def test_a_student_taking_an_exam_neither_reads_nor_writes_where_students_talk(app_db, k):
    """SEC-1 (MSA-09): messaging, the tutor and the planner were closed, the course forum and the club chats were not."""
    s, mate, course = k["s1"], k["s2"], k["course"]
    tid = mate.post(f"/api/courses/{course}/qa", {"title": "Kirxhof qanunu", "text": "İkinci qanunu izah edin."}).json["id"]
    ch = _club(s.user["id"], mate.user["id"])
    calls = [("GET", f"/api/courses/{course}/qa", None), ("POST", f"/api/courses/{course}/qa", {"title": "Sual bir", "text": "Cavab nədir?"}),
             ("GET", f"/api/qa/topics/{tid}", None), ("POST", f"/api/qa/topics/{tid}/replies", {"text": "Cavab B"}),
             ("GET", f"/api/channels/{ch}/messages", None), ("POST", f"/api/channels/{ch}/messages", {"text": "Cavab B"})]
    assert {s.request(*x).status for x in calls} == {200}
    t = store.iso(store.now())
    aid = run("INSERT INTO exam_attempts(exam_id, student_id, started_at, deadline_at, auto, status) VALUES(999999, ?, ?, ?, 0, 'in_progress')",
              (s.user["id"], t, t))
    try:
        for x in calls:
            r = s.request(*x)
            assert (r.status, r.json.get("code")) == (403, "exam"), (x, r.text)
        assert mate.get(f"/api/qa/topics/{tid}").status == k["lead"].get(f"/api/courses/{course}/qa").status == 200, "others are not held back"
    finally:
        run("DELETE FROM exam_attempts WHERE id=?", (aid,))
    assert {s.request(*x).status for x in calls} == {200}


def _leave_traces(s, name: str, mark: str, me: int, lead: int) -> None:
    """A person's topic, ticket, conversation, booking, request and Radar notices in other people's lists and e-mails."""
    assert s.post("/api/courses/1/qa", {"title": f"{mark} mövzu", "text": f"{mark} sualı izah edin"}).status == 200
    assert s.post("/api/support/tickets", {"category": "other", "subject": f"{mark} dəstək", "body": f"{mark} kömək edin"}).status == 200
    conv = run("INSERT INTO conversations(kind,a_user_id,b_user_id,opened_by,created_at) VALUES('direct',?,?,?,?)",
               (min(me, lead), max(me, lead), me, store.iso(store.now())))
    req = f"/office/request/{run('INSERT INTO requests(type_code,student_id,data,status,created_at) VALUES(?,?,?,?,?)', ('transcript', me, '{}', 'issued', ''))}"
    c = store.connect()
    try:
        from zeka.core.i18n import T3, Lit
        for title, body, link in ((T3("{name} sizə yazdı", name=Lit(name)), "", f"/messages/{conv}"),
                                  (T3("{name} qəbul saatına yazıldı", name=Lit(name)), "", "/office-hours"),
                                  (T3("Yeni müraciət: {type}", type="Arayış"), f"{name} · Arayış", req),
                                  (T3("{student} dəstək planını tamamladı", student=name), "", f"/radar/student/{me}?course=1")):
            store.notify(c, [lead], "support", title, body, link, email=False, push=False)
        run_sql = "INSERT INTO outbox(user_id,address,kind,template,params,lang,next_at,created_at) VALUES(?,?,'support','notification',?,'az',?,?)"
        c.execute(run_sql, (lead, "x@example.edu", json.dumps({"title": f"{name}: sorğu", "body": "", "link": req}, ensure_ascii=False), "", ""))
        c.commit()
    finally:
        c.close()


@pytest.mark.parametrize("namesake", (False, True))
def test_an_erased_person_s_name_and_words_leave_other_people_s_notices(app_db, namesake):
    """SEC-2 (SA-F6): the erasure deleted the person's own notices only. A namesake keeps the notices of theirs."""
    lead = uid("rauf")
    who = q("SELECT id, username, full_name FROM users WHERE role='student' AND synthetic=1 AND status='active' ORDER BY id LIMIT 1 OFFSET ?",
            (21 + namesake,))[0]
    name, me, mark = who["full_name"], who["id"], f"ZZMARK{int(namesake)}"
    s = student(app_db, who["username"])
    if not q("SELECT 1 FROM enrollments WHERE user_id=? AND course_id=1", (me,)):
        run("INSERT INTO enrollments(user_id, course_id) VALUES(?, 1)", (me,))
    booking = "INSERT INTO office_bookings(hours_id,teacher_id,student_id,day,start,end,status,created_at) VALUES(1,?,?,'2026-12-01','10:00','10:20','done','')"
    run(booking, (lead, me))
    _leave_traces(s, name, mark, me, lead)
    if namesake:
        other = q("SELECT id FROM users WHERE role='student' AND id<>? ORDER BY id DESC", (me,))[0]["id"]
        run("UPDATE users SET full_name=? WHERE id=?", (name, other))
        run("INSERT INTO notifications(user_id,kind,title,body,link,created_at) VALUES(?,'radar',?,'',?,'')", (lead, f"{name} planı", f"/radar/student/{other}?course=1"))
    left = lambda word: q("SELECT title, body, link FROM notifications WHERE user_id<>? AND (instr(title, ?) OR instr(body, ?))", (me, word, word))  # noqa: E731
    assert len(left(name)) >= 5 and len(left(mark)) >= 2
    c = store.connect()
    try:
        identity_repo.erase(c, me)
        c.commit()
    finally:
        c.close()
    assert left(mark) == []
    if namesake:
        assert [x["link"] for x in left(name)] == [f"/radar/student/{other}?course=1"], left(name)
    else:
        assert left(name) == []
    assert not q("SELECT 1 FROM outbox WHERE instr(params, ?)", (name,))
    assert left(f"#{me} sizə yazdı")


def test_works_not_returned_are_counted_as_held(k):
    """DAY-2: a publication left a graded, not returned work's cell empty and published."""
    lead, course = k["lead"], k["course"]
    a = assignment(lead, course, title="Tutulan iş", component=COMP)["id"]
    sid = k["s2"].post(f"/api/assignments/{a}/submit", {"text": "Həll"}).json["id"]
    assert lead.post(f"/api/submissions/{sid}/grade", {"version_no": 1, "score": 2}).status == 200
    r = lead.post(f"/api/journal/courses/{course}/grades/publish")
    assert r.status == 200 and r.json["held"] == 1, r.text
    me = uid("s002")
    assert q("SELECT score, status FROM grades WHERE user_id=? AND course_id=? AND component=?", (me, course, COMP)) == [{"score": 2.0, "status": "draft"}]
    assert not [n for n in notices(me, "grade") if "dərc olundu" in n["title"] and "ACC-1" in n["title"]]


# ---------------------------------------------------------------- the review of the fixes (round 2)
@pytest.mark.parametrize(("typed", "stored"), (("Orta", "Orta"), ("Orta çətinlik", "Orta"), ("Medium", "Orta"), ("Средний", "Orta"), ("Easy", "Asan"),
                                               ("Asan", "Asan"), ("Hard", "Çətin"), ("", None)))
def test_an_exam_plan_takes_the_level_as_the_question_bank_shows_it(typed, stored):
    """RB-6, RF-1."""
    from zeka.modules.exam import domain
    assert domain.plan_input([{"difficulty": typed, "topic": None, "count": 1}]) == ([{"difficulty": stored, "topic": None, "count": 1}], None)


PURPOSES = {"İş yeri": "qəbul ili: 2025", "Bank": "Təhsilin əsası: dövlət sifarişi.", "Hərbi komissarlıq": "2025–2029-cü illərdir",
            "en": "Period of study: 2025–2029. Mode of study: full-time. Basis of study: state-funded.", "leave": "2-ci kurs tələbəsi"}


@pytest.mark.parametrize("which", PURPOSES)
def test_a_document_issued_before_the_registry_named_everything_reads_as_it_was_issued(app_db, registrar, which):
    """RB-1, RS-1: /doc answered 400 while /verify said the document is valid; a new document never invents a value."""
    import hashlib
    data = {"type": "academic_leave", "reason": "Səhhət", "start": "2026-12-01", "period": "1 il", "order_no": "7", "order_date": "2026-11-19"} if which == "leave" \
        else {"type": "enrollment_certificate", "purpose": "Bank" if which == "en" else which, "lang": "İngilis dili" if which == "en" else "Azərbaycan dili"}
    c = store.connect()
    try:
        doc = store.issue_document(c, "request", uid("aysel"), "Sənəd", data, registrar.user["id"], "ARY")
        p = json.loads(doc["payload"])
        assert p["v"] == 3 and p["holder"].pop("study_form") == "full"        # versions 1 and 2 did not hold it: full-time for all
        p["holder"].update(year=None, admission_year=None, funding=None)
        p["ctx"]["specialty"]["years"] = 4
        assert p["ctx"]["specialty"].pop("years_extramural") is None        # 0157

        def stored(v):
            text = store.canonical({**p, "v": v})
            c.execute("UPDATE documents SET payload=?, hash=? WHERE id=?", (text, hashlib.sha256(text.encode()).hexdigest(), doc["id"]))
            store.seal_document(c, doc["id"])
            c.commit()
        stored(1)
        page = app_db.client("student").get(f"/doc/{doc['id']}")
        assert page.status == 200 and PURPOSES[which] in page.text, page.text
        if which == "Bank":
            p["holder"].update(year=2, admission_year=2025)
            stored(2)
            page = app_db.client("student").get(f"/doc/{doc['id']}")
            assert page.status == 200 and "Təhsilin əsası" not in page.text and "Təhsil forması: əyani;" in page.text
    finally:
        c.execute("DELETE FROM documents WHERE id=?", (doc["id"],))
        c.commit()
        c.close()


def load(kind: str, text: str, **kw) -> dict:
    from zeka.modules.integration import importer
    c = store.connect()
    try:
        return importer.run(c, kind, "round2", f"{kind}.csv", text.encode(), **kw)
    finally:
        c.close()


def spec(code: str) -> tuple:
    return tuple(q("SELECT name, name_en, degree, years FROM specialties WHERE code=?", (code,))[0].values())


def test_a_specialty_file_without_the_optional_columns_leaves_them_alone(app_db):
    """RB-4: they conflicted with what the runbook asks the office to fill in, or silently became a bachelor's of no length."""
    fac = q("SELECT code FROM faculties ORDER BY id")[0]["code"]
    short = lambda name: f"sourcedId,identifier,name,faculty\nR1,R2-SPEC,{name},{fac}\n"  # noqa: E731
    full = lambda name, rest: f"sourcedId,identifier,name,nameEn,degree,years,faculty\nR1,R2-SPEC,{name},{rest},{fac}\n"  # noqa: E731
    assert load("specialties", short("Kiber"))["inserted"] == 1 and spec("R2-SPEC") == ("Kiber", None, "bachelor", None)
    run("UPDATE specialties SET name_en='Cyber security', years=4 WHERE code='R2-SPEC'")
    r = load("specialties", short("Kiber"))
    assert not r["conflicts"] and r["unchanged"] == 1, r
    r = load("specialties", short("Kibertəhlükəsizlik"))
    assert not r["conflicts"] and spec("R2-SPEC") == ("Kibertəhlükəsizlik", "Cyber security", "bachelor", 4), r
    r = load("specialties", full("Kibertəhlükəsizlik", "Cyber defence,master,2"))
    assert r["conflicts"][0]["fields"] == ["degree", "name_en", "years"], r                    # the office's own values: not overwritten
    load("specialties", full("Kibertəhlükəsizlik", "Cyber defence,master,2"), prefer_source=True)
    assert spec("R2-SPEC") == ("Kibertəhlükəsizlik", "Cyber defence", "master", 2)
    r = load("specialties", short("Kiber təhlükəsizliyi"))                                     # a short file after a full one
    assert not r["conflicts"] and spec("R2-SPEC") == ("Kiber təhlükəsizliyi", "Cyber defence", "master", 2), r
    run("UPDATE specialties SET name='Əl ilə' WHERE code='R2-SPEC'")
    assert load("specialties", short("Kiber"))["conflicts"][0]["fields"] == ["name"]
    load("specialties", short("Kiber"), prefer_source=True)
    assert spec("R2-SPEC") == ("Kiber", "Cyber defence", "master", 2)


def test_a_full_specialty_file_after_a_short_one_fills_what_was_not_stated(app_db):
    fac = q("SELECT code FROM faculties ORDER BY id")[0]["code"]
    load("specialties", f"sourcedId,identifier,name,faculty\nR3,R3-SPEC,Magistr ixtisası,{fac}\n")
    r = load("specialties", f"sourcedId,identifier,name,nameEn,degree,years,faculty\nR3,R3-SPEC,Magistr ixtisası,Masters,master,2,{fac}\n")
    assert not r["conflicts"] and spec("R3-SPEC") == ("Magistr ixtisası", "Masters", "master", 2), r


def test_a_text_that_is_one_unit_s_id_and_another_s_code_is_refused(app_db):
    """RB-5: the person went to the other department without a word."""
    fac, dep = q("SELECT code FROM faculties ORDER BY id")[0]["code"], q("SELECT id, code, name FROM departments ORDER BY id")[0]
    assert not (o := load("orgs", f"sourcedId,name,type,identifier,parentSourcedId\nF-R2,Fakültə R2,faculty,FR2,\n{dep['code']},Başqa kafedra,department,BK-1,F-R2\n"))["errors"], o
    people = lambda d: f"sourcedId,username,givenName,familyName,role,department\nP1,r2.person,Ad,Soyad,teacher,{d}\n"  # noqa: E731
    r = load("users", people(dep["code"]))
    assert r["inserted"] == 0 and "Başqa kafedra" in r["errors"][0]["reason"]["az"] and dep["name"] in r["errors"][0]["reason"]["az"], r
    assert load("users", people("BK-1"))["inserted"] == 1 and fac
    # RS-2: a group's faculty is its specialty's
    code = q("SELECT code FROM specialties WHERE faculty_id=(SELECT id FROM faculties WHERE code=?) ORDER BY id", (fac,))[0]["code"]
    r = load("groups", f"sourcedId,name,year,specialty,faculty\nGR2,R2-G1,2025,{code},FR2\n")
    assert r["inserted"] == 0 and "fakültəsindən fərqlidir" in r["errors"][0]["reason"]["az"], r


def test_the_directory_screen_refuses_a_group_of_another_faculty_than_its_specialty_s(app_db, admin):
    """RS-2 on the screen: the import's rule and message, for a new group and for a change of either field."""
    s = q("SELECT id, faculty_id FROM specialties ORDER BY id")[0]
    other = admin.post("/api/directory/faculties", {"code": "RSX", "name": "Başqa fakültə"}).json["id"]
    body = {"name": "RSX-1", "year": 2025, "faculty_id": other, "specialty_id": s["id"]}
    r = admin.post("/api/directory/groups", body)
    assert r.status == 400 and r.json["error"] == "Qrupun fakültəsi ixtisasının fakültəsindən fərqlidir: Başqa fakültə", r.text
    gid = admin.post("/api/directory/groups", {**body, "faculty_id": s["faculty_id"]}).json["id"]
    assert admin.put(f"/api/directory/groups/{gid}", {"faculty_id": other}).status == 400
    assert admin.put(f"/api/directory/groups/{gid}", {"faculty_id": other, "specialty_id": None}).status == 200
    assert admin.put(f"/api/directory/groups/{gid}", {"specialty_id": s["id"]}).status == 400
    assert q("SELECT faculty_id, specialty_id FROM study_groups WHERE id=?", (gid,)) == [{"faculty_id": other, "specialty_id": None}]


def group_form(name: str):
    return q("SELECT study_form FROM study_groups WHERE name=?", (name,))[0]["study_form"]


def test_a_group_s_form_of_study_is_edited_on_the_screen(app_db, admin):
    assert group_form("İT-25-1") == "full", "the demo's groups are full-time"
    fac = q("SELECT id FROM faculties ORDER BY id")[0]["id"]
    g = admin.post("/api/directory/groups", {"name": "FRM-0", "year": 2025, "faculty_id": fac}).json
    assert g["study_form"] is None
    assert admin.put(f"/api/directory/groups/{g['id']}", {"study_form": "extramural"}).json["study_form"] == "extramural"
    r = admin.put(f"/api/directory/groups/{g['id']}", {"study_form": "axşam"})
    assert r.status == 400 and r.json["error"] == "«Təhsil forması» sahəsində əyani və ya qiyabi seçin", r.text
    assert admin.put(f"/api/directory/groups/{g['id']}", {"study_form": ""}).json["study_form"] is None      # the form's «—»


def test_a_groups_file_states_the_form_of_study_or_leaves_it_alone(app_db):
    code = q("SELECT code FROM specialties ORDER BY id")[0]["code"]
    short = lambda year: f"sourcedId,name,year,specialty\nFR1,FRM-1,{year},{code}\n"  # noqa: E731
    full = lambda year, form, head="studyForm": f"sourcedId,name,year,specialty,{head}\nFR1,FRM-1,{year},{code},{form}\n"  # noqa: E731
    assert load("groups", short(2024))["inserted"] == 1 and group_form("FRM-1") is None
    run("UPDATE study_groups SET study_form='extramural' WHERE name='FRM-1'")                 # filled in on the screen
    for text, done in ((short(2024), "unchanged"), (full(2024, ""), "unchanged"), (short(2025), "updated")):
        r = load("groups", text)
        assert not r["conflicts"] and r[done] == 1 and group_form("FRM-1") == "extramural", r
    r = load("groups", full(2025, "əyani"))
    assert r["conflicts"][0]["fields"] == ["study_form"] and group_form("FRM-1") == "extramural", r
    for word, stored in (("əyani", "full"), ("QİYABİ", "extramural"), ("full", "full"), ("Extramural", "extramural")):
        load("groups", full(2025, word, "Təhsil forması"), prefer_source=True)
        assert group_form("FRM-1") == stored, word
    r = load("groups", full(2025, "axşam"))
    assert r["inserted"] == r["updated"] == 0 and "əyani və ya qiyabi" in r["errors"][0]["reason"]["az"], r


def test_a_group_imported_before_the_form_existed_is_no_conflict(app_db):
    """0155 added a compared column: the links written before it hold a hash without it."""
    import hashlib
    code = q("SELECT code FROM specialties ORDER BY id")[0]["code"]
    load("groups", f"sourcedId,name,year,specialty\nFR2,FRM-2,2024,{code}\n")
    g = q("SELECT name, year, faculty_id, specialty_id FROM study_groups WHERE name='FRM-2'")[0]
    old = hashlib.sha256(json.dumps(g, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    assert q("SELECT source_hash FROM import_links WHERE source_id='FR2'") == [{"source_hash": old}]
    r = load("groups", f"sourcedId,name,year,specialty,studyForm\nFR2,FRM-2,2025,{code},qiyabi\n")
    assert not r["conflicts"] and r["updated"] == 1 and group_form("FRM-2") == "extramural", r


def test_the_profile_and_the_document_name_the_faculty_the_dean_s_scope_reads(app_db):
    """RS-2: the specialty's faculty was printed while the scope followed the group's."""
    c = store.connect()
    try:
        me = uid("aysel")
        other = c.execute("INSERT INTO faculties(code,name,active,created_at,updated_at) VALUES('RS2','Qrupun fakültəsi',1,'x','x')").lastrowid
        c.execute("UPDATE study_groups SET faculty_id=? WHERE id=(SELECT group_id FROM users WHERE id=?)", (other, me))
        assert store.holder(c, me)["faculty"]["name"] == "Qrupun fakültəsi"
    finally:
        c.rollback()
        c.close()


def test_a_document_s_term_is_the_registry_s_not_the_profile_s_text(app_db):
    """A new university's certificates printed the profile's dates; its imported term ended on another day."""
    c = store.connect()
    try:
        t, who = directory.current_term(c), uid("aysel")
        dmy = lambda x: ".".join(reversed(x.split("-")))  # noqa: E731
        assert store.holder(c, who)["term"] == f"{dmy(t['teaching_start'])} – {dmy(t['exam_end'])}"
        assert store._snapshot(c, who, None, {}, store.now())["holder"]["term"], "an issued document keeps it"
        add = lambda code, *d: c.execute("INSERT INTO academic_terms(code,name,teaching_start,teaching_end,exam_start,exam_end,active,created_at,"  # noqa: E731
                                         "updated_at) VALUES(?,?,?,?,?,?,1,'2026-01-01','2026-01-01')", (code, code, *d)).lastrowid
        add("BLOK-1", "2026-10-01", "2026-10-20", "2026-10-21", "2026-10-25")            # over, but it began later
        short = add("BLOK-2", "2026-11-16", "2026-11-25", "2026-11-26", "2026-11-28")    # running, and it began later
        cid = c.execute("INSERT INTO courses(code,name,term_id) VALUES('BLOK','Blok',?)", (short,)).lastrowid
        assert store.holder(c, who)["term"] == f"{dmy(t['teaching_start'])} – {dmy(t['exam_end'])}"
        c.execute("INSERT INTO enrollments(user_id,course_id) VALUES(?,?)", (who, cid))
        assert store.holder(c, who)["term"] == f"{dmy(t['teaching_start'])} – {dmy(t['exam_end'])}", "the main semester, not the block"
        c.execute("DELETE FROM enrollments WHERE user_id=? AND course_id<>?", (who, cid))
        assert store.holder(c, who)["term"] == "16.11.2026 – 28.11.2026", "the one the student studies in"
        c.execute("UPDATE academic_terms SET exam_end='2026-11-01' WHERE id IN (?,?)", (t["id"], short))
        assert store.holder(c, who)["term"] is None, "between terms there is no current one"
    finally:
        c.rollback()
        c.close()


@pytest.mark.parametrize("begin, end, day, stated", [
    (None, None, "2026-12-20", True), (None, "2026-12-26", "2027-01-10", True), (None, "2026-12-01", "2027-01-10", False),
    (None, "2026-12-01", "2026-11-30", True), (None, "2026-12-01", "2026-12-01", False), ("2026-12-20", None, "2026-12-01", False),
    ("2026-12-20", None, "2026-12-20", True), (None, None, "2027-01-26", False)])
def test_a_term_is_stated_on_the_days_the_enrolment_holds(app_db, begin, end, day, stated):
    """An enrolment ending with the teaching holds through the exams; one not begun or ended that day does not."""
    c = store.connect()
    try:
        tid = c.execute("INSERT INTO academic_terms(code,name,teaching_start,teaching_end,exam_start,exam_end,active,created_at,updated_at) "
                        "VALUES('ENR','ENR','2026-09-15','2026-12-26','2027-01-04','2027-01-25',1,'2026-01-01','2026-01-01')").lastrowid
        cid = c.execute("INSERT INTO courses(code,name,term_id) VALUES('ENR','ENR',?)", (tid,)).lastrowid
        c.execute("INSERT INTO enrollments(user_id,course_id,begin_date,end_date) VALUES(-1,?,?,?)", (cid, begin, end))
        assert bool(directory_repo.student_term(c, -1, day)) is stated
    finally:
        c.rollback()
        c.close()


def test_the_demo_s_groups_can_be_saved_on_the_screen(app_db, admin):
    g = q("SELECT id, name, year, faculty_id, specialty_id, study_form FROM study_groups WHERE name='İT-25-1'")[0]
    r = admin.put(f"/api/directory/groups/{g.pop('id')}", g)
    assert r.status == 200 and r.json["year"] == 2025, r.text
    c = store.connect()
    try:
        assert (store.holder(c, uid("aysel"))["year"], store.holder(c, uid("aysel"))["admission_year"]) == (2, 2025)
    finally:
        c.close()
