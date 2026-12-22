"""Helpers of the teaching documents' tests (Task 53): a published syllabus written behind the application (the demo's
only one is FİZ-1103's, C-40: ELM-2105 has none), a version moved along the chain the way batch C's steps will, rows read and written directly."""
import json
import re
import secrets

from zeka.legacy import store

COURSE = 1                     # ELM-2105, the demo teacher's (rauf) course in the department the demo head (kafedra) covers
OTHER = 2                      # KOMP-1102: another teacher (leyla), another department
SYLLABUS = {
    "aim": "Elektrik dövrələrinin əsas qanunlarını öyrətmək.", "description": "",
    "outcomes": [{"id": "N1", "text": "Om qanununu sadə dövrələrin hesablanmasına tətbiq edir", "bloom": "apply"},
                 {"id": "N2", "text": "Kirxhof qanunları ilə budaqlanmış dövrələri təhlil edir", "bloom": "analyze"},
                 {"id": "N3", "text": "RC dövrəsində keçid prosesini izah edir", "bloom": "understand"}],
    "plan": [{"week": 1, "topic": "Əsas anlayışlar və Om qanunu", "outcomes": ["N1"], "activity": "Laboratoriya işi № 1"},
             {"week": 2, "topic": "Kirxhof qanunları", "outcomes": ["N2"], "activity": "Seminar"},
             {"week": 3, "topic": "RC dövrələri və keçid prosesləri", "outcomes": ["N3"], "activity": "Laboratoriya işi № 2"},
             {"week": 4, "topic": "Sinusoidal cərəyan dövrələri", "outcomes": ["N1", "N2"], "activity": ""}],
    "assessment": [{"name": "Davamiyyət", "kind": "attendance", "weight": 10, "outcomes": []},
                   {"name": "Laboratoriya", "kind": "component", "weight": 40, "outcomes": ["N1", "N2", "N3"]},
                   {"name": "İmtahan", "kind": "exam", "weight": 50, "outcomes": ["N1", "N2", "N3"]}],
    "rules": {"attendance_limit": 25, "late_policy": "", "ai_policy": "allowed", "ai_note": ""},
    "prerequisites": [], "literature": [{"title": "Əliyev R. Elektrik dövrələrinin nəzəriyyəsi. Bakı: AzTU, 2020.", "kind": "main"},
                                        {"title": "Hayt W., Kemmerly J. Engineering Circuit Analysis. McGraw-Hill, 2018.", "kind": "extra"}]}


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


def publish_syllabus(cid: int = COURSE, data: dict | None = None) -> int:
    """A published syllabus version of the course, as the syllabus's own chain would leave it (its id)."""
    n = q("SELECT COALESCE(MAX(version), 0) + 1 n FROM syllabus_versions WHERE course_id=?", (cid,))[0]["n"]
    return run("INSERT INTO syllabus_versions(course_id, version, status, data, author_id, created_at, verify_code) "
               "VALUES(?,?,'published',?,?,?,?)", (cid, n, json.dumps(data or SYLLABUS, ensure_ascii=False),
                                                     q("SELECT teacher_id FROM courses WHERE id=?", (cid,))[0]["teacher_id"],
                                                     store.iso(store.now()), secrets.token_hex(6).upper()))


def unpublish_syllabi(cid: int):
    """Drop a course's syllabus versions (their guards lifted for the test, as sylhelp.tamper does)."""
    c = store.connect()
    try:
        guards = store.rows(c, "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name='syllabus_versions'")
        c.execute("BEGIN IMMEDIATE")
        for g in guards:
            c.execute(f'DROP TRIGGER "{g["name"]}"')
        c.execute("DELETE FROM syllabus_versions WHERE course_id=?", (cid,))
        for g in guards:
            c.execute(g["sql"])
        c.commit()
    finally:
        c.close()


def move(vid: int, *statuses: str):
    """A version along the chain (saved → submitted → approved → published …), as batch C's steps write it."""
    for s in statuses:
        run("UPDATE content_versions SET status=? WHERE id=?", (s, vid))


def keep(client, did: int, **more):
    """«Versiya saxla» of the working copy the caller sees now."""
    return client.post(f"/api/teaching-docs/{did}/versions", {"rev": client.get(f"/api/teaching-docs/{did}").json["rev"], **more})


def titled(client, did: int, body: dict):
    """«Titul vərəqi» saved over the one the caller sees now."""
    return client.put(f"/api/teaching-docs/{did}/meta", {"meta_rev": client.get(f"/api/teaching-docs/{did}").json["doc"]["meta_rev"], **body})


def login(app_db, role: str, username: str):
    """A session of one of the demo's other teachers (classfix's way: the demo login signs in one per role)."""
    from tests.integration import classfix
    return classfix.teacher(app_db, username) if role == "teacher" else classfix.student(app_db, username)


PIECE = re.compile(r"(?<=[.!?…])\s+|\n+")


def norm(text: str) -> str:
    """A material's text as a draft quotes it: plain, without hidden characters, one space between words."""
    from zeka.legacy import engine
    from zeka.modules.ai import service as ai
    return " ".join(ai.HIDDEN.sub("", engine.plain(text or "")).split())


def misquoted(sections: list[dict]) -> list[str]:
    """The pieces of the engine's and the model's text blocks that are not in the material section they cite, and every
    such block without a citation (C-11: each sentence is the material's, as written)."""
    bad = []
    for s in sections:
        for b in s["blocks"]:
            if b["origin"] not in ("material", "ai") or b["type"] == "gap":
                continue
            cite = b.get("cite") or {}
            got = q("SELECT text FROM chunks WHERE id=?", (cite.get("chunk_id") or 0,))
            if not got:
                bad.append(f"{b['id']}: no citation")
                continue
            src = norm(got[0]["text"])
            if b["type"] == "text":
                bad += [p for p in PIECE.split(b["text"]) if p.strip() and norm(p) not in src]
    return bad


def material(cid: int, title: str, text: str, uid: int, filename: str = "test.md", doc_id: int | None = None) -> int:
    """A material written behind the API (the FAQ is qa's, a document's own is batch C's)."""
    c = store.connect()
    try:
        mid = store.add_material(c, cid, title, filename, text, uid)["id"]
        if doc_id:
            c.execute("UPDATE materials SET doc_id=? WHERE id=?", (doc_id, mid))
        c.commit()
        return mid
    finally:
        c.close()


def drop_material(mid: int):
    c = store.connect()
    try:
        store.delete_material(c, mid)
        c.commit()
    finally:
        c.close()


def chunks_of(mid: int) -> list[int]:
    return [r["id"] for r in q("SELECT id FROM chunks WHERE material_id=? ORDER BY id", (mid,))]
