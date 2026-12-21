"""SQL of messaging (Task 52). Every read of a conversation's messages names the conversation (``conversation_id = ?``):
an id never reaches another conversation's rows (MSA-01). No query walks a table: the lists, the badge and the search go
through the indexes of 0520."""
from __future__ import annotations

from ...legacy.store import row, rows


def lock(c):
    """The write lock before the state a write checks is read (MSA-06), as classwork's and the exam's repo.lock."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")


def _marks(ids: list[int], prefix: str) -> tuple[str, dict]:
    return ",".join(f":{prefix}{i}" for i in range(len(ids))), {f"{prefix}{i}": v for i, v in enumerate(ids)}


# ---------------------------------------------------------------- people
def person(c, uid: int):
    return row(c, "SELECT id, full_name, role, status, department_id FROM users WHERE id = ?", (uid,))


def grants(c, uid: int) -> list[dict]:
    return rows(c, "SELECT role, scope_type, scope_id FROM role_grants WHERE user_id = ?", (uid,))


def faculty_of(c, department_id: int | None) -> int | None:
    r = row(c, "SELECT faculty_id FROM departments WHERE id = ?", (department_id,)) if department_id else None
    return r["faculty_id"] if r else None


def departments(c) -> list[dict]:
    """Every department with its faculty: a university has some dozens."""
    return rows(c, "SELECT id, faculty_id FROM departments")


def taught(c, uid: int) -> set[int]:
    """The active courses a person teaches: as the course's teacher or the teacher of one of its active units."""
    return {r["id"] for r in rows(c, "SELECT id FROM courses WHERE teacher_id = ? AND active = 1 UNION SELECT u.course_id FROM "
                                     "teaching_units u JOIN courses co ON co.id = u.course_id WHERE u.teacher_id = ? AND u.active = 1 "
                                     "AND co.active = 1", (uid, uid))}


def staff(c) -> list[dict]:
    """The active accounts that may be staff in a conversation: a teacher, a department head or a dean's office by their
    primary role or a grant (the role index, then the grants of those roles)."""
    return rows(c, "SELECT id, full_name, role, department_id FROM users WHERE role IN ('teacher', 'dept_head', 'office') "
                   "AND status = 'active' UNION SELECT u.id, u.full_name, u.role, u.department_id FROM role_grants g "
                   "JOIN users u ON u.id = g.user_id WHERE g.role IN ('teacher', 'dept_head', 'office') AND u.status = 'active'")


def staff_grants(c) -> list[dict]:
    return rows(c, "SELECT user_id, role, scope_type, scope_id FROM role_grants WHERE role IN ('teacher', 'dept_head', 'office')")


def teachers_of_courses(c, course_ids: list[int]) -> list[dict]:
    """(teacher_id, course_id) of these courses: each course's teacher and the teachers of its active units."""
    if not course_ids:
        return []
    marks, args = _marks(course_ids, "c")
    return rows(c, f"SELECT teacher_id, id AS course_id FROM courses WHERE id IN ({marks}) AND teacher_id IS NOT NULL "  # nosec B608
                   f"UNION SELECT teacher_id, course_id FROM teaching_units WHERE course_id IN ({marks}) AND active = 1 "
                   "AND teacher_id IS NOT NULL", args)


def names(c, ids: list[int]) -> dict[int, dict]:
    if not ids:
        return {}
    marks, args = _marks(sorted(set(ids)), "p")
    return {r["id"]: r for r in rows(c, f"SELECT id, full_name, role FROM users WHERE id IN ({marks})", args)}  # nosec B608


def course(c, course_id: int):
    """A course with the last day of its term (its exam session's end): a class conversation is read-only after it."""
    return row(c, "SELECT co.id, co.name, co.code, co.teacher_id, co.active, t.exam_end FROM courses co "
                  "LEFT JOIN academic_terms t ON t.id = co.term_id WHERE co.id = ?", (course_id,))


def courses(c, ids: list[int]) -> dict[int, dict]:
    if not ids:
        return {}
    marks, args = _marks(sorted(set(ids)), "c")
    return {r["id"]: r for r in rows(c, "SELECT co.id, co.name, co.code, t.exam_end FROM courses co "  # nosec B608
                                        f"LEFT JOIN academic_terms t ON t.id = co.term_id WHERE co.id IN ({marks})", args)}


def group_names(c, ids: list[int]) -> dict[int, str]:
    if not ids:
        return {}
    marks, args = _marks(sorted(set(ids)), "g")
    return {r["id"]: r["name"] for r in rows(c, f"SELECT id, name FROM study_groups WHERE id IN ({marks})", args)}  # nosec B608


# ---------------------------------------------------------------- conversations
def conversation(c, cid: int):
    return row(c, "SELECT * FROM conversations WHERE id = ?", (cid,))


def direct_between(c, a: int, b: int):
    return row(c, "SELECT * FROM conversations WHERE kind = 'direct' AND a_user_id = ? AND b_user_id = ?", (a, b))


def add_direct(c, a: int, b: int, by: int, at: str) -> int:
    cid = c.execute("INSERT INTO conversations(kind, a_user_id, b_user_id, opened_by, created_at, last_at) VALUES('direct', ?, ?, ?, ?, ?)",
                    (a, b, by, at, at)).lastrowid
    c.executemany("INSERT INTO conversation_members(conversation_id, user_id, last_at) VALUES(?, ?, ?)", [(cid, a, at), (cid, b, at)])
    return cid


def direct_of(c, cid: int, uid: int):
    """A direct conversation as its member ``uid`` reads it, with the other member's read mark and account: one query."""
    return row(c, "SELECT cv.*, m.last_read_id, m.muted, m.unread, o.user_id AS other_id, o.last_read_id AS other_read, "
                  "u.full_name AS other_name, u.role AS other_role, u.status AS other_status FROM conversations cv "
                  "JOIN conversation_members m ON m.conversation_id = cv.id AND m.user_id = ? "
                  "JOIN conversation_members o ON o.conversation_id = cv.id AND o.user_id <> ? JOIN users u ON u.id = o.user_id "
                  "WHERE cv.id = ? AND cv.kind = 'direct'", (uid, uid, cid))


def directs(c, uid: int, before: tuple[str, int] | None, limit: int) -> list[dict]:
    """A person's direct conversations, the latest first (the member index), ``limit`` of them before ``before``."""
    extra, args = ("AND (m.last_at < :at OR (m.last_at = :at AND m.conversation_id < :cid))",
                   {"at": before[0], "cid": before[1]}) if before else ("", {})
    return rows(c, "SELECT m.conversation_id AS id, m.unread, m.muted, m.last_at, cv.last_id, o.user_id AS other_id, "  # nosec B608
                   "u.full_name AS other_name, u.role AS other_role FROM conversation_members m "
                   "JOIN conversations cv ON cv.id = m.conversation_id JOIN conversation_members o ON o.conversation_id = m.conversation_id "
                   f"AND o.user_id <> m.user_id JOIN users u ON u.id = o.user_id WHERE m.user_id = :uid {extra} "
                   "ORDER BY m.last_at DESC, m.conversation_id DESC LIMIT :n", {"uid": uid, "n": limit, **args})


def add_channel(c, course_id: int, by: int, at: str, targets: list[tuple[int, int | None]]) -> int:
    cid = c.execute("INSERT INTO conversations(kind, course_id, opened_by, created_at, last_at) VALUES('channel', ?, ?, ?, ?)",
                    (course_id, by, at, at)).lastrowid
    c.executemany("INSERT INTO conversation_targets(conversation_id, course_id, group_id, subgroup) VALUES(?, ?, ?, ?)",
                  [(cid, course_id, g, s) for g, s in targets])
    return cid


def taken(c, course_id: int, targets: list[tuple[int, int | None]]) -> bool:
    return any(row(c, "SELECT 1 FROM conversation_targets WHERE course_id = ? AND group_id = ? AND IFNULL(subgroup, 0) = ?",
                   (course_id, g, s or 0)) for g, s in targets)


def targets(c, cids: list[int]) -> dict[int, list[dict]]:
    if not cids:
        return {}
    marks, args = _marks(sorted(set(cids)), "v")
    out: dict[int, list[dict]] = {x: [] for x in cids}
    for t in rows(c, f"SELECT conversation_id, group_id, subgroup FROM conversation_targets WHERE conversation_id IN ({marks}) "  # nosec B608
                     "ORDER BY group_id, subgroup", args):
        out[t["conversation_id"]].append({"group_id": t["group_id"], "subgroup": t["subgroup"]})
    return out


def channel_read(c, cid: int, uid: int):
    return row(c, "SELECT * FROM channel_reads WHERE conversation_id = ? AND user_id = ?", (cid, uid))


def student_channels(c, uid: int, day: str) -> list[dict]:
    """The class conversations a student is in today (an active account, an enrolment in force, the effective group and
    subgroup in one of the targets), with their read row: one query from the student's enrolments."""
    return rows(c, "SELECT DISTINCT cv.id, cv.course_id, cv.state, cv.last_id, cv.last_at, r.last_read_id, r.muted "
                   "FROM enrollments e JOIN users u ON u.id = e.user_id JOIN conversation_targets t ON t.course_id = e.course_id "
                   "AND (t.group_id = 0 OR t.group_id = COALESCE(e.group_id, u.group_id)) AND (t.subgroup IS NULL OR t.subgroup = e.subgroup) "
                   "JOIN conversations cv ON cv.id = t.conversation_id LEFT JOIN channel_reads r ON r.conversation_id = cv.id AND r.user_id = :uid "
                   "WHERE e.user_id = :uid AND u.status = 'active' AND u.role = 'student' AND (e.begin_date IS NULL OR e.begin_date <= :day) "
                   "AND (e.end_date IS NULL OR e.end_date > :day) ORDER BY cv.last_at DESC", {"uid": uid, "day": day})


def course_channels(c, course_ids: list[int], uid: int) -> list[dict]:
    """The class conversations of these courses with the person's read row (a teacher's: which are theirs is the scope's)."""
    if not course_ids:
        return []
    marks, args = _marks(course_ids, "c")
    return rows(c, "SELECT cv.id, cv.course_id, cv.state, cv.last_id, cv.last_at, r.last_read_id, r.muted FROM conversations cv "  # nosec B608
                   "LEFT JOIN channel_reads r ON r.conversation_id = cv.id AND r.user_id = :uid "
                   f"WHERE cv.kind = 'channel' AND cv.course_id IN ({marks}) ORDER BY cv.last_at DESC", {**args, "uid": uid})


def set_state(c, cid: int, state: str):
    c.execute("UPDATE conversations SET state = ?, rev = rev + 1 WHERE id = ?", (state, cid))


# ---------------------------------------------------------------- read marks, mute
def read_direct(c, cid: int, uid: int, upto: int) -> int:
    """The member's read mark moved forward to ``upto`` and their unread count recounted; 0 rows when it is there already
    (nothing changes: no event, MSA-50)."""
    return c.execute("UPDATE conversation_members SET last_read_id = :upto, unread = (SELECT COUNT(*) FROM conversation_messages "
                     "WHERE conversation_id = :cid AND id > :upto AND author_id <> :uid) WHERE conversation_id = :cid AND user_id = :uid "
                     "AND last_read_id < :upto", {"cid": cid, "uid": uid, "upto": upto}).rowcount


def read_channel(c, cid: int, uid: int, upto: int) -> int:
    cur = c.execute("INSERT INTO channel_reads(conversation_id, user_id, last_read_id) VALUES(?, ?, ?) ON CONFLICT(conversation_id, user_id) "
                    "DO UPDATE SET last_read_id = excluded.last_read_id WHERE channel_reads.last_read_id < excluded.last_read_id",
                    (cid, uid, upto))
    return cur.rowcount


def mute_direct(c, cid: int, uid: int, muted: bool) -> int:
    return c.execute("UPDATE conversation_members SET muted = ? WHERE conversation_id = ? AND user_id = ? AND muted <> ?",
                     (int(muted), cid, uid, int(muted))).rowcount


def mute_channel(c, cid: int, uid: int, muted: bool) -> int:
    return c.execute("INSERT INTO channel_reads(conversation_id, user_id, muted) VALUES(?, ?, ?) ON CONFLICT(conversation_id, user_id) "
                     "DO UPDATE SET muted = excluded.muted WHERE channel_reads.muted <> excluded.muted", (cid, uid, int(muted))).rowcount


# ---------------------------------------------------------------- messages
COLS = "m.id, m.conversation_id, m.author_id, m.text, m.mentions, m.created_at, m.edited_at, m.deleted_at, m.hidden_at, u.full_name AS author"


def page(c, cid: int, before: int | None, after: int | None, limit: int) -> list[dict]:
    """A conversation's messages, oldest first: the newest ``limit`` (before ``before``), or those after ``after``."""
    if after is not None:
        return rows(c, f"SELECT {COLS} FROM conversation_messages m JOIN users u ON u.id = m.author_id "  # nosec B608
                       "WHERE m.conversation_id = ? AND m.id > ? ORDER BY m.id LIMIT ?", (cid, after, limit))
    out = rows(c, f"SELECT {COLS} FROM conversation_messages m JOIN users u ON u.id = m.author_id "  # nosec B608
                  "WHERE m.conversation_id = ? AND m.id < ? ORDER BY m.id DESC LIMIT ?", (cid, before or 2 ** 63 - 1, limit))
    return out[::-1]


def message(c, mid: int):
    return row(c, f"SELECT {COLS}, m.client_key, m.first_text FROM conversation_messages m JOIN users u ON u.id = m.author_id "  # nosec B608
                  "WHERE m.id = ?", (mid,))


def by_key(c, author: int, key: str):
    return row(c, "SELECT id, conversation_id FROM conversation_messages WHERE author_id = ? AND client_key = ?", (author, key))


def recent_authors(c, cid: int, n: int) -> list[int]:
    return [r["author_id"] for r in rows(c, "SELECT author_id FROM conversation_messages WHERE conversation_id = ? ORDER BY id DESC LIMIT ?",
                                         (cid, n))]


def recent_texts(c, cid: int, author: int, n: int) -> list[str]:
    return [r["text"] for r in rows(c, "SELECT text FROM conversation_messages WHERE author_id = ? AND conversation_id = ? AND deleted_at IS NULL "
                                       "ORDER BY id DESC LIMIT ?", (author, cid, n))]


def add_message(c, cid: int, author: int, text: str, mentions: str | None, key: str | None, at: str) -> int:
    return c.execute("INSERT INTO conversation_messages(conversation_id, author_id, text, mentions, client_key, created_at) "
                     "VALUES(?, ?, ?, ?, ?, ?)", (cid, author, text, mentions, key, at)).lastrowid


def sent(c, cid: int, mid: int, author: int, at: str, direct: bool):
    """A new message's marks: the conversation's last message; in a direct one the other member's unread count and both
    members' order, the author's own message read; in a channel the author's read mark."""
    c.execute("UPDATE conversations SET last_id = ?, last_at = ? WHERE id = ?", (mid, at, cid))
    if direct:
        c.execute("UPDATE conversation_members SET last_at = :at, unread = unread + (user_id <> :uid), "
                  "last_read_id = CASE WHEN user_id = :uid THEN :mid ELSE last_read_id END WHERE conversation_id = :cid",
                  {"at": at, "uid": author, "mid": mid, "cid": cid})
    else:
        read_channel(c, cid, author, mid)


def edit(c, mid: int, text: str, at: str):
    """The new text; the first edit keeps the text before it (MSA-10: for a report, never shown)."""
    c.execute("UPDATE conversation_messages SET first_text = COALESCE(first_text, text), text = ?, edited_at = ? WHERE id = ?", (text, at, mid))


def delete(c, mid: int, at: str):
    c.execute("UPDATE conversation_messages SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL", (at, mid))


def bump(c, cid: int):
    """A message of the conversation changed (an edit, a deletion): a poll that holds the old revision reads the page again."""
    c.execute("UPDATE conversations SET rev = rev + 1 WHERE id = ?", (cid,))


# ---------------------------------------------------------------- terms (MSG-07)
def set_terms(c, cid: int, mid: int, terms: list[str]):
    c.execute("DELETE FROM message_terms WHERE message_id = ?", (mid,))
    c.executemany("INSERT OR IGNORE INTO message_terms(conversation_id, term, message_id) VALUES(?, ?, ?)", [(cid, t, mid) for t in terms])


def search(c, cids: list[int], terms: list[str], limit: int) -> list[dict]:
    """The visible messages of these conversations holding every term (each term a lookup of the primary key), the
    newest first."""
    if not cids or not terms:
        return []
    marks, args = _marks(cids, "v")
    where = " AND ".join(f"m.id IN (SELECT message_id FROM message_terms WHERE conversation_id IN ({marks}) AND term = :t{i})"
                         for i in range(len(terms)))
    return rows(c, f"SELECT {COLS} FROM conversation_messages m JOIN users u ON u.id = m.author_id WHERE {where} "  # nosec B608
                   f"AND m.conversation_id IN ({marks}) AND m.deleted_at IS NULL AND m.hidden_at IS NULL ORDER BY m.id DESC LIMIT :n",
                {**args, **{f"t{i}": t for i, t in enumerate(terms)}, "n": limit})


# ---------------------------------------------------------------- files (MSG-06)
def own_free_files(c, owner: int, ids: list[int]) -> list[dict]:
    """The owner's message uploads among ``ids`` that no message holds yet (MSA-15)."""
    if not ids:
        return []
    marks, args = _marks(ids, "f")
    return rows(c, f"SELECT f.id FROM files f WHERE f.id IN ({marks}) AND f.owner_id = :owner AND f.purpose = 'message' "  # nosec B608
                   "AND NOT EXISTS (SELECT 1 FROM message_files x WHERE x.file_id = f.id)", {**args, "owner": owner})


def attach(c, mid: int, ids: list[int]):
    c.executemany("INSERT INTO message_files(message_id, file_id, position) VALUES(?, ?, ?)", [(mid, f, i) for i, f in enumerate(ids)])


def files_of(c, mids: list[int]) -> dict[int, list[dict]]:
    if not mids:
        return {}
    marks, args = _marks(sorted(set(mids)), "m")
    out: dict[int, list[dict]] = {}
    for f in rows(c, f"SELECT x.message_id, f.id, f.filename, f.size, f.mime FROM message_files x JOIN files f ON f.id = x.file_id "  # nosec B608
                     f"WHERE x.message_id IN ({marks}) ORDER BY x.message_id, x.position", args):
        out.setdefault(f.pop("message_id"), []).append(f)
    return out


def file(c, fid: int):
    """A message file with the message that holds it (none yet: an upload not sent)."""
    return row(c, "SELECT f.id, f.owner_id, f.filename, f.path, f.size, x.message_id, m.conversation_id, m.author_id, m.deleted_at, "
                  "m.hidden_at FROM files f LEFT JOIN message_files x ON x.file_id = f.id LEFT JOIN conversation_messages m "
                  "ON m.id = x.message_id WHERE f.id = ? AND f.purpose = 'message'", (fid,))


def orphan_files(c, before: str, limit: int) -> list[dict]:
    return rows(c, "SELECT id, path FROM files f WHERE purpose = 'message' AND created_at < ? "
                   "AND NOT EXISTS (SELECT 1 FROM message_files x WHERE x.file_id = f.id) LIMIT ?", (before, limit))


def drop_file(c, fid: int):
    c.execute("DELETE FROM files WHERE id = ?", (fid,))


def path_used(c, path: str) -> bool:
    return row(c, "SELECT 1 FROM files WHERE path = ? LIMIT 1", (path,)) is not None


# ---------------------------------------------------------------- the badge (MSG-09)
def unread_direct(c, uid: int) -> int:
    """The unread messages of the person's direct conversations that are not muted: the partial index of 0520."""
    return row(c, "SELECT COALESCE(SUM(unread), 0) AS n FROM conversation_members WHERE user_id = ? AND unread > 0 AND muted = 0", (uid,))["n"]


def direct_ids(c, uid: int) -> list[int]:
    return [r["conversation_id"] for r in rows(c, "SELECT conversation_id FROM conversation_members WHERE user_id = ?", (uid,))]


def course_targets(c, course_ids: list[int]) -> list[dict]:
    """Every class of these courses that has a conversation: (course_id, group_id, subgroup, conversation_id)."""
    if not course_ids:
        return []
    marks, args = _marks(course_ids, "c")
    return rows(c, f"SELECT course_id, group_id, subgroup, conversation_id FROM conversation_targets WHERE course_id IN ({marks})", args)  # nosec B608
