"""SQL of the AI module (Task 51): ``ai_usage`` (0511), ``ai_events`` (0512) and what they read of the platform.

``ai_events`` is read here and nowhere else (SA-T07): the course's anonymous insights and the person's own export and
erasure. The counters of ``ai_usage`` are written in the caller's own short transaction (``own``), never in a request's.
"""
from __future__ import annotations

import json
from contextlib import contextmanager

from ...legacy import store
from ...legacy.store import iso, now, row, rows

_ADD = ("INSERT INTO ai_usage(day,user_id,course_id,channel,provider,questions,tokens_in,tokens_out,cost_micro) VALUES(?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(day,user_id,course_id,channel,provider) DO UPDATE SET questions=questions+excluded.questions, "
        "tokens_in=tokens_in+excluded.tokens_in, tokens_out=tokens_out+excluded.tokens_out, cost_micro=cost_micro+excluded.cost_micro")
_MERGE = ("INSERT INTO ai_usage(day,user_id,course_id,channel,provider,questions,tokens_in,tokens_out,cost_micro) "
          "SELECT day,0,course_id,channel,provider,SUM(questions),SUM(tokens_in),SUM(tokens_out),SUM(cost_micro) FROM ai_usage "
          "WHERE {where} GROUP BY day,course_id,channel,provider "
          "ON CONFLICT(day,user_id,course_id,channel,provider) DO UPDATE SET questions=questions+excluded.questions, "
          "tokens_in=tokens_in+excluded.tokens_in, tokens_out=tokens_out+excluded.tokens_out, cost_micro=cost_micro+excluded.cost_micro")


@contextmanager
def own():
    """A connection of its own in one IMMEDIATE transaction, committed at once: the reservation of a question and the
    cost of a model call stand whatever the request does afterwards (SA-T04 b, SA-T05), and across the workers. A kept
    connection (``store.take``): a new one would read the whole schema first (T-51, SA-T41)."""
    c = store.take()
    try:
        c.execute("BEGIN IMMEDIATE")
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        store.give(c)


# ---------------------------------------------------------------- usage
ASKED = "('tutor','campus','planner')"      # the channels of a person's questions (a model call's rows carry a provider)


def asked(c, day: str, uid: int) -> int:
    """The questions a person asked the tutor, the campus assistant and the planner's model on a day (Task 54, AI-01:
    one daily limit for all three; the planner counts only a question a model answers, STA-33)."""
    return row(c, "SELECT COALESCE(SUM(questions),0) n FROM ai_usage WHERE day=? AND user_id=? AND provider='' "
                  f"AND channel IN {ASKED}", (day, uid))["n"]  # nosec B608 - a constant


def asked_course(c, day: str, uid: int, cid: int) -> int:
    return row(c, "SELECT COALESCE(SUM(questions),0) n FROM ai_usage WHERE day=? AND user_id=? AND course_id=? AND channel='tutor' "
                  "AND provider=''", (day, uid, cid))["n"]


def model_calls(c, day: str, uid: int) -> int:
    """The model calls a person's questions made on a day (any provider)."""
    return row(c, "SELECT COALESCE(SUM(questions),0) n FROM ai_usage WHERE day=? AND user_id=? AND provider<>'' AND channel<>'*'",
               (day, uid))["n"]


def add(c, day: str, uid: int, cid: int, channel: str, provider: str, questions: int = 0, tokens_in: int = 0,
        tokens_out: int = 0, cost: int = 0):
    c.execute(_ADD, (day, uid, cid, channel, provider, questions, tokens_in, tokens_out, cost))


def total(c, key: str) -> dict:
    """A day's (YYYY-MM-DD) or a month's (YYYY-MM) model use over every provider: one lookup of the total rows."""
    r = row(c, "SELECT COALESCE(SUM(cost_micro),0) cost_micro, COALESCE(SUM(tokens_in+tokens_out),0) tokens, COALESCE(SUM(questions),0) calls "
               "FROM ai_usage WHERE day=? AND user_id=0 AND course_id=0 AND channel='*'", (key,))
    return dict(r)


def month_providers(c, month: str) -> list[dict]:
    return rows(c, "SELECT provider, questions calls, tokens_in, tokens_out, cost_micro FROM ai_usage WHERE day=? AND user_id=0 "
                   "AND course_id=0 AND channel='*' ORDER BY cost_micro DESC, provider", (month,))


def month_courses(c, first: str, after: str, limit: int = 50) -> list[dict]:
    """The month's use per course of the tutor (no person): questions asked, model calls, tokens and cost."""
    return rows(c, "SELECT u.course_id, co.code, co.name, SUM(CASE WHEN u.provider='' THEN u.questions ELSE 0 END) questions, "
                   "SUM(CASE WHEN u.provider<>'' THEN u.questions ELSE 0 END) calls, SUM(u.tokens_in+u.tokens_out) tokens, "
                   "SUM(u.cost_micro) cost_micro FROM ai_usage u LEFT JOIN courses co ON co.id=u.course_id "
                   "WHERE u.day>=? AND u.day<? AND u.channel='tutor' GROUP BY u.course_id ORDER BY cost_micro DESC, questions DESC LIMIT ?",
                (first, after, limit))


def month_questions(c, first: str, after: str) -> dict:
    out = {"tutor": 0, "campus": 0, "planner": 0}
    for r in rows(c, f"SELECT channel, SUM(questions) n FROM ai_usage WHERE day>=? AND day<? AND provider='' AND channel IN {ASKED} "  # nosec B608
                     "GROUP BY channel", (first, after)):
        out[r["channel"]] = r["n"]
    return out


def tutor_days(c, first: str) -> list[dict]:
    """The tutor's questions per day and course since a day (the leadership dashboard's weekly counts)."""
    return rows(c, "SELECT day, course_id, SUM(questions) n FROM ai_usage WHERE day>=? AND channel='tutor' AND provider='' "
                   "GROUP BY day, course_id", (first,))


def no_source_weeks(c, first: str, middle: str, end: str) -> list[dict]:
    """Per course, the no-source questions and their distinct students in [first, middle) and [middle, end): two weeks
    of the weekly digest (T-52), read through the events' time index."""
    return rows(c, "SELECT e.course_id, SUM(e.at>=?) now_n, COUNT(DISTINCT CASE WHEN e.at>=? THEN e.user_id END) now_k, SUM(e.at<?) prev_n, "
                   "co.teacher_id, co.name FROM ai_events e JOIN courses co ON co.id=e.course_id WHERE e.kind='no_source' AND e.at>=? AND e.at<? "
                   "GROUP BY e.course_id", (middle, middle, middle, first, end))


def roll(c, before: str) -> int:
    """Rows older than a day lose their person: summed into person 0 (the counts stay, SA-T08)."""
    c.execute(_MERGE.format(where="day<? AND user_id<>0"), (before,))
    return c.execute("DELETE FROM ai_usage WHERE day<? AND user_id<>0", (before,)).rowcount


def anonymise(c, uid: int, before: str | None = None) -> int:
    """A person's counts summed into person 0 (consent withdrawn, erasure: the totals do not change); with ``before``
    only the days before it (a withdrawal keeps today's counter: the day's limits hold, TUT-R1)."""
    if before:
        c.execute(_MERGE.format(where="user_id=? AND day<?"), (uid, before))
        return c.execute("DELETE FROM ai_usage WHERE user_id=? AND day<?", (uid, before)).rowcount
    c.execute(_MERGE.format(where="user_id=?"), (uid,))
    return c.execute("DELETE FROM ai_usage WHERE user_id=?", (uid,)).rowcount


def counted_people(c, before: str) -> set[int]:
    """The people whose counts before ``before`` still name them (the daily job, never a request)."""
    return {r["user_id"] for r in rows(c, "SELECT DISTINCT user_id FROM ai_usage WHERE day<? AND user_id<>0", (before,))}


def backfill(c) -> int:
    """The questions of the chats a database holds, once, when it has no counts yet (the demo's seeded chats)."""
    if row(c, "SELECT 1 FROM ai_usage LIMIT 1"):
        return 0
    return c.execute("INSERT INTO ai_usage(day,user_id,course_id,channel,provider,questions) SELECT substr(created_at,1,10), user_id, "
                     "COALESCE(course_id,0), channel, '', COUNT(*) FROM messages WHERE role='user' AND user_id IS NOT NULL "
                     "GROUP BY 1,2,3,4").rowcount


# ---------------------------------------------------------------- events
def add_event(c, at: str, cid: int, uid: int, kind: str, mode, topic, terms: list[str] | None, ref, flag) -> int:
    return c.execute("INSERT INTO ai_events(at,course_id,user_id,kind,mode,topic,terms,ref,flag) VALUES(?,?,?,?,?,?,?,?,?)",
                     (at, cid, uid, kind, mode, topic, json.dumps(terms, ensure_ascii=False) if terms else None,
                      None if ref is None else str(ref), flag)).lastrowid


def add_blocked(c, at: str, cid: int, uid: int, reason: str) -> bool:
    """A refused question: at most one event per student, course, reason and hour (0513, SA-T22)."""
    return c.execute("INSERT OR IGNORE INTO ai_events(at,course_id,user_id,kind,ref,flag) VALUES(?,?,?,'blocked',NULL,?)",
                     (at, cid, uid, reason)).rowcount == 1


def set_rating(c, at: str, cid: int, uid: int, mid: int, flag: str | None, topic: str | None):
    """A rating is one event per message (0513, SA-T28): changed in place, gone when taken back."""
    if flag is None:
        c.execute("DELETE FROM ai_events WHERE user_id=? AND kind='rating' AND ref=?", (uid, str(mid)))
    elif not c.execute("UPDATE ai_events SET flag=?, at=? WHERE user_id=? AND kind='rating' AND ref=?", (flag, at, uid, str(mid))).rowcount:
        c.execute("INSERT INTO ai_events(at,course_id,user_id,kind,topic,ref,flag) VALUES(?,?,?,'rating',?,?,?)",
                  (at, cid, uid, topic, str(mid), flag))


def course_events(c, cid: int, start: str, end: str) -> list[dict]:
    """A course's events in a window ``[start, end)`` (index ``(course_id, at)``): the anonymous insights' one read. The
    person's id is used only to count distinct students; it never leaves the service (SA-T30)."""
    return rows(c, "SELECT at, user_id, kind, topic, terms, ref, flag FROM ai_events WHERE course_id=? AND at>=? AND at<?",
                (cid, start, end))


def add_events(c, items: list[tuple]) -> int:
    """The demo's synthetic events (``store.seed``; never in prod, SA-T43): (at, course, user, kind, topic, terms, ref, flag)."""
    c.executemany("INSERT OR IGNORE INTO ai_events(at,course_id,user_id,kind,mode,topic,terms,ref,flag) VALUES(?,?,?,?,NULL,?,?,?,?)",
                  [(at, cid, uid, kind, topic, json.dumps(terms, ensure_ascii=False) if terms else None, ref, flag)
                   for at, cid, uid, kind, topic, terms, ref, flag in items])
    return len(items)


def questions_of(c, cid: int, ids: list[int]) -> list[dict]:
    """The course's own questions a misconception names (the teacher's question bank, no student's text)."""
    if not ids:
        return []
    return rows(c, f"SELECT id, qtype, text, options, topic FROM questions WHERE course_id=? AND id IN ({','.join('?' * len(ids))})",  # nosec B608
                (cid, *ids))


def chunk_titles(c, cid: int, ids: list[int]) -> list[dict]:
    """The material sections of the course that carried text like an instruction (SA-T14): their titles only."""
    if not ids:
        return []
    return rows(c, "SELECT ch.id, ch.heading, m.title material FROM chunks ch JOIN materials m ON m.id=ch.material_id "  # nosec B608
                   f"WHERE ch.course_id=? AND ch.id IN ({','.join('?' * len(ids))})", (cid, *ids))


def course(c, cid: int):
    return row(c, "SELECT * FROM courses WHERE id=?", (cid,))


def forwarded(c, cid: int) -> dict:
    """The questions the course's students forwarded to its teachers (the existing forum): how many wait, how many in all."""
    r = row(c, "SELECT COUNT(*) n, COALESCE(SUM(status='open'),0) open FROM teacher_questions WHERE course_id=?", (cid,))
    return {"open": r["open"], "total": r["n"]}


def events_of(c, uid: int) -> list[dict]:
    """A person's own events: their export only."""
    return rows(c, "SELECT id, at, course_id, kind, mode, topic, terms, ref, flag FROM ai_events WHERE user_id=? ORDER BY id", (uid,))


def delete_events(c, uid: int) -> int:
    return c.execute("DELETE FROM ai_events WHERE user_id=?", (uid,)).rowcount


def purge_events(c, before: str, batched: bool = True, batch: int = 5000) -> int:
    """Events older than the chats' retention period (SA-T08); ``batched``: committed per batch, like store.purge."""
    if not batched:
        return c.execute("DELETE FROM ai_events WHERE at<?", (before,)).rowcount
    total = 0
    while True:
        n = c.execute("DELETE FROM ai_events WHERE id IN (SELECT id FROM ai_events WHERE at<? LIMIT ?)", (before, batch)).rowcount
        c.commit()
        total += n
        if n < batch:
            return total


# ---------------------------------------------------------------- what the module reads of the platform
def person(c, uid: int):
    """What names a person in a text they typed (SA-T03): masked before anything leaves for a model."""
    return row(c, "SELECT u.role, u.full_name, u.patronymic, u.username, u.email, u.student_no, g.name grp FROM users u "
                  "LEFT JOIN study_groups g ON g.id=u.group_id WHERE u.id=?", (uid,))


def admins(c) -> list[int]:
    """The active administrators: the primary role or a grant without a scope."""
    return [r["id"] for r in rows(c, "SELECT id FROM users WHERE role='admin' AND status='active' UNION SELECT u.id FROM role_grants g "
                                     "JOIN users u ON u.id=g.user_id WHERE g.role='admin' AND g.scope_type IS NULL AND u.status='active' ORDER BY 1")]


def once(c, mark: str) -> bool:
    """True the first time a mark is set (a budget alert of a month, a local-address warning of a day)."""
    return c.execute("INSERT OR IGNORE INTO reminders_sent(kind,obj_id,threshold,sent_at) VALUES('ai',0,?,?)",
                     (mark, iso(now()))).rowcount == 1
