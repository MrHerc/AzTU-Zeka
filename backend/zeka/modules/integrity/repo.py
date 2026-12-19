"""SQL of the integrity alerts and the ledger's roots (Task 49)."""
from __future__ import annotations

from ...legacy.store import row, rows


def bump(c, rule: str, actor_id: int | None, course_id: int | None, hour: str, at: str) -> bool:
    """One more of an alert already raised this hour for the same rule, actor and course; False when there is none."""
    return c.execute("UPDATE integrity_alerts SET count=count+1, last_at=? WHERE rule=? AND IFNULL(actor_id, 0)=? AND IFNULL(course_id, 0)=? "
                     "AND hour=?", (at, rule, actor_id or 0, course_id or 0, hour)).rowcount == 1


def add(c, v: dict) -> int:
    return c.execute("INSERT INTO integrity_alerts(rule, severity, actor_id, course_id, subject_id, detail, hour, count, first_at, last_at, "
                     "request_id) VALUES(:rule, :severity, :actor_id, :course_id, :subject_id, :detail, :hour, 1, :at, :at, :request_id)",
                     v).lastrowid


def alert(c, aid: int):
    return row(c, "SELECT * FROM integrity_alerts WHERE id=?", (aid,))


NOT_ADMIN = "id NOT IN (SELECT id FROM users WHERE role='admin' UNION SELECT user_id FROM role_grants WHERE role='admin')"


def holders(c, role: str, unscoped: bool = True) -> list[int]:
    """Active accounts holding ``role`` as their primary role or by a grant (``unscoped``: a grant without a scope only,
    which for the academic office means the whole university), never one that also holds the administrator's role: the
    one an alert may be about is not the one told of it."""
    scope = "AND g.scope_type IS NULL " if unscoped else ""
    return [r["id"] for r in rows(c, f"SELECT id FROM (SELECT id FROM users WHERE role=? AND status='active' UNION SELECT u.id FROM "  # nosec B608
                                     f"role_grants g JOIN users u ON u.id=g.user_id WHERE g.role=? {scope}AND u.status='active') "
                                     f"WHERE {NOT_ADMIN} ORDER BY 1", (role, role))]


def add_root(c, day: str, kind: str, seq: int, mac: str, at: str) -> int:
    return c.execute("INSERT INTO integrity_roots(day, kind, seq, mac, at) VALUES(?,?,?,?,?)", (day, kind, seq, mac, at)).lastrowid


def root_sunk(c, rid: int, at: str):
    c.execute("UPDATE integrity_roots SET sink_at=? WHERE id=? AND sink_at IS NULL", (at, rid))


def course_code(c, course_id: int) -> str | None:
    r = row(c, "SELECT code FROM courses WHERE id=?", (course_id,))
    return r["code"] if r else None
