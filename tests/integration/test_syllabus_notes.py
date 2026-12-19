"""Section notes on a syllabus (the syllabus program, batch 2: S4, C1, SA-9, SA-17). A department head, the dean's office
and the academic office comment on a section of a version of a course their scope covers, never outside it (404);
leadership and the administrator read and never write; the head teacher resolves a note, once; a unit's teacher reads and
does not resolve. The text is the reviewer's, as written, never in a notification or the audit; the head teacher hears of
new notes once until the notice is read; the course's open notes are a warning of the checks, never a block."""
import json
from pathlib import Path

import pytest

from tests.sylhelp import aligned
from zeka.legacy import store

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


@pytest.fixture(scope="module")
def world(app_db):
    """A: the demo teacher heads it (demo department), one saved version. U: another teacher heads it, the demo teacher
    teaches a unit. B: a course of another faculty. The demo's department head and dean's office (faculty 1), and its
    dean's office's academic office grant narrowed to faculty 1 for this module."""
    admin, teacher = app_db.client("admin"), app_db.client("teacher")
    term = q("SELECT id FROM academic_terms WHERE active=1")[0]["id"]
    dep = q("SELECT department_id FROM users WHERE username='kafedra'")[0]["department_id"]
    other = q("SELECT id FROM users WHERE role='teacher' AND id<>? AND status='active' ORDER BY id LIMIT 1", (teacher.user["id"],))[0]["id"]

    def course(code, head, department):
        return admin.post("/api/directory/courses", {"code": code, "name": f"Şərh sınağı {code}", "credits": 4, "term_id": term,
                                                     "teacher_id": head, "department_id": department}).json["id"]
    a, u = course("NT-A", teacher.user["id"], dep), course("NT-U", other, dep)
    admin.post("/api/directory/units", {"course_id": u, "kind": "lab", "teacher_id": teacher.user["id"]})
    fac = run("INSERT INTO faculties(code,name,active,created_at,updated_at) VALUES('NTF','Şərhsiz fakültə',1,?,?)", (T, T))
    far = run("INSERT INTO departments(faculty_id,code,name,active,created_at,updated_at) VALUES(?,'NTD','Uzaq kafedra',1,?,?)", (fac, T, T))
    b = course("NT-B", other, far)
    d = teacher.post(f"/api/syllabi/{a}/draft").json["data"]
    d["outcomes"] = [{"id": "N1", "text": "Dövrəni təhlil edir və hesablayır", "bloom": "analyze"}]
    assert teacher.put(f"/api/syllabi/{a}", {"data": aligned(d)}).status == 200
    data = q("SELECT data FROM syllabus_versions WHERE course_id=?", (a,))[0]["data"]
    vu = run("INSERT INTO syllabus_versions(course_id,version,status,data,author_id,created_at) VALUES(?,1,'draft',?,?,?)", (u, data, other, T))
    vb = run("INSERT INTO syllabus_versions(course_id,version,status,data,author_id,created_at) VALUES(?,1,'draft',?,?,?)", (b, data, other, T))
    nigar = q("SELECT id FROM users WHERE username='nigar'")[0]["id"]          # the academic office of faculty 1 only
    run("UPDATE role_grants SET scope_type='faculty', scope_id=1 WHERE user_id=? AND role='academic_office'", (nigar,))
    registrar = app_db.client("office")
    assert registrar.post("/api/me/role", {"role": "academic_office"}).status == 200
    yield {"A": (a, q("SELECT id FROM syllabus_versions WHERE course_id=?", (a,))[0]["id"]), "U": (u, vu), "B": (b, vb),
            "teacher": teacher, "admin": admin, "leader": app_db.client("leader"),
            "reviewers": {"dept_head": app_db.client("dept_head"), "office": app_db.client("office"), "academic_office": registrar}}
    run("UPDATE role_grants SET scope_type=NULL, scope_id=NULL WHERE user_id=? AND role='academic_office'", (nigar,))


def note(client, where, section="plan", text="Həftəlik planda laboratoriya işləri azdır", **extra):
    cid, vid = where
    return client.post(f"/api/syllabi/{cid}/notes", {"version": vid, "section": section, "text": text, **extra})


@pytest.mark.parametrize("role", ("dept_head", "office", "academic_office"))
def test_each_reviewer_writes_within_the_scope_and_never_outside(world, role):
    client = world["reviewers"][role]
    r = note(client, world["A"], item="Həftə 3")
    assert r.status == 200, r.text
    mine = [x for x in r.json["items"] if x["author_role"] == role]
    assert mine and mine[0]["section"] == "plan" and mine[0]["item"] == "Həftə 3" and mine[0]["version"] == 1 and mine[0]["author"]
    assert r.json["can_write"] is True and r.json["can_resolve"] is False
    assert note(client, world["B"]).status == 404, "out of the scope a course is not there"
    assert client.get(f"/api/syllabi/{world['B'][0]}/notes").status == 404
    assert not q("SELECT 1 FROM syllabus_notes WHERE course_id=?", (world["B"][0],))


@pytest.mark.parametrize("who", ("leader", "admin", "teacher"))
def test_leadership_the_administrator_and_a_teacher_do_not_write(world, who):
    assert note(world[who], world["A"]).status == 403
    if who != "teacher":
        assert world[who].get(f"/api/syllabi/{world['A'][0]}/notes").status == 200, "they read"


def test_a_unit_teacher_reads_the_notes_and_does_not_resolve_them(world):
    nid = note(world["reviewers"]["dept_head"], world["U"]).json["items"][0]["id"]
    teacher, cid = world["teacher"], world["U"][0]
    got = teacher.get(f"/api/syllabi/{cid}/notes")
    assert got.status == 200 and got.json["can_resolve"] is False and got.json["can_write"] is False
    r = teacher.post(f"/api/syllabi/{cid}/notes/{nid}/resolve")
    assert r.status == 403 and r.json["error"] == "Şərhi fənnin rəhbər müəllimi həll edir"
    assert q("SELECT resolved_at FROM syllabus_notes WHERE id=?", (nid,))[0]["resolved_at"] is None


def test_the_head_teacher_resolves_once_and_a_resolved_note_leaves_the_open_ones(world):
    cid = world["A"][0]
    first = note(world["reviewers"]["office"], world["A"], section="literature", text="Əsas dərslik köhnədir").json
    nid = next(x["id"] for x in first["items"] if x["text"] == "Əsas dərslik köhnədir")
    teacher = world["teacher"]
    before = teacher.get(f"/api/syllabi/{cid}/notes").json
    assert before["can_resolve"] is True and before["open"] >= 1
    assert [x["resolved_at"] is None for x in before["items"]] == sorted((x["resolved_at"] is None for x in before["items"]), reverse=True)
    r = teacher.post(f"/api/syllabi/{cid}/notes/{nid}/resolve")
    assert r.status == 200 and r.json["open"] == before["open"] - 1
    done = next(x for x in r.json["items"] if x["id"] == nid)
    assert done["resolved_at"] and done["resolver"] == teacher.user["full_name"]
    assert r.json["items"][-1]["resolved_at"], "the resolved ones come after the open ones"
    again = teacher.post(f"/api/syllabi/{cid}/notes/{nid}/resolve")
    assert again.status == 409 and again.json["error"] == "Bu şərh artıq həll olunub"
    assert len(q("SELECT 1 FROM audit WHERE action='syllabus_note_resolved' AND detail=?", (f"NT-A · #{nid}",))) == 1


def test_a_note_is_bound_to_its_course_and_to_a_version_of_it(world):
    a_nid = note(world["reviewers"]["dept_head"], world["A"]).json["items"][0]["id"]
    teacher = world["teacher"]
    assert teacher.post(f"/api/syllabi/{world['U'][0]}/notes/{a_nid}/resolve").status == 404, "A's note on U's path"
    assert teacher.post(f"/api/syllabi/{world['B'][0]}/notes/{a_nid}/resolve").status == 404, "a course the teacher does not read"
    assert teacher.post(f"/api/syllabi/{world['A'][0]}/notes/999999/resolve").status == 404
    r = note(world["reviewers"]["dept_head"], (world["A"][0], world["B"][1]))
    assert r.status == 400 and r.json["error"] == "Şərh bu fənnin geri götürülməmiş versiyasına yazılır", "B's version on A"
    assert note(world["reviewers"]["dept_head"], (world["A"][0], True)).status == 400


@pytest.mark.parametrize("change, ok", [
    ({"text": "a"}, False), ({"text": "ab"}, True), ({"text": "x" * 1000}, True), ({"text": "x" * 1001}, False),
    ({"text": "  \n\t "}, False), ({"text": ["list"]}, False), ({"section": "x"}, False), ({"section": None}, False),
    ({"section": "aim"}, True), ({"item": "i" * 100}, True), ({"item": "i" * 101}, False), ({"item": {"a": 1}}, False)])
def test_a_note_s_fields_are_checked(world, change, ok):
    body = {"version": world["A"][1], "section": "plan", "text": "Yoxlanan şərh", **change}
    r = world["reviewers"]["academic_office"].post(f"/api/syllabi/{world['A'][0]}/notes", body)
    assert r.status == (200 if ok else 400), (change, r.text[:200])


def test_a_withdrawn_version_takes_no_note(world):
    cid = world["U"][0]
    vid = run("INSERT INTO syllabus_versions(course_id,version,status,data,author_id,created_at) VALUES(?,2,'withdrawn','{}',NULL,?)", (cid, T))
    assert note(world["reviewers"]["dept_head"], (cid, vid)).status == 400


def test_control_characters_are_dropped_and_the_text_is_shown_as_written(world, app_db):
    r = note(world["reviewers"]["office"], world["A"], text="Qaralama", item="Bənd\u202e 2\x00")
    x = next(i for i in r.json["items"] if i["text"] == "Qaralama")
    assert x["item"] == "Bənd 2"
    en = app_db.client("office", lang="en")
    shown = [i["text"] for i in en.get(f"/api/syllabi/{world['A'][0]}/notes").json["items"]]
    assert "Qaralama" in shown and "Draft" not in shown, "a reviewer's text equal to a catalogue key is not translated (SA-8)"


def test_the_head_teacher_hears_once_by_the_section_and_never_the_text(world):
    cid, head = world["A"][0], world["teacher"].user["id"]
    run("UPDATE notifications SET read_at=? WHERE user_id=? AND read_at IS NULL", (T, head))
    for k in range(5):
        assert note(world["reviewers"]["dept_head"], world["A"], section="outcomes", text=f"Gizli rəy mətni {k}").status == 200
    told = q("SELECT title, body, link, kind FROM notifications WHERE user_id=? AND read_at IS NULL", (head,))
    assert len(told) == 1, told
    t = told[0]
    assert t["kind"] == "syllabus" and t["link"] == f"/teacher/syllabus?course={cid}&notes=1"
    assert "Təlim nəticələri" in t["body"] and "Gizli rəy mətni" not in t["title"] + t["body"]
    assert "Şərh sınağı NT-A" in t["title"]
    assert not q("SELECT 1 FROM outbox WHERE params LIKE ?", ("%Gizli rəy mətni%",))
    audits = q("SELECT detail FROM audit WHERE action='syllabus_note' AND detail LIKE 'NT-A · v1 · outcomes · #%'")
    assert len(audits) >= 5 and not [a for a in audits if "Gizli" in a["detail"]]


def test_a_reviewer_s_own_note_on_a_course_they_head_tells_nobody(world, app_db):
    # the role the session acts in is the row's: a teacher who is also a department head writes as dept_head
    admin, teacher, cid = world["admin"], world["teacher"], world["A"][0]
    admin.post(f"/api/admin/users/{teacher.user['id']}/roles", {"role": "dept_head", "scope_type": "course", "scope_id": cid})
    own = app_db.client("teacher")
    try:
        assert own.post("/api/me/role", {"role": "dept_head"}).status == 200
        run("UPDATE notifications SET read_at=? WHERE user_id=? AND read_at IS NULL", (T, teacher.user["id"]))
        r = note(own, world["A"], text="Öz qeydim")
        assert r.status == 200
        assert q("SELECT author_role FROM syllabus_notes WHERE text='Öz qeydim'") == [{"author_role": "dept_head"}]
        assert not q("SELECT 1 FROM notifications WHERE user_id=? AND read_at IS NULL", (teacher.user["id"],))
    finally:
        for g in q("SELECT id FROM role_grants WHERE user_id=? AND role='dept_head'", (teacher.user["id"],)):
            admin.delete(f"/api/admin/users/{teacher.user['id']}/roles/{g['id']}")


def test_open_notes_warn_the_editor_and_never_block(world):
    cid = world["A"][0]
    st = world["teacher"].get(f"/api/syllabi/{cid}").json
    n = q("SELECT COUNT(*) n FROM syllabus_notes WHERE course_id=? AND resolved_at IS NULL", (cid,))[0]["n"]
    found = [x for x in st["checks"]["items"] if x["id"] == "open_notes"]
    assert n and found == [{"id": "open_notes", "level": "warn", "where": "notes", "text": f"Açıq şərhlər: {n}"}]
    assert st["checks"]["blocked"] is False
    head = world["reviewers"]["dept_head"].get(f"/api/syllabi/{cid}/versions/{world['A'][1]}").json
    assert any(x["id"] == "open_notes" for x in head["checks"]["items"])


def test_a_course_holds_at_most_200_open_notes(world):
    cid, vid = world["U"]
    have = q("SELECT COUNT(*) n FROM syllabus_notes WHERE course_id=? AND resolved_at IS NULL", (cid,))[0]["n"]
    c = store.connect()
    try:
        c.executemany("INSERT INTO syllabus_notes(course_id,version_id,section,author_id,author_role,text,created_at) VALUES(?,?,'plan',1,'office','Doldurma',?)",
                      [(cid, vid, T)] * (200 - have))
        c.commit()
    finally:
        c.close()
    r = note(world["reviewers"]["dept_head"], world["U"])
    assert r.status == 409 and r.json["error"] == "Bu fənnin açıq şərhləri çoxdur: əvvəlcə müəllim onlara baxmalıdır"


def test_31_notes_in_ten_minutes_are_refused(world, rate_limits):
    client = world["reviewers"]["academic_office"]
    got = [note(client, world["A"], text=f"Sürət {k}").status for k in range(31)]
    assert got[:30] == [200] * 30 and got[30] == 429, got


def test_a_note_is_neither_edited_nor_deleted(world):
    cid = world["A"][0]
    nid = q("SELECT id FROM syllabus_notes WHERE course_id=? ORDER BY id LIMIT 1", (cid,))[0]["id"]
    client = world["reviewers"]["dept_head"]
    assert client.put(f"/api/syllabi/{cid}/notes/{nid}", {"text": "dəyişdi"}).status in (404, 405)
    assert client.delete(f"/api/syllabi/{cid}/notes/{nid}").status in (404, 405)
    matrix = json.loads((Path(__file__).resolve().parents[1] / "security" / "matrix.json").read_text(encoding="utf-8"))
    assert sorted(k for k in matrix if "/notes" in k and k.split()[1].startswith("/api/syllabi/")) == [
        "GET /api/syllabi/{id:int}/notes", "POST /api/syllabi/{id:int}/notes", "POST /api/syllabi/{id:int}/notes/{nid:int}/resolve"]


def test_a_cross_site_note_or_resolution_is_refused(world):
    cid, vid = world["A"]
    hostile = {"Sec-Fetch-Site": "cross-site"}
    before = q("SELECT COUNT(*) n FROM syllabus_notes")[0]["n"]
    r = world["reviewers"]["office"].request("POST", f"/api/syllabi/{cid}/notes", {"version": vid, "section": "plan", "text": "Kənardan"},
                                             headers=hostile)
    assert r.status == 403 and q("SELECT COUNT(*) n FROM syllabus_notes")[0]["n"] == before
    nid = q("SELECT id FROM syllabus_notes WHERE course_id=? AND resolved_at IS NULL ORDER BY id LIMIT 1", (cid,))[0]["id"]
    assert world["teacher"].request("POST", f"/api/syllabi/{cid}/notes/{nid}/resolve", {}, headers=hostile).status == 403
    assert q("SELECT resolved_at FROM syllabus_notes WHERE id=?", (nid,))[0]["resolved_at"] is None


def test_the_author_exports_their_notes_and_nobody_else_s(world):
    office, teacher = world["reviewers"]["office"], world["teacher"]
    mine = office.get("/api/me/export").json["tables"]["syllabus_notes"]
    assert mine and all(x["author_id"] == office.user["id"] for x in mine) and any(x["text"] for x in mine)
    assert all(x["author_id"] == teacher.user["id"] for x in teacher.get("/api/me/export").json["tables"]["syllabus_notes"])
