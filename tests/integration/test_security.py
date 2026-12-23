"""Access control, redirects, one-time links and HTML escaping."""
import base64
import json
import re
import sqlite3

import pytest

from zeka.legacy import common, store


# ---------------------------------------------------------------- authentication
@pytest.mark.parametrize("method, path", [
    ("GET", "/api/me"), ("GET", "/api/courses"), ("GET", "/api/notifications"), ("POST", "/api/tutor/1/ask"),
    ("GET", "/api/requests"), ("GET", "/api/support/tickets"), ("GET", "/doc/1"), ("GET", "/api/files/1"), ("GET", "/syllabus/1"),
])
def test_protected_routes_need_a_session(anon, method, path):
    assert anon.request(method, path, {} if method == "POST" else None).status == 401


@pytest.mark.parametrize("path", ["/api/bootstrap", "/api/achievements", "/api/contact", "/verify/AAAA-BBBB"])
def test_public_routes(anon, path):
    assert anon.get(path).status == 200


def test_the_session_travels_only_in_the_cookie(app_db):
    r = app_db.client().post("/api/auth/demo", {"role": "teacher"})
    sid = re.search(r"zeka_sid=([^;]+)", r.headers["Set-Cookie"]).group(1)
    assert "token" not in r.json and sid not in r.text            # never in a response body (Task 11)
    assert app_db.client().get("/api/me", headers={"X-Session": sid}).status == 401
    assert app_db.client().get("/api/me", headers={"Cookie": f"zeka_sid={sid}"}).json["role"] == "teacher"


def test_logout_invalidates_the_session(app_db):
    c = app_db.client("student")
    assert c.get("/api/me").status == 200
    r = c.post("/api/auth/logout")
    assert r.status == 200 and "Max-Age=0" in r.headers["Set-Cookie"]
    assert c.get("/api/me").status == 401


@pytest.mark.parametrize("role", [None, "", "superuser", ["student"], {"r": 1}, 5])
def test_unknown_demo_roles_are_rejected(anon, role):
    # a list or dict used to crash the "role in logins" lookup (unhashable) with a 500
    assert anon.post("/api/auth/demo", {"role": role}).status == 400


def test_session_cookie_flags(app_db, monkeypatch):
    r = app_db.client().post("/api/auth/demo", {"role": "student"})
    ck = r.headers["Set-Cookie"]
    assert "HttpOnly" in ck and "SameSite=Lax" in ck and "Path=/" in ck and "Secure" not in ck
    monkeypatch.setitem(common.BASE_URL, "value", "https://zeka.example.az")
    assert "; Secure" in common.session_cookie("abc")[1]
    assert "Max-Age=0" in common.session_cookie(expire=True)[1]


# ---------------------------------------------------------------- roles
@pytest.mark.parametrize("role, path", [
    ("student", "/api/analytics"), ("teacher", "/api/analytics"), ("office", "/api/analytics"),
    ("student", "/api/admin/status"), ("leader", "/api/admin/status"), ("teacher", "/api/office/summary"),
    ("student", "/api/academy"), ("office", "/api/academy"), ("student", "/api/tools"), ("teacher", "/api/attendance"),
    ("student", "/api/feedback/summary"), ("teacher", "/api/support/summary"), ("student", "/api/news/manage"),
    ("teacher", "/api/documents"),
])
def test_role_guards(app_db, role, path):
    assert app_db.client(role).get(path).status == 403


def test_students_and_teachers_only_reach_their_own_courses(app_db, admin):
    # a course the demo teacher does not teach
    other = next(co for co in admin.get("/api/courses").json if co["teacher"] != app_db.client("teacher").get("/api/me").json["full_name"])
    assert app_db.client("teacher").get(f"/api/courses/{other['id']}").status == 403
    # Task 51 (SA-T10): another course's tutor answers like a course that does not exist
    assert app_db.client("teacher").post(f"/api/tutor/{other['id']}/ask", {"message": "Salam"}).status == 404
    assert app_db.client("student").get("/api/courses/999").status == 404


def test_a_student_cannot_see_another_students_request(app_db, office):
    other = next(r for r in office.get("/api/requests?status=all").json if r["student"] != "Aysel Məmmədova")
    assert app_db.client("student").get(f"/api/requests/{other['id']}").status == 404
    assert app_db.client("teacher").get(f"/api/requests/{other['id']}").status == 404


# ---------------------------------------------------------------- demo login redirect
@pytest.mark.parametrize("nxt, expected", [
    ("/#/student/services", "/#/student/services"),
    ("//evil.example", "/"), ("/\\evil.example", "/"), ("https://evil.example", "/"), ("evil.example", "/"),
    ("/\t/evil.example", "/"),              # browsers drop TAB: "/\t/evil" becomes "//evil"
    ("/\n/evil.example", "/"),
    ("/x\r\nSet-Cookie: zeka_sid=attacker", "/"),   # CR/LF would have been written into the Location header
    ("/ə", "/"),                            # non-Latin-1 text crashed the header writer
])
def test_demo_login_redirect_only_to_safe_local_paths(app_db, nxt, expected):
    import http.client
    import urllib.parse

    conn = http.client.HTTPConnection("127.0.0.1", app_db.port, timeout=5)
    try:
        conn.request("GET", "/demo/login?role=student&next=" + urllib.parse.quote(nxt, safe=""))
        r = conn.getresponse()
        r.read()
        assert r.status == 302
        assert r.getheader("Location") == expected
        assert all("attacker" not in v for k, v in r.getheaders() if k.lower() == "set-cookie")
    finally:
        conn.close()


def test_demo_login_default_redirect_goes_to_the_role_home(app_db):
    import http.client

    conn = http.client.HTTPConnection("127.0.0.1", app_db.port, timeout=5)
    try:
        conn.request("GET", "/demo/login?role=office")
        r = conn.getresponse()
        r.read()
        assert r.status == 302 and r.getheader("Location") == "/#/office" and "zeka_sid=" in r.getheader("Set-Cookie")
    finally:
        conn.close()


# ---------------------------------------------------------------- syllabus page escaping
SYL_XSS = "<img src=x onerror=alert(1)>"


def test_syllabus_page_escapes_every_saved_value(app_db, teacher):
    syl = teacher.post("/api/syllabi/1/draft").json["data"]
    syl["plan"][0]["topic"] = SYL_XSS
    syl["outcomes"][0]["text"] = SYL_XSS + " izah edir"
    syl["description"] = SYL_XSS
    assert teacher.put("/api/syllabi/1", {"data": syl}).status == 200
    page = teacher.get("/syllabus/1").text
    # regression: week, credits and workload numbers were interpolated into the HTML unescaped (Task 23: every value)
    assert SYL_XSS not in page and "&lt;img src=x onerror=alert(1)&gt;" in page


@pytest.mark.parametrize("mutate", [
    lambda s: s.pop("plan"),
    lambda s: s.update(plan="not a list"),
    lambda s: s["plan"].append({"week": 31, "topic": "Artıq həftə", "outcomes": []}),
    lambda s: s["assessment"].append({"name": "x", "kind": "component", "weight": "<b>50</b>"}),
    lambda s: s.pop("outcomes"),
    lambda s: s.pop("rules"),
])
def test_syllabus_save_rejects_incomplete_data(teacher, mutate):
    syl = teacher.post("/api/syllabi/1/draft").json["data"]
    mutate(syl)
    # regression: only the "course" key was checked, and a partial object broke the editor and the printable page
    assert teacher.put("/api/syllabi/1", {"data": syl}).status == 400
    assert teacher.get("/syllabus/1").status == 200


def test_syllabus_page_for_an_unknown_course_is_404(admin, leader):
    # regression: admin/leader skip the course-access check and the page crashed on None with a 500
    assert admin.get("/syllabus/999999").status == 404
    assert leader.get("/syllabus/999999").status == 404
    assert admin.get("/syllabus/1").status == 200


# ---------------------------------------------------------------- one-time keys
def test_one_time_document_link_is_single_use_and_scoped(app_db, student):
    reqs = student.get("/api/requests").json
    doc = next(r["document"] for r in reqs if r.get("document"))
    url = student.post(f"/api/documents/{doc['id']}/link").json["url"]
    assert re.fullmatch(rf"/doc/{doc['id']}\?k=[\w-]+", url)
    other_id = doc["id"] + 1
    assert app_db.client().get(url.replace(f"/doc/{doc['id']}", f"/doc/{other_id}")).status == 401   # key bound to its id
    assert app_db.client().get(url).status == 401                                                       # …and consumed by that try
    url = student.post(f"/api/documents/{doc['id']}/link").json["url"]
    assert app_db.client().get(url).status == 200
    assert app_db.client().get(url).status == 401


def test_one_time_keys_expire(app_db, monkeypatch):
    from datetime import timedelta

    c = store.connect()
    try:
        key = common.make_key(c, "doc", 1, 1)
        c.execute("UPDATE doc_keys SET expires_at=? WHERE key=?", (store.iso(store.now() - timedelta(minutes=10)), key))
        c.commit()
    finally:
        c.close()
    assert app_db.client().get(f"/doc/1?k={key}").status == 401


def test_a_document_link_for_someone_elses_document_is_404(app_db, student, office):
    docs = office.get("/api/documents").json
    foreign = next(d for d in docs if d["holder"] != "Aysel Məmmədova")
    assert student.post(f"/api/documents/{foreign['id']}/link").status == 404
    assert student.get(f"/doc/{foreign['id']}").status == 403


def test_teachers_cannot_open_student_files(app_db, office):
    files = [a for r in office.get("/api/requests?status=all").json if r["files"]
             for a in office.get(f"/api/requests/{r['id']}").json["attachments"]]
    assert files
    assert app_db.client("teacher").get(f"/api/files/{files[0]['id']}").status == 403
    assert office.get(f"/api/files/{files[0]['id']}").status == 200


def test_the_administrator_opens_a_ticket_s_screenshot_but_no_request_attachment(app_db, admin, office, teacher):
    mine = next(a for r in office.get("/api/requests?status=all").json if r["files"]
                for a in office.get(f"/api/requests/{r['id']}").json["attachments"])
    for path in ("", "/preview"):
        assert admin.get(f"/api/files/{mine['id']}{path}").status == 403
    assert admin.post(f"/api/files/{mine['id']}/link").status == 403
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 64).decode()
    shot = teacher.post("/api/files", {"filename": "ekran.png", "content_b64": png}).json["id"]
    assert teacher.post("/api/support/tickets", {"category": "technical", "priority": "normal", "subject": "Səhifə açılmır",
                                                 "body": "Jurnal səhifəsi boş görünür.", "file_id": shot}).status == 200
    assert admin.get(f"/api/files/{shot}").status == 200


def test_json_responses_never_echo_raw_html_unescaped_in_html_pages(app_db, student):
    # user text is returned as JSON data (rendered by the client with escaping), not as server-rendered HTML
    r = student.post("/api/support/tickets", {"category": "other", "subject": "<script>x</script>", "body": "<b>body</b> text here"})
    assert r.status == 200 and r.headers["Content-Type"].startswith("application/json")
    assert json.loads(r.body)["subject"] == "<script>x</script>"


def test_rate_limit_rows_of_clients_that_never_come_back_are_swept(tmp_path, monkeypatch):
    from pathlib import Path

    from zeka.core import security
    path = tmp_path / "limits.db"
    c = sqlite3.connect(path)
    c.executescript((Path(__file__).resolve().parents[2] / "backend" / "migrations" / "0070_shared_state.sql").read_text())
    c.close()
    monkeypatch.setattr(security, "_SHARED_DB", [str(path)])
    now = [1_000_000.0]
    monkeypatch.setattr(security.time, "time", lambda: now[0])
    lim = security.RateLimiter(5, 60, name="sweep-test")
    for i in range(50):
        assert lim.hit(f"client-{i}")
    now[0] += 120
    assert lim.hit("someone-else")
    c = sqlite3.connect(path)
    try:
        assert c.execute("SELECT COUNT(*) FROM rate_hits").fetchone()[0] == 1
    finally:
        c.close()


def test_a_limiter_s_kept_connection_never_writes_to_a_file_made_anew(tmp_path, monkeypatch):
    """SA-T41: a named limiter keeps its connection for the next hit, per process and database file; a database made
    anew at the same path (a reset) is counted from nothing, never through the old file's connection. Two folders and one
    relative path stand for the two files: Windows removes no file that is still open."""
    from pathlib import Path

    from zeka.core import security
    schema = (Path(__file__).resolve().parents[2] / "backend" / "migrations" / "0070_shared_state.sql").read_text()
    path = "limits.db"

    def enter(folder: str):
        (tmp_path / folder).mkdir()
        monkeypatch.chdir(tmp_path / folder)
        c = sqlite3.connect(path)
        c.executescript(schema)
        c.close()
    enter("old")
    monkeypatch.setattr(security, "_SHARED_DB", [path])
    lim = security.RateLimiter(2, 60, name="kept-test")
    assert lim.hit("k") and lim.hit("k") and not lim.hit("k")
    kept = [c for k, c in security._KEPT if k and k[1] == path]
    assert kept, "the connection is kept"
    enter("new")
    assert lim.hit("k"), "the new file counts from nothing"
    with pytest.raises(sqlite3.ProgrammingError):
        kept[0].execute("SELECT 1")                     # the old file's connection is closed, not only left unused
    c = sqlite3.connect(path)
    try:
        assert c.execute("SELECT COUNT(*) FROM rate_hits WHERE name='kept-test'").fetchone()[0] == 1
    finally:
        c.close()
    store.drain()                                       # before a database file is replaced: no kept connection holds it
    assert not security._KEPT
    (tmp_path / "new" / path).unlink()
