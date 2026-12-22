"""SQL of the teaching documents (Task 53). Every list selects named columns, never a document's text (SA-C34)."""
from __future__ import annotations

from contextlib import contextmanager

from ...legacy import store
from ...legacy.store import row, rows

DOC_COLS = ("d.id, d.course_id, d.kind, d.title, d.weeks, d.lab_no, d.created_by, d.authors, d.reviewers, d.city, d.year, "
            "d.syllabus_version_id, d.rev, d.work_by, d.work_at, d.llm, d.assisted, d.material_id, d.copied_from, d.created_at")
VERSION_COLS = ("v.id, v.doc_id, v.version, v.status, v.reason, v.llm, v.assisted, v.digest, v.author_id, v.created_at, v.decided_by, "
                "v.decided_at, v.note, v.protocol_no, v.protocol_date")
REVIEWED_STATUSES = ("submitted", "approved", "returned", "published", "retracted", "withdrawn")   # what a department head reads (SA-C04)
REVIEWED = "(" + ",".join(f"'{x}'" for x in REVIEWED_STATUSES) + ")"
# a document's state in every answer: its newest version past saved (None: never submitted)
STATUS = "(SELECT v.status FROM content_versions v WHERE v.doc_id = d.id AND v.status <> 'saved' ORDER BY v.version DESC LIMIT 1) AS status"
# ... and that version's title page: what a department head sees of the document (SA-C04)
SEEN = "(SELECT v.meta FROM content_versions v WHERE v.doc_id = d.id AND v.status <> 'saved' ORDER BY v.version DESC LIMIT 1) AS seen_meta"
# A document's live version: the newest of its published and retracted ones, when it is published. An older published one
# stays in the history (a status moves only along the chain) but is no longer what students read; a retraction ends both.
LIVE = ("(SELECT x.id FROM content_versions x WHERE x.doc_id = {d} AND x.status IN ('published', 'retracted') "
        "ORDER BY x.version DESC LIMIT 1)")
IS_LIVE = f"EXISTS (SELECT 1 FROM content_versions v WHERE v.id = {LIVE.format(d='d.id')} AND v.status = 'published')"


@contextmanager
def own():
    """A kept connection of its own in one IMMEDIATE transaction, committed at once (ai.repo.own's way): the claim of a
    document's model call stands across the workers before the call, and the request itself stays a reader while it
    waits on the network (SA-C30)."""
    k = store.take()
    try:
        k.execute("BEGIN IMMEDIATE")
        yield k
        k.commit()
    except BaseException:
        k.rollback()
        raise
    finally:
        store.give(k)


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
    return row(c, f"SELECT {DOC_COLS}, {STATUS}, {SEEN}, d.work FROM content_docs d WHERE d.id = ?", (did,))  # nosec B608: constant columns


def doc_head(c, did: int):
    """A document without its working copy: what a reach check and a list need."""
    return row(c, f"SELECT {DOC_COLS}, {STATUS}, {SEEN} FROM content_docs d WHERE d.id = ?", (did,))  # nosec B608


def course_docs(c, cid: int, reviewed_only: bool) -> list[dict]:
    """A course's documents with their newest version's status, never a text; a department head's list holds only those
    with a submitted or later version (SA-C04)."""
    extra = f" AND EXISTS (SELECT 1 FROM content_versions x WHERE x.doc_id = d.id AND x.status IN {REVIEWED})" if reviewed_only else ""
    return rows(c, f"SELECT {DOC_COLS}, {STATUS}{', ' + SEEN if reviewed_only else ''}, (SELECT COUNT(*) FROM content_notes n WHERE n.doc_id = d.id AND "  # nosec B608
                   f"n.resolved_at IS NULL) AS open_notes FROM content_docs d WHERE d.course_id = ?{extra} ORDER BY d.id DESC", (cid,))


def reviewed_courses(c, scope: dict) -> list[dict]:
    """The courses of a department head's scope with a document they may read (SA-C04), and the counts of the course cards."""
    cond, args = _scope_sql(scope)
    return rows(c, "SELECT co.id, co.code, co.name, COUNT(*) AS docs, "  # nosec B608
                   f"SUM({IS_LIVE}) AS published FROM content_docs d JOIN courses co ON co.id = d.course_id "
                   f"LEFT JOIN departments dp ON dp.id = co.department_id WHERE {cond} AND EXISTS (SELECT 1 FROM content_versions x "
                   f"WHERE x.doc_id = d.id AND x.status IN {REVIEWED}) GROUP BY co.id ORDER BY co.name, co.id", args)


def doc_counts(c, cids: list[int]) -> dict[int, dict]:
    """Per course: its documents and how many of them are published now (a fixed number of queries)."""
    if not cids:
        return {}
    marks = ",".join("?" * len(cids))
    return {r["course_id"]: r for r in rows(
        c, f"SELECT d.course_id, COUNT(*) AS docs, "  # nosec B608
           f"SUM({IS_LIVE}) AS published FROM content_docs d WHERE d.course_id IN ({marks}) GROUP BY d.course_id", cids)}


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


def set_syllabus(c, did: int, svid: int):
    c.execute("UPDATE content_docs SET syllabus_version_id = ? WHERE id = ?", (svid, did))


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
    """F16: a version the server made (an autosave's, the one kept before a draft or a restore) older than the newest
    ``keep`` of them goes; one saved by hand, submitted or decided on never does."""
    made = "reason IN ('auto', 'generate', 'restore') AND status = 'saved'"
    return c.execute(f"DELETE FROM content_versions WHERE doc_id = ? AND {made} AND id NOT IN "  # nosec B608: constant
                     f"(SELECT id FROM content_versions WHERE doc_id = ? AND {made} ORDER BY version DESC LIMIT ?)",
                     (did, did, keep)).rowcount


def live(c, did: int):
    """The document's live (published) version with its text and title page, None when nothing is published now."""
    return row(c, f"SELECT {VERSION_COLS}, v.data, v.meta FROM content_versions v WHERE v.id = {LIVE.format(d='?')} "  # nosec B608: constant
                  "AND v.status = 'published'", (did,))


def live_head(c, did: int):
    """The live version without its text: its id, number and title page (a list, a link's check)."""
    return row(c, f"SELECT {VERSION_COLS}, v.meta FROM content_versions v WHERE v.id = {LIVE.format(d='?')} "  # nosec B608: constant
                  "AND v.status = 'published'", (did,))


def published_texts(c, limit: int) -> list[dict]:
    """SA-C12: each document's live version and its material's text, for the hourly comparison (content.clean)."""
    return rows(c, f"SELECT d.id doc_id, d.course_id, v.id version_id, v.version, v.data, v.meta, m.text FROM content_docs d "  # nosec B608
                   f"JOIN content_versions v ON v.id = {LIVE.format(d='d.id')} AND v.status = 'published' "
                   "JOIN materials m ON m.id = d.material_id WHERE d.material_id IS NOT NULL ORDER BY d.id LIMIT ?", (limit,))


def admins(c) -> list[int]:
    return [r["id"] for r in rows(c, "SELECT id FROM users WHERE role = 'admin' AND status = 'active'")]


def first_time(c, kind: str, oid: int, mark: str, day: str) -> bool:
    """True the first time this mark is seen (reminders_sent: one alert, whichever worker or job sees it)."""
    return c.execute("INSERT OR IGNORE INTO reminders_sent(kind, obj_id, threshold, sent_at) VALUES(?,?,?,?)", (kind, oid, mark, day)).rowcount == 1


def published_data(c, did: int):
    return row(c, f"SELECT id, data FROM content_versions WHERE id = {LIVE.format(d='?')} AND status = 'published'", (did,))  # nosec B608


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
    """The document's live version holds the figure (SA-C16: what a student reads; nothing after a retraction)."""
    return row(c, f"SELECT 1 FROM content_versions WHERE id = {LIVE.format(d='?')} AND status = 'published' "  # nosec B608: constant
                  "AND instr(data, ?) > 0", (did, f'"file_id":{fid},')) is not None


def orphan_files(c, before: str, limit: int) -> list[dict]:
    return rows(c, "SELECT id, path FROM files f WHERE purpose = 'content' AND created_at < ? "
                   "AND NOT EXISTS (SELECT 1 FROM content_figures x WHERE x.file_id = f.id) LIMIT ?", (before, limit))


def drop_file(c, fid: int):
    c.execute("DELETE FROM files WHERE id = ?", (fid,))


def path_used(c, path: str) -> bool:
    return row(c, "SELECT 1 FROM files WHERE path = ? LIMIT 1", (path,)) is not None



# ---------------------------------------------------------------- the source set (batch B: D-8, F6, SA-C29)
_SOURCE = ("m.course_id = ? AND m.doc_id IS NULL AND m.filename <> ? "
           "AND NOT EXISTS (SELECT 1 FROM materials n WHERE n.replaces_id = m.id)")
CHUNK_COLS = "ch.id, ch.material_id, ch.course_id, ch.heading, ch.section, ch.page, ch.anchor, ch.text, m.title AS material"


def source_materials(c, cid: int, faq: str) -> set[int]:
    """The course's materials a document is drafted from: current (no newer version), uploaded (not a document's own)
    and not the FAQ (its sections are students' questions)."""
    return {r["id"] for r in rows(c, f"SELECT m.id FROM materials m WHERE {_SOURCE}", (cid, faq))}  # nosec B608: constant


def source_chunk(c, cid: int, chunk_id: int, faq: str):
    """One section of the source set, read again at every use (SA-C29); None for any other."""
    return row(c, f"SELECT {CHUNK_COLS} FROM chunks ch JOIN materials m ON m.id = ch.material_id WHERE ch.id = ? AND {_SOURCE}",  # nosec B608
               (chunk_id, cid, faq))


def source_chunks(c, cid: int, faq: str) -> list[dict]:
    """Every section of the source set, in the materials' order (a section's heading decides the safety, equipment and
    procedure sections, SA-C14)."""
    return rows(c, f"SELECT {CHUNK_COLS} FROM materials m JOIN chunks ch ON ch.material_id = m.id WHERE {_SOURCE} "  # nosec B608
                   "ORDER BY m.id, ch.seq, ch.id", (cid, faq))


def enrolled_people(c, cid: int) -> list[dict]:
    """The full names and student numbers of the course's students (SA-C27): a passage naming one never reaches a model."""
    return rows(c, "SELECT u.full_name, u.student_no FROM enrollments e JOIN users u ON u.id = e.user_id WHERE e.course_id = ?", (cid,))


def mark_drafted(c, did: int, llm: bool):
    """Once the engine or a model wrote a block, the document says so for good (the print's disclosure, F17)."""
    c.execute("UPDATE content_docs SET assisted = 1, llm = MAX(llm, ?) WHERE id = ?", (int(llm), did))


def claim_assist(c, did: int, until: str, at: str) -> bool:
    """The document's one open model call (SA-C30): taken only when none is open or the last one ran out."""
    return c.execute("UPDATE content_docs SET assist_until = ? WHERE id = ? AND (assist_until IS NULL OR assist_until < ?)",
                     (until, did, at)).rowcount == 1


def release_assist(c, did: int):
    c.execute("UPDATE content_docs SET assist_until = NULL WHERE id = ?", (did,))


def acked(c, uid: int, did: int) -> bool:
    """The teacher confirmed sending this document's material to the external model (SA-C31, audit content_ai_ack)."""
    return row(c, "SELECT 1 FROM audit WHERE action = 'content_ai_ack' AND +user_id = ? AND +entity = 'content_doc' AND detail = ? LIMIT 1",
               (uid, f"#{did}")) is not None     # the unary + keeps SQLite on the rare action's index, not every document's rows


# ---------------------------------------------------------------- the chain (batch C: C-20, C-22)
def set_status(c, vid: int, old: str, new: str, **once) -> bool:
    """A version's step, only from the status the caller read (a second click or a lost race changes nothing); ``once``:
    the columns a step writes the first time (decided_by, decided_at, note, protocol_no, protocol_date: 0530 keeps them)."""
    cols = "".join(f", {k} = COALESCE({k}, ?)" for k in once)
    return c.execute(f"UPDATE content_versions SET status = ?{cols} WHERE id = ? AND status = ?",  # nosec B608: the column names are the caller's constants
                     (new, *once.values(), vid, old)).rowcount == 1


def add_step(c, vid: int, action: str, uid: int, at: str, note: str | None = None):
    c.execute("INSERT INTO content_steps(version_id, action, user_id, at, note) VALUES(?,?,?,?,?)", (vid, action, uid, at, note or None))


def steps(c, vid: int) -> list[dict]:
    return rows(c, "SELECT s.action, s.at, s.note, u.full_name who FROM content_steps s LEFT JOIN users u ON u.id = s.user_id "
                   "WHERE s.version_id = ? ORDER BY s.id", (vid,))


def waiting(c, did: int, keep: int) -> list[int]:
    """The document's submitted or approved versions other than ``keep``: a newer submission withdraws them (S1's rule)."""
    return [r["id"] for r in rows(c, "SELECT id FROM content_versions WHERE doc_id = ? AND id <> ? AND status IN ('submitted', 'approved')",
                                  (did, keep))]


def newer_decided(c, did: int, version: int) -> bool:
    """A version after this one went past saved: this one is no longer the one a step acts on."""
    return row(c, "SELECT 1 FROM content_versions WHERE doc_id = ? AND version > ? AND status <> 'saved' LIMIT 1", (did, version)) is not None


def set_material(c, did: int, mid: int | None):
    c.execute("UPDATE content_docs SET material_id = ? WHERE id = ?", (mid, did))


def material_of(c, did: int) -> int | None:
    r = row(c, "SELECT material_id FROM content_docs WHERE id = ?", (did,))
    return r["material_id"] if r else None


def linked(c, did: int, kind: str) -> list[int]:
    return [r["ref_id"] for r in rows(c, "SELECT DISTINCT ref_id FROM content_links WHERE doc_id = ? AND kind = ? ORDER BY ref_id", (did, kind))]


def students(c, cid: int, today: str) -> list[int]:
    """The course's students now: an enrolment not ended before today and an active account (who reads a publication)."""
    return [r["user_id"] for r in rows(c, "SELECT e.user_id FROM enrollments e JOIN users u ON u.id = e.user_id WHERE e.course_id = ? "
                                          "AND (e.end_date IS NULL OR e.end_date >= ?) AND u.status = 'active'", (cid, today))]


def unit_teachers(c, cid: int) -> list[int]:
    return [r["teacher_id"] for r in rows(c, "SELECT DISTINCT teacher_id FROM teaching_units WHERE course_id = ? AND active = 1 "
                                             "AND teacher_id IS NOT NULL", (cid,))]


def told(c, uids: list[int], link: str, since: str) -> bool:
    """One of these students was told of the document's publication since then (SA-C37: at most once a day)."""
    if not uids:
        return False
    marks = ",".join("?" * len(uids))
    return row(c, f"SELECT 1 FROM notifications WHERE user_id IN ({marks}) AND kind = 'content' AND link = ? AND created_at >= ? LIMIT 1",  # nosec B608
               [*uids, link, since]) is not None


def unread_notice(c, uid: int, link: str) -> bool:
    return row(c, "SELECT 1 FROM notifications WHERE user_id = ? AND read_at IS NULL AND kind = 'content' AND link = ? LIMIT 1",
               (uid, link)) is not None


# ---------------------------------------------------------------- review notes and the queue (C-21)
NOTE_COLS = ("n.id, n.version_id, v.version, n.section, n.text, n.created_at, n.resolved_at, a.full_name author, r.full_name resolver")


def notes(c, did: int) -> list[dict]:
    return rows(c, f"SELECT {NOTE_COLS} FROM content_notes n JOIN content_versions v ON v.id = n.version_id "  # nosec B608: constant
                   "LEFT JOIN users a ON a.id = n.author_id LEFT JOIN users r ON r.id = n.resolved_by WHERE n.doc_id = ? "
                   "ORDER BY n.resolved_at IS NOT NULL, n.id DESC", (did,))


def note(c, did: int, nid: int):
    return row(c, "SELECT id, author_id, resolved_at FROM content_notes WHERE id = ? AND doc_id = ?", (nid, did))


def add_note(c, did: int, vid: int, section: str, text: str, uid: int, at: str) -> int:
    return c.execute("INSERT INTO content_notes(doc_id, version_id, section, text, author_id, created_at) VALUES(?,?,?,?,?,?)",
                     (did, vid, section, text, uid, at)).lastrowid


def resolve_note(c, did: int, nid: int, uid: int, at: str) -> bool:
    return c.execute("UPDATE content_notes SET resolved_by = ?, resolved_at = ? WHERE id = ? AND doc_id = ? AND resolved_at IS NULL",
                     (uid, at, nid, did)).rowcount == 1


def open_notes(c, did: int) -> int:
    return row(c, "SELECT COUNT(*) n FROM content_notes WHERE doc_id = ? AND resolved_at IS NULL", (did,))["n"]


def _scope_sql(scope: dict) -> tuple[str, list]:
    """A role's scope ({all, faculties, departments, courses}) as a condition on ``co`` and ``dp`` (SA-C44: in SQL)."""
    if scope.get("all"):
        return "1", []
    parts, args = [], []
    for col, key in (("co.department_id", "departments"), ("dp.faculty_id", "faculties"), ("co.id", "courses")):
        ids = sorted(scope.get(key) or ())
        if ids:
            parts.append(f"{col} IN ({','.join('?' * len(ids))})")
            args += ids
    return ("(" + " OR ".join(parts) + ")") if parts else "0", args


def queue(c, scope: dict, offset: int, limit: int) -> tuple[int, list[dict]]:
    """The submitted versions of the documents in a department head's scope, oldest first, a page at a time: two queries
    whatever the page's length (the count, then the page with its course, document, title page, submitter, the previous
    decided version and the open notes)."""
    cond, args = _scope_sql(scope)
    frm = ("FROM content_versions v JOIN content_docs d ON d.id = v.doc_id JOIN courses co ON co.id = d.course_id "
           "LEFT JOIN departments dp ON dp.id = co.department_id")
    where = f"WHERE v.status = 'submitted' AND {cond}"
    total = row(c, f"SELECT COUNT(*) n {frm} {where}", args)["n"]  # nosec B608: constant parts and marks
    page = rows(c, f"SELECT v.id version_id, v.version, v.created_at submitted_at, v.meta, d.id doc_id, d.title, d.kind, d.course_id, "  # nosec B608
                   "co.code, co.name course, u.full_name submitted_by, (SELECT p.id FROM content_versions p WHERE p.doc_id = d.id AND "
                   "p.version < v.version AND p.status IN ('returned', 'withdrawn', 'published', 'retracted') ORDER BY p.version DESC LIMIT 1) "
                   "previous_id, (SELECT COUNT(*) FROM content_notes n WHERE n.doc_id = d.id AND n.resolved_at IS NULL) open_notes "
                   f"{frm} LEFT JOIN users u ON u.id = v.author_id {where} ORDER BY v.created_at, v.id LIMIT ? OFFSET ?", [*args, limit, offset])
    return total, page


# ---------------------------------------------------------------- links (C-26, C-27)
def add_link(c, did: int, vid: int, kind: str, ref: int, uid: int, at: str):
    c.execute("INSERT INTO content_links(doc_id, version_id, kind, ref_id, created_by, at) VALUES(?,?,?,?,?,?)", (did, vid, kind, ref, uid, at))


def doc_of_assignment(c, aid: int) -> int | None:
    """The newest document a lab assignment was linked to."""
    r = row(c, "SELECT doc_id FROM content_links WHERE kind = 'assignment' AND ref_id = ? ORDER BY id DESC LIMIT 1", (aid,))
    return r["doc_id"] if r else None


# ---------------------------------------------------------------- copying an earlier document (C-28)
def copy_sources(c, uid: int, code: str, cid: int) -> list[dict]:
    """The caller's own documents of the same course code in its other offerings (SA-C09: never another person's)."""
    return rows(c, "SELECT d.id, d.kind, d.title, d.weeks, d.lab_no, d.course_id, d.created_at, co.code, t.name term FROM content_docs d "
                   "JOIN courses co ON co.id = d.course_id LEFT JOIN academic_terms t ON t.id = co.term_id "
                   "WHERE d.created_by = ? AND co.code = ? AND d.course_id <> ? ORDER BY d.id DESC LIMIT 200", (uid, code, cid))


def copy_doc(c, did: int):
    """A document to copy with its text: its live version's, else its working copy."""
    return row(c, f"SELECT {DOC_COLS}, COALESCE((SELECT v.data FROM content_versions v WHERE v.id = {LIVE.format(d='d.id')} "  # nosec B608
                  "AND v.status = 'published'), d.work) text FROM content_docs d WHERE d.id = ?", (did,))


def add_copy(c, cid: int, src: dict, title: str, weeks: str, lab_no, uid: int, authors: str, svid: int, work: str, at: str) -> int:
    return c.execute("INSERT INTO content_docs(course_id, kind, title, weeks, lab_no, created_by, authors, reviewers, city, year, syllabus_version_id, "
                     "work, rev, work_by, work_at, llm, assisted, copied_from, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?,?,?,?)",
                     (cid, src["kind"], title, weeks, lab_no, uid, authors, src["reviewers"], src["city"], src["year"], svid, work, uid, at,
                      src["llm"], src["assisted"], src["id"], at)).lastrowid


def copy_figures(c, src: int, did: int, ids: list[int], uid: int, at: str):
    """SA-C09: the copy holds the same figure rows of the source document only (never a file the source does not hold)."""
    if ids:
        marks = ",".join("?" * len(ids))
        c.execute(f"INSERT OR IGNORE INTO content_figures(doc_id, file_id, added_by, added_at, confirmed_by, confirmed_at) "  # nosec B608: marks only
                  f"SELECT ?, file_id, ?, ?, confirmed_by, confirmed_at FROM content_figures WHERE doc_id = ? AND file_id IN ({marks})",
                  (did, uid, at, src, *ids))


# ---------------------------------------------------------------- warnings and the print (C-25, C-29)
def alive(c, cid: int, ids: list[int], faq: str) -> set[int]:
    """Of the cited passages, those still in the course's source set (their material current and uploaded)."""
    if not ids:
        return set()
    marks = ",".join("?" * len(ids))
    return {r["id"] for r in rows(c, f"SELECT ch.id FROM chunks ch JOIN materials m ON m.id = ch.material_id WHERE ch.id IN ({marks}) "  # nosec B608
                                     f"AND {_SOURCE}", [*ids, cid, faq])}


def source_changed(c, cid: int, faq: str) -> set[int]:
    """The course's documents whose working copy cites a passage no longer in its source set (C-29's «source» and
    «copied» warnings, as the course page's mark)."""
    return {r["id"] for r in rows(c, "SELECT DISTINCT d.id FROM content_docs d, json_tree(d.work, '$.sections') j WHERE d.course_id = ? "  # nosec B608
                                     "AND j.key = 'chunk_id' AND NOT EXISTS (SELECT 1 FROM chunks ch JOIN materials m ON m.id = ch.material_id "
                                     f"WHERE ch.id = j.atom AND {_SOURCE})", (cid, cid, faq))}


def print_head(c, cid: int) -> dict:
    return row(c, "SELECT f.name faculty, dp.name department, t.name term FROM courses co LEFT JOIN departments dp ON dp.id = co.department_id "
                  "LEFT JOIN faculties f ON f.id = dp.faculty_id LEFT JOIN academic_terms t ON t.id = co.term_id WHERE co.id = ?", (cid,)) or {}
