"""SQL of messaging (Task 52). Every read of a conversation's messages names the conversation (``conversation_id = ?``):
an id never reaches another conversation's rows (MSA-01). No query walks a table: the lists, the badge and the search go
through the indexes of 0520."""
from __future__ import annotations

from ...legacy.store import row, rows
from .domain import SEP


def lock(c):
    """The write lock before the state a write checks is read (MSA-06), as classwork's and the exam's repo.lock."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")


def _marks(ids: list, prefix: str) -> tuple[str, dict]:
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
    """A direct conversation as its member ``uid`` reads it, with the other member's read mark and account: one query.
    The other is named by the conversation's pair, so an erased member's conversation stays readable (MSG-15)."""
    return row(c, "SELECT cv.*, m.last_read_id, m.notified_id, m.muted, m.unread, u.id AS other_id, o.last_read_id AS other_read, "
                  "u.full_name AS other_name, u.role AS other_role, u.status AS other_status, u.department_id AS other_department_id "
                  "FROM conversations cv "
                  "JOIN conversation_members m ON m.conversation_id = cv.id AND m.user_id = :uid "
                  "JOIN users u ON u.id = CASE WHEN cv.a_user_id = :uid THEN cv.b_user_id ELSE cv.a_user_id END "
                  "LEFT JOIN conversation_members o ON o.conversation_id = cv.id AND o.user_id = u.id "
                  "WHERE cv.id = :cid AND cv.kind = 'direct'", {"uid": uid, "cid": cid})


def directs(c, uid: int, before: tuple[str, int] | None, limit: int) -> list[dict]:
    """A person's direct conversations, the latest first (the member index), ``limit`` of them before ``before``."""
    extra, args = ("AND (m.last_at < :at OR (m.last_at = :at AND m.conversation_id < :cid))",
                   {"at": before[0], "cid": before[1]}) if before else ("", {})
    return rows(c, "SELECT m.conversation_id AS id, m.unread, m.muted, m.last_at, cv.last_id, u.id AS other_id, "  # nosec B608
                   "u.full_name AS other_name, u.role AS other_role FROM conversation_members m "
                   "JOIN conversations cv ON cv.id = m.conversation_id "
                   "JOIN users u ON u.id = CASE WHEN cv.a_user_id = m.user_id THEN cv.b_user_id ELSE cv.a_user_id END "
                   f"WHERE m.user_id = :uid {extra} "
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
    return row(c, f"SELECT {COLS}, m.client_key, m.first_text, m.blanked_at FROM conversation_messages m JOIN users u ON u.id = m.author_id "  # nosec B608
                  "WHERE m.id = ?", (mid,))


def by_key(c, author: int, key: str):
    return row(c, "SELECT id, conversation_id FROM conversation_messages WHERE author_id = ? AND client_key = ?", (author, key))


def recent_authors(c, cid: int, n: int) -> list[int]:
    return [r["author_id"] for r in rows(c, "SELECT author_id FROM conversation_messages WHERE conversation_id = ? ORDER BY id DESC LIMIT ?",
                                         (cid, n))]


def recent_texts(c, cid: int, n: int) -> list[tuple[int, str]]:
    """The conversation's last ``n`` messages not deleted, whoever wrote them, the newest first: (author, text)."""
    return [(r["author_id"], r["text"]) for r in rows(c, "SELECT author_id, text FROM conversation_messages WHERE conversation_id = ? "
                                                         "AND deleted_at IS NULL ORDER BY id DESC LIMIT ?", (cid, n))]


def add_message(c, cid: int, author: int, text: str, mentions: str | None, key: str | None, at: str) -> int:
    return c.execute("INSERT INTO conversation_messages(conversation_id, author_id, text, mentions, client_key, created_at) "
                     "VALUES(?, ?, ?, ?, ?, ?)", (cid, author, text, mentions, key, at)).lastrowid


def sent(c, cid: int, mid: int, author: int, at: str, direct: bool):
    """A new message's marks: the conversation's last message; in a direct one the other member's unread count and both
    members' order, the author's own message read (all before it too: MSG-R4); in a channel the author's read mark."""
    c.execute("UPDATE conversations SET last_id = ?, last_at = ? WHERE id = ?", (mid, at, cid))
    if direct:
        c.execute("UPDATE conversation_members SET last_at = :at, unread = CASE WHEN user_id = :uid THEN 0 ELSE unread + 1 END, "
                  "last_read_id = CASE WHEN user_id = :uid THEN :mid ELSE last_read_id END WHERE conversation_id = :cid",
                  {"at": at, "uid": author, "mid": mid, "cid": cid})
    else:
        read_channel(c, cid, author, mid)


def edit(c, mid: int, text: str, at: str):
    """The new text; every edit keeps the text before it, each after the last, apart by domain.SEP (MSA-10, SEC-MSG-1: a
    second edit never removes what the other side read; for a report, never shown)."""
    c.execute("UPDATE conversation_messages SET first_text = CASE WHEN first_text IS NULL THEN text ELSE first_text || ? || text END, "
              "text = ?, edited_at = ? WHERE id = ?", (SEP, text, at, mid))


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


# ---------------------------------------------------------------- notifications (MSG-10, MSG-11)
def notice_direct(c, cid: int, uid: int, mid: int) -> bool:
    """The other member of a direct conversation is told of ``mid`` when they are not muting it and have read what they
    were last told of (decision 14: one notice until they read); True when this call marks it."""
    return c.execute("UPDATE conversation_members SET notified_id = ? WHERE conversation_id = ? AND user_id = ? AND muted = 0 "
                     "AND last_read_id >= notified_id", (mid, cid, uid)).rowcount == 1


def add_notice(c, cid: int, mid: int, author: int, mentions: str | None, teacher: bool, at: str):
    c.execute("INSERT INTO channel_notices(conversation_id, message_id, author_id, mentions, teacher, created_at) VALUES(?, ?, ?, ?, ?, ?)",
              (cid, mid, author, mentions, int(teacher), at))


def notice_head(c):
    """The class conversation whose notice waits longest, and its newest notice: (conversation_id, upto)."""
    return row(c, "SELECT n.conversation_id, (SELECT MAX(id) FROM channel_notices WHERE conversation_id = n.conversation_id) AS upto "
                  "FROM channel_notices n WHERE n.id = (SELECT MIN(id) FROM channel_notices)")


def notices(c, cid: int, upto: int) -> list[dict]:
    return rows(c, "SELECT message_id, author_id, mentions, teacher FROM channel_notices WHERE conversation_id = ? AND id <= ? ORDER BY id",
                (cid, upto))


def drop_notices(c, cid: int, upto: int):
    c.execute("DELETE FROM channel_notices WHERE conversation_id = ? AND id <= ?", (cid, upto))


def channel_reads_of(c, cid: int) -> dict[int, dict]:
    return {r["user_id"]: r for r in rows(c, "SELECT user_id, last_read_id, notified_id, muted FROM channel_reads WHERE conversation_id = ?",
                                          (cid,))}


def mark_notified(c, cid: int, marks: list[tuple[int, int]]):
    c.executemany("INSERT INTO channel_reads(conversation_id, user_id, notified_id) VALUES(?, ?, ?) ON CONFLICT(conversation_id, user_id) "
                  "DO UPDATE SET notified_id = excluded.notified_id", [(cid, uid, mid) for uid, mid in marks])


def unread_people(c) -> list[dict]:
    """Who has something unread they were told of (the digest's candidates): per person the unread direct messages, the
    class conversations told and not read, and the newest message among them. Two walks of the partial indexes."""
    out: dict[int, dict] = {}
    for r in rows(c, "SELECT m.user_id, SUM(m.unread) AS n, MAX(cv.last_id) AS top FROM conversation_members m "
                     "JOIN conversations cv ON cv.id = m.conversation_id WHERE m.unread > 0 AND m.muted = 0 GROUP BY m.user_id"):
        out[r["user_id"]] = {"direct": r["n"], "channels": 0, "top": r["top"]}
    for r in rows(c, "SELECT user_id, COUNT(*) AS n, MAX(notified_id) AS top FROM channel_reads "
                     "WHERE notified_id > last_read_id AND muted = 0 GROUP BY user_id"):
        x = out.setdefault(r["user_id"], {"direct": 0, "channels": 0, "top": 0})
        x["channels"], x["top"] = r["n"], max(x["top"], r["top"])
    return [{"user_id": k, **v} for k, v in out.items()]


def digests(c, uids: list[int]) -> dict[int, dict]:
    if not uids:
        return {}
    marks, args = _marks(uids, "u")
    return {r["user_id"]: r for r in rows(c, f"SELECT user_id, day, upto FROM messaging_digests WHERE user_id IN ({marks})", args)}  # nosec B608


def digest_sent(c, uid: int, day: str, upto: int):
    c.execute("INSERT INTO messaging_digests(user_id, day, upto) VALUES(?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET day = excluded.day, "
              "upto = excluded.upto", (uid, day, upto))


# ---------------------------------------------------------------- moderation (MSG-12..14)
def restricted_until(c, uid: int, at: str) -> str | None:
    r = row(c, "SELECT MAX(until) AS until FROM messaging_restrictions WHERE user_id = ? AND until > ?", (uid, at))
    return r["until"] if r else None


def add_restriction(c, uid: int, until: str, report_id: int, by: int, at: str):
    c.execute("INSERT INTO messaging_restrictions(user_id, until, report_id, set_by, created_at) VALUES(?, ?, ?, ?, ?)",
              (uid, until, report_id, by, at))


def around(c, cid: int, mid: int, n: int) -> list[dict]:
    """The message ``mid`` and ``n`` before and after it in its conversation, oldest first (a report's copy)."""
    cols = f"{COLS}, m.first_text"
    before = rows(c, f"SELECT {cols} FROM conversation_messages m JOIN users u ON u.id = m.author_id "  # nosec B608
                     "WHERE m.conversation_id = ? AND m.id <= ? ORDER BY m.id DESC LIMIT ?", (cid, mid, n + 1))
    after = rows(c, f"SELECT {cols} FROM conversation_messages m JOIN users u ON u.id = m.author_id "  # nosec B608
                    "WHERE m.conversation_id = ? AND m.id > ? ORDER BY m.id LIMIT ?", (cid, mid, n))
    return before[::-1] + after


def report_of(c, mid: int, reporter: int):
    return row(c, "SELECT id, status FROM message_reports WHERE message_id = ? AND reporter_id = ?", (mid, reporter))


def add_report(c, r: dict) -> int:
    keys = ("message_id", "conversation_id", "kind", "reporter_id", "author_id", "reason", "note", "snapshot", "parties", "faculties",
            "author_student", "created_at")
    return c.execute(f"INSERT INTO message_reports({', '.join(keys)}) VALUES({', '.join('?' * len(keys))})",  # nosec B608
                     tuple(r[k] for k in keys)).lastrowid


REPORT = ("id, message_id, conversation_id, kind, reporter_id, author_id, reason, status, parties, faculties, author_student, opened_by, "
          "opened_at, outcome, restrict_days, decided_at, hold_until, created_at")


def report(c, rid: int):
    return row(c, f"SELECT {REPORT} FROM message_reports WHERE id = ?", (rid,))  # nosec B608


def report_copy(c, rid: int):
    return row(c, "SELECT note, snapshot FROM message_reports WHERE id = ?", (rid,))


def reports(c, statuses: tuple[str, ...]) -> list[dict]:
    """The reports of these statuses, the oldest first (the status index): a queue is some dozens."""
    marks, args = _marks(list(statuses), "s")
    return rows(c, f"SELECT {REPORT} FROM message_reports WHERE status IN ({marks}) ORDER BY created_at, id", args)  # nosec B608


def closed_reports(c, before: str | None, limit: int) -> list[dict]:
    return rows(c, f"SELECT {REPORT} FROM message_reports WHERE status = 'closed' AND created_at < ? "  # nosec B608
                   "ORDER BY created_at DESC, id DESC LIMIT ?", (before or "9999", limit))


def review(c, rid: int, by: int, at: str, reason: str) -> bool:
    return c.execute("UPDATE message_reports SET status = 'reviewing', opened_by = ?, opened_at = ?, open_reason = ? WHERE id = ? "
                     "AND status = 'open'", (by, at, reason, rid)).rowcount == 1


def decide(c, rid: int, by: int, at: str, outcome: str, days: int | None, note: str | None, hold: str | None) -> bool:
    return c.execute("UPDATE message_reports SET status = 'closed', outcome = ?, restrict_days = ?, decided_by = ?, decided_at = ?, "
                     "decision_note = ?, hold_until = ? WHERE id = ? AND status = 'reviewing' AND opened_by = ?",
                     (outcome, days, by, at, note, hold, rid, by)).rowcount == 1


def moderators(c) -> list[dict]:
    """The active accounts of the academic office (the primary role or a grant), with their grants of it."""
    out: dict[int, dict] = {}
    for r in rows(c, "SELECT id, role FROM users WHERE role = 'academic_office' AND status = 'active'"):
        out[r["id"]] = {"id": r["id"], "primary": True, "grants": []}
    for g in rows(c, "SELECT g.user_id, g.scope_type, g.scope_id FROM role_grants g JOIN users u ON u.id = g.user_id "
                     "WHERE g.role = 'academic_office' AND u.status = 'active'"):
        out.setdefault(g["user_id"], {"id": g["user_id"], "primary": False, "grants": []})["grants"].append(g)
    return list(out.values())


def faculties_of(c, ids: list[int]) -> dict[int, int]:
    """The faculty of each of these students (their group's)."""
    if not ids:
        return {}
    marks, args = _marks(sorted(set(ids)), "u")
    return {r["id"]: r["faculty_id"] for r in rows(c, "SELECT s.id, sg.faculty_id FROM users s JOIN study_groups sg ON sg.id = s.group_id "  # nosec B608
                                                   f"WHERE s.id IN ({marks}) AND s.role = 'student'", args)}


def hide(c, mid: int, by: int, at: str) -> bool:
    return c.execute("UPDATE conversation_messages SET hidden_at = ?, hidden_by = ? WHERE id = ? AND hidden_at IS NULL", (at, by, mid)).rowcount == 1


def silence(c, cid: int, uid: int, until: str | None, by: int):
    c.execute("INSERT INTO channel_reads(conversation_id, user_id, silenced_until, silenced_by) VALUES(?, ?, ?, ?) "
              "ON CONFLICT(conversation_id, user_id) DO UPDATE SET silenced_until = excluded.silenced_until, silenced_by = excluded.silenced_by",
              (cid, uid, until, by))


def silenced(c, cid: int, at: str) -> dict[int, str]:
    return {r["user_id"]: r["silenced_until"] for r in rows(c, "SELECT user_id, silenced_until FROM channel_reads WHERE conversation_id = ? "
                                                              "AND silenced_until > ?", (cid, at))}


def once(c, kind: str, obj_id: int, mark: str, at: str) -> bool:
    """True the first time (kind, obj_id, mark) is recorded (the reminders' table, as periodic._once)."""
    return c.execute("INSERT OR IGNORE INTO reminders_sent(kind, obj_id, threshold, sent_at) VALUES(?, ?, ?, ?)",
                     (kind, obj_id, mark, at)).rowcount == 1


# ---------------------------------------------------------------- retention (MSG-15)
def held(c, at: str) -> list[int]:
    """The conversations an incident holds (MSA-16)."""
    return [r["conversation_id"] for r in rows(c, "SELECT DISTINCT conversation_id FROM message_reports WHERE hold_until IS NOT NULL "
                                                  "AND hold_until > ?", (at,))]


def under_review(c) -> list[int]:
    """The messages of a report not closed (their files and text stay, MSA-17)."""
    return [r["message_id"] for r in rows(c, "SELECT message_id FROM message_reports WHERE status IN ('open', 'reviewing')")]


def _outside(held_: list[int], kept: list[int]) -> tuple[str, dict]:
    h, ha = _marks(held_ or [0], "h")
    k, ka = _marks(kept or [0], "k")
    return f"conversation_id NOT IN ({h}) AND id NOT IN ({k})", {**ha, **ka}


def old_messages(c, before: str, held_: list[int], kept: list[int], limit: int) -> list[int]:
    cond, args = _outside(held_, kept)
    return [r["id"] for r in rows(c, f"SELECT id FROM conversation_messages WHERE created_at < :before AND {cond} "  # nosec B608
                                     "ORDER BY created_at LIMIT :n", {**args, "before": before, "n": limit})]


def gone_messages(c, before: str, held_: list[int], kept: list[int], limit: int) -> list[int]:
    """Deleted messages past the report window not blanked yet: a text, an earlier text or files (SEC-MSG-3: a message of
    files only too)."""
    cond, args = _outside(held_, kept)
    return [r["id"] for r in rows(c, "SELECT id FROM conversation_messages WHERE deleted_at IS NOT NULL AND blanked_at IS NULL "  # nosec B608
                                     f"AND deleted_at < :before AND {cond} LIMIT :n", {**args, "before": before, "n": limit})]


def edited_messages(c, before: str, held_: list[int], kept: list[int], limit: int) -> list[int]:
    cond, args = _outside(held_, kept)
    return [r["id"] for r in rows(c, f"SELECT id FROM conversation_messages WHERE first_text IS NOT NULL AND edited_at < :before AND {cond} "  # nosec B608
                                     "LIMIT :n", {**args, "before": before, "n": limit})]


def drop_messages(c, mids: list[int]):
    """Messages gone for good: their terms, their files' links (the files become uploads nobody sent: the job
    messaging.files deletes them and their blobs) and their rows."""
    marks, args = _marks(mids, "m")
    for sql in ("DELETE FROM message_terms WHERE message_id IN ({m})", "DELETE FROM message_files WHERE message_id IN ({m})",
                "DELETE FROM conversation_messages WHERE id IN ({m})"):
        c.execute(sql.format(m=marks), args)  # nosec B608


def blank_messages(c, mids: list[int], at: str):
    """Messages whose text goes and whose place stays «silinib»: text, the text before an edit, mentions, terms and the
    files' links (messaging.files then deletes the files)."""
    marks, args = _marks(mids, "m")
    c.execute(f"DELETE FROM message_files WHERE message_id IN ({marks})", args)  # nosec B608
    c.execute(f"DELETE FROM message_terms WHERE message_id IN ({marks})", args)  # nosec B608
    c.execute(f"UPDATE conversation_messages SET text = '', first_text = NULL, mentions = NULL, deleted_at = COALESCE(deleted_at, :at), "  # nosec B608
              f"blanked_at = :at WHERE id IN ({marks})", {**args, "at": at})


def retire(c, mids: list[int], at: str):
    """Messages «silinib» to the members while a report or an incident keeps their text and files (an erasure, MSG-R3):
    out of the search; the purge blanks them once the report closes or the hold ends."""
    marks, args = _marks(mids, "m")
    c.execute(f"DELETE FROM message_terms WHERE message_id IN ({marks})", args)  # nosec B608
    c.execute(f"UPDATE conversation_messages SET deleted_at = COALESCE(deleted_at, :at) WHERE id IN ({marks})", {**args, "at": at})  # nosec B608


def forget_first(c, mids: list[int]):
    marks, args = _marks(mids, "m")
    c.execute(f"UPDATE conversation_messages SET first_text = NULL WHERE id IN ({marks})", args)  # nosec B608


def drop_copies(c, decided_before: str, at: str) -> int:
    """The copies (and the reporter's notes) of closed reports past KEEP_COPY, an incident's once its hold ends."""
    return c.execute("UPDATE message_reports SET snapshot = NULL, note = NULL WHERE status = 'closed' AND (snapshot IS NOT NULL OR note IS NOT NULL) "
                     "AND ((outcome <> 'incident' AND decided_at < ?) OR (outcome = 'incident' AND hold_until < ?))",
                     (decided_before, at)).rowcount


def drop_reports(c, before: str, at: str) -> int:
    return c.execute("DELETE FROM message_reports WHERE status = 'closed' AND created_at < ? AND (hold_until IS NULL OR hold_until < ?)",
                     (before, at)).rowcount


def drop_restrictions(c, before: str) -> int:
    return c.execute("DELETE FROM messaging_restrictions WHERE until < ?", (before,)).rowcount


def empty_directs(c, before: str, held_: list[int], limit: int) -> list[int]:
    h, args = _marks(held_ or [0], "h")
    return [r["id"] for r in rows(c, f"SELECT cv.id FROM conversations cv WHERE cv.kind = 'direct' AND cv.last_at < :before AND cv.id NOT IN ({h}) "  # nosec B608
                                     "AND NOT EXISTS (SELECT 1 FROM conversation_messages m WHERE m.conversation_id = cv.id) LIMIT :n",
                                  {**args, "before": before, "n": limit})]


def drop_conversations(c, cids: list[int]):
    marks, args = _marks(cids, "v")
    c.execute(f"DELETE FROM conversation_members WHERE conversation_id IN ({marks})", args)  # nosec B608
    c.execute(f"DELETE FROM conversations WHERE id IN ({marks})", args)  # nosec B608


def channel_messages_of(c, uid: int) -> list[dict]:
    """A person's own messages in class conversations that still hold something (their erasure, MSA-36)."""
    return rows(c, "SELECT m.id, m.conversation_id FROM conversation_messages m JOIN conversations cv ON cv.id = m.conversation_id "
                   "WHERE m.author_id = ? AND cv.kind = 'channel' AND (m.text <> '' OR m.first_text IS NOT NULL OR m.mentions IS NOT NULL "
                   "OR EXISTS (SELECT 1 FROM message_files x WHERE x.message_id = m.id))", (uid,))


def conversation_rows(c, cid: int, authors: list[int]) -> list[dict]:
    """An incident's extract (MSA-16): the conversation's messages of these authors, oldest first, deleted ones with
    their text and the text before an edit."""
    marks, args = _marks(authors, "a")
    return rows(c, f"SELECT {COLS}, m.first_text FROM conversation_messages m JOIN users u ON u.id = m.author_id "  # nosec B608
                   f"WHERE m.conversation_id = :cid AND m.author_id IN ({marks}) ORDER BY m.id", {**args, "cid": cid})


def totals(c, at: str, since: str) -> dict:
    """The university's totals of messaging (the administrator's counts, MSA-33): numbers only. The messages are those
    written since ``since`` (the time index; a count of every message would walk the whole table, SC-01)."""
    one = row(c, "SELECT (SELECT COUNT(*) FROM conversations WHERE kind = 'direct') AS direct, "
                 "(SELECT COUNT(*) FROM conversations WHERE kind = 'channel') AS channels, "
                 "(SELECT COUNT(*) FROM conversation_messages WHERE created_at >= :since) AS messages_30d, "
                 "(SELECT COUNT(*) FROM message_reports WHERE status IN ('open', 'reviewing')) AS open_reports, "
                 "(SELECT COUNT(*) FROM messaging_restrictions WHERE until > :at) AS restrictions, "
                 "(SELECT COALESCE(SUM(size), 0) FROM files WHERE purpose = 'message') AS stored_bytes", {"at": at, "since": since})
    return dict(one)


def admins(c) -> list[int]:
    return [r["id"] for r in rows(c, "SELECT id FROM users WHERE role = 'admin' AND status = 'active'")]


# ---------------------------------------------------------------- the demo (SC-03)
def ids_by_username(c, names: list[str]) -> dict[str, int]:
    marks, args = _marks(sorted(set(names)), "n")
    return {r["username"]: r["id"] for r in rows(c, f"SELECT id, username FROM users WHERE username IN ({marks})", args)}  # nosec B608


def class_of(c, code: str, group: str):
    return row(c, "SELECT co.id AS course_id, g.id AS group_id FROM courses co, study_groups g WHERE co.code = ? AND g.name = ? "
                  "ORDER BY co.id LIMIT 1", (code, group))
