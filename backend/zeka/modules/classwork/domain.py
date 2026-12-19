"""Classwork (Task 22; Task 50, classroom): assignments, a student's work on them and what the student sees. No I/O.

A teacher sets an assignment of a course: text, due time, maximum score, the grade component it counts toward and what a
late submission is ('mark': accepted and marked late, 'refuse': not accepted). A graded submission's score goes to that
component: the sum of the student's graded assignments of the component, never above the component's maximum.

A student's work moves through the states of ``state`` (docs/plans/classroom/final-plan.md §2): assigned, missing (the
effective due time passed without a submission), submitted (marked late when after it), graded (the teacher's view
only: the student still sees "submitted"), returned (the score and the feedback are open to the student) and revision
(sent back for another version). The effective due time is the revision's own one, else the student's extension, else
the group's, else the assignment's. Every answer a student receives about their work goes through ``student_view``
(SA-06): the score and the feedback are not in it until the work is returned.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime

from ...core.i18n import E

LATE_RULES = ("mark", "refuse")
DUE = re.compile(r"^\d{4}-\d{2}-\d{2}T([01]\d|2[0-3]):[0-5]\d$", re.ASCII)        # local university time, minutes
STATES = ("assigned", "missing", "submitted", "graded", "returned", "revision")
TEXT_MAX = 20000
MAX_FILES = 10                                   # files of one version (decision 11)
MAX_TOTAL = 50 * 1024 * 1024                     # their sum
COMMENT_MAX = 2000
RETURNED_ONLY = ("score", "feedback", "graded_at", "graded_by", "rubric_marks", "score_reason")   # SA-06
STUDENT_KEYS = ("id", "assignment_id", "submitted_at", "late", "version_no", "returned_at", "revision_at", "revision_note",
                "revision_due")


def assignment_input(body, components: dict[str, float]) -> tuple[dict, dict | None]:
    """title, body, due_at, max_score, component, late_rule; ``components``: {name: maximum} the score may count toward."""
    title = " ".join(str(body.get("title") or "").split())
    text = str(body.get("body") or "").strip()
    if not 2 <= len(title) <= 200:
        return {}, E("«{field}» sahəsi 2–200 simvol olmalıdır", field="title")
    if not 1 <= len(text) <= TEXT_MAX:
        return {}, E("Tapşırığın mətnini yazın")
    due = body.get("due_at")
    if not (isinstance(due, str) and DUE.fullmatch(due) and _real_date(due)):
        return {}, E("Son tarix İİİİ-AA-GGTSS:DD formatında olmalıdır")
    comp = body.get("component")
    if not isinstance(comp, str) or comp not in components:
        return {}, E("Komponent fənnin sxemində yoxdur: {x}", x=str(comp))
    mx = body.get("max_score")
    if isinstance(mx, bool) or not isinstance(mx, (int, float)) or not 0 < mx <= components[comp]:
        return {}, E("Maksimum bal 0-dan böyük və komponentin maksimumundan ({n}) çox olmamalıdır", n=components[comp])
    rule = body.get("late_rule") or "mark"
    if rule not in LATE_RULES:
        return {}, E("Gecikmə qaydası: qeyd et və ya qəbul etmə")
    return {"title": title, "body": text, "due_at": due, "max_score": float(mx), "component": comp, "late_rule": rule}, None


def _real_date(due: str) -> bool:
    try:
        datetime.strptime(due, "%Y-%m-%dT%H:%M")
        return True
    except ValueError:                                  # 2026-02-31
        return False


def is_late(submitted_at: str, due_at: str) -> bool:
    """``submitted_at`` is an ISO time with seconds; ``due_at`` is to the minute and includes that minute."""
    return submitted_at[:16] > due_at


def component_total(scores: list[float], maximum: float) -> float | None:
    return round(min(sum(scores), maximum), 2) if scores else None


def effective_due(due_at: str, group_due: str | None = None, student_due: str | None = None, revision_due: str | None = None) -> str:
    """The due time that counts for one student: a revision's own, else the student's extension, else the group's."""
    return revision_due or student_due or group_due or due_at


def state(sub: dict | None, due: str, now: str) -> str:
    """The teacher's view of a student's work; ``due`` the effective due time, ``now`` the local time (ISO)."""
    if sub and sub.get("revision_at"):
        return "revision"
    if sub and sub.get("score") is not None:
        return "returned" if sub.get("returned_at") else "graded"
    if sub and sub.get("submitted_at"):
        return "submitted"
    return "missing" if now[:16] > due else "assigned"


def student_state(sub: dict | None, due: str, now: str) -> str:
    """The student's view: a score not yet returned is not there."""
    s = state(sub, due, now)
    if s != "graded":
        return s
    return "submitted" if sub and sub.get("submitted_at") else ("missing" if now[:16] > due else "assigned")


def student_view(sub: dict | None, due: str, now: str) -> dict | None:
    """The one form of a submission a student is given (SA-06): the score, the feedback and who graded it only once the
    work is returned; the state as the student sees it."""
    if not sub:
        return None
    out = {k: sub.get(k) for k in STUDENT_KEYS}
    if sub.get("returned_at") and not sub.get("revision_at"):
        out.update({k: sub[k] for k in RETURNED_ONLY if k in sub})
    out["state"] = student_state(sub, due, now)
    return out


def receipt(assignment_id: int, student_id: int, version_no: int, submitted_at: str, text: str | None, file_hashes: list[str]) -> str:
    """The SHA-256 of what was handed in and when (SA-20): the student keeps it, the teacher's page recomputes it."""
    doc = [assignment_id, student_id, version_no, submitted_at, hashlib.sha256((text or "").encode("utf-8")).hexdigest(), sorted(file_hashes)]
    return hashlib.sha256(json.dumps(doc, separators=(",", ":")).encode("ascii")).hexdigest()


def work_input(body) -> tuple[str | None, list[int], dict | None]:
    """A version's text and file ids: at most ``TEXT_MAX`` characters, ``MAX_FILES`` distinct ids, one of the two."""
    raw = body.get("text")
    if raw is not None and not isinstance(raw, str):
        return None, [], E("Yanlış dəyər: {field}", field="text")
    text = (raw or "").strip() or None
    if text and len(text) > TEXT_MAX:
        return None, [], E("Mətn ən çox {n} simvol ola bilər", n=TEXT_MAX)
    ids = body.get("file_ids")
    if ids is None:
        ids = []
    if not isinstance(ids, list) or any(isinstance(x, bool) or not isinstance(x, int) or x <= 0 for x in ids):
        return None, [], E("Yanlış dəyər: {field}", field="file_ids")
    if len(set(ids)) > MAX_FILES:
        return None, [], E("Ən çox {n} fayl əlavə etmək olar", n=MAX_FILES)
    if not text and not ids:
        return None, [], E("Mətn yazın və ya fayl əlavə edin")
    return text, list(dict.fromkeys(ids)), None


def comment_input(body) -> tuple[str, dict | None]:
    raw = body.get("body")
    if not isinstance(raw, str) or not raw.strip():
        return "", E("Şərhi yazın")
    text = raw.strip()
    if len(text) > COMMENT_MAX:
        return "", E("Şərh ən çox {n} simvol ola bilər", n=COMMENT_MAX)
    return text, None
