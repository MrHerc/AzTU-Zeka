"""A dean's office sees its own faculty; reading another person's data is audited (tasks/todo.md, Task 13, slice 2)."""
import base64

import pytest

from zeka.legacy import radar as engine, store


def db():
    return store.connect()


@pytest.fixture(scope="module")
def setting(app_db):
    """Aysel moves to a second faculty B; her request, document and file are what the dean's office of A must not see."""
    admin = app_db.client("admin")
    fb = admin.post("/api/directory/faculties", {"code": "FB", "name": "B fakültəsi"}).json["id"]
    gb = admin.post("/api/directory/groups", {"name": "B-25-1", "year": 2025, "faculty_id": fb}).json["id"]
    c = db()
    try:
        aysel = store.row(c, "SELECT id FROM users WHERE username='aysel'")["id"]
        c.execute("UPDATE users SET group_id=? WHERE id=?", (gb, aysel))
        c.commit()
        rid = store.row(c, "SELECT id FROM requests WHERE student_id=? ORDER BY id LIMIT 1", (aysel,))["id"]
        did = store.row(c, "SELECT id FROM documents WHERE holder_id=? ORDER BY id LIMIT 1", (aysel,))["id"]
        office = store.row(c, "SELECT id FROM users WHERE username=?", (store.setting(c, "demo_logins")["office"],))["id"]
    finally:
        c.close()
    student = app_db.client("student")
    pdf = base64.b64encode(store.demo_pdf(["DEMO ARAYIS"])).decode()
    fid = student.post("/api/files", {"filename": "arayis.pdf", "content_b64": pdf})
    assert fid.status == 200, fid.text
    return {"faculty_b": fb, "aysel": aysel, "request": rid, "document": did, "office": office, "file": fid.json["id"]}


def test_a_dean_s_office_gets_404_for_another_faculty_s_student(app_db, setting):
    office = app_db.client("office")
    assert office.get(f"/api/requests/{setting['request']}").status == 404
    assert setting["request"] not in {r["id"] for r in office.get("/api/requests?status=all").json}
    assert office.get(f"/doc/{setting['document']}").status == 404
    assert setting["document"] not in {d["id"] for d in office.get("/api/documents").json}
    assert office.get(f"/api/files/{setting['file']}").status == 404
    assert office.get("/api/requests?status=all").json, "its own faculty's requests are still there"


def test_a_grant_for_the_other_faculty_opens_it(app_db, setting):
    admin = app_db.client("admin")
    gid = admin.post(f"/api/admin/users/{setting['office']}/roles",
                     {"role": "office", "scope_type": "faculty", "scope_id": setting["faculty_b"]}).json["id"]
    office = app_db.client("office")
    try:
        assert office.get(f"/api/requests/{setting['request']}").status == 200
        assert office.get(f"/doc/{setting['document']}").status == 200
        assert office.get(f"/api/files/{setting['file']}").status == 200
    finally:
        admin.delete(f"/api/admin/users/{setting['office']}/roles/{gid}")


def test_leadership_and_admin_follow_every_request_but_never_read_it(app_db, setting):
    """DPIA D-07: an illness is written in the form, the letters, the notes and the files' names, and those are the student's
    and the acting offices'; the notice of a letter (and its e-mail) does not carry its text either."""
    rid, word = setting["request"], "Qrip səbəbi ilə"
    at = store.iso(store.now())
    c = db()
    c.execute("UPDATE requests SET data=json_set(data, '$.reason', ?), answer=? WHERE id=?", (word, word, rid))
    c.execute("INSERT INTO request_events(request_id,actor_id,action,note,created_at) VALUES(?,?,'returned',?,?)", (rid, setting["office"], word, at))
    c.execute("INSERT INTO files(owner_id,request_id,filename,mime,size,created_at) VALUES(?,?,?,'application/pdf',1,?)",
              (setting["aysel"], rid, word + ".pdf", at))
    c.commit()
    c.close()
    student = app_db.client("student")
    assert student.post(f"/api/requests/{rid}/messages", {"text": word}).status == 200
    assert student.get(f"/api/requests/{rid}").text.count(word) >= 4
    for role in ("leader", "admin"):
        who = app_db.client(role)
        r, rs = who.get(f"/api/requests/{rid}"), who.get("/api/requests?status=all")
        assert r.status == 200 and r.json["withheld"] and r.json["student"] and r.json["steps"] and r.json["events"], role
        assert rid in {x["id"] for x in rs.json} and word not in r.text and word not in rs.text, role
        assert who.post(f"/api/requests/{rid}/messages", {"text": "salam"}).status == 403, role
        assert who.get(f"/api/requests/{rid}/preview").status == 403, role
    c = db()
    try:
        assert not store.row(c, "SELECT 1 FROM notifications WHERE title LIKE ? OR body LIKE ?", (f"%{word}%", f"%{word}%"))
    finally:
        c.close()


def test_a_dean_s_office_s_radar_is_its_own_faculty_s(app_db, setting):
    office, sid = app_db.client("office"), setting["aysel"]
    everyone, mine = app_db.client("leader").get("/api/radar").json, office.get("/api/radar").json
    ids = {r["id"] for r in mine["rows"]}
    assert sid in {r["id"] for r in everyone["rows"]} and ids and sid not in ids
    assert mine["counts"]["students"] == len(ids) and mine["scope"]["faculty"] and not everyone["scope"]["faculty"]
    assert sid not in {x["student_id"] for x in mine["impact"]["items"]}
    course = next(r for r in everyone["rows"] if r["id"] == sid)["course_id"]
    missing, got = office.get("/api/radar/student/999999"), office.get(f"/api/radar/student/{sid}")
    assert (got.status, got.json["error"]) == (404, missing.json["error"])
    assert office.post(f"/api/radar/student/{sid}/plan", {"course_id": course, "preview": True}).status == 404
    c = db()
    engine.summarize(c)
    c.commit()
    c.close()
    assert office.get("/api/badges").json["radar"] == mine["counts"]["high"]
    assert reads("risk_list"), "the named list is an audited read"


def test_an_office_account_without_a_faculty_sees_no_request(app_db, setting):
    c = db()
    grants = store.rows(c, "SELECT * FROM role_grants WHERE user_id=?", (setting["office"],))
    c.execute("DELETE FROM role_grants WHERE user_id=?", (setting["office"],))
    c.commit()
    c.close()
    try:
        office = app_db.client("office")
        assert office.get("/api/requests?status=all").json == []
        assert office.get("/api/documents").json == []
    finally:
        c = db()
        c.executemany("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_at) VALUES(?,?,?,?,?)",
                      [(g["user_id"], g["role"], g["scope_type"], g["scope_id"], g["granted_at"]) for g in grants])
        c.commit()
        c.close()


def reads(kind):
    c = db()
    try:
        return store.rows(c, "SELECT user_id, detail FROM audit WHERE action=?", (f"read_{kind}",))
    finally:
        c.close()


def test_reading_another_person_s_data_is_audited_and_one_s_own_is_not(app_db, setting):
    before = len(reads("request"))
    me = app_db.client("student")                     # Aysel reads her own request: not written
    assert me.get(f"/api/requests/{setting['request']}").status == 200
    assert len(reads("request")) == before
    admin = app_db.client("admin")
    assert admin.get(f"/api/requests/{setting['request']}").status == 200
    entry = reads("request")[-1]
    assert len(reads("request")) == before + 1 and f"#{setting['request']}" in entry["detail"] and f"#{setting['aysel']}" in entry["detail"]
    assert admin.get(f"/doc/{setting['document']}").status == 200 and reads("document")
    teacher = app_db.client("teacher")
    radar = teacher.get("/api/radar").json["rows"]
    assert teacher.get(f"/api/radar/student/{radar[0]['id']}").status == 200
    assert any(f"#{radar[0]['id']}" in r["detail"] for r in reads("risk_profile"))
