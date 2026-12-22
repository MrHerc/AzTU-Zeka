"""The planner's SQL (Task 54): its own tables only (``0540``-``0542``). Every read names the student: a primary key
or ``idx_planner_blocks_slot``."""
from __future__ import annotations

import json

from ...legacy.store import purge as store_purge
from ...legacy.store import row, rows, set_setting, setting


def lock(c):
    """The write lock before the state a write checks is read (as classwork's repo.lock)."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")


# ---------------------------------------------------------------- blocks
BLOCK = "SELECT id, kind, ref, day, start, end FROM planner_blocks "


def blocks(c, sid: int, first: str, last: str) -> list[dict]:
    return rows(c, BLOCK + "WHERE student_id=? AND day BETWEEN ? AND ? ORDER BY day, start", (sid, first, last))


def block(c, sid: int, bid: int):
    return row(c, BLOCK + "WHERE id=? AND student_id=?", (bid, sid))


def day_blocks(c, sid: int, day: str) -> list[dict]:
    return rows(c, BLOCK + "WHERE student_id=? AND day=? ORDER BY start", (sid, day))


def add_block(c, sid: int, kind: str, ref: str, day: str, start: str, end: str, at: str) -> int:
    return c.execute("INSERT INTO planner_blocks(student_id, kind, ref, day, start, end, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?)",
                     (sid, kind, ref, day, start, end, at, at)).lastrowid


def move_block(c, bid: int, day: str, start: str, end: str, at: str):
    c.execute("UPDATE planner_blocks SET day=?, start=?, end=?, updated_at=? WHERE id=?", (day, start, end, at, bid))


def delete_block(c, sid: int, bid: int) -> int:
    return c.execute("DELETE FROM planner_blocks WHERE id=? AND student_id=?", (bid, sid)).rowcount


# ---------------------------------------------------------------- skips
def skips(c, sid: int) -> set[tuple[str, str]]:
    return {(r["kind"], r["ref"]) for r in rows(c, "SELECT kind, ref FROM planner_skips WHERE student_id=?", (sid,))}


def skip_count(c, sid: int) -> int:
    return row(c, "SELECT COUNT(*) n FROM planner_skips WHERE student_id=?", (sid,))["n"]


def add_skip(c, sid: int, kind: str, ref: str, at: str) -> int:
    return c.execute("INSERT OR IGNORE INTO planner_skips(student_id, kind, ref, created_at) VALUES(?,?,?,?)", (sid, kind, ref, at)).rowcount


def delete_skip(c, sid: int, kind: str, ref: str) -> int:
    return c.execute("DELETE FROM planner_skips WHERE student_id=? AND kind=? AND ref=?", (sid, kind, ref)).rowcount


# ---------------------------------------------------------------- preferences
def prefs(c, sid: int) -> dict | None:
    r = row(c, "SELECT digest, data FROM planner_prefs WHERE student_id=?", (sid,))
    if not r:
        return None
    try:
        data = json.loads(r["data"] or "{}")
    except ValueError:
        data = {}
    return {"digest": r["digest"], "data": data if isinstance(data, dict) else {}}


def put_prefs(c, sid: int, digest: int, data: dict, at: str):
    c.execute("INSERT INTO planner_prefs(student_id, digest, data, updated_at) VALUES(?,?,?,?) ON CONFLICT(student_id) "
              "DO UPDATE SET digest=excluded.digest, data=excluded.data, updated_at=excluded.updated_at",
              (sid, digest, json.dumps(data, separators=(",", ":"), sort_keys=True), at))
    c.execute("UPDATE planner_prefs SET digest_day=COALESCE(digest_day, '') WHERE student_id=?", (sid,))   # the digest's index reads ''


def prefs_of(c, sids: list[int]) -> dict[int, dict]:
    """The stored data of these students' preferences (the job reads their muted kinds)."""
    out: dict[int, dict] = {}
    for i in range(0, len(sids), 500):
        part = sids[i:i + 500]
        for r in rows(c, f"SELECT student_id, data FROM planner_prefs WHERE student_id IN ({','.join('?' * len(part))})", tuple(part)):  # nosec B608
            try:
                d = json.loads(r["data"] or "{}")
            except ValueError:
                d = {}
            out[r["student_id"]] = d if isinstance(d, dict) else {}
    return out


# ---------------------------------------------------------------- warnings (B2)
WARN = "SELECT student_id, course_id, kind, level, facts, first_at, updated_at, level_since, notified_level, notify_at FROM planner_warnings "


def course_warnings(c, cid: int) -> dict[tuple[int, str], dict]:
    return {(r["student_id"], r["kind"]): r for r in rows(c, WARN + "WHERE course_id=?", (cid,))}


def student_warnings(c, sid: int) -> list[dict]:
    return rows(c, WARN + "WHERE student_id=? AND level<>'ok' ORDER BY course_id, kind", (sid,))


def put_warning(c, w: dict):
    c.execute("INSERT INTO planner_warnings(student_id, course_id, kind, level, facts, first_at, updated_at, level_since, notified_level, notify_at) "
              "VALUES(:student_id, :course_id, :kind, :level, :facts, :first_at, :updated_at, :level_since, :notified_level, :notify_at) "
              "ON CONFLICT(student_id, course_id, kind) DO UPDATE SET level=excluded.level, facts=excluded.facts, updated_at=excluded.updated_at, "
              "level_since=excluded.level_since, notified_level=excluded.notified_level, notify_at=excluded.notify_at", w)


def drop_warnings(c, cid: int, sids: list[int]) -> int:
    n = 0
    for i in range(0, len(sids), 500):
        part = sids[i:i + 500]
        n += c.execute(f"DELETE FROM planner_warnings WHERE course_id=? AND student_id IN ({','.join('?' * len(part))})", (cid, *part)).rowcount  # nosec B608
    return n


def drop_course(c, cid: int) -> int:
    return c.execute("DELETE FROM planner_warnings WHERE course_id=?", (cid,)).rowcount


def warning_courses(c) -> list[int]:
    """The courses with a warning row: one index step per course, never a walk of every student's rows."""
    return [r["id"] for r in rows(c, "WITH RECURSIVE w(id) AS (SELECT MIN(course_id) FROM planner_warnings UNION ALL "
                                     "SELECT (SELECT MIN(course_id) FROM planner_warnings WHERE course_id > w.id) FROM w WHERE w.id IS NOT NULL) "
                                     "SELECT id FROM w WHERE id IS NOT NULL")]


def settle(c) -> int:
    """End every waiting notice as told, without one (the demo's seed: a level found there tells nobody)."""
    return c.execute("UPDATE planner_warnings SET notified_level=level, notify_at=NULL WHERE notify_at IS NOT NULL").rowcount


# ---------------------------------------------------------------- retention (STA-42)
def purge(c, block_day: str, skipped: str, ok: str) -> tuple[int, int, int]:
    """Blocks of a day before ``block_day``, skips made before ``skipped``, 'ok' warnings unchanged since before ``ok``:
    each by its index, in batches (``store.purge``)."""
    return (store_purge(c, "planner_blocks", "day<?", (block_day,)), store_purge(c, "planner_skips", "created_at<?", (skipped,)),
            store_purge(c, "planner_warnings", "level='ok' AND updated_at<?", (ok,)))


_ENROLLED = ("EXISTS (SELECT 1 FROM enrollments e WHERE e.user_id = w.student_id AND e.course_id = w.course_id "
             "AND (e.begin_date IS NULL OR e.begin_date <= ?) AND (e.end_date IS NULL OR e.end_date > ?))")


def due_courses(c, at: str) -> list[int]:
    """The courses with a notice due."""
    return [r["course_id"] for r in rows(c, "SELECT DISTINCT course_id FROM planner_warnings WHERE notify_at IS NOT NULL AND notify_at <= ?", (at,))]


def due_notices(c, at: str, day: str, but: list[int], limit: int) -> list[dict]:
    """The attendance warnings whose notice is due (STA-12), of active student accounts enrolled that day (STA-07); none of
    the courses ``but``."""
    return rows(c, "SELECT w.student_id, w.course_id, w.kind, w.level, w.notified_level, co.name AS course FROM planner_warnings w "  # nosec B608
                   "JOIN users u ON u.id = w.student_id LEFT JOIN courses co ON co.id = w.course_id WHERE w.notify_at IS NOT NULL AND w.notify_at <= ? "
                   f"AND u.status = 'active' AND +u.role = 'student' AND {_ENROLLED} AND w.course_id NOT IN (SELECT value FROM json_each(?)) "
                   "ORDER BY w.notify_at LIMIT ?", (at, day, day, json.dumps(but), limit))


def stale_notices(c, at: str, day: str, limit: int) -> list[dict]:
    """Due notices of accounts no longer active students or no longer on the course: their wait is ended without a notice."""
    return rows(c, "SELECT w.student_id, w.course_id, w.kind FROM planner_warnings w LEFT JOIN users u ON u.id = w.student_id "  # nosec B608
                   "WHERE w.notify_at IS NOT NULL AND w.notify_at <= ? AND (u.id IS NULL OR u.status <> 'active' OR u.role <> 'student' "
                   f"OR NOT {_ENROLLED}) LIMIT ?", (at, day, day, limit))


def told(c, sid: int, cid: int, kind: str, level: str | None):
    """The notice of a warning sent (``level``) or its wait ended without one (None keeps the level told before)."""
    c.execute("UPDATE planner_warnings SET notify_at=NULL, notified_level=COALESCE(?, notified_level) WHERE student_id=? AND course_id=? AND kind=?",
              (level, sid, cid, kind))


def badge(c, sid: int, day: str) -> int:
    """«Mənim həftəm»'s menu count (B-01): the student's stored warnings not 'ok', of a course they are enrolled in today,
    of a kind they did not mute; one query by the primary key."""
    return row(c, "SELECT COUNT(*) n FROM planner_warnings w JOIN enrollments e ON e.user_id = w.student_id AND e.course_id = w.course_id "
                  "WHERE w.student_id = ? AND w.level <> 'ok' AND (e.begin_date IS NULL OR e.begin_date <= ?) AND (e.end_date IS NULL OR e.end_date > ?) "
                  "AND NOT EXISTS (SELECT 1 FROM planner_prefs p, json_each(p.data, '$.mute') m WHERE p.student_id = w.student_id AND m.value = w.kind)",
               (sid, day, day))["n"]


# ---------------------------------------------------------------- the jobs' pointers and the digest
def pointer(c, key: str, default=None):
    return setting(c, key, default)


def set_pointer(c, key: str, value):
    set_setting(c, key, value)


def digest_due(c, day: str, limit: int) -> list[int]:
    """Students who asked for the morning digest and were not given today's (``idx_planner_prefs_digest``)."""
    return [r["student_id"] for r in rows(c, "SELECT p.student_id FROM planner_prefs p JOIN users u ON u.id = p.student_id "
                                             "WHERE p.digest = 1 AND p.digest_day < ? AND u.status = 'active' AND +u.role = 'student' "
                                             "ORDER BY p.digest_day, p.student_id LIMIT ?", (day, limit))]


def digest_given(c, sid: int, day: str):
    c.execute("UPDATE planner_prefs SET digest_day=? WHERE student_id=?", (day, sid))
