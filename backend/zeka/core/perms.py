"""Roles and permissions (tasks/todo.md, Task 13). Pure data: which role holds which permission.

A user has one primary role (``users.role``) and may hold more through ``role_grants`` (with a scope such as a faculty).
A session acts in one of them at a time (``sessions.role``). Routes declare either ``roles=(...)`` or ``perm="..."``;
the router turns a permission into the roles that hold it, so both are checked the same way.

Club leaders and moderators are not roles: a club leader is a field of the club (Task 35, an object-level check), and
moderation is the permissions below.
"""
from __future__ import annotations

ROLES = ("student", "teacher", "dept_head", "office", "academic_office", "proctor", "leader", "admin")
STAFF_ROLES = tuple(r for r in ROLES if r != "student")

# Permission -> roles holding it by default. The owner confirms the moderation split at Checkpoint B (SPEC, Open Q 24).
PERMS: dict[str, tuple[str, ...]] = {
    "qa.moderate": ("office", "admin"),
    "community.moderate": ("office", "admin"),            # plus the leader of a club, inside that club (Task 35)
    "roles.grant": ("admin",),
    "users.manage": ("admin",),
    "directory.read": STAFF_ROLES,                         # structure lists (Task 15)
    "directory.manage": ("admin", "academic_office"),      # create, change, deactivate structure and terms
    # Task 15, slice 2. Who enters status orders on screen is the owner's decision (SPEC, Open Q 17); until then only the
    # academic office. Reading them: the registry offices, leadership, and a dean's office for its own faculty.
    "students.status": ("academic_office",),
    "students.status.read": ("academic_office", "admin", "office", "leader"),
    "timetable.manage": ("admin", "academic_office"),     # timetable rows, making lessons, cancelling and moving them (Task 19)
    # Task 48: the builder's inputs, readiness and published versions, scoped (faculty, department, course); publishing a
    # version is the official act of an unscoped academic office, never the administrator's (design C2, question Q4)
    "timetable.prepare": ("academic_office", "office", "dept_head", "admin"),
    "timetable.publish": ("academic_office",),
    # Task 20: attendance after the teacher's window, imported rows and opening balances, a lesson's substitute teacher;
    # a department head scoped to departments acts on their courses only. Never a score: only the unit's teacher writes
    # one (Task 49, SA-04). The administrator is a technical role: it reads the academic record and never writes it (the
    # owner's decision, Task 49: separation of duties)
    "journal.correct": ("dept_head",),
    # Task 49: a group's grade statement is closed by its faculty's dean's office; a correction after the close is approved
    # by the dean's office, then the academic office, with an order its registry holds; the ledger's alerts are read by
    # the academic office, leadership and the administrator, and acknowledged by the academic office only
    "journal.close": ("office",),
    "journal.approve": ("office", "academic_office"),
    "orders.manage": ("academic_office",),
    "integrity.read": ("academic_office", "leader", "admin"),
    "integrity.ack": ("academic_office",),
    # Task 32: the campus knowledge base (articles, versions, review dates); who edits it is the owner's call (SPEC, Open Q 24)
    "kb.manage": ("academic_office", "admin"),
    "clubs.approve": ("office", "admin"),                 # a dean's office approves a club (Task 35)
    "integration.manage": ("admin",),                     # API keys, webhooks, exports, the apps page (Task 37)
    # Task 40: deciding a person's request to delete their data. The registry office keeps the academic records the law
    # requires, so it judges what may go; the administrator runs the system and does not decide (the owner confirms it).
    "privacy.decide": ("academic_office",),
    # Task 52 (messaging, final plan §1.14): the queue of reported messages; never a general reading of conversations
    "messaging.moderate": ("academic_office",),
}

SCOPE_TYPES = ("faculty", "department", "course")


def roles_for(perm: str) -> tuple[str, ...]:
    """The roles holding ``perm``; an unknown permission is a programming error, caught when the route is declared."""
    if perm not in PERMS:
        raise KeyError(f"unknown permission {perm!r}: add it to zeka.core.perms.PERMS")
    return PERMS[perm]


def has(role: str, perm: str) -> bool:
    return role in PERMS.get(perm, ())
