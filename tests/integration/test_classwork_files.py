"""Task 50 (CW-10; SA-01, SA-10 to SA-13, SA-15, SA-17, SA-62): the raw upload of classwork files and their download.
The body of POST /api/classwork/files is streamed to disk outside a handler slot, never held in memory; who sends it,
its type and the limits are known before a byte of it is read; four stream at once per process and one per person; a
classwork file is always a sandboxed download and never served by the old file routes; uploads never handed in are
cleaned after a day without touching a blob another row names."""
import base64
import json
import os
import shutil
import socket
import time
import tracemalloc
import urllib.parse
import urllib.request

import pytest

from tests.integration.classfix import assignment, build_class, q, run, student, uid, upload
from zeka.core import security
from zeka.legacy import periodic, store
from zeka.modules.classwork import service
from zeka.modules.identity import domain as identity

MB = 2 ** 20
FULL = 25 * MB


def sid(client) -> str:
    jar = next(h.cookiejar for h in client.opener.handlers if isinstance(h, urllib.request.HTTPCookieProcessor))
    return next(c.value for c in jar if c.name == "zeka_sid")


def opened(app_db, headers: dict, path: str = "/api/classwork/files?name=hesabat.pdf", length: int = FULL, body: bytes = b"",
           ctype: str | None = "application/octet-stream") -> socket.socket:
    """A request whose headers (and ``body``, the start of it at most) are sent; the rest of the body never is."""
    s = socket.create_connection(("127.0.0.1", app_db.port), timeout=10)
    h = {"Host": f"127.0.0.1:{app_db.port}", "Content-Length": str(length), **({"Content-Type": ctype} if ctype else {}), **headers}
    s.sendall(f"POST {path} HTTP/1.1\r\n".encode() + "".join(f"{k}: {v}\r\n" for k, v in h.items()).encode("latin-1") + b"\r\n" + body)
    return s


def answer(s: socket.socket) -> tuple[int, dict, bytes]:
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = s.recv(65536)
        if not chunk:
            break
        buf += chunk
    head, _, rest = buf.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    headers = dict(x.split(": ", 1) for x in lines[1:])
    while len(rest) < int(headers.get("Content-Length", 0)):
        chunk = s.recv(65536)
        if not chunk:
            break
        rest += chunk
    return int(lines[0].split()[1]), headers, rest


def parts() -> list[str]:
    tmp = service.upload_tmp()
    return sorted(p.name for p in tmp.glob("*.part")) if tmp.is_dir() else []


def wait_for(cond, seconds: float = 10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def pdf(size: int, fill: bytes = b"0") -> bytes:
    return b"%PDF-1.4\n" + fill * (size - 9)


@pytest.fixture(scope="module")
def s1(app_db):
    return student(app_db, "aysel")


def test_a_25_mb_file_streams_to_disk_and_the_memory_stays_flat(app_db, s1):
    data = pdf(FULL)
    tracemalloc.start()
    try:
        base = tracemalloc.get_traced_memory()[0]
        s = opened(app_db, {"Cookie": f"zeka_sid={sid(s1)}"})
        view = memoryview(data)
        for i in range(0, len(data), MB):
            s.sendall(view[i:i + MB])
        status, _, body = answer(s)
        s.close()
        peak = tracemalloc.get_traced_memory()[1] - base
    finally:
        tracemalloc.stop()
    assert status == 200, body
    f = json.loads(body)
    assert f["size"] == FULL and f["scan"] == "basic" and peak < 10 * MB, peak
    row = q("SELECT owner_id, purpose, scan, sha256, path FROM files WHERE id=?", (f["id"],))[0]
    assert (row["owner_id"], row["purpose"], row["scan"]) == (uid("aysel"), "submission", "basic")
    blob = store.UPLOADS / row["path"]
    assert blob.stat().st_size == FULL and parts() == []
    if os.name == "posix":                              # SA-62
        assert blob.stat().st_mode & 0o777 == 0o600 and service.upload_tmp().stat().st_mode & 0o777 == 0o700
    got = s1.get(f"/api/classwork/files/{f['id']}")
    assert got.status == 200 and got.body == data


def test_one_byte_more_is_refused_before_the_body(app_db, s1):
    s = opened(app_db, {"Cookie": f"zeka_sid={sid(s1)}"}, length=FULL + 1)
    status, headers, body = answer(s)
    s.close()
    assert status == 413 and headers.get("Connection") == "close" and "25 MB" in json.loads(body)["error"]


def test_every_other_route_still_takes_json_only(s1):
    r = s1.request("POST", "/api/assignments/1/submit", raw=b"text=x", headers={"Content-Type": "text/plain"})
    assert r.status == 415


def exam_session(username: str) -> str:
    sid_ = identity.new_session_id()
    t = store.iso(store.now())
    run("INSERT INTO sessions(id_hash,user_id,created_at,last_seen,scope) VALUES(?,?,?,?,'exam:1')", (identity.session_hash(sid_), uid(username), t, t))
    return sid_


@pytest.mark.parametrize("who,status", [("fake", 401), ("expired", 401), ("admin", 403), ("office", 403), ("exam", 403),
                                        ("must_change", 403)])
def test_who_sends_it_is_known_before_a_byte_is_read(app_db, who, status):
    """SA-10: the answer comes while the client has sent the headers only, and nothing is spooled."""
    if who == "fake":
        cookie = "nope"
    elif who in ("admin", "office"):
        cookie = sid(app_db.client(who))
    elif who == "exam":
        cookie = exam_session("s004")
    else:
        c = student(app_db, "s013")
        cookie = sid(c)
        if who == "expired":
            run("UPDATE sessions SET last_seen='2000-01-01T00:00:00' WHERE id_hash=?", (identity.session_hash(cookie),))
        else:
            run("UPDATE users SET must_change=1 WHERE username='s013'")
    try:
        s = opened(app_db, {"Cookie": f"zeka_sid={cookie}"})
        got, headers, _ = answer(s)
        s.close()
    finally:
        run("UPDATE users SET must_change=0 WHERE username='s013'")
    assert got == status and headers.get("Connection") == "close" and parts() == []


@pytest.mark.parametrize("headers,ctype,status", [({"Sec-Fetch-Site": "cross-site"}, "application/octet-stream", 403),
                                                  ({"Origin": "https://evil.example"}, "application/octet-stream", 403),
                                                  ({}, "text/plain", 415), ({}, "multipart/form-data; boundary=x", 415), ({}, None, 415),
                                                  ({}, "application/json", 415)])
def test_the_upload_takes_only_its_own_type_and_never_from_another_site(app_db, s1, headers, ctype, status):
    """SA-13: a form of another site cannot post a file into the portal."""
    s = opened(app_db, {"Cookie": f"zeka_sid={sid(s1)}", **headers}, ctype=ctype)
    got, _, _ = answer(s)
    s.close()
    assert got == status and parts() == []


def test_the_name_is_checked_before_the_body(app_db, s1):
    for name in ("virus.exe", "hesabat.docm", "şəkil.svg", ""):
        s = opened(app_db, {"Cookie": f"zeka_sid={sid(s1)}"}, path=f"/api/classwork/files?name={urllib.parse.quote(name)}")
        got, _, _ = answer(s)
        s.close()
        assert got == 400, name


def test_four_stream_at_once_one_per_person_and_the_portal_keeps_answering(app_db):
    """SA-11: four stalled uploads hold the four slots; the fifth person waits for none (503), the same person gets 429;
    /healthz answers at once; a dropped upload frees its slot and leaves no file."""
    people = [student(app_db, n) for n in ("s006", "s008", "s009", "s010", "s011")]
    stalled = [opened(app_db, {"Cookie": f"zeka_sid={sid(p)}"}, body=b"%PDF-1.4\n" + b"0" * 1000) for p in people[:4]]
    try:
        assert wait_for(lambda: len(parts()) == 4), parts()
        fifth = opened(app_db, {"Cookie": f"zeka_sid={sid(people[4])}"})
        stalled.append(fifth)
        got, headers, _ = answer(fifth)
        assert got == 503 and headers["Retry-After"] == "5"
        again = opened(app_db, {"Cookie": f"zeka_sid={sid(people[0])}"})
        stalled.append(again)
        assert answer(again)[0] == 429
        t = time.monotonic()
        assert app_db.client().get("/healthz").status == 200 and time.monotonic() - t < 1
    finally:
        for s in stalled:
            s.close()
    assert wait_for(lambda: parts() == []), "a dropped upload leaves no spooled file"
    assert wait_for(lambda: upload(people[4], "hesabat.pdf", pdf(2000)).status == 200)


def test_a_classwork_file_is_always_a_sandboxed_download(app_db, s1):
    """SA-15: whatever it holds and whatever its name says."""
    for name, data in (("qeyd.md", b"<script>alert(1)</script>\n"), ("c.csv", b"=cmd|' /C calc'!A0\n"), ("a.py", b"print(1)\n"),
                       ("d.ipynb", b'{"cells": []}'), ("s.txt", b"<html><script>alert(document.cookie)</script></html>")):
        f = upload(s1, name, data).json
        r = s1.get(f"/api/classwork/files/{f['id']}")
        assert r.status == 200 and r.body == data
        assert r.headers["Content-Type"] == "application/octet-stream"
        assert r.headers["Content-Disposition"] == f"attachment; filename*=UTF-8''{urllib.parse.quote(name)}"
        assert r.headers["Content-Security-Policy"] == "sandbox; default-src 'none'"
        assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["Cache-Control"] == "private, no-store"
        assert "Accept-Ranges" not in r.headers
    other = student(app_db, "s002")
    assert other.get(f"/api/classwork/files/{f['id']}").status == 404, "another student"
    assert app_db.client().get(f"/api/classwork/files/{f['id']}?k=x").status == 401, "no one-time key opens it"


def test_the_old_file_routes_never_serve_a_classwork_file(app_db, s1):
    """SA-01: owner, administrator and dean's office alike; and it cannot be bound to a request or a support ticket."""
    f = upload(s1, "hesabat.pdf", pdf(3000)).json["id"]
    for who in (s1, app_db.client("admin"), app_db.client("office")):
        assert who.get(f"/api/files/{f}").status == 404
        assert who.get(f"/api/files/{f}/preview").status == 404
        assert who.post(f"/api/files/{f}/link").status == 404
    tickets = q("SELECT COUNT(*) n FROM support_tickets")[0]["n"]
    r = s1.post("/api/support/tickets", {"category": "other", "subject": "Faylım açılmır", "body": "Tapşırıq faylım açılmır, baxın.", "file_id": f})
    assert r.status == 400 and not q("SELECT 1 FROM support_messages WHERE file_id=?", (f,))
    assert q("SELECT COUNT(*) n FROM support_tickets")[0]["n"] == tickets, "nothing half made"
    days = sorted({r["day"] for r in s1.get("/api/attendance").json["records"] if r["status"] == "absent"})
    absent = s1.get(f"/api/me/absences?from={days[0]}&to={days[-1]}").json
    data = {"reason": "Xəstəlik", "period": {"from": days[0], "to": days[-1]}, "absences": [x["lesson_id"] for x in absent]}
    r = s1.post("/api/requests", {"type_code": "absence_excuse", "files": [f], "data": data})
    assert r.status == 400 and not q("SELECT 1 FROM files WHERE id=? AND request_id IS NOT NULL", (f,)), "never a request's attachment"
    old = s1.post("/api/files", {"filename": "arayis.pdf", "content_b64": base64.b64encode(pdf(500)).decode()}).json["id"]
    a = assignment(app_db.client("teacher"), q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"], title="Köhnə fayl")
    assert s1.post(f"/api/assignments/{a['id']}/submit", {"file_ids": [old]}).status == 400, "an ordinary file is not a submission's"


def test_the_upload_count_and_the_daily_megabytes_have_limits(app_db, rate_limits, monkeypatch):
    s = student(app_db, "s014")
    monkeypatch.setattr(security.LIMITS["upload"], "limit", 2)
    assert [upload(s, "a.pdf", pdf(100)).status for _ in range(3)] == [200, 200, 429]
    security.LIMITS["upload"].reset()
    security.LIMITS["cw_upload_mb"].reset()
    monkeypatch.setattr(security.LIMITS["upload"], "limit", 100)
    monkeypatch.setattr(security.LIMITS["cw_upload_mb"], "limit", 3)
    assert upload(s, "a.pdf", pdf(2 * MB)).status == 200
    r = upload(s, "b.pdf", pdf(2 * MB))
    assert r.status == 429 and "həddinə" in r.json["error"]


def test_a_nearly_full_disk_refuses_uploads_and_tells_the_administrators_once(app_db, s1, monkeypatch):
    """SA-12: under 5 GB or 5% free, 503 with Retry-After; ops.check names the disk once a day."""
    real = shutil.disk_usage
    monkeypatch.setattr(shutil, "disk_usage", lambda p: real(p)._replace(free=4 * 2 ** 30, total=2000 * 2 ** 30))
    r = upload(s1, "a.pdf", pdf(100))
    assert r.status == 503 and r.headers["Retry-After"] == "5" and parts() == []
    disk = "SELECT COUNT(*) n FROM notifications WHERE kind='ops' AND title LIKE '%Diskdə boş yer%'"
    c = store.connect()
    try:
        before, admins = q(disk)[0]["n"], len(periodic.admins(c))
        assert "disk" in periodic.ops_check(c) and "disk" in periodic.ops_check(c)
        c.commit()
    finally:
        c.close()
    assert q(disk)[0]["n"] - before == admins > 0


def test_the_clean_up_removes_unbound_uploads_and_never_a_blob_another_row_names(app_db, s1):
    """SA-17: two students upload the same bytes, one hands them in; an ordinary file has the bytes of a third upload."""
    s2 = student(app_db, "s002")
    a = assignment(app_db.client("teacher"), q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"], title="Təmizlik")
    shared, legacy, alone, fresh = pdf(4000, b"1"), pdf(4000, b"2"), pdf(4000, b"3"), pdf(4000, b"4")
    orphan = upload(s1, "eyni.pdf", shared).json["id"]
    kept = upload(s2, "eyni.pdf", shared).json["id"]
    assert s2.post(f"/api/assignments/{a['id']}/submit", {"file_ids": [kept]}).status == 200
    s1.post("/api/files", {"filename": "arayis.pdf", "content_b64": base64.b64encode(legacy).decode()})
    with_legacy = upload(s1, "köhnə.pdf", legacy).json["id"]
    lonely = upload(s1, "tək.pdf", alone).json["id"]
    new = upload(s1, "təzə.pdf", fresh).json["id"]
    day_ago = store.iso(store.now() - service.ORPHAN_AFTER - service.ORPHAN_AFTER / 24)
    old = time.time() - 2 * 86400
    for fid in (orphan, with_legacy, lonely):
        run("UPDATE files SET created_at=? WHERE id=?", (day_ago, fid))
        os.utime(store.UPLOADS / q("SELECT path FROM files WHERE id=?", (fid,))[0]["path"], (old, old))
    tmp = service.upload_tmp()
    (tmp / "old.part").write_bytes(b"x")
    os.utime(tmp / "old.part", (old, old))
    (tmp / "new.part").write_bytes(b"x")
    blob = {fid: q("SELECT path FROM files WHERE id=?", (fid,))[0]["path"] for fid in (orphan, with_legacy, lonely, new, kept)}
    c = store.connect()
    try:
        detail = service.clean_files(c)
    finally:
        c.close()
    assert {r["id"] for r in q(f"SELECT id FROM files WHERE id IN ({orphan},{with_legacy},{lonely},{new},{kept})")} == {new, kept}, detail
    assert (store.UPLOADS / blob[orphan]).exists() and (store.UPLOADS / blob[with_legacy]).exists(), "another row names them"
    assert not (store.UPLOADS / blob[lonely]).exists() and (store.UPLOADS / blob[new]).exists()
    got = s2.get(f"/api/classwork/files/{kept}")
    assert got.status == 200 and got.body == shared
    assert not (tmp / "old.part").exists() and (tmp / "new.part").exists()
    (tmp / "new.part").unlink()


def test_a_get_route_of_classwork_writes_nothing_but_the_bookkeeping(app_db, s1, monkeypatch):
    """SA-13: no state changes on a GET (a link or an image of another site could make one)."""
    teacher = app_db.client("teacher")
    cid = q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"]
    a = assignment(teacher, cid, title="Yalnız oxu")
    f = upload(s1, "a.pdf", pdf(100)).json["id"]
    sub = s1.post(f"/api/assignments/{a['id']}/submit", {"text": "x", "file_ids": [f]}).json["id"]
    written: list[str] = []
    real = store.connect

    def traced():
        c = real()
        c.set_trace_callback(lambda sql: written.append(sql) if sql.lstrip()[:6].upper() in ("INSERT", "UPDATE", "DELETE") else None)
        return c
    monkeypatch.setattr(store, "connect", traced)
    for who, path in ((s1, f"/api/courses/{cid}/assignments"), (s1, f"/api/assignments/{a['id']}"), (s1, "/api/me/work"),
                      (s1, f"/api/submissions/{sub}"), (s1, f"/api/assignments/{a['id']}/comments"), (s1, f"/api/classwork/files/{f}"),
                      (teacher, f"/api/courses/{cid}/assignments"), (teacher, f"/api/assignments/{a['id']}"),
                      (teacher, f"/api/assignments/{a['id']}/submissions"), (teacher, f"/api/submissions/{sub}"),
                      (teacher, f"/api/assignments/{a['id']}/comments?student={uid('aysel')}"), (teacher, f"/api/classwork/files/{f}")):
        assert who.get(path).status == 200, path
    bookkeeping = ("sessions", "audit", "events", "active_days", "rate_hits")
    assert [w for w in written if not any(f" {t}" in w.split("(")[0] or f'"{t}"' in w for t in bookkeeping)] == []


def test_the_administrator_stops_uploads_at_once_and_downloads_go_on(app_db, s1):
    """SA-60 (SEC-CW-2): an incident stops classwork uploads without a redeploy: 503 before a byte of the body, in every
    worker (a setting), audited; a file already there is still downloaded, and the uploads come back on."""
    admin, teacher = app_db.client("admin"), app_db.client("teacher")
    kept = upload(s1, "qalır.pdf", pdf(100)).json["id"]
    assert s1.get("/api/admin/classwork").status == 403 and s1.put("/api/admin/classwork", {"uploads": False}).status == 403
    assert admin.get("/api/admin/classwork").json == {"uploads": True}
    assert admin.put("/api/admin/classwork", {"uploads": "no"}).status == 400
    try:
        assert admin.put("/api/admin/classwork", {"uploads": False}).json == {"uploads": False}
        s = opened(app_db, {"Cookie": f"zeka_sid={sid(s1)}"})
        status, headers, body = answer(s)
        s.close()
        assert status == 503 and headers.get("Connection") == "close" and "dayandırılıb" in json.loads(body)["error"], body
        assert parts() == [] and upload(teacher, "şərt.pdf", pdf(100)).status == 503, "a teacher's file too"
        assert s1.get(f"/api/classwork/files/{kept}").status == 200
        assert q("SELECT 1 FROM audit WHERE action='classwork_uploads_off'")
    finally:
        assert admin.put("/api/admin/classwork", {"uploads": True}).json == {"uploads": True}
    assert upload(s1, "yenə.pdf", pdf(100)).status == 200 and q("SELECT 1 FROM audit WHERE action='classwork_uploads_on'")


def test_handing_in_versions_has_a_limit(app_db, rate_limits):
    """SA-12 (SEC-CW-4): the versions of a work are append-only rows, so a student hands in at most 20 an hour to one
    assignment; a refused hand-in does not count, and another assignment has its own count."""
    k = build_class(app_db, "CW-603")
    s = k["s3"]
    a, b = (assignment(k["lead"], k["course"], title=f"Hədd {x}")["id"] for x in "AB")
    assert s.post(f"/api/assignments/{a}/submit", {"text": ""}).status == 400
    codes = [s.post(f"/api/assignments/{a}/submit", {"text": f"versiya {i}"}).status for i in range(21)]
    assert codes == [200] * 20 + [429]
    assert q("SELECT version_no FROM submissions WHERE assignment_id=? AND student_id=?", (a, uid("s003")))[0]["version_no"] == 20
    assert s.post(f"/api/assignments/{b}/submit", {"text": "başqa iş"}).status == 200


@pytest.mark.skipif(os.name != "posix", reason="file modes")
def test_the_data_and_upload_folders_are_this_account_s_only_with_the_key_from_the_environment(tmp_path):
    """SA-62 (SEC-CW-6): whatever the umask and wherever the VAPID key comes from, a first start leaves the data and the
    upload folders at 0700 (with the key from ZEKA_VAPID_PRIVATE no key file is written to make them so)."""
    import secrets
    import subprocess
    import sys
    from pathlib import Path

    from zeka.core import webpush
    root = Path(__file__).resolve().parents[2]
    ledger_key = tmp_path / "ledger.key"                  # Task 49: prod starts only with the grade ledger's key, kept outside
    ledger_key.write_text(f"p1:{secrets.token_hex(32)}\n")
    ledger_key.chmod(0o600)
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("ZEKA_")}, "ZEKA_DATA": str(tmp_path / "data"), "ZEKA_JOBS": "0",
           "ZEKA_MODE": "prod", "ZEKA_VAPID_PRIVATE": webpush.b64u(webpush.generate_key().to_bytes(32, "big")), "PYTHONIOENCODING": "utf-8",
           "ZEKA_INTEGRITY_KEY_FILE": str(ledger_key)}
    code = ("import os, sys; os.umask(0o022); sys.path.insert(0, sys.argv[1]); from zeka.legacy import store; store.init(); "
            "print(oct(store.DATA.stat().st_mode & 0o777), oct(store.UPLOADS.stat().st_mode & 0o777), (store.DATA / 'vapid.json').exists())")
    run_ = subprocess.run([sys.executable, "-c", code, str(root / "backend")], env=env, capture_output=True, text=True, encoding="utf-8",
                          timeout=300)
    assert run_.returncode == 0, run_.stderr[-2000:]
    assert run_.stdout.split() == ["0o700", "0o700", "False"]
