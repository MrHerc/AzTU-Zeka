"""The syllabus flow in prod (the syllabus program, S17; SA-16): password sessions only, no demo route. The head teacher
submits, the department head approves with the meeting's protocol, the academic office publishes, the enrolled student
reads it, the printed page and the public check answer 200, and no answer says «DEMO». A cross-site approval,
publication or batch-draft request is refused and changes nothing."""
import types

import pytest

from tests.sylhelp import aligned
from zeka.core import config
from zeka.legacy import store
from zeka.modules.identity import domain
from zeka.modules.identity import service as identity
from zeka.modules.syllabus import service

PASSWORD = "dəniz kənarında gəzinti 2026"
HOSTILE = {"Sec-Fetch-Site": "cross-site"}
NOW = 1_900_100_005.0             # the identity service's clock: each staff member's authenticator code is computed for it


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


@pytest.fixture(scope="module")
def prod(app_db):
    """Every demo account gets a password; then the server runs as prod and each actor signs in with it, staff with
    their second factor (enrolled at the first sign-in, Task 12)."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(domain, "N", 2 ** 4)                  # scrypt's cost, same code path
        mp.setattr(identity, "time", types.SimpleNamespace(time=lambda: NOW))
        admin = app_db.client("admin")                   # the course is the administrator's, made before the switch
        term = q("SELECT id FROM academic_terms WHERE active=1")[0]["id"]
        dep = q("SELECT department_id FROM users WHERE username='kafedra'")[0]["department_id"]
        c = store.connect()
        try:
            c.execute("UPDATE users SET password_hash=?, must_change=0, failed_count=0, locked_until=NULL, totp_secret=NULL, "
                      "totp_last=NULL, totp_enabled_at=NULL WHERE username IN "
                      "('rauf','kafedra','tedris','aysel','nigar')", (domain.hash_password(PASSWORD),))
            c.commit()
        finally:
            c.close()
        rauf = q("SELECT id FROM users WHERE username='rauf'")[0]["id"]
        cid = admin.post("/api/directory/courses", {"code": "PD-101", "name": "Prod sınağı", "credits": 5, "term_id": term,
                                                    "teacher_id": rauf, "department_id": dep}).json["id"]
        mp.setattr(config, "MODE", "prod")
        actors = {}
        for key, name in (("teacher", "rauf"), ("head", "kafedra"), ("registrar", "tedris"), ("student", "aysel"), ("office", "nigar")):
            client = app_db.client()
            r = client.post("/api/auth/login", {"login": name, "password": PASSWORD})
            assert r.status == 200, (name, r.text)
            if r.json["user"].get("scope") == "mfa_enroll":
                secret = client.post("/api/auth/mfa/enroll").json["secret"]
                code = domain.hotp(domain.totp_key(secret), int(NOW) // 30)
                assert client.post("/api/auth/mfa/confirm", {"code": code}).status == 200, name
            client.user = r.json["user"]
            actors[key] = client
        aysel = q("SELECT id FROM users WHERE username='aysel'")[0]["id"]
        c = store.connect()
        try:
            c.execute("INSERT INTO enrollments(user_id, course_id) VALUES(?,?)", (aysel, cid))
            c.commit()
        finally:
            c.close()
        yield {**actors, "course": cid, "term": term, "anon": app_db.client()}


def no_demo(r, what):
    assert r.status == 200, (what, r.status, r.text[:300])
    assert "DEMO" not in r.text, what
    return r


def test_prod_has_no_demo_login(prod):
    assert prod["anon"].post("/api/auth/demo", {"role": "teacher"}).status == 404


def test_the_whole_flow_runs_on_password_sessions_and_no_answer_says_demo(prod):
    t, cid = prod["teacher"], prod["course"]
    d = no_demo(t.post(f"/api/syllabi/{cid}/draft"), "draft").json["data"]
    d["aim"] = "Prod rejimində sillabusun axınını yoxlamaq"
    d["outcomes"] = [{"id": "N1", "text": "Dövrəni təhlil edir", "bloom": "analyze"}]
    aligned(d)
    vid = no_demo(t.put(f"/api/syllabi/{cid}", {"data": d}), "save").json["latest"]["id"]
    base = f"/api/syllabi/{cid}/versions/{vid}"
    no_demo(t.post(f"{base}/submit"), "submit")
    no_demo(prod["head"].get("/api/syllabi/queue"), "queue: head")
    no_demo(prod["office"].post(f"/api/syllabi/{cid}/notes", {"version": vid, "section": "plan", "text": "Həftə 3 yoxlanılsın"}), "note")
    no_demo(prod["head"].post(f"{base}/approve", {"protocol_no": "7", "protocol_date": "2026-11-18"}), "approve")
    no_demo(prod["registrar"].get("/api/syllabi/queue"), "queue: registrar")
    no_demo(prod["registrar"].post(f"{base}/publish", {}), "publish")
    v = q("SELECT status, verify_code, digest FROM syllabus_versions WHERE id=?", (vid,))[0]
    assert v["status"] == "published" and v["verify_code"] and len(v["digest"]) == 64
    assert no_demo(prod["student"].get(f"/api/courses/{cid}/syllabus"), "student").json
    page = no_demo(prod["student"].get(f"/syllabus/{cid}"), "print").text
    assert v["verify_code"] in page and "Elektron imza ilə təsdiqlənməyib" in page and "AZƏRBAYCAN TEXNİKİ UNİVERSİTETİ" in page
    check = no_demo(prod["anon"].get(f"/verify/syllabus/{v['verify_code']}"), "verify").text
    assert "Sillabus qüvvədədir" in check
    no_demo(prod["registrar"].get(f"/api/syllabi/overview?term={prod['term']}"), "overview")


def test_a_cross_site_approval_publication_or_batch_draft_is_refused_and_changes_nothing(prod):
    t, cid = prod["teacher"], prod["course"]
    d = t.post(f"/api/syllabi/{cid}/draft").json["data"]
    d["aim"] = "Prod rejimində ikinci versiya"
    d["outcomes"] = [{"id": "N1", "text": "Dövrəni təhlil edir", "bloom": "analyze"}]
    aligned(d)
    vid = t.put(f"/api/syllabi/{cid}", {"data": d}).json["latest"]["id"]
    base = f"/api/syllabi/{cid}/versions/{vid}"
    assert t.post(f"{base}/submit", headers=HOSTILE).status == 403
    assert q("SELECT status FROM syllabus_versions WHERE id=?", (vid,))[0]["status"] == "draft"
    assert t.post(f"{base}/submit").status == 200
    assert prod["head"].post(f"{base}/approve", {}, headers=HOSTILE).status == 403
    assert q("SELECT status FROM syllabus_versions WHERE id=?", (vid,))[0]["status"] == "submitted"
    assert prod["head"].post(f"{base}/approve", {}).status == 200
    assert prod["registrar"].post(f"{base}/publish", {}, headers=HOSTILE).status == 403
    assert q("SELECT status FROM syllabus_versions WHERE id=?", (vid,))[0]["status"] == "approved"
    c = store.connect()
    try:
        queued = store.setting(c, service.DRAFT_QUEUE, [])
    finally:
        c.close()
    audits = len(q("SELECT 1 FROM audit WHERE action='syllabus_drafts_queued'"))
    assert prod["registrar"].post("/api/syllabi/drafts", {"term": prod["term"]}, headers=HOSTILE).status == 403
    c = store.connect()
    try:
        assert store.setting(c, service.DRAFT_QUEUE, []) == queued
    finally:
        c.close()
    assert len(q("SELECT 1 FROM audit WHERE action='syllabus_drafts_queued'")) == audits
