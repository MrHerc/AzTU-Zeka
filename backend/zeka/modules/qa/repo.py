"""SQL of the course forum (tasks/todo.md, Task 33)."""
from __future__ import annotations

from ...legacy.store import row, rows

FAQ_FILE = "qa-faq.md"


def course(c, cid: int):
    return row(c, "SELECT * FROM courses WHERE id=?", (cid,))


def user(c, uid: int):
    return row(c, "SELECT id, role FROM users WHERE id=?", (uid,))


def topics(c, cid: int) -> list[dict]:
    return rows(c, "SELECT tq.id, tq.course_id, tq.student_id, tq.anonymous, tq.private, tq.title, tq.tag, tq.status, tq.hidden, tq.faq_chunk_id, "
                   "tq.created_at, u.full_name AS author, u.role AS author_role, "
                   "(SELECT COUNT(*) FROM qa_replies r WHERE r.topic_id=tq.id AND r.hidden=0) AS replies FROM teacher_questions tq "
                   "JOIN users u ON u.id=tq.student_id WHERE tq.course_id=? ORDER BY tq.id DESC LIMIT 500", (cid,))


def topic(c, tid: int):
    return row(c, "SELECT tq.*, u.full_name AS author, u.role AS author_role FROM teacher_questions tq JOIN users u ON u.id=tq.student_id "
                  "WHERE tq.id=?", (tid,))


def replies(c, tid: int) -> list[dict]:
    return rows(c, "SELECT r.id, r.topic_id, r.author_id, r.text, r.accepted, r.hidden, r.created_at, u.full_name AS author, u.role AS author_role "
                   "FROM qa_replies r JOIN users u ON u.id=r.author_id WHERE r.topic_id=? ORDER BY r.id", (tid,))


def reply(c, rid: int):
    return row(c, "SELECT * FROM qa_replies WHERE id=?", (rid,))


def add_topic(c, cid: int, uid: int, v: dict, at: str) -> int:
    return c.execute("INSERT INTO teacher_questions(course_id,student_id,anonymous,title,question,tag,context,status,created_at,updated_at) "
                     "VALUES(?,?,?,?,?,?,'',?,?,?)", (cid, uid, int(v["anonymous"]), v["title"], v["text"], v["tag"], "open", at, at)).lastrowid


def add_reply(c, tid: int, uid: int, text: str, at: str) -> int:
    rid = c.execute("INSERT INTO qa_replies(topic_id,author_id,text,created_at) VALUES(?,?,?,?)", (tid, uid, text, at)).lastrowid
    c.execute("UPDATE teacher_questions SET updated_at=? WHERE id=?", (at, tid))
    return rid


def accept(c, tid: int, rid: int, text: str, at: str):
    """The accepted reply (one per topic); the old single-answer columns follow it for the teacher's list."""
    c.execute("UPDATE qa_replies SET accepted=(id=?) WHERE topic_id=?", (rid, tid))
    c.execute("UPDATE teacher_questions SET status='answered', answer=?, answered_at=?, updated_at=? WHERE id=?", (text, at, at, tid))


def accepted(c, tid: int):
    return row(c, "SELECT * FROM qa_replies WHERE topic_id=? AND accepted=1 AND hidden=0", (tid,))


def set_draft(c, tid: int, text: str | None):
    c.execute("UPDATE teacher_questions SET ai_draft=? WHERE id=?", (text, tid))


def set_hidden(c, table: str, oid: int, hidden: bool):
    c.execute({"topic": "UPDATE teacher_questions SET hidden=? WHERE id=?", "reply": "UPDATE qa_replies SET hidden=? WHERE id=?"}[table],
              (int(hidden), oid))


def faq_material_id(c, cid: int) -> int | None:
    m = row(c, "SELECT id FROM materials WHERE course_id=? AND filename=?", (cid, FAQ_FILE))
    return m["id"] if m else None


def faq_material(c, cid: int, title: str, by: int, at: str) -> int:
    m = faq_material_id(c, cid)
    if m:
        return m
    return c.execute("INSERT INTO materials(course_id,title,filename,text,chunk_count,term_count,uploaded_by,created_at) VALUES(?,?,?,'',0,0,?,?)",
                     (cid, title, FAQ_FILE, by, at)).lastrowid


def add_faq_chunk(c, mid: int, cid: int, heading: str, text: str) -> int:
    seq = row(c, "SELECT COALESCE(MAX(seq), -1) + 1 AS n FROM chunks WHERE material_id=?", (mid,))["n"]
    # its place for a citation (Task 51, T-10): the topic's title as the section, an anchor unique by its sequence number
    return c.execute("INSERT INTO chunks(material_id,course_id,seq,heading,text,section,anchor) VALUES(?,?,?,?,?,?,?)",
                     (mid, cid, seq, heading, text, heading[:300], f"faq-{seq + 1}")).lastrowid


def drop_faq_chunk(c, chunk_id: int):
    c.execute("DELETE FROM chunks WHERE id=?", (chunk_id,))


def set_faq(c, tid: int, chunk_id: int | None):
    c.execute("UPDATE teacher_questions SET faq_chunk_id=? WHERE id=?", (chunk_id, tid))


def refresh_faq_material(c, mid: int):
    """The FAQ material's text and count are its current sections, so the course's material list reads true."""
    parts = rows(c, "SELECT heading, text FROM chunks WHERE material_id=? ORDER BY seq", (mid,))
    c.execute("UPDATE materials SET text=?, chunk_count=? WHERE id=?",
              ("\n\n".join(f"## {p['heading']}\n\n{p['text']}" for p in parts), len(parts), mid))


def add_report(c, tid: int, rid: int | None, uid: int, reason: str, at: str) -> int:
    return c.execute("INSERT INTO qa_reports(topic_id,reply_id,reporter_id,reason,created_at) VALUES(?,?,?,?,?)", (tid, rid, uid, reason, at)).lastrowid


def open_reports(c, scope: str = "1=1", params: tuple = ()) -> list[dict]:
    """The open reports with what was reported and its real author (a moderator sees an anonymous one, Task 33); ``scope``
    limits the topic's author (``tq.student_id``)."""
    return rows(c, "SELECT p.id, p.topic_id, p.reply_id, p.reason, p.created_at, tq.title, tq.question, tq.course_id, co.name AS course, "
                   "ta.full_name AS topic_author, tq.anonymous, r.text AS reply_text, ra.full_name AS reply_author, u.full_name AS reporter "
                   "FROM qa_reports p JOIN teacher_questions tq ON tq.id=p.topic_id JOIN courses co ON co.id=tq.course_id "
                   "JOIN users ta ON ta.id=tq.student_id LEFT JOIN qa_replies r ON r.id=p.reply_id LEFT JOIN users ra ON ra.id=r.author_id "
                   "JOIN users u ON u.id=p.reporter_id WHERE p.resolved_at IS NULL AND " + scope + " ORDER BY p.id LIMIT 200", params)


def report(c, pid: int):
    return row(c, "SELECT * FROM qa_reports WHERE id=?", (pid,))


def resolve(c, pid: int, by: int, outcome: str, at: str):
    """Every open report on the same target is closed with it."""
    p = report(c, pid)
    c.execute("UPDATE qa_reports SET resolved_at=?, resolved_by=?, outcome=? WHERE topic_id=? AND COALESCE(reply_id,0)=? AND resolved_at IS NULL",
              (at, by, outcome, p["topic_id"], p["reply_id"] or 0))


# ---------------------------------------------------------------- office hours (Task 34; Task 52, B3)
def hours_of(c, teacher_id: int, today: str | None = None) -> list[dict]:
    """A teacher's active ranges; with ``today``, a one-off date already past is left out."""
    return rows(c, "SELECT * FROM office_hours WHERE teacher_id=? AND active=1 AND (day IS NULL OR day>=?) ORDER BY day IS NOT NULL, day, weekday, start",
                (teacher_id, today or ""))


def with_hours(c, ids: list[int], today: str) -> set[int]:
    marks = ",".join("?" * len(ids))
    return {r["teacher_id"] for r in rows(c, f"SELECT DISTINCT teacher_id FROM office_hours WHERE teacher_id IN ({marks}) "  # nosec B608
                                            "AND active=1 AND (day IS NULL OR day>=?)", (*ids, today))}


def hours(c, hid: int):
    return row(c, "SELECT * FROM office_hours WHERE id=?", (hid,))


def user_id(c, username: str) -> int:
    return c.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()[0]


def add_hours(c, teacher_id: int, v: dict, at: str) -> int:
    return c.execute("INSERT INTO office_hours(teacher_id,weekday,start,end,slot_min,place,online_url,capacity,day,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (teacher_id, v["weekday"], v["start"], v["end"], v["slot_min"], v["place"], v["online_url"], v["capacity"], v["day"], at)).lastrowid


def drop_hours(c, hid: int, at: str):
    c.execute("UPDATE office_hours SET active=0, ended_at=? WHERE id=?", (at, hid))


def booked_slots(c, teacher_id: int, first: str, last: str, student_id: int = 0) -> tuple[dict[tuple[str, str], int], set[tuple[str, str]]]:
    """(booked seats by (day, start), the slots ``student_id`` holds) of a teacher's bookings from ``first`` to ``last``."""
    taken: dict[tuple[str, str], int] = {}
    mine: set[tuple[str, str]] = set()
    for r in rows(c, "SELECT day, start, student_id FROM office_bookings WHERE teacher_id=? AND status='booked' AND day BETWEEN ? AND ?",
                  (teacher_id, first, last)):
        taken[(r["day"], r["start"])] = taken.get((r["day"], r["start"]), 0) + 1
        if r["student_id"] == student_id:
            mine.add((r["day"], r["start"]))
    return taken, mine


def add_booking(c, h: dict, student_id: int, day: str, start: str, end: str, topic: str | None, at: str) -> int:
    """Raises sqlite3.IntegrityError when the student already holds this slot (idx_office_bookings_seat)."""
    return c.execute("INSERT INTO office_bookings(hours_id,teacher_id,student_id,day,start,end,topic,created_at) VALUES(?,?,?,?,?,?,?,?)",
                     (h["id"], h["teacher_id"], student_id, day, start, end, topic, at)).lastrowid


def lock(c):
    """The write lock before a check and its write (the cap of upcoming bookings, Checkpoint E, TM-E9; a slot's capacity)."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")


def open_bookings_with(c, student_id: int, teacher_id: int, today: str, hhmm: str) -> int:
    """Upcoming bookings only: one that ended earlier today no longer counts (CR-E4)."""
    return row(c, "SELECT COUNT(*) AS n FROM office_bookings WHERE student_id=? AND teacher_id=? AND status='booked' "
                  "AND (day>? OR (day=? AND end>?))", (student_id, teacher_id, today, today, hhmm))["n"]


def open_bookings(c, student_id: int, today: str, hhmm: str) -> int:
    """A student's upcoming bookings with every teacher (MSA-44)."""
    return row(c, "SELECT COUNT(*) AS n FROM office_bookings WHERE student_id=? AND status='booked' AND (day>? OR (day=? AND end>?))",
               (student_id, today, today, hhmm))["n"]


def booking(c, bid: int):
    return row(c, "SELECT b.*, h.place, h.online_url FROM office_bookings b JOIN office_hours h ON h.id=b.hours_id WHERE b.id=?", (bid,))


def cancel_booking(c, bid: int, by: int, at: str, reason: str | None):
    c.execute("UPDATE office_bookings SET status='cancelled', cancelled_at=?, cancelled_by=?, cancel_reason=? WHERE id=? AND status='booked'",
              (at, by, reason, bid))


def future_bookings_of_hours(c, hid: int, today: str, hhmm: str) -> list[dict]:
    """The range's bookings not started yet (a meeting under way or over stays as it was)."""
    return rows(c, "SELECT * FROM office_bookings WHERE hours_id=? AND status='booked' AND (day>? OR (day=? AND start>?))",
                (hid, today, today, hhmm))


def bookings_on(c, teacher_id: int, day: str, hhmm: str | None) -> list[dict]:
    """A teacher's bookings of one day not started yet (``hhmm``: now, on today's date; None: the whole day)."""
    return rows(c, "SELECT * FROM office_bookings WHERE teacher_id=? AND status='booked' AND day=? AND start>?",
                (teacher_id, day, hhmm or ""))


def bookings_for(c, uid: int, first: str, last: str) -> list[dict]:
    """A person's bookings as student or teacher, with the other party's name, from ``first`` to ``last``."""
    return rows(c, "SELECT b.id, b.day, b.start, b.end, b.topic, b.status, b.teacher_id, b.student_id, b.cancelled_by, b.cancelled_at, "
                   "b.cancel_reason, h.place, h.online_url, t.full_name AS teacher, s.full_name AS student FROM office_bookings b "
                   "JOIN office_hours h ON h.id=b.hours_id JOIN users t ON t.id=b.teacher_id JOIN users s ON s.id=b.student_id "
                   "WHERE (b.student_id=? OR b.teacher_id=?) AND b.day BETWEEN ? AND ? ORDER BY b.day, b.start", (uid, uid, first, last))


def bookings_between(c, first: str, last: str) -> list[dict]:
    """Booked meetings from ``first`` to ``last`` (dates) with both names (the reminder job, idx_office_bookings_day)."""
    return rows(c, "SELECT b.*, t.full_name AS teacher, s.full_name AS student FROM office_bookings b JOIN users t ON t.id=b.teacher_id "
                   "JOIN users s ON s.id=b.student_id WHERE b.status='booked' AND b.day BETWEEN ? AND ?", (first, last))


def closure(c, teacher_id: int, day: str):
    return row(c, "SELECT * FROM office_closures WHERE teacher_id=? AND day=?", (teacher_id, day))


def closures(c, teacher_id: int, first: str, last: str) -> list[dict]:
    return rows(c, "SELECT day, reason, created_at FROM office_closures WHERE teacher_id=? AND day BETWEEN ? AND ? ORDER BY day",
                (teacher_id, first, last))


def close_day(c, teacher_id: int, day: str, reason: str, at: str):
    c.execute("INSERT INTO office_closures(teacher_id,day,reason,created_at) VALUES(?,?,?,?)", (teacher_id, day, reason, at))


def reopen_day(c, teacher_id: int, day: str) -> int:
    return c.execute("DELETE FROM office_closures WHERE teacher_id=? AND day=?", (teacher_id, day)).rowcount


def teacher_names(c, ids: list[int]) -> dict[int, str]:
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    return {r["id"]: r["full_name"] for r in rows(c, f"SELECT id, full_name FROM users WHERE id IN ({marks})", tuple(ids))}  # nosec B608


# ---- statistics of the dean's office and the department head (OH-05)
def grants(c, uid: int, role: str) -> list[dict]:
    return rows(c, "SELECT scope_type, scope_id FROM role_grants WHERE user_id=? AND role=?", (uid, role))


def departments_of_faculties(c, faculties: list[int]) -> list[int]:
    if not faculties:
        return []
    marks = ",".join("?" * len(faculties))
    return [r["id"] for r in rows(c, f"SELECT id FROM departments WHERE faculty_id IN ({marks})", tuple(faculties))]  # nosec B608


def staff_in(c, departments: list[int], courses: list[int]) -> list[dict]:
    """The active teachers and department heads of the departments, and the teachers of the courses (a head's course
    grant), by name (idx_users_role: never a scan of the students)."""
    out: dict[int, dict] = {}
    if departments:
        marks = ",".join("?" * len(departments))
        for r in rows(c, f"SELECT id, full_name FROM users WHERE role IN ('teacher','dept_head') AND status='active' "  # nosec B608
                         f"AND department_id IN ({marks})", tuple(departments)):
            out[r["id"]] = r
    if courses:
        marks = ",".join("?" * len(courses))
        for r in rows(c, f"SELECT u.id, u.full_name FROM users u WHERE u.status='active' AND u.id IN (SELECT teacher_id FROM courses "  # nosec B608
                         f"WHERE id IN ({marks}) UNION SELECT teacher_id FROM teaching_units WHERE active=1 AND course_id IN ({marks}))",
                      tuple(courses) * 2):
            out[r["id"]] = r
    return sorted(out.values(), key=lambda r: (r["full_name"], r["id"]))


def _ids(teachers: list[int]) -> str:
    return ",".join(str(int(t)) for t in teachers)


def ranges_of(c, teachers: list[int]) -> list[dict]:
    """Every range of the teachers, ended ones too (the slots of the last 30 days)."""
    if not teachers:
        return []
    return rows(c, f"SELECT * FROM office_hours WHERE teacher_id IN ({_ids(teachers)})")  # nosec B608: ints only


def booked_counts(c, teachers: list[int], first: str, last: str) -> dict[int, int]:
    if not teachers:
        return {}
    return {r["teacher_id"]: r["n"] for r in rows(
        c, f"SELECT teacher_id, COUNT(*) AS n FROM office_bookings WHERE status='booked' AND teacher_id IN ({_ids(teachers)}) "  # nosec B608
           "AND day BETWEEN ? AND ? GROUP BY teacher_id", (first, last))}


def closed_days(c, teachers: list[int], first: str, last: str) -> dict[int, set[str]]:
    out: dict[int, set[str]] = {}
    if teachers:
        for r in rows(c, f"SELECT teacher_id, day FROM office_closures WHERE teacher_id IN ({_ids(teachers)}) AND day BETWEEN ? AND ?",  # nosec B608
                      (first, last)):
            out.setdefault(r["teacher_id"], set()).add(r["day"])
    return out


def reminders_of(c, bids: list[int]) -> dict[int, set[str]]:
    """The reminder tiers already recorded for these bookings (``reminders_sent``, kind ``office``)."""
    out: dict[int, set[str]] = {}
    if bids:
        for r in rows(c, f"SELECT obj_id, threshold FROM reminders_sent WHERE kind='office' AND obj_id IN ({_ids(bids)})"):  # nosec B608
            out.setdefault(r["obj_id"], set()).add(r["threshold"])
    return out
