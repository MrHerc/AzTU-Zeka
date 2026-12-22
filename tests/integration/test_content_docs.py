"""Task 53, batch A (C-01..C-07): a course's teaching documents over HTTP. The reach (SA-C01, SA-C02, SA-C04, SA-C05),
a new document from the published syllabus only (D-4), the title page (SA-C08), autosave under a revision, versions,
their comparison, restore and pruning (D-21, F16, SA-C36), the database's guards (SA-C11), figures (SA-C15..SA-C20), the
gate lists (SA-C34, SA-C38, SA-C42)."""
import hashlib
import json
import os
import re
import struct
import threading
import time
import zlib
from datetime import timedelta

import pytest

from tests.integration.contentfix import COURSE, OTHER, SYLLABUS, keep, login, move, publish_syllabus, q, run, titled, unpublish_syllabi
from tests.security.test_grade_integrity import traced
from zeka.legacy import store
from zeka.modules.classwork import service as classwork
from zeka.modules.content import domain, service

API = "/api/teaching-docs"


def chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)


def png(comment: bytes = b"") -> bytes:
    raw = b"\x00\x00\x80\xff\x00\x80\xff" * 2
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
            + (chunk(b"tEXt", b"GPS\x00" + comment) if comment else b"") + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def upload(client, data: bytes, name: str = "sxem.png"):
    return client.request("POST", f"{API}/files?name={name}", raw=data, headers={"Content-Type": "application/octet-stream"})


@pytest.fixture(scope="module")
def head(app_db):
    return login(app_db, "teacher", "rauf")


@pytest.fixture(scope="module")
def unit_teacher(app_db):
    """t00 given the course's lab unit: a unit's teacher, not its head."""
    run("UPDATE teaching_units SET teacher_id=(SELECT id FROM users WHERE username='t00') WHERE course_id=? AND kind='lab'", (COURSE,))
    return login(app_db, "teacher", "t00")


@pytest.fixture(scope="module")
def stranger(app_db):
    return login(app_db, "teacher", "leyla")


@pytest.fixture(scope="module")
def kafedra(app_db):
    return app_db.client("dept_head")


@pytest.fixture(scope="module")
def syllabus(app_db):
    return publish_syllabus(COURSE)


def new_doc(client, kind="lab_work", weeks=(1,), lab_no=1, **extra):
    r = client.post(f"{API}/courses/{COURSE}/docs", {"kind": kind, "weeks": list(weeks), "lab_no": lab_no, **extra})
    assert r.status == 201, r.text
    return r.json


def put(client, doc, sections, rev=None):
    return client.put(f"{API}/{doc['doc']['id']}", {"rev": doc["rev"] if rev is None else rev, "sections": sections})


def fresh(client, did):
    r = client.get(f"{API}/{did}")
    assert r.status == 200, r.text
    return r.json


# ---------------------------------------------------------------- C-01: the schema and its guards (SA-C11)
def test_a_submitted_version_cannot_change(head, syllabus):
    doc = new_doc(head)
    r = keep(head, doc["doc"]["id"])
    assert r.status == 200, r.text                                                   # the template is kept when the document is made
    vid = r.json["version"]["id"]
    run("UPDATE content_versions SET status='submitted' WHERE id=?", (vid,))         # the chain's first step is allowed
    for sql in ("UPDATE content_versions SET data='{}' WHERE id=?", "UPDATE content_versions SET meta='{}' WHERE id=?",
                "UPDATE content_versions SET digest='x' WHERE id=?", "UPDATE content_versions SET author_id=0 WHERE id=?",
                "UPDATE content_versions SET llm=1 WHERE id=?", "UPDATE content_versions SET status='saved' WHERE id=?",
                "UPDATE content_versions SET status='published' WHERE id=?", "DELETE FROM content_versions WHERE id=?"):
        with pytest.raises(Exception, match="content version"):
            run(sql, (vid,))
    move(vid, "approved")
    run("UPDATE content_versions SET protocol_no='5', decided_by=9 WHERE id=?", (vid,))
    with pytest.raises(Exception, match="keeps its decision"):
        run("UPDATE content_versions SET protocol_no='6' WHERE id=?", (vid,))
    move(vid, "published")
    with pytest.raises(Exception, match="along the chain"):
        run("UPDATE content_versions SET status='returned' WHERE id=?", (vid,))
    move(vid, "retracted")
    sid = run("INSERT INTO content_steps(version_id, action, user_id, at) VALUES(?, 'submit', 2, 'x')", (vid,))
    for sql in ("UPDATE content_steps SET note='x' WHERE id=?", "DELETE FROM content_steps WHERE id=?"):
        with pytest.raises(Exception, match="append-only"):
            run(sql, (sid,))
    assert q("SELECT name FROM pragma_table_info('materials') WHERE name='doc_id'")


# ---------------------------------------------------------------- C-04: a new document (D-4, F1)
def test_a_course_without_a_published_syllabus_gets_no_document(app_db, stranger):
    unpublish_syllabi(OTHER)
    r = stranger.post(f"{API}/courses/{OTHER}/docs", {"kind": "lab_work", "weeks": [1], "lab_no": 1})
    assert r.status == 409 and r.json["code"] == "no_syllabus", r.text
    page = stranger.get(f"{API}/courses/{OTHER}").json
    assert page["syllabus"] is None and page["can_create"] is False and page["docs"] == []
    assert stranger.post(f"{API}/courses/{OTHER}/docs", {"kind": "poster", "weeks": [1]}).status == 400


def test_a_new_lab_work_holds_the_week_outcomes_as_written(head, syllabus):
    page = head.get(f"{API}/courses/{COURSE}").json
    assert page["can_create"] and [w["week"] for w in page["syllabus"]["weeks"] if w["lab"]] == [1, 3]
    doc = new_doc(head, weeks=[3], lab_no=2)
    assert doc["doc"]["title"] == "Laboratoriya işi № 2. RC dövrələri və keçid prosesləri"
    assert [s["title"] for s in doc["sections"]] == [t for _, t in domain.LAB]
    outcomes = doc["sections"][0]["blocks"][0]
    assert outcomes["origin"] == "syllabus" and outcomes["items"] == [{"id": "N3", "text": SYLLABUS["outcomes"][2]["text"]}]
    assert {c["id"] for c in doc["checks"]} >= {"empty", "marked"} and all(c["text"] and c["where"] for c in doc["checks"])
    assert doc["doc"]["authors"] == [{"id": head.user["id"], "full_name": "Rauf Əliyev"}] and doc["can_edit"] and doc["is_head"]
    for body in ({"kind": "lab_work", "weeks": [9], "lab_no": 1}, {"kind": "lab_work", "weeks": [1, 3], "lab_no": 1},
                 {"kind": "lecture_notes", "weeks": "1"}, {"kind": "lab_work", "weeks": [1], "lab_no": 1, "title": "x\u202ey"}):
        r = head.post(f"{API}/courses/{COURSE}/docs", body)
        assert r.status == 400 and r.json["where"] and r.json["error"], (body, r.text)
    notes = new_doc(head, kind="lecture_notes", weeks=[1, 2], lab_no=None)
    assert notes["doc"]["weeks"] == [1, 2] and notes["doc"]["lab_no"] is None
    assert q("SELECT action FROM audit WHERE action='content_create' AND detail LIKE ?", (f"#{doc['doc']['id']} %",))


def test_a_course_holds_at_most_a_hundred_documents(head, syllabus):
    n = q("SELECT COUNT(*) n FROM content_docs WHERE course_id=?", (COURSE,))[0]["n"]
    c = store.connect()
    try:
        c.executemany("INSERT INTO content_docs(course_id, kind, title, created_by, work, created_at) VALUES(?, 'guide', 'x', 2, '{}', 'x')",
                      [(COURSE,)] * (service.DOCS_MAX - n))
        c.commit()
        r = head.post(f"{API}/courses/{COURSE}/docs", {"kind": "lab_work", "weeks": [1], "lab_no": 1})
        assert r.status == 409 and r.json["code"] == "too_many"
    finally:
        c.execute("DELETE FROM content_docs WHERE course_id=? AND title='x' AND work='{}'", (COURSE,))
        c.commit()
        c.close()


# ---------------------------------------------------------------- C-03: reach (SA-C01, SA-C02, SA-C04, SA-C05)
def test_outside_the_reach_is_the_same_404_as_nothing(app_db, head, stranger, kafedra, syllabus):
    did = new_doc(head)["doc"]["id"]
    missing = 10 ** 9
    bodies = set()
    for client, path in ((stranger, f"{API}/{did}"), (stranger, f"{API}/{missing}"), (kafedra, f"{API}/{did}"), (head, f"{API}/{missing}"),
                         (stranger, f"{API}/{did}/versions/1"), (head, f"{API}/{did}/versions/{missing}"), (stranger, f"{API}/courses/{COURSE}"),
                         (head, f"{API}/courses/{missing}"), (head, f"{API}/files/{missing}")):
        r = client.get(path)
        assert r.status == 404, (path, r.status, r.text)
        bodies.add(r.body)
    assert len(bodies) == 1, bodies                                 # byte for byte (SA-C02)
    for role in ("student", "office", "leader", "admin"):
        assert app_db.client(role).get(f"{API}/{did}").status == 403          # refused by role before any object is read
    r = stranger.put(f"{API}/{did}", {"rev": 1, "sections": []})
    row = traced(stranger, r, 404)                                   # a reach for what is not theirs is traced
    assert f"/api/teaching-docs/{did}" in row["detail"]


def test_a_unit_teacher_reads_the_course_documents_and_writes_only_their_own(head, unit_teacher, syllabus):
    theirs = new_doc(head)
    seen = fresh(unit_teacher, theirs["doc"]["id"])
    assert seen["can_edit"] is False and seen["sections"] == theirs["sections"]
    r = put(unit_teacher, theirs, theirs["sections"])
    assert r.status == 403 and r.json["code"] == "not_editor"
    assert not q("SELECT 1 FROM audit WHERE request_id=? AND action='refused'", (r.headers["X-Request-Id"],))   # a reason: not traced
    mine = new_doc(unit_teacher, weeks=[3], lab_no=2)
    assert mine["can_edit"] and not mine["is_head"]
    assert put(unit_teacher, mine, mine["sections"]).status == 200
    assert fresh(head, mine["doc"]["id"])["can_edit"] is True                 # the course's head writes every document
    run("UPDATE teaching_units SET active=0 WHERE course_id=? AND kind='lab'", (COURSE,))
    try:
        assert put(unit_teacher, fresh(head, mine["doc"]["id"]), mine["sections"]).status == 404     # SA-C05: read again at the write
        assert unit_teacher.get(f"{API}/{mine['doc']['id']}").status == 404
    finally:
        run("UPDATE teaching_units SET active=1 WHERE course_id=? AND kind='lab'", (COURSE,))


def test_a_department_head_reads_only_submitted_versions(head, kafedra, syllabus):
    doc = new_doc(head)
    did = doc["doc"]["id"]
    saved = keep(head, did).json["version"]["id"]
    assert kafedra.get(f"{API}/{did}").status == 404                          # nothing submitted yet: not theirs to read
    put(head, fresh(head, did), [s | {"title": s["title"] + " (yeni)"} for s in doc["sections"]])
    sub = keep(head, did).json["version"]["id"]
    move(sub, "submitted")
    seen = kafedra.get(f"{API}/{did}")
    assert seen.status == 200 and "sections" not in seen.json and "rev" not in seen.json
    assert [v["id"] for v in seen.json["versions"]] == [sub]
    assert kafedra.get(f"{API}/{did}/versions/{saved}").status == 404
    assert kafedra.get(f"{API}/{did}/versions/{sub}").json["data"]["sections"][0]["title"].endswith("(yeni)")
    assert kafedra.get(f"{API}/{did}/compare?a={sub}").status == 404           # the working copy is never theirs
    listed = {d["id"] for d in kafedra.get(f"{API}/courses/{COURSE}").json["docs"]}
    assert did in listed and listed == {r["doc_id"] for r in q("SELECT DISTINCT v.doc_id FROM content_versions v JOIN content_docs d ON "
                                                               "d.id = v.doc_id WHERE d.course_id=? AND v.status <> 'saved'", (COURSE,))}
    assert kafedra.put(f"{API}/{did}", {"rev": 1, "sections": []}).status == 403


# ---------------------------------------------------------------- C-04: title page and delete (SA-C08)
def test_the_title_page_names_the_course_teachers_only(head, unit_teacher, syllabus):
    doc = new_doc(head)
    did = doc["doc"]["id"]
    t00 = unit_teacher.user["id"]
    body = {"title": "Laboratoriya işi № 1. Om qanunu", "authors": [head.user["id"], t00], "city": "Bakı", "year": 2026,
            "reviewers": [{"name": "Həsənov Elçin", "degree": "f.-r.e.d., professor", "place": "BDU"}]}
    r = titled(head, did, body)
    assert r.status == 200, r.text
    assert [a["id"] for a in r.json["doc"]["authors"]] == [head.user["id"], t00] and r.json["doc"]["reviewers"][0]["place"] == "BDU"
    for bad, where in (({"authors": [3]}, "authors"), ({"authors": [10 ** 6]}, "authors"), ({"authors": []}, "authors"),
                       ({"reviewers": [{"name": "Rəyçi r@x.az"}]}, "reviewers.0"), ({"title": "x"}, "title")):
        r = titled(head, did, body | bad)
        assert r.status == 400 and r.json["where"] == where, (bad, r.text)
    mine = new_doc(unit_teacher)
    r = titled(unit_teacher, mine['doc']['id'], body)
    assert r.status == 403 and r.json["code"] == "not_head"
    assert titled(unit_teacher, mine['doc']['id'], body | {"authors": [t00]}).status == 200


def test_only_a_document_never_submitted_is_deleted(head, unit_teacher, syllabus):
    gone = new_doc(head)
    keep(head, gone['doc']['id'])
    assert unit_teacher.delete(f"{API}/{gone['doc']['id']}").status == 403
    assert head.delete(f"{API}/{gone['doc']['id']}").json == {"deleted": True}
    assert not q("SELECT 1 FROM content_versions WHERE doc_id=?", (gone["doc"]["id"],))
    kept = new_doc(head)
    move(keep(head, kept['doc']['id']).json["version"]["id"], "submitted")
    r = head.delete(f"{API}/{kept['doc']['id']}")
    assert r.status == 409 and r.json["code"] == "submitted"


# ---------------------------------------------------------------- C-05: autosave, versions, compare, restore
def test_autosave_writes_over_its_revision_only(head, syllabus):
    doc = new_doc(head)
    did = doc["doc"]["id"]
    sections = doc["sections"]
    sections[1]["blocks"].append({"id": "t1", "type": "text", "text": "Om qanunu: I = U / R.", "origin": "material",
                                  "cite": {"chunk_id": 1, "material": "Saxta"}, "checked": True})
    r = put(head, doc, sections)
    assert r.status == 200, r.text
    assert r.json["rev"] == doc["rev"] + 1 and r.json["version_id"] is None            # the newest version (the template) is not 10 minutes old
    b = domain.blocks_of({"sections": r.json["sections"]})["t1"]
    assert (b["origin"], b["checked"], "cite" in b) == ("teacher", False, False)       # SA-C13: the server's fields
    before = q("SELECT work, rev FROM content_docs WHERE id=?", (did,))[0]
    stale = put(head, doc, sections)
    assert stale.status == 409 and stale.json["code"] == "stale"
    assert q("SELECT work, rev FROM content_docs WHERE id=?", (did,))[0] == before
    audit = q("SELECT COUNT(*) n FROM audit WHERE action='refused'")[0]["n"]
    for _ in range(20):
        put(head, doc, sections)
    assert q("SELECT COUNT(*) n FROM audit WHERE action='refused'")[0]["n"] == audit       # SA-C42: a stale revision is not traced
    cur = fresh(head, did)
    results = []
    threads = [threading.Thread(target=lambda: results.append(put(head, cur, cur["sections"]).status)) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [200, 409]                                               # two saves of one revision: one wins


def test_a_body_over_the_limit_is_refused_before_it_is_read_and_a_full_document_saves(head, syllabus):
    doc = new_doc(head)
    big = head.request("PUT", f"{API}/{doc['doc']['id']}", raw=b'{"rev":1,"sections":"' + b"a" * 700_000 + b'"}',
                       headers={"Content-Type": "application/json"})
    assert big.status == 413
    full = [{"title": f"Bölmə {i}", "blocks": [{"type": "text", "text": "a" * 16000}] * 1} for i in range(31)]
    r = put(head, doc, full)                                                           # ~500 KB under ZEKA_TX_GUARD
    assert r.status == 200, r.text
    assert put(head, fresh(head, doc["doc"]["id"]), full + [{"title": "Artıq", "blocks": [{"type": "text", "text": "a" * 20000}] * 2}]).status == 400


def test_versions_by_hand_are_made_once_per_text_and_automatic_ones_are_pruned(head, syllabus):
    doc = new_doc(head)
    did = doc["doc"]["id"]
    assert not keep(head, did).json["created"]                                          # the template is a version already
    doc["sections"][1]["blocks"].append({"type": "text", "text": "Müəllimin mətni."})
    doc["rev"] = put(head, doc, doc["sections"]).json["rev"]
    first = keep(head, did)
    assert first.status == 201 and first.json["created"]
    again = keep(head, did)
    assert again.status == 200 and not again.json["created"] and again.json["version"]["id"] == first.json["version"]["id"]
    old = "2026-11-01T10:00:00"
    c = store.connect()
    try:
        c.executemany("INSERT INTO content_versions(doc_id, version, status, reason, data, meta, digest, author_id, created_at) "
                      "VALUES(?,?, 'saved', 'auto', '{\"sections\":[]}', '{}', ?, 2, ?)",
                      [(did, 100 + i, f"d{i}", old) for i in range(service.AUTO_KEEP)])
        c.commit()
    finally:
        c.close()
    r = put(head, doc, doc["sections"][:-1])
    assert r.status == 200 and r.json["version_id"]
    autos = q("SELECT version FROM content_versions WHERE doc_id=? AND reason='auto' ORDER BY version", (did,))
    assert len(autos) == service.AUTO_KEEP and autos[0]["version"] == 101                # the oldest went
    assert q("SELECT 1 FROM content_versions WHERE id=?", (first.json["version"]["id"],))   # a manual one never goes
    r = put(head, fresh(head, did), doc["sections"])
    assert r.status == 200 and r.json["version_id"] is None                           # the newest is not 10 minutes old


def test_a_refused_save_is_kept_as_a_version_beside_the_other_person_s_text(head, syllabus):
    """D-21: «Mənim mətnimi ayrıca versiya kimi saxla» writes a version only; the working copy stays the other window's."""
    doc = new_doc(head)
    did = doc["doc"]["id"]
    mine = [s | {"blocks": [dict(b) for b in s["blocks"]]} for s in doc["sections"]]
    theirs = [s | {"blocks": [b for b in s["blocks"] if b["type"] != "table"]} for s in doc["sections"]]      # the other window drops a block
    assert put(head, doc, theirs).status == 200
    mine[1]["blocks"].append({"id": "m1", "type": "text", "text": "Birinci pəncərənin mətni", "origin": "material", "checked": True})
    assert put(head, doc, mine).status == 409
    before = q("SELECT work, rev FROM content_docs WHERE id=?", (did,))[0]
    r = head.post(f"{API}/{did}/versions", {"sections": mine})
    assert r.status == 201 and r.json["created"], r.text
    assert q("SELECT work, rev FROM content_docs WHERE id=?", (did,))[0] == before
    blocks = domain.blocks_of(head.get(f"{API}/{did}/versions/{r.json['version']['id']}").json["data"])
    assert blocks["m1"]["text"] == "Birinci pəncərənin mətni" and blocks["m1"]["origin"] == "teacher"        # SA-C13
    assert any(b["type"] == "table" for b in blocks.values())
    assert head.post(f"{API}/{did}/versions", {"sections": [{"title": "x", "blocks": [{"type": "gap", "text": "x"}]}]}).status == 400
    fid = upload(head, png(b"other")).json["id"]
    run("UPDATE files SET owner_id=0 WHERE id=?", (fid,))
    assert head.post(f"{API}/{did}/versions", {"sections": [{"title": "x", "blocks": [{"type": "figure", "file_id": fid}]}]}).status == 400   # SA-C15


def test_the_editor_is_told_which_sections_a_draft_fills_and_that_no_model_writes(head, syllabus):
    """C-31: «Materialdan doldur» only where a draft fills the section, «AI ilə yaz» only where a model may answer (the demo: none)."""
    doc = new_doc(head)
    v = head.get(f"{API}/{doc['doc']['id']}").json
    ids = {s["key"]: s["id"] for s in v["sections"]}
    assert v["drafts"][ids["theory"]] == "text" and v["drafts"][ids["safety"]] == "safety" and ids["aim"] not in v["drafts"]
    assert v["model"] is False


def test_compare_and_restore(head, syllabus):
    doc = new_doc(head)
    did = doc["doc"]["id"]
    s = doc["sections"]
    s[1]["blocks"] = [{"id": "x1", "type": "text", "text": "Gərginlik düz mütənasibdir."}]
    put(head, doc, s)
    a = keep(head, did).json["version"]["id"]
    cur = fresh(head, did)
    s2 = cur["sections"]
    s2[1]["blocks"][0]["text"] = "Gərginlik tərs mütənasibdir."
    s2[2]["blocks"].append({"id": "x2", "type": "text", "text": "Yeni"})
    put(head, cur, s2)
    b = keep(head, did).json["version"]["id"]
    d = head.get(f"{API}/{did}/compare?a={a}&b={b}").json
    blocks = {x["id"]: x for sec in d["sections"] for x in sec["blocks"]}
    assert blocks["x1"]["status"] == "changed" and blocks["x2"]["status"] == "added"
    assert {"op": "add", "text": "tərs"} in blocks["x1"]["parts"]
    assert head.get(f"{API}/{did}/compare?a={a}").json["sections"]                    # against the working copy
    assert head.get(f"{API}/{did}/compare").status == 400
    cur = fresh(head, did)
    cur["sections"][3]["blocks"].append({"id": "x3", "type": "text", "text": "Saxlanmamış iş"})
    cur["rev"] = put(head, cur, cur["sections"]).json["rev"]
    r = head.post(f"{API}/{did}/versions/{a}/restore", {"rev": cur["rev"]})
    assert r.status == 200, r.text
    assert domain.blocks_of({"sections": r.json["sections"]})["x1"]["text"] == "Gərginlik düz mütənasibdir."
    kept = q("SELECT reason, data FROM content_versions WHERE doc_id=? ORDER BY version DESC LIMIT 1", (did,))[0]
    assert kept["reason"] == "restore" and "Saxlanmamış iş" in kept["data"]                # the work before the restore is kept
    assert head.post(f"{API}/{did}/versions/{a}/restore", {"rev": cur["rev"]}).status == 409


def test_confirming_a_marked_block(head, syllabus):
    doc = new_doc(head)
    did = doc["doc"]["id"]
    table = doc["sections"][5]["blocks"][0]
    assert table["origin"] == "template"
    r = head.post(f"{API}/{did}/blocks/{table['id']}/confirm", {"rev": doc["rev"]})
    assert r.status == 200, r.text
    assert domain.blocks_of({"sections": r.json["sections"]})[table["id"]]["checked"] is True
    assert q("SELECT 1 FROM audit WHERE action='content_confirm' AND detail=?", (f"#{did} · {table['id']}",))
    outcomes = doc["sections"][0]["blocks"][0]["id"]
    assert head.post(f"{API}/{did}/blocks/{outcomes}/confirm", {"rev": r.json["rev"]}).status == 404


# ---------------------------------------------------------------- C-06: figures (SA-C15..SA-C20)
def test_a_figure_is_kept_without_its_metadata_and_served_only_to_its_readers(app_db, head, stranger, syllabus):
    r = upload(head, png(b"40.4093 N, 49.8671 E"))
    assert r.status == 201, r.text
    fid = r.json["id"]
    f = q("SELECT path, size, mime, purpose FROM files WHERE id=?", (fid,))[0]
    blob = (store.UPLOADS / f["path"]).read_bytes()
    assert b"tEXt" not in blob and b"40.4093" not in blob and f["purpose"] == "content" and f["size"] == len(blob)
    assert f["path"] == hashlib.sha256(blob).hexdigest() + ".bin"                      # SA-C17: named by what is stored
    got = head.get(f"{API}/files/{fid}")
    assert got.status == 200 and got.body == blob and got.headers["Content-Type"] == "image/png"
    assert got.headers["X-Content-Type-Options"] == "nosniff" and got.headers["Content-Security-Policy"] == "sandbox; default-src 'none'"
    assert got.headers["Content-Disposition"].startswith("inline") and "no-store" in got.headers["Cache-Control"]
    assert stranger.get(f"{API}/files/{fid}").status == 404
    assert app_db.client("student").get(f"{API}/files/{fid}").status == 404
    for data, name in ((b"<html><script>alert(1)</script></html>", "x.png"), (png(), "x.pdf"), (png(), "x.gif"), (b"", "x.png")):
        assert upload(head, data, name).status in (400, 411), name


def test_a_figure_in_a_document_follows_its_versions(app_db, head, stranger, kafedra, syllabus):
    doc = new_doc(head)
    did = doc["doc"]["id"]
    fid = upload(head, png()).json["id"]
    other = upload(stranger, png(b"x")).json["id"]                   # another teacher's file, held by no document
    s = doc["sections"]
    fig = {"id": "f1", "type": "figure", "file_id": fid, "caption": "Dövrənin sxemi", "alt": "Rezistor və mənbə", "rights": "own"}
    s[1]["blocks"].append(fig)
    r = put(head, doc, s)
    assert r.status == 200, r.text
    assert q("SELECT added_by FROM content_figures WHERE doc_id=? AND file_id=?", (did, fid))[0]["added_by"] == head.user["id"]
    s[1]["blocks"].append(fig | {"id": "f2", "file_id": other})
    bad = put(head, fresh(head, did), s)
    assert bad.status == 400 and bad.json["where"] == "sections"                     # SA-C15: not theirs, held by no document
    vid = keep(head, did).json["version"]["id"]
    move(vid, "submitted", "approved", "published")
    student = app_db.client("student")
    assert q("SELECT 1 FROM enrollments WHERE user_id=? AND course_id=?", (student.user["id"], COURSE))
    assert student.get(f"{API}/files/{fid}").status == 200                          # in the published version
    assert kafedra.get(f"{API}/files/{fid}").status == 200
    later = upload(head, png(b"later")).json["id"]
    cur = fresh(head, did)
    cur["sections"][1]["blocks"].append(fig | {"id": "f3", "file_id": later})
    assert put(head, cur, cur["sections"]).status == 200
    assert student.get(f"{API}/files/{later}").status == 404                        # SA-C16: only the published version's
    assert kafedra.get(f"{API}/files/{later}").status == 404
    assert student.get(f"{API}/{did}").status == 403                                # SA-C03: no JSON API for a student


def test_a_document_holds_at_most_forty_figures(head, syllabus):
    doc = new_doc(head)
    at = store.iso(store.now())
    c = store.connect()
    try:
        ids = [c.execute("INSERT INTO files(owner_id, filename, mime, size, sha256, path, purpose, scan, created_at) "
                         "VALUES(?, 'f.png', 'image/png', 1, ?, ?, 'content', 'basic', ?)", (head.user["id"], f"{i:064x}", f"{i:064x}.bin", at)).lastrowid
               for i in range(domain.FIGURES_MAX + 1)]
        c.commit()
    finally:
        c.close()
    blocks = [{"type": "figure", "file_id": f, "caption": "a", "alt": "b", "rights": "own"} for f in ids]
    r = put(head, doc, [{"title": "Şəkillər", "blocks": blocks}])
    assert r.status == 409 and r.json["code"] == "figures"
    assert put(head, doc, [{"title": "Şəkillər", "blocks": blocks[:-1]}]).status == 200


def test_uploads_stop_with_the_switch_and_orphans_go_after_a_day(head, syllabus):
    c = store.connect()
    try:
        classwork.set_uploads(c, {"id": 1}, False)
        c.commit()
        assert upload(head, png()).status == 503
        classwork.set_uploads(c, {"id": 1}, True)
        c.commit()
    finally:
        c.close()
    fid = upload(head, png(b"orphan")).json["id"]
    run("UPDATE files SET created_at='2026-01-01T00:00:00' WHERE id=?", (fid,))
    held = q("SELECT file_id FROM content_figures LIMIT 1")
    c = store.connect()
    try:
        assert service.clean(c).startswith("files ")
    finally:
        c.close()
    assert not q("SELECT 1 FROM files WHERE id=?", (fid,))
    assert all(q("SELECT 1 FROM files WHERE id=?", (h["file_id"],)) for h in held)


# ---------------------------------------------------------------- C-07: the gate lists
def test_writes_refuse_another_site_and_reads_write_nothing(head, syllabus):
    doc = new_doc(head)
    did = doc["doc"]["id"]
    for method, path, body in (("PUT", f"{API}/{did}", {"rev": doc["rev"], "sections": []}), ("POST", f"{API}/{did}/versions", {}),
                               ("DELETE", f"{API}/{did}", None), ("PUT", f"{API}/{did}/meta", {"title": "abc"})):
        r = head.request(method, path, body, headers={"Sec-Fetch-Site": "cross-site"})
        assert r.status == 403, (method, path)
    assert upload(head, png()).status == 201
    r = head.request("POST", f"{API}/files?name=a.png", raw=png(), headers={"Content-Type": "application/octet-stream", "Sec-Fetch-Site": "cross-site"})
    assert r.status == 403
    tables = ("content_docs", "content_versions", "content_figures", "audit", "events", "files")
    count = lambda: [q(f"SELECT COUNT(*) n, COALESCE(MAX(rowid), 0) m FROM {t}")[0] for t in tables]  # noqa: E731
    before = count()
    v = q("SELECT id FROM content_versions WHERE doc_id=? LIMIT 1", (did,))
    for path in (f"{API}/courses", f"{API}/courses/{COURSE}", f"{API}/{did}", f"{API}/{did}/compare?a={v[0]['id'] if v else 1}"):
        head.get(path)
    assert count() == before


def test_every_route_of_the_module_is_for_its_roles_only():
    from tests.security.test_authz_matrix import current
    mine = {k: v for k, v in current().items() if "/api/teaching-docs" in k}
    assert len(mine) == 34
    assert [k for k, v in mine.items() if v["slow"]] == ["POST /api/teaching-docs/{id:int}/sections/{sid}/assist"], "only the model's call waits"
    assert all(set(v["access"]) <= {"teacher", "dept_head", "student"} for v in mine.values()), mine
    assert sorted(k for k, v in mine.items() if "student" in v["access"]) == ["GET /api/teaching-docs/assignment/{aid:int}",
                                                                               "GET /api/teaching-docs/files/{id:int}"]
    assert all(v.get("body") == 600 * 1024 for k, v in mine.items() if k.startswith(("POST", "PUT")) and "files" not in k)
    assert not any(v.get("stepup") or v["demo"] for v in mine.values())


def test_the_limits_exist_and_json_answers_keep_the_teachers_text(head, syllabus):
    from zeka.core.security import LIMITS, MEMORY_ONLY
    assert {"content_save", "content_confirm", "content_new", "content_draft", "content_assist", "content_note", "content_step", "content_upload_mb",
            "content_read"} <= set(LIMITS) and "content_read" in MEMORY_ONLY
    doc = new_doc(head)
    s = doc["sections"]
    s[0]["title"] = "Giriş"                                  # a catalogue key: never translated in a teacher's document
    r = head.put(f"{API}/{doc['doc']['id']}", {"rev": doc["rev"], "sections": s}, lang="en")
    assert r.json["sections"][0]["title"] == "Giriş"
    assert re.search(r"[a-z]", head.get(f"{API}/{doc['doc']['id']}", lang="en").json["checks"][0]["text"])
    assert json.loads(head.post(f"{API}/courses/{COURSE}/docs", {"kind": "x"}, lang="ru").text)["error"] != "Sənədin növünü seçin"


@pytest.mark.parametrize("name", ["content_new", "content_save", "content_read", "content_upload_mb"])
def test_each_limit_answers_429_and_writes_nothing(rate_limits, head, syllabus, name):
    """SA-C20, SA-C30, SA-C35, SA-C36: the limits count per person; over one nothing is written."""
    doc = new_doc(head)
    did = doc["doc"]["id"]
    calls = {"content_new": lambda: head.post(f"{API}/courses/{COURSE}/docs", {"kind": "lab_work", "weeks": [1], "lab_no": 1}),
             "content_save": lambda: put(head, fresh(head, did), doc["sections"]),
             "content_read": lambda: head.get(f"{API}/{did}/compare?a={versions[0]}"),
             "content_upload_mb": lambda: upload(head, png())}
    versions = [keep(head, did).json["version"]["id"]] if name == "content_read" else [0]
    rate_limits[name].reset()
    rate_limits[name].limit = 1
    assert calls[name]().status in (200, 201)
    before = q("SELECT COUNT(*) n FROM content_docs")[0]["n"], q("SELECT rev FROM content_docs WHERE id=?", (did,))[0]["rev"]
    r = calls[name]()
    assert r.status == 429, r.text
    assert (q("SELECT COUNT(*) n FROM content_docs")[0]["n"], q("SELECT rev FROM content_docs WHERE id=?", (did,))[0]["rev"]) == before


def test_an_erasure_takes_a_draft_and_keeps_a_submitted_document(app_db, head, unit_teacher, syllabus):
    """SA-C43: a document never submitted goes with its creator, its figures' links too; a submitted one, its versions and
    steps stay (the department's record); the person's export holds their documents."""
    from zeka.modules.identity import repo as identity
    uid = unit_teacher.user["id"]
    draft = new_doc(unit_teacher)["doc"]["id"]
    fid = upload(unit_teacher, png(b"mine")).json["id"]
    d = fresh(unit_teacher, draft)
    d["sections"][1]["blocks"].append({"type": "figure", "file_id": fid, "caption": "a", "alt": "b", "rights": "own"})
    assert put(unit_teacher, d, d["sections"]).status == 200
    kept = new_doc(unit_teacher)["doc"]["id"]
    vid = keep(unit_teacher, kept).json["version"]["id"]
    move(vid, "submitted")
    run("INSERT INTO content_steps(version_id, action, user_id, at) VALUES(?, 'submit', ?, 'x')", (vid, uid))
    c = store.connect()
    try:
        export = identity.export_tables(c, uid)
        assert {x["id"] for x in export["content_docs"]} >= {draft, kept}
        identity.erase(c, uid)
        c.commit()
    finally:
        c.close()
    assert not q("SELECT 1 FROM content_docs WHERE id=?", (draft,)) and not q("SELECT 1 FROM content_versions WHERE doc_id=?", (draft,))
    assert not q("SELECT 1 FROM content_figures WHERE doc_id=?", (draft,))
    assert q("SELECT 1 FROM content_docs WHERE id=?", (kept,)) and q("SELECT 1 FROM content_steps WHERE version_id=?", (vid,))
    assert fresh(head, kept)["doc"]["id"] == kept
    # the figure's file goes with it, row and bytes: the next clean-up once the upload is a day old
    path = store.UPLOADS / q("SELECT path FROM files WHERE id=?", (fid,))[0]["path"]
    assert path.is_file()
    old = store.now() - timedelta(days=2)
    run("UPDATE files SET created_at=? WHERE id=?", (store.iso(old), fid))
    os.utime(path, (time.time() - 2 * 86400,) * 2)
    c = store.connect()
    try:
        service.clean(c)
    finally:
        c.close()
    assert not q("SELECT 1 FROM files WHERE id=?", (fid,)) and not q("SELECT 1 FROM content_authors WHERE doc_id=?", (draft,))
    assert path.exists() == bool(q("SELECT 1 FROM files WHERE path=?", (path.name,)))        # other tests' figures have the same bytes


def test_an_export_names_a_note_s_author_by_role_and_gives_a_co_author_no_working_copy(app_db, head, unit_teacher, kafedra, syllabus):
    """SA-C43: the title page's authors are ids in a JSON list, so the export looks inside it; what a colleague wrote and the
    reviewers they typed stay out. A department head's note on one's document is in the export, its author by role only."""
    from zeka.modules.identity import repo as identity
    from zeka.modules.identity import privacy
    me, other, boss = head.user["id"], unit_teacher.user["id"], kafedra.user["id"]
    doc = new_doc(head)
    did = doc["doc"]["id"]
    r = titled(head, did, {"title": doc["doc"]["title"], "authors": [me, other], "year": 2026, "city": "Bakı",
                                       "reviewers": [{"name": "Rəyçi Adlı", "degree": "dosent", "place": "AzTU"}]})
    assert r.status == 200, r.text
    vid = keep(head, did).json["version"]["id"]
    run("INSERT INTO content_notes(doc_id, version_id, section, text, author_id, created_at) VALUES(?,?,'s','Vahidi yazın',?,'x')", (did, vid, boss))
    c = store.connect()
    try:
        mine, theirs, wrote = (identity.export_tables(c, x) for x in (me, other, boss))
        whole = json.dumps(privacy.export(c, {"id": me})["tables"]["content_notes"], ensure_ascii=False)
        c.rollback()
    finally:
        c.close()
    own = next(x for x in mine["content_docs"] if x["id"] == did)
    named = next(x for x in theirs["content_docs"] if x["id"] == did)
    assert own["work"] and "Rəyçi Adlı" in own["reviewers"]
    assert named["title"] == own["title"] and named["work"] is None and named["reviewers"] is None and named["created_by"] is None
    note = next(x for x in mine["content_notes"] if x["doc_id"] == did)
    assert note["author_role"] == "dept_head" and note["author_id"] is None and note["text"] == "Vahidi yazın"
    assert kafedra.user["full_name"] not in whole
    assert next(x for x in wrote["content_notes"] if x["doc_id"] == did)["author_id"] == boss
    assert did not in {x["doc_id"] for x in theirs["content_notes"]}, "a co-author's export has no note on a colleague's document"


def test_versions_saved_by_hand_have_a_cap(head, syllabus):
    """SA-C36: the 51st version saved by hand is refused with its reason (an automatic one is pruned instead)."""
    doc = new_doc(head)
    did = doc["doc"]["id"]
    c = store.connect()
    try:
        c.executemany("INSERT INTO content_versions(doc_id, version, status, reason, data, meta, digest, author_id, created_at) "
                      "VALUES(?,?, 'saved', 'manual', '{\"sections\":[]}', '{}', ?, 2, 'x')",
                      [(did, i + 2, f"m{i}") for i in range(service.MANUAL_MAX)])
        c.commit()
    finally:
        c.close()
    r = keep(head, did)
    assert r.status == 409 and r.json["code"] == "versions"
    assert q("SELECT COUNT(*) n FROM content_versions WHERE doc_id=?", (did,))[0]["n"] == service.MANUAL_MAX + 1      # and the template's
