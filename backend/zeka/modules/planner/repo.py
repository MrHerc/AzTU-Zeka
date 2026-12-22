"""The planner's SQL (Task 54): its own tables only (``0540_planner.sql``). Every read names the student: a primary key
or ``idx_planner_blocks_slot``."""
from __future__ import annotations

import json

from ...legacy.store import row, rows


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
