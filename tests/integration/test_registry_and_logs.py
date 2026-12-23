"""The small notes of the joint acceptance (2026-12-23): the audit log and the grade ledger are searched by a name or a code,
a sign-in names the role, a specialty takes its groups to its new faculty, the extramural form has its own length and a
document speaks of its own day."""
import hashlib
import json
from datetime import datetime
from urllib.parse import quote

import pytest

from tests.integration.classfix import q, run, uid
from tests.integration.test_acceptance_fixes import load
from tests.integration.test_integrity_alerts import world  # noqa: F401 (a fixture)
from zeka.legacy import periodic, store
from zeka.modules.directory import service as directory


def audit(client, user: str, extra: str = ""):
    return client.get(f"/api/admin/audit?user={quote(user)}{extra}")


# ---------------------------------------------------------------- the audit log and the ledger by name
def test_a_sign_in_names_the_role_and_the_session(app_db):
    s = app_db.client("student")
    r = q("SELECT role, session FROM audit WHERE action='login' AND user_id=? ORDER BY id DESC LIMIT 1", (s.user["id"],))[0]
    assert r["role"] == "student" and r["session"]


def test_the_audit_log_finds_a_person_by_name_user_name_or_student_number(app_db):
    admin, student = app_db.client("admin"), app_db.client("student")
    me = q("SELECT id, username, full_name, student_no FROM users WHERE id=?", (student.user["id"],))[0]
    for typed in (str(me["id"]), me["username"], me["username"].upper(), me["full_name"], "aysel məmm", me["student_no"]):
        r = audit(admin, typed, "&action=login")
        assert r.status == 200 and r.json["total"] >= 1 and {x["user_id"] for x in r.json["items"]} == {me["id"]}, (typed, r.text)
    several = audit(admin, "Əliyev")
    assert several.status == 400 and several.json["error"].startswith("İstifadəçi adını yazın, bir neçə nəfər uyğun gəlir: "), several.text
    for typed in ("Yoxdur Belə Şəxs", "%", "_", "a", "²"):
        assert audit(admin, typed).status == 400, typed
    assert audit(admin, "999999").json["total"] == 0 and audit(admin, "9" * 30).status == 400


def ledger(client, **kw):
    return client.get("/api/integrity/ledger?" + "&".join(f"{k}={quote(str(v))}" for k, v in kw.items()))


def test_the_ledger_is_searched_by_a_code_and_a_name_within_each_caller_s_reach(app_db, world):  # noqa: F811
    ids, seminar, teacher = world["ids"], world["seminar"], world["teacher"]
    office = app_db.client()
    assert office.post("/api/auth/demo", {"role": "academic_office", "user": "tedris"}).status == 200
    for client in (office, teacher):
        r = ledger(client, course="ia-101", student="Bütövlük ia.s1")
        assert r.status == 200 and r.json["total"] and {x["user_id"] for x in r.json["items"]} == {ids["ia.s1"]}, r.text
        assert ledger(client, course="IA-101", actor=teacher.user["username"]).json["total"] >= 1
        assert ledger(client, course="YOX-1").status == 404
    mine = ledger(seminar, course="IA-101", student="ia.s8")
    assert mine.status == 200 and {x["user_id"] for x in mine.json["items"]} == {ids["ia.s8"]}
    # SA-18: a student of the course outside the seminar's own group reads as one who does not exist, by name as by id
    for theirs, nobody in (("Bütövlük ia.s1", "Bütövlük ia.sx"), ("ia.s1", "ia.sx"), ("IA.S1", "IA.SX"), (ids["ia.s1"], 999999)):
        a, b = ledger(seminar, course="IA-101", student=theirs), ledger(seminar, course="IA-101", student=nobody)
        assert a.status == b.status in (400, 404) and a.body == b.body, (theirs, a.text, b.text)
    named = ledger(seminar, course="IA-101", student="Bütövlük")
    assert named.status == 400 and "ia.s8" in named.text and "ia.s1" not in named.text, "only the seminar's own students are named"
    x, y = ledger(world["other"], course="IA-101"), ledger(world["other"], course="YOX-1")
    assert x.status == y.status == 404 and x.body == y.body
    student = app_db.client("student")
    mine, none = ledger(student, course="IA-101"), ledger(student, course="YOX-1")
    assert mine.status == none.status == 200 and mine.body == none.body, "a student learns of no course by its code"
    assert ledger(student, student="aysel").status == ledger(student, actor="rauf").status == 404 and ledger(student).status == 200


def test_a_code_opens_every_term_of_the_course_each_with_its_own_students(app_db, world):  # noqa: F811
    """The same code comes back every year: the newest offering hid the earlier one's ledger, and its students' names."""
    ids, cid, teacher, seminar = world["ids"], world["course"], world["teacher"], world["seminar"]
    before = ledger(teacher, course="IA-101").json["total"]
    run("UPDATE users SET status='graduated' WHERE id=?", (ids["ia.s1"],))
    cols = "code, name, credits, teacher_id, department_id"
    run(f"INSERT INTO courses({cols}, term_id) SELECT {cols}, (SELECT MAX(id) FROM academic_terms) FROM courses WHERE id=?", (cid,))
    new = q("SELECT MAX(id) n FROM courses")[0]["n"]
    # in the new term the seminar's teacher holds the lecture: that term whole, the earlier one their own group only
    run("INSERT INTO teaching_units(course_id, kind, teacher_id, created_at, updated_at) VALUES(?, 'lecture', ?, '2026-11-19', '2026-11-19')", (new, world["t2"]))
    try:
        assert ledger(teacher, course="IA-101").json["total"] == before > 0
        r = ledger(teacher, course="IA-101", student="Bütövlük ia.s1")
        assert r.status == 200 and r.json["total"], "a graduated student's events are found by the name they are listed under"
        group = {ids["ia.s8"], ids["ia.s9"]}
        r = ledger(seminar, course="IA-101").json
        assert r["total"] and {x["user_id"] for x in r["items"]} <= group
        assert ledger(seminar, course="IA-101", student="Bütövlük ia.s1").status == 400
        assert ledger(seminar, course="IA-101", student=ids["ia.s1"]).json.get("total", 0) == 0
    finally:
        run("DELETE FROM teaching_units WHERE course_id=?", (new,))
        run("DELETE FROM courses WHERE id=?", (new,))
        run("UPDATE users SET status='active' WHERE id=?", (ids["ia.s1"],))


@pytest.mark.parametrize("typed", ("a" * 51000, "9" * 4400))
def test_a_very_long_name_is_refused_in_words(app_db, typed):
    admin = app_db.client("admin")
    for r in (audit(admin, typed), ledger(admin, student=typed)):
        assert r.status == 400 and r.json["error"].startswith("Şəxs tapılmadı"), r.text[:200]


# ---------------------------------------------------------------- the registry
@pytest.fixture
def specialty(app_db):
    admin = app_db.client("admin")
    n = q("SELECT COUNT(*) n FROM faculties")[0]["n"]
    a, b = (admin.post("/api/directory/faculties", {"code": f"MV-{n}{x}", "name": f"Köçən {x}{n}"}).json["id"] for x in "ab")
    s = admin.post("/api/directory/specialties", {"code": f"MV-S{n}", "name": "Köçən ixtisas", "faculty_id": a, "degree": "bachelor", "years": 4}).json["id"]
    g = admin.post("/api/directory/groups", {"name": f"MV-G{n}", "year": 2025, "faculty_id": a, "specialty_id": s}).json["id"]
    return {"admin": admin, "a": a, "b": b, "id": s, "group": g, "code": f"MV-S{n}", "fac_b": f"MV-{n}b", "fac_a": f"MV-{n}a"}


def test_a_specialty_takes_its_groups_to_its_new_faculty(specialty):
    s, admin = specialty, specialty["admin"]
    faculty = lambda: q("SELECT faculty_id FROM study_groups WHERE id=?", (s["group"],))[0]["faculty_id"]  # noqa: E731
    others = q("SELECT id, faculty_id FROM study_groups WHERE specialty_id IS NOT ? ORDER BY id", (s["id"],))
    assert admin.put(f"/api/directory/specialties/{s['id']}", {"faculty_id": s["b"]}).status == 200 and faculty() == s["b"]
    assert q("SELECT detail FROM audit WHERE entity='groups' ORDER BY id DESC LIMIT 1")[0]["detail"] == f"{s['group']} · faculty_id: {s['a']} → {s['b']}"
    assert admin.put(f"/api/directory/groups/{s['group']}", {"year": 2024}).status == 200, "the group is still editable"
    row = f"sourcedId,identifier,name,faculty\nMV,{s['code']},Köçən ixtisas,{s['fac_a']}\n"
    assert load("specialties", row, prefer_source=True, dry_run=True) and faculty() == s["b"], "a dry run moves nothing"
    load("specialties", row, prefer_source=True)
    assert faculty() == s["a"]
    assert others == q("SELECT id, faculty_id FROM study_groups WHERE specialty_id IS NOT ? ORDER BY id", (s["id"],))


def test_a_moved_group_is_still_the_source_s_to_change(specialty):
    """A group moved with its specialty was refused by every later import as «changed in Zəka»."""
    s, admin = specialty, specialty["admin"]
    head, sid = "sourcedId,name,year,specialty,faculty", f"MG{s['id']}"
    group = lambda: q("SELECT name, year, faculty_id FROM study_groups WHERE id=?", (s["group"],))[0]  # noqa: E731
    name = group()["name"]
    assert not load("groups", f"{head}\n{sid},{name},2025,{s['code']},{s['fac_a']}\n")["errors"]
    assert admin.put(f"/api/directory/specialties/{s['id']}", {"faculty_id": s["b"]}).status == 200
    r = load("groups", f"{head}\n{sid},{name},2024,{s['code']},{s['fac_b']}\n")
    assert not r["conflicts"] and not r["errors"] and group() == {"name": name, "year": 2024, "faculty_id": s["b"]}, r
    assert admin.put(f"/api/directory/groups/{s['group']}", {"year": 2023}).status == 200
    r = load("groups", f"{head}\n{sid},{name},2022,{s['code']},{s['fac_b']}\n")
    assert r["conflicts"] and group()["year"] == 2023, "a change made in Zəka is still not overwritten"


def test_the_extramural_length_is_kept_on_the_screen_and_by_an_import(specialty):
    s, admin = specialty, specialty["admin"]
    length = lambda: q("SELECT years_extramural y FROM specialties WHERE id=?", (s["id"],))[0]["y"]  # noqa: E731
    head, body = "sourcedId,identifier,name,faculty", f"MX{s['id']},{s['code']},Köçən ixtisas,{s['fac_a']}"
    load("specialties", f"{head}\n{body}\n")
    cur = q("SELECT code, name, name_en, degree, years, faculty_id, department_id FROM specialties WHERE id=?", (s["id"],))[0]
    known = {hashlib.sha256(json.dumps({**cur, **left}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
             for left in ({}, {"degree": None, "years": None}, {"years": None}, {"degree": None})}
    assert q("SELECT source_hash FROM import_links WHERE source_id=?", (f"MX{s['id']}",))[0]["source_hash"] in known, "as before 0157"
    assert admin.put(f"/api/directory/specialties/{s['id']}", {"years_extramural": 5}).json["years_extramural"] == 5
    r = load("specialties", f"{head}\n{body}\n")
    assert not r["conflicts"] and length() == 5, "a file without the column leaves it alone"
    load("specialties", f"{head},yearsExtramural\n{body},6\n", prefer_source=True)
    assert length() == 6
    r = load("specialties", f"{head},yearsExtramural\n{body},9\n")
    assert r["errors"] and length() == 6
    assert admin.put(f"/api/directory/specialties/{s['id']}", {"years_extramural": 9}).status == 400


@pytest.fixture
def certificate(app_db):
    """issue(lang, purpose, at) -> the page of a certificate of an extramural student (aysel's group for the test)."""
    c, ids = store.connect(), []
    group = q("SELECT group_id FROM users WHERE username='aysel'")[0]["group_id"]
    spec = q("SELECT specialty_id s FROM study_groups WHERE id=?", (group,))[0]["s"]

    def issue(lang="İngilis dili", purpose="Bank", at=None):
        doc = store.issue_document(c, "request", uid("aysel"), "Sənəd", {"type": "enrollment_certificate", "purpose": purpose, "lang": lang},
                                   uid("nigar"), "ARY", issued_at=at)
        c.commit()
        ids.append(doc["id"])
        return app_db.client("student").get(f"/doc/{doc['id']}").text, doc
    yield {"issue": issue, "group": group, "spec": spec, "page": lambda did: app_db.client("student").get(f"/doc/{did}").text}
    c.executemany("DELETE FROM documents WHERE id=?", [(i,) for i in ids])
    c.commit()
    c.close()
    run("UPDATE study_groups SET study_form='full' WHERE id=?", (group,))
    run("UPDATE specialties SET years_extramural=NULL WHERE id=?", (spec,))


def test_an_extramural_certificate_states_the_period_once_the_registry_holds_it(certificate):
    run("UPDATE study_groups SET study_form='extramural' WHERE id=?", (certificate["group"],))
    text, before = certificate["issue"]()
    assert "Year of admission: 2025" in text and "Period of study" not in text
    run("UPDATE specialties SET years_extramural=5 WHERE id=?", (certificate["spec"],))
    assert "Period of study: 2025–2030" in certificate["issue"]()[0]
    assert "Tələbə qiyabi təhsil alır; təhsilin normativ müddəti 2025–2030-cu illərdir." in certificate["issue"]("Azərbaycan dili", "Hərbi komissarlıq")[0]
    again = certificate["page"](before["id"])
    assert "Year of admission: 2025" in again and "Period of study" not in again, "an issued document does not change"
    run("UPDATE study_groups SET study_form='full' WHERE id=?", (certificate["group"],))
    assert "Period of study: 2025–2029" in certificate["issue"]()[0]
    assert "2025–2029-cu illərdir" in certificate["issue"]("Azərbaycan dili", "Hərbi komissarlıq")[0]


def test_a_document_speaks_of_the_day_it_is_issued(certificate):
    """A demo seeded on a much later day: the year of study and the running term are those of the document's own time."""
    text, doc = certificate["issue"](at=datetime(2025, 10, 1, 9))
    assert "1st-year student" in text and json.loads(doc["payload"])["holder"]["term"] is None
    assert "2nd-year student" in certificate["issue"]()[0] and "3rd-year student" in certificate["issue"](at=datetime(2027, 9, 16, 9))[0]


def test_no_demo_student_s_title_names_a_year_of_study(app_db):
    assert not q("SELECT username FROM users WHERE title LIKE '%kurs%'")


def test_a_person_is_found_only_among_those_the_caller_reads(app_db):
    c = store.connect()
    try:
        me = uid("aysel")
        assert directory.find_person(c, "aysel", {me}) == me
        for text in ("aysel", "Aysel Məmmədova"):
            with pytest.raises(ValueError):
                directory.find_person(c, text, {uid("rauf")})
    finally:
        c.close()


# ---------------------------------------------------------------- notices and reads (2026-12-23, second round)
def test_a_revoked_document_is_told_to_its_holder_once_and_without_the_reason(app_db):
    office, me = app_db.client("office"), uid("aysel")
    d = q("SELECT id, reg_no, request_id FROM documents WHERE holder_id=? AND status='valid' AND request_id IS NOT NULL ORDER BY id LIMIT 1", (me,))[0]
    told = "SELECT title, body, link FROM notifications WHERE user_id=? AND body=?"
    for _ in range(2):
        assert office.post(f"/api/documents/{d['id']}/revoke", {"reason": "Diaqnoz səhv yazılıb"}).status == 200
    rows = q(told, (me, d["reg_no"]))
    assert len(rows) == 1 and rows[0]["link"] == f"/student/requests/{d['request_id']}" and "Diaqnoz" not in json.dumps(rows, ensure_ascii=False), rows
    assert app_db.client("student").get(f"/api/requests/{d['request_id']}").json["document"]["status"] == "revoked"


def test_reading_the_queue_is_audited_and_one_s_own_list_is_not(app_db):
    n = lambda: q("SELECT COUNT(*) n FROM audit WHERE action='read_request_list'")[0]["n"]      # noqa: E731
    before = n()
    assert app_db.client("student").get("/api/requests").status == 200 and n() == before
    assert app_db.client("office").get("/api/requests?status=done").status == 200 and n() == before + 1
    assert app_db.client("admin").get("/api/requests?status=typed+text").status == 200
    assert q("SELECT detail FROM audit WHERE action='read_request_list' ORDER BY id DESC LIMIT 1")[0]["detail"].startswith("#all "), "a typed value is not kept"


def test_a_support_notice_carries_none_of_the_request_s_words(app_db):
    s, admin = app_db.client("student"), app_db.client("admin")
    t = s.post("/api/support/tickets", {"category": "other", "subject": "GizliMövzu haqqında", "body": "GizliMətn: kömək lazımdır"}).json["id"]
    assert admin.post(f"/api/support/tickets/{t}/messages", {"text": "GizliCavab hazırdır"}).status == 200
    assert s.post(f"/api/support/tickets/{t}/messages", {"text": "GizliSual qaldı"}).status == 200
    run("UPDATE support_tickets SET assignee_id=?, status='open', created_at='2026-11-01T09:00:00' WHERE id=?", (admin.user["id"], t))
    c = store.connect()
    try:
        periodic.reminders_sla(c)
        c.commit()
    finally:
        c.close()
    assert q("SELECT 1 FROM notifications WHERE kind='support' AND title LIKE ?", (f"%müddəti keçdi: № {t}%",))
    mine = q("SELECT title, body FROM notifications WHERE kind='support' AND link LIKE ?", (f"%/support/{t}",))
    assert len(mine) >= 3 and "Gizli" not in json.dumps(mine, ensure_ascii=False), mine


def test_the_sign_in_article_is_read_without_an_account(app_db):
    r = app_db.client().get("/api/guide/sign-in")
    assert r.status == 200 and r.json["id"] == "student-sign-in" and len(r.json["steps"]) > 3
    assert app_db.client().get("/api/bootstrap").json["app"]["tz"] == "Asia/Baku"
