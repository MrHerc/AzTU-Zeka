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
import unicodedata
from datetime import datetime, timedelta

from ...core.i18n import E

LATE_RULES = ("mark", "refuse")
DUE = re.compile(r"^\d{4}-\d{2}-\d{2}T([01]\d|2[0-3]):[0-5]\d$", re.ASCII)        # local university time, minutes
STATES = ("assigned", "missing", "submitted", "graded", "returned", "revision")
TEXT_MAX = 20000
MAX_FILES = 10                                   # files of one version (decision 11)
MAX_TOTAL = 50 * 1024 * 1024                     # their sum
COMMENT_MAX = 2000
FEEDBACK_MAX = 5000
NOTE_MAX = 2000
POST_MAX = 10000
MAX_TARGETS = 50
MAX_STUDENTS = 500                               # ids of one bulk request (SA-42)
NOTICE = timedelta(hours=24)                     # a shortened due time leaves at least this much (decision 16)
RETURNED_ONLY = ("score", "feedback", "graded_at", "graded_by", "rubric_marks", "score_reason")   # SA-06
STUDENT_KEYS = ("id", "assignment_id", "submitted_at", "late", "version_no", "returned_at", "revision_at", "revision_note",
                "revision_due")


def assignment_input(body, components: dict[str, float]) -> tuple[dict, dict | None]:
    """title, body, due_at, max_score, component, late_rule; ``components``: {name: maximum} the score may count toward."""
    title = plain(" ".join(str(body.get("title") or "").split()))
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


def plain(text: str) -> str:
    """A one-line name without control and direction characters (SA-42: U+202E cannot turn a title around)."""
    return "".join(ch for ch in text if unicodedata.category(ch)[0] != "C")


def due_input(due) -> str | None:
    return due if isinstance(due, str) and DUE.fullmatch(due) and _real_date(due) else None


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
    """The due time that counts for one student: a revision's own, else the latest of the assignment's, the group's
    extension and the student's own (an extension never takes time away when the assignment's due time moves later)."""
    return revision_due or max(x for x in (due_at, group_due, student_due) if x)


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


# ---------------------------------------------------------------- the teacher's side (CW-20, CW-21)
def targets_input(raw) -> tuple[list[tuple[int, int | None]] | None, dict | None]:
    """An assignment's or a post's targets: [{group_id, subgroup?}], at most ``MAX_TARGETS``; [] is the whole course,
    None (not given) leaves them as they are. A subgroup of a group also named whole is the whole group."""
    if raw is None:
        return None, None
    if not isinstance(raw, list) or len(raw) > MAX_TARGETS:
        return None, E("Yanlış dəyər: {field}", field="targets")
    out: set[tuple[int, int | None]] = set()
    for t in raw:
        g = t.get("group_id") if isinstance(t, dict) else None
        s = t.get("subgroup") if isinstance(t, dict) else None
        if not isinstance(g, int) or not _id(g) or (s is not None and (isinstance(s, bool) or not isinstance(s, int) or not 1 <= s <= 9)):
            return None, E("Yanlış dəyər: {field}", field="targets")
        out.add((g, s))
    return sorted(((g, s) for g, s in out if s is None or (g, None) not in out), key=lambda x: (x[0], x[1] or 0)), None


def ids_input(raw, field: str, most: int) -> tuple[list[int], dict | None]:
    """A list of row ids (distinct, in order), at most ``most``."""
    if not isinstance(raw, list) or len(raw) > most or not all(_id(x) for x in raw):
        return [], E("Yanlış dəyər: {field}", field=field)
    return list(dict.fromkeys(raw)), None


def _id(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2 ** 63


def reaches(scope: list[tuple[list[int], int | None]], course_groups: list[int], group: int, subgroup: int | None) -> bool:
    """Whether a teacher's units reach all of a target: the group (any of the course's for a unit naming none) and, for a
    unit of one subgroup, that subgroup only."""
    return any((group in groups if groups else group in course_groups) and (sub is None or sub == subgroup) for groups, sub in scope)


def whole_course(scope: list[tuple[list[int], int | None]], course_groups: list[int]) -> bool:
    """Whether a teacher's units reach every student of the course (a lecturer): only they may aim at the whole course."""
    return any(not groups and sub is None for groups, sub in scope) or (
        bool(course_groups) and all(reaches(scope, course_groups, g, None) for g in course_groups))


def edit_problem(old: dict, new: dict, handed_in: bool, ever_graded: bool, now: str) -> dict | None:
    """Decision 16 and SA-22: a due time moves later at any time, earlier only while nobody has handed anything in and
    with at least a day's notice; the maximum and the component stay once a score is given; a late submission stops
    being accepted only before the first one."""
    if new["due_at"] < old["due_at"]:
        if handed_in:
            return E("Təhvil verən var: son tarixi yalnız uzatmaq olar")
        if datetime.strptime(new["due_at"], "%Y-%m-%dT%H:%M") < datetime.fromisoformat(now[:19]) + NOTICE:
            return E("Son tarixi qısaltmaq olar yalnız yeni tarixə ən azı 24 saat qalırsa")
    if ever_graded and (new["max_score"] != old["max_score"] or new["component"] != old["component"]):
        return E("Qiymət verildikdən sonra maksimum bal və komponent dəyişmir")
    if handed_in and old["late_rule"] == "mark" and new["late_rule"] == "refuse":
        return E("Təhvil verən var: gecikmiş göndərişi qəbul etməmək qaydası indi qoyula bilməz")
    return None


def score_input(v, maximum: float) -> tuple[float | None, dict | None]:
    """A score between 0 and the assignment's maximum (SA-21: never a bool, NaN or infinity)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not 0 <= v <= maximum:
        return None, E("Bal 0 ilə {max} arasında olmalıdır", max=maximum)
    return round(float(v), 2), None


def text_input(raw, field: str, most: int) -> tuple[str | None, dict | None]:
    """A free text of at most ``most`` characters; empty is None."""
    if raw is not None and not isinstance(raw, str):
        return None, E("Yanlış dəyər: {field}", field=field)
    text = (raw or "").strip() or None
    if text and len(text) > most:
        return None, E("Mətn ən çox {n} simvol ola bilər", n=most)
    return text, None


def counts(states: list[str]) -> dict[str, int]:
    out = dict.fromkeys(STATES, 0)
    for s in states:
        out[s] += 1
    return out


def in_targets(student: dict, targets: list[dict]) -> bool:
    """``repo._audience``'s target rule for one student (``group_id``: the effective group): no target is the whole course."""
    return not targets or any(t["group_id"] == student["group_id"] and (t["subgroup"] is None or t["subgroup"] == student["subgroup"])
                              for t in targets)
