"""SQL of the teaching documents (Task 53). Every list selects named columns, never a document's text (SA-C34)."""
from __future__ import annotations

from ...legacy.store import row, rows

DOC_COLS = ("d.id, d.course_id, d.kind, d.title, d.weeks, d.lab_no, d.created_by, d.authors, d.reviewers, d.city, d.year, "
            "d.syllabus_version_id, d.rev, d.work_by, d.work_at, d.llm, d.assisted, d.material_id, d.copied_from, d.created_at")
VERSION_COLS = ("v.id, v.doc_id, v.version, v.status, v.reason, v.llm, v.assisted, v.digest, v.author_id, v.created_at, v.decided_by, "
                "v.decided_at, v.note, v.protocol_no, v.protocol_date")
REVIEWED_STATUSES = ("submitted", "approved", "returned", "published", "retracted", "withdrawn")   # what a department head reads (SA-C04)
REVIEWED = "(" + ",".join(f"'{x}'" for x in REVIEWED_STATUSES) + ")"


def lock(c):
    """The write lock before the state a write depends on is read (classwork's repo.lock): an autosave, a version and a
    delete then see the same row in every worker."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")


# ---------------------------------------------------------------- courses and people
def course(c, cid: int):
    return row(c, "SELECT id, code, name, teacher_id, department_id, term_id FROM courses WHERE id = ?", (cid,))


def taught_courses(c, uid: int) -> list[dict]:
    return rows(c, "SELECT id, code, name, teacher_id, term_id FROM courses WHERE id IN (SELECT id FROM courses WHERE teacher_id = ? "
                   "UNION SELECT course_id FROM teaching_units WHERE teacher_id = ? AND active = 1) ORDER BY code, id", (uid, uid))


def course_teachers(c, cid: int) -> list[dict]:
    """The course's head and its active units' teachers: who a title page may name as an author (SA-C08)."""
    return rows(c, "SELECT id, full_name FROM users WHERE id IN (SELECT teacher_id FROM courses WHERE id = ? UNION "
                   "SELECT teacher_id FROM teaching_units WHERE course_id = ? AND active = 1 AND teacher_id IS NOT NULL) ORDER BY full_name",
                (cid, cid))


def names(c, ids: list[int]) -> dict[int, str]:
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    return {r["id"]: r["full_name"] for r in rows(c, f"SELECT id, full_name FROM users WHERE id IN ({marks})", ids)}  # nosec B608: marks only


# ---------------------------------------------------------------- documents
def doc(c, did: int):
    return row(c, f"SELECT {DOC_COLS}, d.work FROM content_docs d WHERE d.id = ?", (did,))  # nosec B608: constant columns


def doc_head(c, did: int):
    """A document without its working copy: what a reach check and a list need."""
    return row(c, f"SELECT {DOC_COLS} FROM content_docs d WHERE d.id = ?", (did,))  # nosec B608


def course_docs(c, cid: int, reviewed_only: bool) -> list[dict]:
    """A course's documents with their newest version's status, never a text; a department head's list holds only those
    with a submitted or later version (SA-C04)."""
    extra = f" AND EXISTS (SELECT 1 FROM content_versions x WHERE x.doc_id = d.id AND x.status IN {REVIEWED})" if reviewed_only else ""
    return rows(c, f"SELECT {DOC_COLS}, (SELECT v.status FROM content_versions v WHERE v.doc_id = d.id AND v.status <> 'saved' "  # nosec B608
                   "ORDER BY v.version DESC LIMIT 1) AS status, (SELECT COUNT(*) FROM content_notes n WHERE n.doc_id = d.id AND "
                   f"n.resolved_at IS NULL) AS open_notes FROM content_docs d WHERE d.course_id = ?{extra} ORDER BY d.id DESC", (cid,))


def doc_counts(c, cids: list[int]) -> dict[int, dict]:
    """Per course: its documents and how many of them a version published (a fixed number of queries)."""
    if not cids:
        return {}
    marks = ",".join("?" * len(cids))
    return {r["course_id"]: r for r in rows(
        c, f"SELECT d.course_id, COUNT(*) AS docs, SUM(EXISTS (SELECT 1 FROM content_versions v WHERE v.doc_id = d.id AND "  # nosec B608
           f"v.status = 'published')) AS published FROM content_docs d WHERE d.course_id IN ({marks}) GROUP BY d.course_id", cids)}


def count_docs(c, cid: int) -> int:
    return row(c, "SELECT COUNT(*) n FROM content_docs WHERE course_id = ?", (cid,))["n"]


def add_doc(c, cid: int, kind: str, title: str, weeks: str, lab_no, uid: int, authors: str, svid: int, work: str, at: str) -> int:
    return c.execute("INSERT INTO content_docs(course_id, kind, title, weeks, lab_no, created_by, authors, syllabus_version_id, work, rev, "
                     "work_by, work_at, created_at) VALUES(?,?,?,?,?,?,?,?,?,1,?,?,?)",
                     (cid, kind, title, weeks, lab_no, uid, authors, svid, work, uid, at, at)).lastrowid


def write_work(c, did: int, rev: int, work: str, uid: int, at: str) -> bool:
    """The working copy, only over the revision the client edited (an older one: nothing is written, 409)."""
    return c.execute("UPDATE content_docs SET work = ?, rev = rev + 1, work_by = ?, work_at = ? WHERE id = ? AND rev = ?",
                     (work, uid, at, did, rev)).rowcount == 1


def write_meta(c, did: int, meta: dict, authors: str, reviewers: str):
    c.execute("UPDATE content_docs SET title = ?, authors = ?, reviewers = ?, city = ?, year = ? WHERE id = ?",
              (meta["title"], authors, reviewers, meta["city"] or None, meta["year"], did))


def submitted_ever(c, did: int) -> bool:
    return row(c, "SELECT 1 FROM content_versions WHERE doc_id = ? AND status <> 'saved' LIMIT 1", (did,)) is not None


def delete_doc(c, did: int):
    """A document never submitted: its versions (all saved), figure links and notes, then itself."""
    for t in ("content_versions", "content_figures", "content_notes", "content_links"):
        c.execute(f"DELETE FROM {t} WHERE doc_id = ?", (did,))  # nosec B608: the tables above
    c.execute("DELETE FROM content_docs WHERE id = ?", (did,))


# ---------------------------------------------------------------- versions
def versions(c, did: int, reviewed_only: bool) -> list[dict]:
    extra = f" AND v.status IN {REVIEWED}" if reviewed_only else ""
    return rows(c, f"SELECT {VERSION_COLS} FROM content_versions v WHERE v.doc_id = ?{extra} ORDER BY v.version DESC", (did,))  # nosec B608


def version(c, did: int, vid: int):
    return row(c, f"SELECT {VERSION_COLS}, v.data, v.meta FROM content_versions v WHERE v.id = ? AND v.doc_id = ?", (vid, did))  # nosec B608


def newest(c, did: int):
    return row(c, f"SELECT {VERSION_COLS} FROM content_versions v WHERE v.doc_id = ? ORDER BY v.version DESC LIMIT 1", (did,))  # nosec B608


def count_versions(c, did: int, reason: str) -> int:
    return row(c, "SELECT COUNT(*) n FROM content_versions WHERE doc_id = ? AND reason = ? AND status = 'saved'", (did, reason))["n"]


def add_version(c, did: int, reason: str, data: str, meta: str, llm: int, assisted: int, digest: str, uid: int, at: str,
                status: str = "saved") -> int:
    return c.execute("INSERT INTO content_versions(doc_id, version, status, reason, data, meta, llm, assisted, digest, author_id, created_at) "
                     "VALUES(?, (SELECT COALESCE(MAX(version), 0) + 1 FROM content_versions WHERE doc_id = ?), ?,?,?,?,?,?,?,?,?)",
                     (did, did, status, reason, data, meta, llm, assisted, digest, uid, at)).lastrowid


def prune_auto(c, did: int, keep: int) -> int:
    """F16: an automatic version older than the newest ``keep`` automatic ones goes; one saved by hand, submitted or
    decided on never does."""
    return c.execute("DELETE FROM content_versions WHERE doc_id = ? AND reason = 'auto' AND status = 'saved' AND id NOT IN "
                     "(SELECT id FROM content_versions WHERE doc_id = ? AND reason = 'auto' AND status = 'saved' ORDER BY version DESC LIMIT ?)",
                     (did, did, keep)).rowcount


def published_data(c, did: int):
    return row(c, "SELECT id, data FROM content_versions WHERE doc_id = ? AND status = 'published' ORDER BY version DESC LIMIT 1", (did,))


# ---------------------------------------------------------------- figures (SA-C15, SA-C16)
def content_file(c, fid: int):
    return row(c, "SELECT id, owner_id, filename, path, mime, size FROM files WHERE id = ? AND purpose = 'content'", (fid,))


def usable_files(c, did: int, uid: int, ids: list[int]) -> set[int]:
    """Of ``ids``: the content files the caller uploaded or the document already holds (SA-C15)."""
    if not ids:
        return set()
    marks = ",".join("?" * len(ids))
    return {r["id"] for r in rows(c, f"SELECT f.id FROM files f WHERE f.id IN ({marks}) AND f.purpose = 'content' AND (f.owner_id = ? "  # nosec B608
                                     "OR EXISTS (SELECT 1 FROM content_figures x WHERE x.file_id = f.id AND x.doc_id = ?))", [*ids, uid, did])}


def figure_files(c, did: int) -> set[int]:
    return {r["file_id"] for r in rows(c, "SELECT file_id FROM content_figures WHERE doc_id = ?", (did,))}


def bind_figures(c, did: int, ids: list[int], uid: int, at: str):
    c.executemany("INSERT OR IGNORE INTO content_figures(doc_id, file_id, added_by, added_at) VALUES(?,?,?,?)", [(did, f, uid, at) for f in ids])


def confirm_figures(c, did: int, ids: list[int], uid: int, at: str):
    """Who confirmed the permission of a third party's figure, the first time (D-24)."""
    c.executemany("UPDATE content_figures SET confirmed_by = ?, confirmed_at = ? WHERE doc_id = ? AND file_id = ? AND confirmed_by IS NULL",
                  [(uid, at, did, f) for f in ids])


def figure_docs(c, fid: int) -> list[dict]:
    return rows(c, "SELECT d.id, d.course_id, d.created_by FROM content_figures x JOIN content_docs d ON d.id = x.doc_id WHERE x.file_id = ?", (fid,))


def reviewed(c, did: int) -> bool:
    return row(c, f"SELECT 1 FROM content_versions WHERE doc_id = ? AND status IN {REVIEWED} LIMIT 1", (did,)) is not None  # nosec B608


# a figure block in a version's canonical JSON (sorted keys, no spaces): "file_id":N, then "id": never inside a string,
# where a quote is escaped
def reviewed_holds(c, did: int, fid: int) -> bool:
    """A version a department head reads holds the figure."""
    return row(c, f"SELECT 1 FROM content_versions WHERE doc_id = ? AND status IN {REVIEWED} AND instr(data, ?) > 0 LIMIT 1",  # nosec B608
               (did, f'"file_id":{fid},')) is not None


def published_holds(c, did: int, fid: int) -> bool:
    return row(c, "SELECT 1 FROM content_versions WHERE id = (SELECT id FROM content_versions WHERE doc_id = ? AND status = 'published' "
                  "ORDER BY version DESC LIMIT 1) AND instr(data, ?) > 0", (did, f'"file_id":{fid},')) is not None


def orphan_files(c, before: str, limit: int) -> list[dict]:
    return rows(c, "SELECT id, path FROM files f WHERE purpose = 'content' AND created_at < ? "
                   "AND NOT EXISTS (SELECT 1 FROM content_figures x WHERE x.file_id = f.id) LIMIT ?", (before, limit))


def drop_file(c, fid: int):
    c.execute("DELETE FROM files WHERE id = ?", (fid,))


def path_used(c, path: str) -> bool:
    return row(c, "SELECT 1 FROM files WHERE path = ? LIMIT 1", (path,)) is not None

