"""Messaging (Task 52, MSG-06; MSA-15, MSA-52): a message's files go through the classwork file checks, are always a
sandboxed download marked unchecked, reach the conversation's members only, are attached once and by their owner only, and
an upload never sent is cleaned after a day by its own job, which classwork's jobs never touch."""
import os
import time
import urllib.parse

import pytest

from zeka.legacy import store
from zeka.modules.classwork import service as classwork
from zeka.modules.messaging import service

from .classfix import build_class, q, run, student, uid, upload as cw_upload
from .msgfix import API, conv, messaging_settings, send, sent, upload, without_demo

MB = 2 ** 20


def pdf(size: int, fill: bytes = b"0") -> bytes:
    return b"%PDF-1.4\n" + fill * (size - 9)


@pytest.fixture(scope="module")
def k(app_db):
    without_demo()
    return build_class(app_db, "MSG-301")


def fid(client, name="qeyd.pdf", data=None) -> int:
    r = upload(client, name, data if data is not None else pdf(2000))
    assert r.status == 200, r.text
    return r.json["id"]


def test_a_message_carries_up_to_five_checked_files_its_members_download(app_db, k):
    s1, lead = k["s1"], k["lead"]
    cid = conv(s1, lead.user["id"])
    for name in ("virus.exe", "makro.docm", "şəkil.svg"):
        assert upload(s1, name, b"MZ\x90\x00").status == 400
    assert upload(s1, "hesabat.pdf", b"PK\x03\x04 not a pdf").status == 400           # the name and the content differ
    ids = [fid(s1, f"f{i}.pdf", pdf(1000 + i)) for i in range(6)]
    assert send(s1, cid, "Altı fayl", file_ids=ids).status == 400
    m = sent(s1, cid, "", file_ids=ids[:5])
    assert [f["id"] for f in m["files"]] == ids[:5] and m["text"] == ""
    for who in (s1, lead):
        r = who.get(f"{API}/files/{ids[0]}")
        assert r.status == 200 and r.body == pdf(1000)
        assert r.headers["Content-Type"] == "application/octet-stream" and r.headers["Cache-Control"] == "private, no-store"
        assert r.headers["Content-Disposition"] == "attachment; filename*=UTF-8''f0.pdf"
        assert r.headers["Content-Security-Policy"] == "sandbox; default-src 'none'"
    assert not q("SELECT 1 FROM audit WHERE action='read_file'")                         # not an audited read (MSA-15)
    assert k["s2"].get(f"{API}/files/{ids[0]}").status == 404
    assert k["s2"].get(f"{API}/files/{ids[5]}").status == 404                            # an upload not sent: its owner's only
    assert s1.get(f"{API}/files/{ids[5]}").status == 200


def test_a_file_is_attached_once_by_its_owner_only(app_db, k):
    s1, s2, lead = k["s1"], k["s2"], k["lead"]
    a, b = conv(s1, lead.user["id"]), conv(s2, lead.user["id"])
    mine, theirs = fid(s1, "mən.pdf", pdf(3001)), fid(s2, "o.pdf", pdf(3002))
    work = cw_upload(s1, "iş.pdf", pdf(3003)).json["id"]
    answers = [send(s1, a, "x1", file_ids=[theirs]), send(s1, a, "x2", file_ids=[work]), send(s1, a, "x3", file_ids=[10 ** 9])]
    assert {r.status for r in answers} == {400} and len({r.text for r in answers}) == 1
    sent(s1, a, "Mənim faylım", file_ids=[mine])
    assert send(s1, a, "Yenə", file_ids=[mine]).status == 400
    assert send(s2, b, "Onun faylı", file_ids=[mine]).status == 400
    r = s1.request("POST", f"{API}/files?purpose=submission&name=" + urllib.parse.quote("növ.pdf"), raw=pdf(900),
                   headers={"Content-Type": "application/octet-stream"})
    assert r.status == 200 and q("SELECT purpose FROM files WHERE id=?", (r.json["id"],))[0]["purpose"] == "message"   # MSA-52


def test_the_other_file_routes_never_give_a_message_file(app_db, k):
    s1, lead = k["s1"], k["lead"]
    cid = conv(s1, lead.user["id"])
    f = fid(s1, "gizli.pdf", pdf(4100))
    sent(s1, cid, "Fayl", file_ids=[f])
    for who in (lead, app_db.client("admin"), app_db.client("office")):
        assert who.get(f"/api/files/{f}").status == 404
        assert who.get(f"/api/classwork/files/{f}").status in (403, 404)
    assert lead.get(f"/api/classwork/files/{f}").status == 404


def test_a_deleted_message_s_files_are_given_to_nobody_and_a_leaver_gets_none(app_db, k):
    s1, lead = k["s1"], k["lead"]
    g1 = k["groups"][0]
    r = k["ta"].post(f"{API}/channels", {"course_id": k["course"], "targets": [{"group_id": g1}]})
    cid = r.json["id"] if r.status == 201 else q("SELECT conversation_id FROM conversation_targets WHERE course_id=? AND group_id=?",
                                                  (k["course"], g1))[0]["conversation_id"]
    f = fid(lead, "slayd.pdf", pdf(5100))
    m = sent(lead, cid, "Slaydlar", file_ids=[f])
    assert s1.get(f"{API}/files/{f}").status == 200
    run("UPDATE enrollments SET end_date=? WHERE user_id=? AND course_id=?", (store.now().date().isoformat(), s1.user["id"], k["course"]))
    try:
        assert s1.get(f"{API}/files/{f}").status == 404
    finally:
        run("UPDATE enrollments SET end_date=NULL WHERE user_id=? AND course_id=?", (s1.user["id"], k["course"]))
    assert lead.delete(f"{API}/messages/{m['id']}").status == 200
    assert s1.get(f"{API}/files/{f}").status == 404 and lead.get(f"{API}/files/{f}").status == 404


def parts() -> list[str]:
    tmp = classwork.upload_tmp()
    return sorted(p.name for p in tmp.glob("*.part")) if tmp.is_dir() else []


def test_the_switches_stop_an_upload_before_its_body(app_db, k):
    s1 = k["s1"]
    cid = conv(s1, k["lead"].user["id"])
    messaging_settings(enabled=False)
    try:
        assert upload(s1, "a.pdf", pdf(100)).status == 503 and parts() == []
        assert send(s1, cid, "Salam").status == 503 and s1.get(f"{API}/conversations/{cid}").status == 200
    finally:
        messaging_settings(enabled=True)
    c = store.connect()
    try:
        classwork.set_uploads(c, {"id": uid("admin")}, False)
        c.commit()
        assert upload(s1, "a.pdf", pdf(100)).status == 503 and parts() == []
        classwork.set_uploads(c, {"id": uid("admin")}, True)
        c.commit()
    finally:
        c.close()
    assert upload(s1, "a.pdf", pdf(100)).status == 200


def test_the_daily_megabytes_have_their_own_limit(app_db, rate_limits, monkeypatch):
    s = student(app_db, "s015")
    monkeypatch.setattr(rate_limits["msg_upload_mb"], "limit", 3)
    assert upload(s, "a.pdf", pdf(2 * MB)).status == 200
    r = upload(s, "b.pdf", pdf(2 * MB))
    assert r.status == 429 and not q("SELECT 1 FROM rate_hits WHERE name='cw_upload_mb'")


def test_the_clean_up_drops_unsent_uploads_and_classwork_s_jobs_never_touch_them(app_db, k):
    s1, lead = k["s1"], k["lead"]
    cid = conv(s1, lead.user["id"])
    shared, alone = pdf(6000, b"7"), pdf(6000, b"8")
    orphan, lonely = fid(s1, "a.pdf", shared), fid(s1, "b.pdf", alone)
    kept = fid(s1, "c.pdf", shared)
    sent(s1, cid, "Saxlanan", file_ids=[kept])
    blob = {f: q("SELECT path FROM files WHERE id=?", (f,))[0]["path"] for f in (orphan, lonely, kept)}
    day_ago, old = store.iso(store.now() - service.ORPHAN_AFTER * 2), time.time() - 2 * 86400
    for f in (orphan, lonely, kept):
        run("UPDATE files SET created_at=? WHERE id=?", (day_ago, f))
        os.utime(store.UPLOADS / blob[f], (old, old))
    c = store.connect()
    try:
        classwork.clean_files(c)
        classwork.purge_old(c, 1)
        assert {r["id"] for r in q(f"SELECT id FROM files WHERE id IN ({orphan},{lonely},{kept})")} == {orphan, lonely, kept}
        service.clean_files(c)
    finally:
        c.close()
    assert {r["id"] for r in q(f"SELECT id FROM files WHERE id IN ({orphan},{lonely},{kept})")} == {kept}
    assert (store.UPLOADS / blob[orphan]).exists(), "the sent copy names the same bytes"
    assert not (store.UPLOADS / blob[lonely]).exists()
    assert lead.get(f"{API}/files/{kept}").body == shared
