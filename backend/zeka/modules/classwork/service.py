"""Classwork (Task 22; Task 50, classroom): assignments set by a course's teachers, the work their students hand in, version
by version with files and a private comment thread, graded into the journal.

Who sees what (SA-02): a teacher reaches the students of their own teaching units only (``scope``: the units' groups and
subgroups through ``timetable.service.audience``; every student for the course's teacher when the course has no unit);
admin, the offices and the leadership reach nothing here (the routes refuse their roles). A student reaches a published
assignment they are in the audience of today (``repo.audience``) and their own work. Anything outside that is answered
as missing, whatever the reason (SA-03). A score reaches the journal only through ``journal.service``.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess  # nosec B404: textx.py only, fixed argv
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ...core import jobs
from ...core.i18n import S_, E, Lit, T3, date3
from ...core.web import HTTPError
from ...legacy import pdftext, store
from ...legacy.store import audit, iso, notify, now
from ..comms import service as comms
from ..exam import service as exam
from ..journal import service as journal
from ..syllabus import service as syllabus
from ..timetable import domain as rules
from ..timetable import service as timetable
from . import domain, filecheck, repo

TEACHERS = ("teacher", "dept_head")
MIN = "%Y-%m-%dT%H:%M"                             # a due time: local university time to the minute
PURPOSES = ("submission", "material")              # a student's work; a teacher's file of an assignment or a post
ORPHAN_AFTER = timedelta(hours=24)
MATERIAL_MAX = store.MAX_FILE                       # a teacher's file of an assignment or a post (decision 11)
DISK_FREE = (5 * 2 ** 30, 0.05)                    # an upload needs 5 GB and 5% of the data disk free (SA-12)


def _today() -> str:
    return now().date().isoformat()


def _components(c, co: dict) -> dict[str, float]:
    """The components a score may count toward: every column of the grade table but attendance and the exam."""
    return {x["key"]: x["max"] for x in journal.columns(c, co) if x["kind"] == "component"}


def _component_list(c, co: dict) -> list[dict]:
    """``_components`` for a page: the key an assignment names, the name shown (in the reader's language, as the journal's
    columns) and the maximum."""
    return [{"key": x["key"], "name": x["name"], "max": x["max"]} for x in journal.columns(c, co) if x["kind"] == "component"]


# ---------------------------------------------------------------- scope (S1, SA-02)
def scope(c, user, co: dict) -> list[tuple[list[int], int | None]] | None:
    """What a teacher covers in a course: [(groups, subgroup)] of their own active units (a unit without a teacher is the
    course teacher's; one without groups covers every group); every student, [([], None)], for the course's teacher
    when the course has no unit; None: nothing. The session's role counts: a teacher grant without a unit gives nothing.
    The grade journal's own rule (Task 49, S1; SA-37): the students whose scores the user writes (``_unit_scopes`` is
    its form for every course at once)."""
    return journal.unit_scope(c, user, co)


def covers(sc: list | None, student: dict | None) -> bool:
    return bool(sc and student) and any(rules.attends(student, groups, sub) for groups, sub in sc or [])  # type: ignore[arg-type]


def _teaching(c, user, course_id: int):
    """(course, scope) when the user teaches some of its students, else None."""
    co = repo.course(c, course_id)
    sc = scope(c, user, co) if co else None
    return (co, sc) if sc else None


def _mine(c, user, aid: int, archived: bool = False):
    """(assignment, course, scope) of a teacher's course; None otherwise (a draft too: the teacher sees their drafts;
    an archived one with ``archived``)."""
    a = repo.assignment(c, aid, archived)
    t = _teaching(c, user, a["course_id"]) if a else None
    return (a, *t) if t else None


def _for_student(c, user, aid: int):
    """(assignment, the student's audience row) when the assignment is published and the student is in its audience
    today; None otherwise: a draft, another group's work, an ended enrolment and no such id read the same (SA-03)."""
    if user["role"] != "student":
        return None
    a = repo.assignment(c, aid)
    if not a or not a["published_at"]:
        return None
    me = repo.audience(c, a["course_id"], _today(), aid, user["id"])
    return (a, me[0]) if me else None


def _due(a: dict, student: dict, sub: dict | None, exts: list[dict] | None = None) -> str:
    revision = sub.get("revision_due") if sub else None
    if not exts:                                    # the common case, once per student and assignment on the cards
        return max(revision or "", a["due_at"])
    own = next((x["due_at"] for x in exts if x["student_id"] == student["id"]), None)
    grp = next((x["due_at"] for x in exts if x["student_id"] is None and x["group_id"] == student["group_id"]), None)
    return domain.effective_due(a["due_at"], grp, own, revision)


PUBLIC = ("id", "course_id", "course", "course_code", "title", "body", "due_at", "max_score", "component", "late_rule", "week", "topic",
          "published_at", "rubric")


# ---------------------------------------------------------------- assignments
def list_for(c, user, course_id: int) -> list[dict] | None:
    """A teacher's view (with the counts of their own students) or a student's (with their own work); None for anyone else."""
    t = _teaching(c, user, course_id)
    if t:
        co, sc = t
        day = _today()
        mine = {s["id"] for s in repo.audience(c, course_id, day) if covers(sc, s)}
        subs = repo.course_submissions(c, course_id)
        out = []
        for a in repo.of_course(c, course_id):
            own = [s for s in subs if s["assignment_id"] == a["id"] and s["student_id"] in mine]
            out.append({**a, "submitted": sum(1 for s in own if s["submitted_at"]), "graded": sum(1 for s in own if s["score"] is not None)})
        return out
    if user["role"] != "student" or not repo.audience(c, course_id, _today(), None, user["id"]):
        return None
    t_now = iso(now())
    out = []
    for w in repo.work_of(c, user["id"], _today(), course_id):
        sub = _sub_of_work(w)
        due = domain.effective_due(w["due_at"], w["group_due"], w["student_due"], w["revision_due"])
        out.append({**{k: w[k] for k in PUBLIC if k in w}, "due_at": due, "assigned_due_at": w["due_at"],
                    "submission": domain.student_view(sub, due, t_now), "state": domain.student_state(sub, due, t_now)})
    return sorted(out, key=lambda x: (x["due_at"], x["id"]))


def _sub_of_work(w: dict) -> dict | None:
    if not w["sub_id"]:
        return None
    return {**{k: w[k] for k in domain.STUDENT_KEYS if k in w}, "id": w["sub_id"], **{k: w[k] for k in domain.RETURNED_ONLY if k in w}}


def create(c, user, course_id: int, body, gate=None) -> tuple[str, object]:
    """A new assignment for the teacher's own students (their groups by default, chosen ones within them with
    ``targets``), with the teacher's files; its students are told. ``gate()``: the rate limit, counted only for a valid
    assignment (SA-40)."""
    t = _teaching(c, user, course_id)
    if not t:
        return "missing", None
    co, sc = t
    values, problem = _values(c, user, co, body)
    if problem:
        return "invalid", problem
    at = iso(now())
    how, problem = domain.publish_input(body, values["due_at"], at)
    if problem or how is None:
        return "invalid", problem
    targets, problem = _targets(c, co, sc, body.get("targets"))
    if problem:
        return "invalid", problem
    files, problem = _materials(c, user, body.get("file_ids"), 0)
    if problem:
        return "invalid", problem
    if gate:
        gate()
    aid = repo.insert(c, course_id, values, user["id"], at, how[0] == "now", how[1])
    repo.set_targets(c, aid, _own_groups(c, co, sc) if targets is None else targets)
    repo.attach(c, "assignment_files", "assignment_id", aid, files)
    audit(c, user["id"], "assignment_create", "course", f"#{course_id} · {values['title']} · {how[0]} {how[1] or ''}".rstrip())
    announce(c, repo.assignment(c, aid), co)
    return "ok", teacher_view(c, user, aid)


def _values(c, user, co: dict, body, old: dict | None = None) -> tuple[dict, dict | None]:
    """An assignment's fields from a request (``old``: the stored ones a field not sent keeps): the base fields, the rubric
    checked against the maximum (decision 19) and the syllabus week with its topic's text (CW-41)."""
    keys = ("title", "body", "due_at", "max_score", "component", "late_rule")
    merged = {k: (body[k] if k in body else old[k]) for k in keys} if old else body
    values, problem = domain.assignment_input(merged, _components(c, co))
    if problem:
        return {}, problem
    rubric, problem = domain.rubric_input(body["rubric"] if "rubric" in body else domain.rubric_of(old and old["rubric"]),
                                          values["max_score"])
    if problem:
        return {}, problem
    values["rubric"] = _rubric_text(rubric)
    if "week" in body and not (old and old["week"] == body["week"]):
        week, problem = domain.week_input(body["week"], _plan(c, user, co["id"]) if body["week"] is not None else [])
        if problem or week is None:
            return {}, problem
        values["week"], values["topic"] = week
    else:                                                   # a link kept keeps its topic's text, whatever the syllabus says now
        values["week"], values["topic"] = (old["week"], old["topic"]) if old else (None, None)
    return values, None


def _rubric_text(rubric: dict | None) -> str | None:
    """A rubric as stored: as ``domain.rubric_input`` gives it (points as floats), so a stored one reads back the same."""
    return json.dumps(rubric, ensure_ascii=False, separators=(",", ":")) if rubric else None


def _plan(c, user, course_id: int) -> list[dict]:
    """The weeks of the course's published syllabus, read through the syllabus's service only (CW-41); [] without one."""
    pub = syllabus.published_for(c, user, course_id)
    plan = ((pub or {}).get("data") or {}).get("plan") or []
    return [p for p in plan if isinstance(p, dict) and isinstance(p.get("week"), int)]


def weeks(c, user, course_id: int) -> dict | None:
    """GET /api/courses/{id}/weeks: the published plan's weeks and topics an assignment may be linked to."""
    if not _teaching(c, user, course_id):
        return None
    plan = _plan(c, user, course_id)
    return {"weeks": [{"week": p["week"], "topic": p.get("topic") if isinstance(p.get("topic"), str) else None} for p in plan],
            "published": bool(plan)}


def copy_sources(c, user, course_id: int) -> list[dict] | None:
    """GET /api/courses/{id}/assignments/sources: the teacher's own assignments of this course's code, of any term (CW-42)."""
    t = _teaching(c, user, course_id)
    if not t:
        return None
    return [{**x, "has_rubric": bool(x["has_rubric"])} for x in repo.copy_sources(c, user["id"], t[0]["code"])]


def copy(c, user, course_id: int, body, gate=None) -> tuple[str, object]:
    """POST /api/courses/{id}/assignments/copy {source_id, due_at, title?}: a draft of the teacher's own earlier assignment
    of the same course code (decision 23): its title, text, files, rubric, maximum, component and late rule, and its week
    when this course's published plan has it (the topic read from this plan). The due time is the teacher's confirmed
    one; no submission, score, extension or target is copied (the teacher's own groups, as for a new one). Always a draft
    (SA-07): the teacher reviews it and publishes it."""
    t = _teaching(c, user, course_id)
    if not t or not domain.ids_input([body.get("source_id")], "source_id", 1)[0]:
        return "missing", None
    co, sc = t
    src = repo.assignment(c, body["source_id"], archived=True)
    if not src or src["created_by"] != user["id"] or src["course_code"] != co["code"]:
        return "missing", None
    if not domain.due_input(body.get("due_at")):
        return "invalid", E("Yeni son tarixi təsdiqləyin")
    fields = {k: src[k] for k in ("title", "body", "max_score", "component", "late_rule")}
    fields.update({k: body[k] for k in ("title", "due_at", "max_score", "component") if k in body})
    values, problem = domain.assignment_input(fields, _components(c, co))
    if problem:
        return "invalid", problem
    rubric, problem = domain.rubric_input(domain.rubric_of(src["rubric"]), values["max_score"])
    if problem:
        return "invalid", problem
    values["rubric"] = _rubric_text(rubric)
    hit = next((p for p in _plan(c, user, course_id) if p["week"] == src["week"]), None) if src["week"] else None
    values["week"], values["topic"] = domain.week_input(src["week"], [hit])[0] if hit else (None, None)  # type: ignore[misc]
    if gate:
        gate()
    at = iso(now())
    aid = repo.insert(c, course_id, values, user["id"], at, False, None, src["id"])
    repo.set_targets(c, aid, _own_groups(c, co, sc))
    repo.attach(c, "assignment_files", "assignment_id", aid, [f["id"] for f in repo.files_of_assignment(c, src["id"])])
    audit(c, user["id"], "assignment_copy", "course", f"#{course_id} · #{src['id']} → #{aid} · {values['title']}")
    return "ok", teacher_view(c, user, aid)


def announce(c, a: dict, co: dict) -> int:
    """«Yeni tapşırıq» to the students the assignment is for today, at its publication (CW-31)."""
    return _tell(c, a, [s["id"] for s in repo.audience(c, co["id"], _today(), a["id"])], "assignment",
                 T3("Yeni tapşırıq: {title}", title=Lit(a["title"])), T3("{course} · son tarix {due}", course=Lit(co["code"]), due=_when(a["due_at"])))


def _when(due: str) -> dict:
    return date3(datetime.strptime(due, MIN), time=True)


def _tell(c, a: dict, ids: list[int], kind: str, title, body, email: bool = True) -> int:
    """A notification about an assignment to some of its students, linked to its page; nothing while it is not published
    (SA-07: a draft or a scheduled one tells nobody); a crowd by the fan-out job (SA-40). The title and the text carry
    names and times only, never a score, a feedback, a comment or a note (SA-33)."""
    if not a.get("published_at") or not ids:
        return 0
    return comms.notify_many(c, ids, kind, title, body, f"/student/work/{a['id']}", email=email)


def _targets(c, co: dict, sc: list, raw) -> tuple[list | None, dict | None]:
    """Targets a teacher chose: each within their own units (SA-22); the whole course ([]) only for one whose units reach
    all of it. None: not given."""
    targets, problem = domain.targets_input(raw)
    if problem or targets is None:
        return None, problem
    groups = repo.course_groups(c, co["id"])
    if not targets:
        return ([], None) if domain.whole_course(sc, groups) else (None, E("Tapşırığı yalnız öz qruplarınıza verə bilərsiniz"))
    if not all(domain.reaches(sc, groups, g, sub) for g, sub in targets):
        return None, E("Tapşırığı yalnız öz qruplarınıza verə bilərsiniz")
    return targets, None


def _materials(c, user, raw, held: int) -> tuple[list[int], dict | None]:
    """The teacher's own classwork files to attach (``held``: how many the object already has)."""
    if raw is None:
        return [], None
    ids, problem = domain.ids_input(raw, "file_ids", domain.MAX_FILES)
    if problem:
        return [], problem
    if held + len(ids) > domain.MAX_FILES:
        return [], E("Ən çox {n} fayl əlavə etmək olar", n=domain.MAX_FILES)
    if ids and len(repo.own_materials(c, user["id"], ids)) != len(ids):
        return [], E("Fayl tapılmadı və ya bu işə aid deyil")
    return ids, None


def _own_groups(c, co: dict, sc: list) -> list[tuple[int, int | None]]:
    """An assignment's targets by default: none (the whole course) for a teacher who covers every group of it whole (a
    lecturer), else the groups (and subgroups) of the teacher's own units, so a seminar teacher's assignment reaches
    their own students only."""
    if any(not groups and sub is None for groups, sub in sc):
        return []
    course = repo.course_groups(c, co["id"])
    out = {(g, sub) for groups, sub in sc for g in (groups or course)}
    if all((g, None) in out for g in course):
        return []
    return sorted(out, key=lambda x: (x[0], x[1] or 0))


def teacher_view(c, user, aid: int) -> dict | None:
    m = _mine(c, user, aid, archived=True)
    if not m:
        return None
    a, co, sc = m
    day, t_now = _today(), iso(now())
    students = [s for s in repo.audience(c, co["id"], day, aid) if covers(sc, s)]
    subs = {s["student_id"]: s for s in repo.submissions_of(c, aid)}
    exts = repo.extensions(c, aid)
    counts = dict.fromkeys(domain.STATES, 0)
    for s in students:
        counts[domain.state(subs.get(s["id"]), _due(a, s, subs.get(s["id"]), exts), t_now)] += 1
    return {**a, "rubric": domain.rubric_of(a["rubric"]), "targets": repo.targets(c, aid), "files": repo.files_of_assignment(c, aid),
            "students": len(students), "counts": counts,
            "archived": not a["active"], "can_edit": user["id"] in (a["created_by"], co["teacher_id"]), "groups": _groups_of(c, co, sc),
            "ever_graded": repo.ever_graded(c, aid), "handed_in": repo.handed_in(c, aid)}


def audience_of(c, user, aid: int) -> tuple[dict, set[int]] | None:
    """(the assignment, the ids of its students this teacher covers) for one of the teacher's assignments, else None: the
    tutor's insights count an assignment's hints-only questions over these students only (Task 51, SA-T24)."""
    m = _mine(c, user, aid, archived=True)
    if not m:
        return None
    a, co, sc = m
    return a, {s["id"] for s in repo.audience(c, co["id"], _today(), aid) if covers(sc, s)}


def _groups_of(c, co: dict, sc: list) -> list[dict]:
    """The targets a teacher may choose: the groups (and subgroups) their units reach, named."""
    course = repo.course_groups(c, co["id"])
    names = repo.group_names(c, sorted({g for groups, _ in sc for g in (groups or course)}))
    out = {(g, sub) for groups, sub in sc for g in (groups or course)}
    return [{"group_id": g, "subgroup": sub, "group": names.get(g)} for g, sub in sorted(out, key=lambda x: (x[0], x[1] or 0))
            if sub is None or (g, None) not in out]


# ---------------------------------------------------------------- editing (CW-20)
def _editable(c, user, aid: int, archived: bool = False):
    """(assignment, course, scope) for its author or the course's lead teacher while they teach it; 'forbidden' for
    another teacher of the course (who reads it); None for anyone else."""
    m = _mine(c, user, aid, archived)
    if not m:
        return None
    a, co, _ = m
    return m if user["id"] in (a["created_by"], co["teacher_id"]) else "forbidden"


NOT_YOURS = S_("Tapşırığı yalnız onun müəllifi və fənnin rəhbər müəllimi dəyişir")


def edit(c, user, aid: int, body) -> tuple[str, object]:
    """Decision 16: the title, the text, the targets and a later due time at any time; an earlier one only before anyone
    hands in and with a day's notice; the maximum and the component until the first score; 'refuse late work' only
    before the first submission. The students a new target adds are told of the assignment, those whose own due time
    (their work's included) moved of the new one; every change is audited (SA-22)."""
    repo.lock(c)
    m = _editable(c, user, aid)
    if m is None:
        return "missing", None
    if m == "forbidden":
        return "forbidden", E(NOT_YOURS)
    a, co, sc = m
    values, problem = _values(c, user, co, body, a)
    if problem:
        return "invalid", problem
    targets, problem = _targets(c, co, sc, body.get("targets"))
    if problem:
        return "invalid", problem
    t_now = iso(now())
    problem = domain.edit_problem(a, values, repo.handed_in(c, aid), repo.ever_graded(c, aid), t_now)
    if problem:
        return "conflict", problem
    schedule = None
    if "publish_at" in body or "draft" in body:
        if a["published_at"]:
            return "conflict", E("Tapşırıq artıq dərc olunub")
        schedule, problem = domain.publish_input(body, values["due_at"], t_now)
        if problem or schedule is None:
            return "invalid", problem
        if schedule[0] == "now":
            return "invalid", E("Qaralamanı «Dərc et» ilə dərc edin")
    elif a["publish_at"] and a["publish_at"] >= values["due_at"]:
        return "invalid", E("Dərc vaxtı son tarixdən əvvəl olmalıdır")
    day = _today()
    before = {s["id"]: s for s in repo.audience(c, co["id"], day, aid)}
    added: list[int] = []
    if targets is not None:
        old_targets = repo.targets(c, aid)
        repo.set_targets(c, aid, targets)
        after = {s["id"] for s in repo.audience(c, co["id"], day, aid)}
        dropped = [s for sid, s in before.items() if sid not in after]
        held = {x["student_id"] for x in repo.submissions_of(c, aid)}
        if any(s["id"] in held for s in dropped):
            repo.set_targets(c, aid, [(t["group_id"], t["subgroup"]) for t in old_targets])
            return "conflict", E("Bu qrupdan iş təhvil verən və ya qiymət alan var: onu hədəfdən çıxarmaq mümkün deyil")
        added = sorted(after - set(before))
    repo.update(c, aid, values, t_now)
    if schedule:
        repo.set_publish_at(c, aid, schedule[1])
    changed = [f"{k}: {a[k]} → {values[k]}" for k in ("due_at", "late_rule", "max_score", "component", "week") if a[k] != values[k]]
    if targets is not None:
        changed.append(f"targets: {len(targets)}")
    if domain.rubric_of(values["rubric"]) != domain.rubric_of(a["rubric"]):
        changed.append("rubric")
    if schedule:
        changed.append(f"publish_at: {a['publish_at']} → {schedule[1]}")
    audit(c, user["id"], "assignment_edit", "assignment", f"#{aid} · " + (" · ".join(changed) or "text"))
    if added:
        _tell(c, a, added, "assignment", T3("Yeni tapşırıq: {title}", title=Lit(values["title"])),
              T3("{course} · son tarix {due}", course=Lit(co["code"]), due=_when(values["due_at"])))
    if values["due_at"] != a["due_at"]:
        exts, new = repo.extensions(c, aid), {**a, "due_at": values["due_at"]}
        work = {w["student_id"]: w for w in repo.work_of_assignments(c, [aid]).values()}
        moved: dict[str, list[int]] = {}
        for s in repo.audience(c, co["id"], day, aid):
            due = _due(new, s, work.get(s["id"]), exts)
            if s["id"] not in added and due != _due(a, s, work.get(s["id"]), exts):
                moved.setdefault(due, []).append(s["id"])
        for due, uids in moved.items():                 # each is told the due time that is theirs now
            _tell(c, a, uids, "assignment", T3("Son tarix dəyişdi: {title}", title=Lit(values["title"])),
                  T3("{course} · yeni son tarix {due}", course=Lit(co["code"]), due=_when(due)))
    return "ok", teacher_view(c, user, aid)


def remove(c, user, aid: int) -> tuple[str, object]:
    """Delete an assignment nobody has worked on, with what its students were told of it (its id may be taken again);
    archive one with work or comments (its students no longer see it, its teachers still read the work, and the scores
    stay in the journal)."""
    repo.lock(c)
    m = _editable(c, user, aid)
    if m is None:
        return "missing", None
    if m == "forbidden":
        return "forbidden", E(NOT_YOURS)
    a = m[0]
    if repo.has_work(c, aid):
        repo.set_active(c, aid, False, iso(now()))
        audit(c, user["id"], "assignment_archive", "assignment", f"#{aid} · {a['title']}")
        return "ok", {"archived": True}
    comms.withdraw(c, f"/student/work/{aid}", repo.enrolled_ever(c, a["course_id"]), ("assignment", "deadline"))
    repo.delete(c, aid)
    audit(c, user["id"], "assignment_delete", "assignment", f"#{aid} · {a['title']}")
    return "ok", {"deleted": True}


def publish_now(c, user, aid: int) -> tuple[str, object]:
    """«Dərc et»: a draft or a scheduled assignment is published at once and its students are told (CW-44)."""
    repo.lock(c)
    m = _editable(c, user, aid)
    if m is None:
        return "missing", None
    if m == "forbidden":
        return "forbidden", E(NOT_YOURS)
    a, co, _ = m
    if a["published_at"]:
        return "conflict", E("Tapşırıq artıq dərc olunub")
    _publish(c, a, co, user["id"])
    return "ok", teacher_view(c, user, aid)


def _publish(c, a: dict, co: dict, by: int | None) -> bool:
    if not repo.publish(c, a["id"], iso(now())):
        return False
    audit(c, by, "assignment_publish", "assignment", f"#{a['id']} · {a['title']}" + ("" if by else " · scheduled"))
    announce(c, repo.assignment(c, a["id"]), co)
    return True


PUBLISH_BATCH = 20


def publish_due(c, at: datetime | None = None) -> str:
    """The job classwork.publish (every minute): each scheduled assignment whose time has come is published once and its
    students are told once (SA-07: never before); one transaction per assignment."""
    until = (at or now()).strftime(MIN)
    n = 0
    for aid in repo.due_publications(c, until, PUBLISH_BATCH):
        repo.lock(c)
        a = repo.assignment(c, aid)
        if a and _publish(c, a, repo.course(c, a["course_id"]), None):
            n += 1
        c.commit()
    return f"published {n}"


def restore(c, user, aid: int) -> tuple[str, object]:
    repo.lock(c)
    m = _editable(c, user, aid, archived=True)
    if m is None:
        return "missing", None
    if m == "forbidden":
        return "forbidden", E(NOT_YOURS)
    repo.set_active(c, aid, True, iso(now()))
    audit(c, user["id"], "assignment_restore", "assignment", f"#{aid} · {m[0]['title']}")
    return "ok", teacher_view(c, user, aid)


def add_files(c, user, aid: int, body) -> tuple[str, object]:
    repo.lock(c)
    m = _editable(c, user, aid)
    if m is None:
        return "missing", None
    if m == "forbidden":
        return "forbidden", E(NOT_YOURS)
    ids, problem = _materials(c, user, body.get("file_ids"), len(repo.files_of_assignment(c, aid)))
    if problem or not ids:
        return "invalid", problem or E("Fayl seçin")
    repo.attach(c, "assignment_files", "assignment_id", aid, ids)
    audit(c, user["id"], "assignment_files", "assignment", f"#{aid} · +{len(ids)}")
    return "ok", teacher_view(c, user, aid)


def drop_file(c, user, aid: int, fid: int) -> tuple[str, object]:
    m = _editable(c, user, aid)
    if m is None:
        return "missing", None
    if m == "forbidden":
        return "forbidden", E(NOT_YOURS)
    if not repo.detach(c, "assignment_files", "assignment_id", aid, fid):
        return "missing", None
    audit(c, user["id"], "assignment_files", "assignment", f"#{aid} · -#{fid}")
    return "ok", teacher_view(c, user, aid)


def extend(c, user, aid: int, body) -> tuple[str, object]:
    """A later due time for one student or one group the teacher covers whole (SA-22): never earlier than the one in
    force for them (a student's: their work's revision and their group's extension included; a group's: its own
    extension); the students whose own due time it moves are told that time. Any teacher of those students may grant it."""
    repo.lock(c)
    m = _mine(c, user, aid)
    if not m:
        return "missing", None
    a, co, sc = m
    due = domain.due_input(body.get("due_at"))
    sid, gid = body.get("student_id"), body.get("group_id")
    if not due:
        return "invalid", E("Son tarix İİİİ-AA-GGTSS:DD formatında olmalıdır")
    if (sid is None) == (gid is None) or not domain.ids_input([sid if sid is not None else gid], "student_id", 1)[0]:
        return "invalid", E("Uzatma bir tələbəyə və ya bir qrupa verilir")
    day = _today()
    students = [s for s in repo.audience(c, co["id"], day, aid) if covers(sc, s)]
    if sid is not None:
        reached = [s for s in students if s["id"] == sid]
        if not reached:
            return "missing", None
    else:
        reached = [s for s in students if s["group_id"] == gid]
        if not reached or not domain.reaches(sc, repo.course_groups(c, co["id"]), gid, None):
            return "missing", None
    cur, exts = repo.extension(c, aid, sid, gid), repo.extensions(c, aid)
    work = {w["student_id"]: w for w in repo.work_of_assignments(c, [aid]).values()}
    was = {s["id"]: _due(a, s, work.get(s["id"]), exts) for s in reached}
    floor = was[sid] if sid is not None else max(a["due_at"], cur["due_at"]) if cur else a["due_at"]
    if due <= floor:
        return "invalid", E("Uzadılmış son tarix indikindən ({due}) gec olmalıdır", due=_when(floor))
    at = iso(now())
    repo.put_extension(c, aid, sid, gid, due, user["id"], at)
    audit(c, user["id"], "assignment_extend", "assignment", f"#{aid} · {'student' if sid else 'group'} #{sid or gid} · {floor} → {due}")
    exts = repo.extensions(c, aid)
    _tell(c, a, [s["id"] for s in reached if was[s["id"]] != _due(a, s, work.get(s["id"]), exts) == due], "assignment",
          T3("Son tarix uzadıldı: {title}", title=Lit(a["title"])), T3("{course} · yeni son tarix {due}", course=Lit(co["code"]), due=_when(due)))
    return "ok", teacher_view(c, user, aid)


def reached(c, user, aid: int) -> dict | None:
    """{id, course_id, title, published, ever_graded} of an assignment the user reads by this module's own rule (a teacher of
    some of its students, a draft too; a student of its audience, published only), None otherwise (Task 53, SA-C39: the
    teaching document a lab assignment links answers only where the assignment does)."""
    m = _mine(c, user, aid) if user["role"] in TEACHERS else None
    a = m[0] if m else (f[0] if (f := _for_student(c, user, aid)) else None)
    if a is None:
        return None
    return {"id": a["id"], "course_id": a["course_id"], "title": a["title"], "published": bool(a["published_at"]),
            "max_score": a["max_score"], "ever_graded": repo.ever_graded(c, aid) if m else None}


def rubric_problem(raw, maximum: float) -> dict | None:
    """Why a rubric is not one an assignment of this maximum takes (its domain.rubric_input), None when it is (Task 53,
    F14: a lab work's assessment block checked before it becomes an assignment's rubric)."""
    return domain.rubric_input(raw, maximum)[1]


def view(c, user, aid: int) -> dict | None:
    """The assignment page: the teacher's view, or the student's with their own work, its versions and their files."""
    if user["role"] in TEACHERS:
        return teacher_view(c, user, aid)
    f = _for_student(c, user, aid)
    if not f:
        return None
    a, me = f
    sub = repo.submission_of(c, aid, user["id"])
    due = _due(a, me, sub, repo.extensions(c, aid, user["id"]))
    t_now = iso(now())
    return {**{k: a[k] for k in PUBLIC}, "rubric": domain.rubric_of(a["rubric"]), "due_at": due, "assigned_due_at": a["due_at"],
            "files": repo.files_of_assignment(c, aid),
            "state": domain.student_state(sub, due, t_now), "submission": domain.student_view(sub, due, t_now),
            "versions": _versions(c, sub, a, check=False) if sub else [], "limits": _limits()}


def _limits() -> dict:
    return {"files": domain.MAX_FILES, "file_mb": filecheck.MAX_FILE // 2 ** 20, "total_mb": domain.MAX_TOTAL // 2 ** 20,
            "text": domain.TEXT_MAX, "accept": sorted({"." + k for k in filecheck.KINDS})}


def _versions(c, sub: dict, a: dict, check: bool) -> list[dict]:
    """The versions handed in, newest first, with their files; ``check``: the teacher's page recomputes each receipt (SA-20)."""
    vs = repo.versions(c, sub["id"])
    files = repo.version_files(c, [v["id"] for v in vs])
    out = []
    for v in vs:
        mine = [f for f in files if f["version_id"] == v["id"]]
        x = {**{k: v[k] for k in ("version_no", "text", "submitted_at", "late", "receipt")},
             "files": [{k: f[k] for k in ("id", "filename", "size", "scan")} for f in mine]}
        if check:
            x["receipt_ok"] = None if not v["receipt"] else v["receipt"] == domain.receipt(
                a["id"], sub["student_id"], v["version_no"], v["submitted_at"], v["text"], [f["sha256"] for f in mine])
        out.append(x)
    return out


# ---------------------------------------------------------------- handing in (CW-11)
def _hand_in(c, user, aid: int, ids: list[int], problem: dict | None) -> tuple[str, Any]:
    """The checks of a new version: ('ok', (assignment, the student's audience row, the work so far, its files, the time,
    the due time, late)) or what refuses it."""
    f = _for_student(c, user, aid)
    if not f:
        return "missing", None
    if problem:
        return "invalid", problem
    a, me = f
    prev = repo.submission_of(c, aid, user["id"])
    files = repo.usable_files(c, user["id"], ids, prev["id"] if prev else None) if ids else []
    if len(files) != len(ids):
        return "invalid", E("Fayl tapılmadı və ya bu işə aid deyil")
    if sum(x["size"] for x in files) > domain.MAX_TOTAL:
        return "invalid", E("Faylların cəmi {n} MB-dan çox ola bilməz", n=domain.MAX_TOTAL // 2 ** 20)
    if prev and prev["score"] is not None and not prev["revision_at"]:
        return "invalid", E("Göndəriş artıq qiymətləndirilib")
    at = iso(now())
    due = _due(a, me, prev, repo.extensions(c, aid, user["id"]))
    late = domain.is_late(at, due)
    if late and a["late_rule"] == "refuse":
        return "late", E("Son tarix keçib: bu tapşırıq gecikmiş göndərişi qəbul etmir")
    return "ok", (a, me, prev, files, at, due, late)


def submit(c, user, aid: int, body, gate=None) -> tuple[str, object]:
    """('ok', the work) | ('missing', None) | ('invalid', reason) | ('late', reason). A new version until the work is graded;
    after a return for revision, another one. The files must be the student's own classwork uploads, not handed in with
    another work, at most MAX_FILES and MAX_TOTAL bytes. ``gate()``: the rate limit, counted only for a version the checks
    would keep (SA-12: the versions are append-only), before the write lock (the limiter writes in its own transaction);
    the checks are made again under the lock."""
    text, ids, problem = domain.work_input(body)
    if gate and _hand_in(c, user, aid, ids, problem)[0] == "ok":
        gate()
    repo.lock(c)
    status, got = _hand_in(c, user, aid, ids, problem)
    if status != "ok":
        return status, got
    a, _, _, files, at, due, late = got
    saved = repo.save_submission(c, aid, user["id"], at, late)
    if not saved:
        return "invalid", E("Göndəriş artıq qiymətləndirilib")
    sid, no = saved
    by_id = {x["id"]: x for x in files}
    receipt = domain.receipt(aid, user["id"], no, at, text, [by_id[i]["sha256"] for i in ids])
    vid = repo.add_version(c, sid, no, text, at, late, receipt)
    repo.add_version_files(c, vid, ids)
    repo.queue_text(c, vid, sid, aid, user["id"], at)              # the similarity job compares it later (CW-43)
    audit(c, user["id"], "work_submitted", "submission", f"#{sid} · v{no} · {receipt[:16]}")
    # the receipt leaves the database with the student (SA-20); the device that just handed it in is not buzzed
    notify(c, user["id"], "assignment", T3("Təhvil qəbul olundu: {title}", title=Lit(a["title"])),
           T3("Versiya {n} · qəbz {receipt}", n=no, receipt=Lit(receipt)), f"/student/work/{aid}", push=False)
    sub = repo.submission(c, sid)
    return "ok", {**domain.student_view(sub, due, at), "receipt": receipt}       # type: ignore[dict-item]


# ---------------------------------------------------------------- the teacher's reading and grading
def submissions(c, user, aid: int) -> list[dict] | None:
    """The work of the teacher's own students in the assignment's audience, with each one's versions."""
    m = _mine(c, user, aid)
    if not m:
        return None
    a, co, sc = m
    mine = {s["id"]: s for s in repo.audience(c, co["id"], _today(), aid) if covers(sc, s)}
    exts, out = repo.extensions(c, aid), []
    for s in repo.submissions_of(c, aid):
        if s["student_id"] in mine and (s["submitted_at"] or s["score"] is not None):
            out.append({**s, "late": int(domain.late(s, _due(a, mine[s["student_id"]], s, exts))), "versions": _versions(c, s, a, check=True)})
    return out


def _reads_work(c, user, course_id: int, student_id: int) -> bool:
    """A teacher reads a student's work when their scope covers the student's enrolment (an ended one too)."""
    t = _teaching(c, user, course_id)
    return bool(t) and covers(t[1] if t else None, repo.enrolment(c, course_id, student_id))


def submission(c, user, sid: int) -> dict | None:
    """Its student (in the student's form) and the teachers who cover the student read a submission."""
    s = repo.submission(c, sid, archived=user["role"] in TEACHERS)
    if not s:
        return None
    a = repo.assignment(c, s["assignment_id"], archived=True)
    if user["role"] == "student":
        if s["student_id"] != user["id"] or not a["published_at"]:
            return None
        me = repo.enrolment(c, a["course_id"], user["id"])
        due = _due(a, me, s, repo.extensions(c, a["id"], user["id"])) if me else a["due_at"]
        return {**domain.student_view(s, due, iso(now())), "versions": _versions(c, s, a, check=False)}  # type: ignore[dict-item]
    if not _reads_work(c, user, s["course_id"], s["student_id"]):
        return None
    me = repo.enrolment(c, a["course_id"], s["student_id"])
    due, floor, t_now = _due(a, me, s, repo.extensions(c, a["id"], s["student_id"])), _revision_floor(c, a, me), iso(now())
    return {**s, "rubric_marks": domain.marks_of(s["rubric_marks"]), "state": domain.state(s, due, t_now), "due_at": due,
            "late": int(domain.late(s, due)), "revision_floor": floor, "revision_needs_due": a["late_rule"] == "refuse" and t_now[:16] > floor,
            "versions": _versions(c, s, a, check=True),
            "revisions": [{**r, "rubric_marks": domain.marks_of(r["rubric_marks"])} for r in repo.revisions(c, s["id"])],
            "flags": flags_for(c, user, s, a)}


# ---------------------------------------------------------------- grading, returning, revision (CW-21)
def _grade_target(c, user, aid: int, student_id, archived: bool = False):
    """(assignment, course, scope, student, work) a teacher grades: the work of a student they cover, or, when there is
    none yet, a student of the assignment's audience today they cover (a paper or oral work, a zero for nothing; SA-21)."""
    m = _mine(c, user, aid, archived)
    if not m or not domain.ids_input([student_id], "student_id", 1)[0]:
        return None
    a, co, sc = m
    sub = repo.submission_of(c, aid, student_id)
    if sub:
        me = repo.enrolment(c, co["id"], student_id)
    else:
        aud = repo.audience(c, co["id"], _today(), aid, student_id)
        me = aud[0] if aud else None
    return (a, co, sc, me, sub) if covers(sc, me) else None


def _version(sub: dict | None, body) -> tuple[str, object] | None:
    """SA-21: the score is for the version the teacher looked at; a newer one (or a return for revision) meanwhile is 409."""
    seen, current = body.get("version_no"), sub["version_no"] if sub else 0
    if isinstance(seen, bool) or not isinstance(seen, int):
        return "invalid", E("Yanlış dəyər: {field}", field="version_no")
    if seen != current:
        return "conflict", E("İşin yeni versiyası təhvil verilib: əvvəlcə ona baxın")
    if sub and sub["revision_at"]:
        return "conflict", E("İş yenidən işləməyə qaytarılıb: tələbənin yeni versiyasını gözləyin")
    return None


def _to_journal(c, user, co: dict, a: dict, uids: list[int], comps: dict[str, float], reason: str, typed: str | None = None,
                ask: bool = False, moved=(), was: dict[int, float | None] | None = None):
    """The students' totals of the assignment's component into the grade journal through journal.service only: one
    write_cell for one student, one save_grades call for many (decision 18, §1.7). A draft cell holds every graded work
    (the teacher's own view); a published one, which the student reads, only the returned ones (SA-06), so it moves only
    for the students in ``moved``, whose returned scores this act changed: grading or sending back a work not returned
    leaves it as it is (SEC-MRG-C). Any refusal of the journal is raised, so nothing of the request stays (SA-21). A
    published total this act moves needs the teacher's own reason ``typed`` by the journal's rule when ``ask`` (a regrade
    or a revision of a returned work, MRG-SEC-3), or when it is not ``was``, the returned works' total before the act (a
    return over a score typed in the journal, SEC-MRG-B); a return that only shows a score for the first time writes the
    fixed reason."""
    open_ = journal.published_cells(c, co["id"], a["component"], uids)
    uids = [u for u in uids if u not in open_ or u in moved]
    if not uids:
        return
    scores = repo.component_scores(c, co["id"], a["component"], [u for u in uids if u not in open_])
    scores.update(repo.component_scores(c, co["id"], a["component"], [u for u in uids if u in open_], returned=True))
    totals = {u: domain.component_total(scores[u], comps[a["component"]]) for u in uids}
    moves = [u for u in uids if u in open_ and totals[u] != open_[u]]
    problem = journal.reason_problem(typed)
    if problem and moves and ask:
        raise HTTPError(400, problem, code="reason_required")
    if problem and was is not None and any(open_[u] != was.get(u) for u in moves):
        raise HTTPError(400, E("Tələbənin jurnalda dərc olunmuş balı qaytarılmış işlərin cəmi deyil: onu dəyişməyin səbəbini ən azı 10 mənalı simvolla yazın"),
                        code="reason_required")
    if len(uids) == 1:
        status, value = journal.write_cell(c, user, co["id"], uids[0], a["component"], totals[uids[0]], reason)
    else:
        status, value = journal.save_grades(c, user, co["id"], {"cells": [{"student_id": u, "component": a["component"], "score": v}
                                                                          for u, v in totals.items()], "reason": reason}, answer=False)
        if status == "cells":
            status, value = "invalid", value[0]["reason"]                # type: ignore[index]
    if status != "ok":
        raise HTTPError({"forbidden": 403, "invalid": 400}.get(status, 403),
                        value if isinstance(value, (str, dict)) else E("Qiymət jurnalı bu yazını qəbul etmədi"))


def returned_totals(c, co: dict, cells: list[tuple[int, str]]) -> dict[tuple[int, str], float | None]:
    """SEC-MRG-A: {(student, component): the returned works' total} of the journal cells among ``cells`` that hold a
    graded work not returned yet (a draft holds every graded work), the value such a cell is published with: a score
    reaches the student at its work's return only (SA-06), whoever publishes the journal."""
    comps, out = _components(c, co), {}
    by: dict[str, list[int]] = {}
    for u, k in cells:
        if k in comps:
            by.setdefault(k, []).append(u)
    for k, uids in by.items():
        every = repo.component_scores(c, co["id"], k, uids)
        shown = repo.component_scores(c, co["id"], k, uids, returned=True)
        out.update({(u, k): domain.component_total(shown[u], comps[k]) for u in uids if len(every[u]) != len(shown[u])})
    return out


def told_cells(c, co: dict, cells: list[dict]) -> set[tuple[int, str]]:
    """The (student, component) of these journal cells that hold the returned works' total and nothing else: the return
    has already told the student of each (DAY-5)."""
    comps = _components(c, co)
    by: dict = {}
    for x in cells:
        if x["component"] in comps and x["score"] is not None:
            by.setdefault(x["component"], {})[x["user_id"]] = x["score"]
    out: set[tuple[int, str]] = set()
    for k, scores in by.items():
        shown = repo.component_scores(c, co["id"], k, list(scores), returned=True)
        out |= {(u, k) for u, v in scores.items() if shown[u] and domain.component_total(shown[u], comps[k]) == v}
    return out


def _ledger(c, co: dict, a: dict, before: dict[int, dict | None], reason: str) -> None:
    """MRG-SEC-1: each of these works whose score or return changed is a grade ledger event (journal.work_events), so a
    score changed behind the application is found by the nightly check before a later total takes it in."""
    if before:
        after = [s for s in repo.submissions_of(c, a["id"]) if s["id"] in before]
        journal.work_events(c, co["id"], a["component"], [(s["id"], s["student_id"], before[s["id"]], s) for s in after], reason)


# The reason a score changed in the grade journal's change log: stored text, like a reason a teacher types (shown as
# written in every language), so it is the university's language.
REASONS = {"grade": "Tapşırıq", "revision": "Yenidən işləmə"}


def _reason(kind: str, a: dict, typed: str | None = None) -> str:
    base = f"{REASONS[kind]}: {a['title']}"
    return f"{typed[:200]} · {base}" if typed else base


def _typed(raw) -> str | None:
    """The teacher's own reason for a change of a score the student has seen (``reason``), as the journal keeps one."""
    return " ".join(str(raw or "").split())[:300] or None


def _graded_notice(what: str, co: dict) -> tuple[dict, dict]:
    """The title and text of a notice of kind ``grade`` (MRG-SEC-8, SA-28 on classwork by SA-37): the course's code and
    «sign in to see» only, never the assignment's title (typed text, which can hold a score or a name), a score or who
    gave it. The link opens the work."""
    code = Lit(co["code"])
    title = {"updated": T3("{code} fənnində işinizin balı yeniləndi", code=code), "returned": T3("{code} fənnində işiniz qaytarıldı", code=code),
             "revision": T3("{code} fənnində işiniz yenidən işləməyə qaytarıldı", code=code)}[what]
    return title, T3("Sistemə daxil olub baxın.")


def _component(c, co: dict, a: dict) -> dict[str, float]:
    comps = _components(c, co)
    if a["component"] not in comps:                     # the grading scheme changed after the assignment was set
        raise HTTPError(400, E("Komponent fənnin sxemində yoxdur: {x}", x=a["component"]))
    return comps


def grade(c, user, sid: int, body) -> tuple[str, object]:
    """POST /api/submissions/{id}/grade: the work's score and feedback for its version ``version_no``."""
    s = repo.submission(c, sid)
    if not s:
        return "missing", None
    return grade_student(c, user, s["assignment_id"], s["student_id"], body)


def grade_student(c, user, aid: int, student_id, body) -> tuple[str, object]:
    """A score and feedback for one student's work (with or without a submission), into the journal as a draft. The
    student sees them once the work is returned; a returned score that changes is told to them at once."""
    repo.lock(c)
    t = _grade_target(c, user, aid, student_id)
    if not t:
        return "missing", None
    a, co, _, _, sub = t
    refused, g = _graded(a, sub, body)
    if refused:
        return refused
    comps = _component(c, co, a)
    at = iso(now())
    sid = sub["id"] if sub else repo.open_work(c, aid, student_id)
    repo.grade(c, sid, *g, user["id"], at)
    score, typed = g[0], _typed(body.get("reason"))
    _ledger(c, co, a, {sid: sub}, _reason("grade", a, typed))
    _to_journal(c, user, co, a, [student_id], comps, _reason("grade", a, typed), typed, ask=True,
                moved=[student_id] if sub and sub["returned_at"] else [])
    audit(c, user["id"], "assignment_graded", "submission", f"#{sid} · {sub['score'] if sub else None} → {score}"
          + (f" · reason: {g[3]}" if g[3] else ""))
    if sub and sub["returned_at"] and sub["score"] != score:
        _tell(c, a, [student_id], "grade", *_graded_notice("updated", co))
    return "ok", submission(c, user, sid)


Grade = tuple[float, str | None, str | None, str | None]
NO_GRADE: Grade = (0.0, None, None, None)


def _graded(a: dict, sub: dict | None, body) -> tuple[tuple[str, object] | None, Grade]:
    """(None, (score, feedback, the rubric's levels as stored, the reason of a score other than theirs)) of one grade
    item, or (its refusal, NO_GRADE)."""
    stale = _version(sub, body)
    if stale:
        return stale, NO_GRADE
    got, problem = domain.rubric_score(body, domain.rubric_of(a["rubric"]), a["max_score"])
    if problem or got is None:
        return ("invalid", problem), NO_GRADE
    feedback, problem = domain.text_input(body.get("feedback"), "feedback", domain.FEEDBACK_MAX)
    if problem:
        return ("invalid", problem), NO_GRADE
    score, marks, reason = got
    return None, (score, feedback, json.dumps(marks) if marks is not None else None, reason)


def grade_many(c, user, aid: int, body) -> tuple[str, object]:
    """Several students' scores at once: all of them or none (SA-21); the journal hears them in one save_grades call."""
    repo.lock(c)
    m = _mine(c, user, aid)
    items = body.get("grades")
    if not m:
        return "missing", None
    if not isinstance(items, list) or not 1 <= len(items) <= domain.MAX_STUDENTS or not all(isinstance(x, dict) for x in items):
        return "invalid", E("Yanlış dəyər: {field}", field="grades")
    a, co, sc = m
    uids = [x.get("student_id") for x in items]
    if not domain.ids_input(uids, "student_id", domain.MAX_STUDENTS)[0]:
        return "invalid", E("Yanlış dəyər: {field}", field="student_id")
    subs = {s["student_id"]: s for s in repo.submissions_of(c, aid)}
    aud = {s["id"]: s for s in repo.audience(c, co["id"], _today(), aid)}
    enrol = {s["id"]: s for s in repo.students_ever(c, co["id"], [u for u in uids if u in subs])}
    todo: dict[int, tuple[dict | None, Grade]] = {}
    for x in items:
        uid = x["student_id"]
        sub = subs.get(uid)
        me = enrol.get(uid) if sub else aud.get(uid)
        if not covers(sc, me):
            return "missing", None
        refused, g = _graded(a, sub, x)
        if refused:
            return refused
        todo[uid] = (sub, g)
    comps = _component(c, co, a)
    at = iso(now())
    changed, before, typed = [], {}, _typed(body.get("reason"))
    for uid, (sub, g) in todo.items():
        sid = sub["id"] if sub else repo.open_work(c, aid, uid)
        repo.grade(c, sid, *g, user["id"], at)
        before[sid] = sub
        if sub and sub["returned_at"] and sub["score"] != g[0]:
            changed.append(uid)
    _ledger(c, co, a, before, _reason("grade", a, typed))
    _to_journal(c, user, co, a, list(todo), comps, _reason("grade", a, typed), typed, ask=True,
                moved=[u for u, (sub, _) in todo.items() if sub and sub["returned_at"]])
    audit(c, user["id"], "assignment_graded", "assignment", f"#{aid} · {len(todo)}")
    _tell(c, a, changed, "grade", *_graded_notice("updated", co))
    return "ok", {"graded": len(todo)}


def return_one(c, user, sid: int, body) -> tuple[str, object]:
    """Give one graded work back: its student now sees the score and the feedback, and is told (never the score itself)."""
    repo.lock(c)
    s = repo.submission(c, sid)
    t = _grade_target(c, user, s["assignment_id"], s["student_id"]) if s else None
    if not t:
        return "missing", None
    if s["score"] is None or s["revision_at"]:
        return "conflict", E("Əvvəlcə işi qiymətləndirin")
    _give_back(c, user, t[0], t[1], [s["id"]], _typed(body.get("reason")))
    return "ok", submission(c, user, sid)


def return_many(c, user, aid: int, body) -> tuple[str, object]:
    """«Hamısını qaytar»: every graded, unreturned work of the teacher's own students (of ``student_ids`` when given)."""
    repo.lock(c)
    m = _mine(c, user, aid)
    if not m:
        return "missing", None
    a, co, sc = m
    only = None
    if body.get("student_ids") is not None:
        only, problem = domain.ids_input(body.get("student_ids"), "student_ids", domain.MAX_STUDENTS)
        if problem:
            return "invalid", problem
    ready = [s for s in repo.submissions_of(c, aid) if s["score"] is not None and not s["returned_at"] and not s["revision_at"]
             and (only is None or s["student_id"] in only)]
    enrol = {s["id"]: s for s in repo.students_ever(c, co["id"], [s["student_id"] for s in ready])}
    ready = [s for s in ready if covers(sc, enrol.get(s["student_id"]))]
    return "ok", {"returned": _give_back(c, user, a, co, [s["id"] for s in ready], _typed(body.get("reason")))}


def _give_back(c, user, a: dict, co: dict, sids: list[int], typed: str | None = None) -> int:
    """``typed``: the teacher's reason, needed when a published total this return moves was typed in the journal."""
    done = repo.give_back(c, sids, user["id"], iso(now()))
    if done:
        _ledger(c, co, a, {d["id"]: {"score": d["score"], "returned_at": None} for d in done}, _reason("grade", a, typed))
        comps = _components(c, co)
        shown = journal.published_cells(c, co["id"], a["component"], [d["student_id"] for d in done]) if a["component"] in comps else {}
        if shown:                                   # a published total takes in the scores just returned (SA-06); a draft has them
            was = repo.component_scores(c, co["id"], a["component"], sorted(shown), returned=True)
            for d in done:
                if d["student_id"] in was:
                    was[d["student_id"]].remove(d["score"])
            _to_journal(c, user, co, a, sorted(shown), comps, _reason("grade", a, typed), typed, moved=sorted(shown),
                        was={u: domain.component_total(v, comps[a["component"]]) for u, v in was.items()})
        audit(c, user["id"], "work_returned", "assignment", f"#{a['id']} · {len(done)}")
        _tell(c, a, [d["student_id"] for d in done], "grade", *_graded_notice("returned", co))
    return len(done)


def _revision_floor(c, a: dict, me: dict) -> str:
    """The due time a return for revision leaves the student without a new one (an earlier revision's own goes with it):
    a new one must be later, and an assignment that refuses late work needs one once it has passed (decision 15: the
    student hands in a new version)."""
    return _due(a, me, None, repo.extensions(c, a["id"], me["id"]))


def revision(c, user, sid: int, body) -> tuple[str, object]:
    """Send a work back for another version (decision 15): a note is required, a new due time optional unless the
    assignment refuses late work and the student's due time has passed. Its score leaves the work and the journal's
    component total is written again; the old score stays in the revision row."""
    repo.lock(c)
    s = repo.submission(c, sid)
    t = _grade_target(c, user, s["assignment_id"], s["student_id"]) if s else None
    if not t:
        return "missing", None
    a, co, _, me, sub = t
    stale = _version(sub, body)
    if stale:
        return stale
    if not sub["submitted_at"] and sub["score"] is None:
        return "conflict", E("Tələbə hələ heç nə təhvil verməyib")
    note, problem = domain.text_input(body.get("note"), "note", domain.NOTE_MAX)
    if problem or not note:
        return "invalid", problem or E("Tələbəyə nəyi düzəltməli olduğunu yazın")
    due, floor, t_now = body.get("due_at"), _revision_floor(c, a, me), iso(now())[:16]
    if due is not None:
        due = domain.due_input(due)
        if not due or due <= t_now:
            return "invalid", E("Yeni son tarix gələcəkdə olmalıdır")
        if due <= floor:
            return "invalid", E("Yeni son tarix tələbənin indiki son tarixindən ({due}) gec olmalıdır", due=_when(floor))
    elif a["late_rule"] == "refuse" and t_now > floor:
        return "invalid", E("Son tarix keçib və tapşırıq gecikmiş işi qəbul etmir: tələbəyə yeni son tarix verin")
    comps = _component(c, co, a) if sub["score"] is not None else None
    at = iso(now())
    if not repo.revise(c, sub, note, due, user["id"], at):
        return "conflict", E("İşin yeni versiyası təhvil verilib: əvvəlcə ona baxın")
    _ledger(c, co, a, {sub["id"]: sub}, _reason("revision", a, note))
    if comps:
        _to_journal(c, user, co, a, [sub["student_id"]], comps, _reason("revision", a, note), note, ask=True,
                    moved=[sub["student_id"]] if sub["returned_at"] else [])
    audit(c, user["id"], "work_revision", "submission", f"#{sid} · v{sub['version_no']} · {sub['score']} → – · {due or ''}")
    _tell(c, a, [sub["student_id"]], "grade", *_graded_notice("revision", co))
    return "ok", submission(c, user, sid)


# ---------------------------------------------------------------- similarity hints (CW-43, decision 20)
def flags_for(c, user, s: dict, a: dict) -> list[dict]:
    """A work's similarity hints, for a teacher who reads it (never a student, never a department head's counts): what
    the job found, nothing computed here. The other work's student is named only when this teacher reads that work too
    (SA-05); otherwise the hint says only where it is: another class of the assignment, the assignment it was copied
    from ('source') or one copied from it ('copy')."""
    out, scopes = [], {}
    for f in repo.flags_of(c, s["id"]):
        if f["course_id"] not in scopes:
            t = _teaching(c, user, f["course_id"])
            scopes[f["course_id"]] = t[1] if t else None
        named = covers(scopes[f["course_id"]], repo.enrolment(c, f["course_id"], f["student_id"]))
        where = "same" if f["assignment_id"] == s["assignment_id"] else "source" if f["assignment_id"] == a["copied_from"] else "copy"
        out.append({"kind": f["kind"], "score": f["score"], "where": where,
                    "other": {"student": f["full_name"], "submission_id": f["other_id"]} if named else None})
    return out


SIM_ROWS, SIM_BUDGET_S, SIM_ROW_S = 200, 20.0, 30.0       # works and seconds of one run; seconds of one work's files
TEXT_FILES = frozenset({"txt", "md", "csv", "py", "c", "cpp", "h", "java", "m"})
PACKED_FILES = frozenset({"docx", "pptx", "xlsx", "ipynb"})
TEXTX = Path(__file__).with_name("textx.py")


def _isolated_text(kind: str, raw: bytes, timeout: float) -> str:
    """textx.py in its own limited interpreter (SA-18): no text when it fails, overruns or is refused."""
    try:
        p = subprocess.run([sys.executable, "-I", str(TEXTX), kind], input=raw, capture_output=True,  # nosec B603: fixed argv, no shell
                           timeout=timeout, check=False)
        out = json.loads(p.stdout.decode("utf-8")) if p.returncode == 0 else {}
        return out.get("text") or "" if isinstance(out, dict) else ""
    except (subprocess.SubprocessError, OSError, ValueError):
        return ""


def _file_text(f: dict, deadline: float) -> str:
    """A work file's text by its kind: a PDF's pages and an Office or notebook file's text in a child process, a text
    file as it is; an image or an archive has none. Never raises: the file is a student's."""
    ext, left = filecheck.extension(f["filename"] or ""), deadline - time.monotonic()
    if left < 1 or not (ext == "pdf" or ext in TEXT_FILES or ext in PACKED_FILES):
        return ""
    try:
        raw = (store.UPLOADS / f["path"]).read_bytes()
    except (OSError, TypeError):
        return ""
    if ext == "pdf":
        return "\n".join(pdftext.extract_pages_isolated(raw, 60, min(pdftext.CHILD_TIMEOUT, left)))
    if ext in TEXT_FILES:
        return raw[:800_000].decode("utf-8", "replace")
    return _isolated_text(ext, raw, min(pdftext.CHILD_TIMEOUT, left))


def _own_of(c, a: dict, deadline: float) -> tuple[set[int], set[str]]:
    """The assignment's own trigrams (its title, text and files) and its files' SHA-256s: a work that repeats them is
    not alike for that."""
    blobs = repo.assignment_blobs(c, a["id"])
    text = "\n".join([a["title"], a["body"] or "", *(_file_text(f, deadline) for f in blobs)])
    return domain.grams(text), {f["sha256"] for f in blobs if f["sha256"]}


def similarity(c, at: datetime | None = None, commit: bool = True) -> str:
    """The job classwork.similarity (every 2 minutes): each queued work's text and files are read (outside any write
    lock, a file in a limited child process) and compared with the other students' works of the same assignment and of
    the one it was copied from or to; a pair alike is a flag. At most SIM_ROWS works and SIM_BUDGET_S seconds a run;
    the rest waits for the next. Waits while an exam is open. Nothing is sent anywhere: the text stays on the server.
    ``commit`` False: inside the caller's transaction (the demo seed, which commits once)."""
    if exam.open_count(c):
        return "waiting, an exam is open"
    start, stamp = time.monotonic(), iso(at or now())
    own: dict[int, tuple[set[int], set[str]]] = {}
    peers: dict[int, dict[int, dict]] = {}
    done = flagged = 0
    for r in repo.queued_texts(c, SIM_ROWS):
        if time.monotonic() - start >= SIM_BUDGET_S:
            break
        deadline = time.monotonic() + SIM_ROW_S
        a = repo.assignment(c, r["assignment_id"], archived=True)
        if not a:
            repo.lock(c)
            repo.drop_text(c, r["version_id"])
            if commit:
                c.commit()
            continue
        if a["id"] not in own:
            own[a["id"]] = _own_of(c, a, deadline)
        terms_own, files_own = own[a["id"]]
        blobs = repo.version_blobs(c, r["version_id"])
        text = "\n".join([repo.version_text(c, r["version_id"]), *(_file_text(f, deadline) for f in blobs)])
        chars, terms = domain.terms_of(text, terms_own)
        mine = {"chars": chars, "terms": terms, "files": sorted({f["sha256"] for f in blobs if f["sha256"]} - files_own)}
        hits: list[tuple[int, int, str, float]] = []
        for x in repo.related(c, a):
            if x not in peers:
                peers[x] = {p["version_id"]: {**p, "terms": json.loads(p["terms"] or "[]"), "files": json.loads(p["files"] or "[]")}
                            for p in repo.compared(c, x)}
            hits += [(vid, p["submission_id"], kind, score) for vid, p in peers[x].items() if p["student_id"] != r["student_id"]
                     for kind, score in domain.similar(mine, p)]
        repo.lock(c)
        if repo.set_text(c, r["version_id"], chars, json.dumps(terms), json.dumps(mine["files"]), stamp):
            alive = repo.still_compared(c, [h[0] for h in hits])
            flags = [(sid, kind, score) for vid, sid, kind, score in hits if vid in alive]
            repo.add_flags(c, a["id"], r["submission_id"], flags, stamp)
            peers.setdefault(a["id"], {})[r["version_id"]] = {**mine, "submission_id": r["submission_id"], "student_id": r["student_id"]}
            done, flagged = done + 1, flagged + len(flags)
        if commit:
            c.commit()
    return f"compared {done}, flags {flagged}"


# ---------------------------------------------------------------- private comments (CW-12)
def _thread_of(c, user, aid: int, student, write: bool = False) -> tuple[dict, int] | None:
    """(assignment, the student whose thread it is): a student's own always (whatever ``student`` says, SA-08); a
    teacher's for a student of the assignment's audience their scope covers, read on an archived assignment too and
    written only on an active one."""
    if user["role"] == "student":
        f = _for_student(c, user, aid)
        return (f[0], user["id"]) if f else None
    m = _mine(c, user, aid, archived=not write)
    if not m or not isinstance(student, int):
        return None
    a, co, sc = m
    me = repo.audience(c, co["id"], _today(), aid, student)
    return (a, student) if me and covers(sc, me[0]) else None


def thread(c, user, aid: int, student) -> dict | None:
    t = _thread_of(c, user, aid, student)
    if not t:
        return None
    return {"assignment_id": aid, "student_id": t[1], "comments": repo.comments(c, aid, t[1])}


def comment(c, user, aid: int, student, body) -> tuple[str, object]:
    t = _thread_of(c, user, aid, student, write=True)
    if not t:
        return "missing", None
    text, problem = domain.comment_input(body)
    if problem:
        return "invalid", problem
    a, sid = t
    cid = repo.add_comment(c, aid, sid, user["id"], text, iso(now()))
    # the text stays in the portal: a lock screen or an inbox shows whose work it is about, never what was said (SA-33)
    title = T3("Yeni şərh: {title}", title=Lit(a["title"]))
    if user["role"] == "student":
        co = repo.course(c, a["course_id"])
        me = repo.enrolment(c, co["id"], sid)
        to = [t_["id"] for t_ in repo.course_teachers(c, co["id"]) if covers(scope(c, t_, co), me)]
        if to:                                          # the teacher's grading page opens on this student and the thread
            notify(c, to, "comment", title, co["name"], f"/teacher/grade/{aid}?student={sid}")
    else:
        _tell(c, a, [sid], "comment", title, a["course"])
    return "ok", repo.comment(c, cid)


# ---------------------------------------------------------------- reminders (CW-30)
REMIND_BATCH = 200                                  # recipients of one transaction of the job (the write lock stays short)


def _since(a: dict, s: dict, w: dict | None, exts: list[dict], due: str) -> datetime:
    """When the student's due time ``due`` came into force, the student being told each time: the latest of the return
    for revision, the extensions that set it and, when it is the assignment's own, its publication or the edit that last
    moved it."""
    told = [x["granted_at"] for x in exts if x["due_at"] == due > a["due_at"]
            and (x["student_id"] == s["id"] or (x["student_id"] is None and x["group_id"] == s["group_id"]))]
    if w and w["revision_at"]:
        told.append(w["revision_at"])
    if due == a["due_at"] or not told:
        told.append(max(a["published_at"], a["due_set_at"] or ""))
    return datetime.fromisoformat(max(told)[:19])


def _reminder_text(a: dict, tier: str, due: str) -> tuple[dict, dict]:
    """A reminder names the real due time, never the tier (a tier moved out of the quiet hours goes earlier, §1.3)."""
    if tier == "due":
        return T3("Son tarix keçdi: {title}", title=Lit(a["title"])), (
            T3("{course} · gecikmiş iş hələ qəbul olunur", course=a["course"]) if a["late_rule"] == "mark"
            else T3("{course} · son tarixdən sonra iş qəbul olunmur", course=a["course"]))
    return T3("Son tarix {due}: {title}", due=_when(due), title=Lit(a["title"])), T3("{course} · iş hələ təhvil verilməyib", course=a["course"])


def owing(a: dict, students: list[dict], targets: list[dict], work: dict) -> list[dict]:
    """Whom an assignment's reminders go to: of the course's students today (``repo.students_of``), those of its targets
    (``repo._audience``'s rule, ``domain.in_targets``) who still owe the work (``work``: by (assignment, student))."""
    return [s for s in students if domain.in_targets(s, targets) and domain.to_do(work.get((a["id"], s["id"])))]


def remind(c, at: datetime | None = None) -> str:
    """The job classwork.remind (every 5 minutes; decisions 4 to 6). Each student who still owes a published assignment
    (``domain.to_do``) hears of their due time 48, 24 and 2 hours before it and at it, each tier once per due time
    (``classwork_reminders``: a new due time plans the tiers again), moved out of their quiet hours (``domain.fire_time``);
    after a standstill, only the nearest tier still worth sending (``domain.reminder_plan``). The students are the
    assignment's audience now (SA-41), never a stored list. E-mail on the 24-hour tier only, the deadline tier within the
    quiet hours in the portal only; at most REMIND_BATCH recipients per transaction."""
    t = at or now()
    lo, hi = (t - domain.LATE_WINDOW).strftime(MIN), (t + domain.HORIZON).strftime(MIN)
    found = repo.reminder_assignments(c, lo, hi)
    if not found:
        return "reminders 0"
    aids = [a["id"] for a in found]
    targets, exts, work, done = repo.targets_of(c, aids), repo.extensions_of(c, aids), repo.work_of_assignments(c, aids), repo.reminders_of(c, aids)
    by_course: dict[int, list[dict]] = {}
    for s in repo.students_of(c, sorted({a["course_id"] for a in found}), t.date().isoformat()):
        by_course.setdefault(s["course_id"], []).append(s)
    quiet = comms.quiet_hours(c, sorted({s["id"] for group in by_course.values() for s in group}))
    sends: dict[tuple, list[int]] = {}
    passed: list[tuple] = []
    for a in found:
        for s in owing(a, by_course.get(a["course_id"], []), targets[a["id"]], work):
            w = work.get((a["id"], s["id"]))
            due_s = _due(a, s, w, exts[a["id"]])
            if not lo <= due_s <= hi:
                continue
            due, q = datetime.strptime(due_s, MIN), quiet.get(s["id"])
            settled = {k for k, r in done.get((a["id"], s["id"]), {}).items() if r["due_at"] == due_s}
            send, skip = domain.reminder_plan(due, _since(a, s, w, exts[a["id"]], due_s), q, settled, t)
            passed += [(a["id"], s["id"], k, due_s, None) for k in skip]
            if send:
                sends.setdefault((a["id"], send, due_s, *domain.reminder_channels(send, due, q, t)), []).append(s["id"])
    for i in range(0, len(passed), 500):
        repo.settle(c, passed[i:i + 500])
        c.commit()
    by_id, stamp, told = {a["id"]: a for a in found}, iso(t), 0
    for (aid, tier, due_s, email, push), uids in sends.items():
        title, body = _reminder_text(by_id[aid], tier, due_s)
        due = datetime.strptime(due_s, MIN)
        for i in range(0, len(uids), REMIND_BATCH):
            repo.lock(c)                                    # a long run: what changed since the plan is read again
            a = repo.assignment(c, aid)
            if not a or a["due_at"] != by_id[aid]["due_at"]:
                c.rollback()                                # taken away or moved: the next run plans it anew
                break
            work = repo.work_of_assignments(c, [aid])
            part = [u for u in uids[i:i + REMIND_BATCH] if domain.to_do(work.get((aid, u)))]
            notify(c, part, "deadline", title, body, f"/student/work/{aid}", email=email, push=push,
                   push_until=due + domain.LATE_WINDOW if tier == "due" else due)
            repo.settle(c, [(aid, u, tier, due_s, stamp) for u in part])
            c.commit()
            told += len(part)
    return f"reminders {told} · passed {len(passed)}"


# ---------------------------------------------------------------- the teacher's «Xatırlat» and daily digest (CW-32)
def remind_students(c, user, aid: int, body, gate=None) -> tuple[str, object]:
    """«Xatırlat»: a fixed reminder (SA-33: the teacher writes no text) to the chosen students of the teacher's own who
    still owe the work and may still hand it in, each at most once in ``domain.MANUAL_EVERY`` whoever asks. A student
    outside the teacher's scope or the assignment's audience makes the whole request 404 (SA-02); the answer says how many
    were reminded and why the others were not. ``gate()``: the rate limit, counted for a valid request only (SA-40)."""
    ids, problem = domain.ids_input(body.get("student_ids"), "student_ids", domain.MAX_STUDENTS)
    m = _mine(c, user, aid)
    if not m:
        return "missing", None
    if problem or not ids:
        return "invalid", problem or E("Tələbə seçin")
    a, co, sc = m
    aud = {s["id"]: s for s in repo.audience(c, co["id"], _today(), aid) if covers(sc, s)}
    if any(i not in aud for i in ids):
        return "missing", None
    if not a["published_at"]:
        return "conflict", E("Tapşırıq hələ dərc olunmayıb")
    if gate:
        gate()                                      # its own short transaction: before this request takes the write lock
    repo.lock(c)                                    # the work and the last reminders are read under it (two presses, one each)
    t = now()
    t_now, recent = iso(t), iso(t - domain.MANUAL_EVERY)
    work = {w["student_id"]: w for w in repo.work_of_assignments(c, [aid]).values()}
    exts, last = repo.extensions(c, aid), repo.manual_reminders(c, aid, ids)
    skipped = {"handed_in": 0, "closed": 0, "recent": 0}
    send: dict[str, list[int]] = {}
    for i in ids:
        w = work.get(i)
        due = _due(a, aud[i], w, exts)
        why = ("handed_in" if not domain.to_do(w) else "closed" if a["late_rule"] == "refuse" and t_now[:16] > due
               else "recent" if (last.get(i) or "") > recent else None)
        if why:
            skipped[why] += 1
        else:
            send.setdefault(due, []).append(i)
    for due, uids in send.items():
        _tell(c, a, uids, "deadline", T3("Müəllim xatırladır: {title}", title=Lit(a["title"])),
              T3("{course} · son tarix {due}", course=Lit(co["code"]), due=_when(due)), email=False)
        repo.settle(c, [(aid, u, "manual", due, t_now) for u in uids])
    sent = sum(len(x) for x in send.values())
    audit(c, user["id"], "assignment_remind", "assignment", f"#{aid} · {sent} · " + " · ".join(f"{k} {v}" for k, v in skipped.items()))
    return "ok", {"sent": sent, "skipped": skipped}


DIGEST_HOUR = 8                                     # the digest goes from this local hour on, once a day
REVIEW_LINK = "/teacher/review"


def to_check(c, user) -> int:
    """How many works handed in and not graded yet the teacher's classes hold (the review queue's total)."""
    d = _load(c, user)
    return sum(st == "submitted" for *_, st in _states(d, iso(now()))) if d else 0


def digest(c, at: datetime | None = None) -> str:
    """The job classwork.digest (hourly; decision 24: no push or e-mail for each submission): from DIGEST_HOUR on, once a
    day, each teacher with work to check in their classes hears how many, in the portal only; nothing is sent for none."""
    t = at or now()
    if t.hour < DIGEST_HOUR:
        return "not yet"
    teachers = repo.teachers_to_review(c)
    told = repo.told_today(c, [u["id"] for u in teachers], REVIEW_LINK, t.date().isoformat())
    n = 0
    for u in teachers:
        k = 0 if u["id"] in told else to_check(c, u)
        if k:
            notify(c, u["id"], "assignment", T3("Yoxlanılmamış işlər: {n}", n=k), T3("Siniflərim · yoxlama növbəsi"), REVIEW_LINK,
                   email=False, push=False)
            c.commit()
            n += 1
    return f"teachers {n} of {len(teachers)}"


# ---------------------------------------------------------------- "My work" (CW-13)
TABS = {"assigned": "todo", "revision": "todo", "missing": "missing", "submitted": "submitted", "returned": "returned"}


def my_work(c, user, status: str, course_id: int | None, frm: str | None, to: str | None) -> dict:
    """Every published assignment of the student's courses that is for them today, in the student's form, the graded tests
    of those courses (shown, taken on their own page) and the exams as dates: a fixed number of queries."""
    day, t_now = _today(), iso(now())
    work = repo.work_of(c, user["id"], day, course_id)
    items, counts = [], dict.fromkeys(("todo", "missing", "submitted", "returned"), 0)
    for w in work:
        sub = _sub_of_work(w)
        due = domain.effective_due(w["due_at"], w["group_due"], w["student_due"], w["revision_due"])
        st = domain.student_state(sub, due, t_now)
        tab = TABS[st]
        if (frm and due[:10] < frm) or (to and due[:10] > to):
            continue
        counts[tab] += 1
        if status and tab != status:
            continue
        items.append({"id": w["id"], "course_id": w["course_id"], "course": w["course"], "course_code": w["course_code"],
                      "title": w["title"], "due_at": due, "assigned_due_at": w["due_at"], "max_score": w["max_score"], "week": w["week"],
                      "topic": w["topic"], "state": st, "tab": tab, "submission": domain.student_view(sub, due, t_now)})
    items.sort(key=lambda x: (x["due_at"], x["id"]))      # by the student's own due time: an extension moves the work down
    courses = [{"id": x["id"], "name": x["name"], "code": x["code"]} for x in repo.enrolled_courses(c, user["id"], day)]
    ids = [course_id] if course_id else [x["id"] for x in courses]
    ids = [i for i in ids if any(x["id"] == i for x in courses)]
    return {"items": items, "counts": counts, "courses": courses, "tests": repo.graded_quizzes(c, user["id"], ids),
            "exams": exam.dates_for(c, ids, frm, to)}


# ---------------------------------------------------------------- for the student's planner (Task 54, PL-02)
PLANNER_KEYS = ("id", "course_id", "course", "course_code", "title", "due_at", "max_score", "late_rule", "week")


def planner_work(c, user) -> dict:
    """«Mənim həftəm»'s classwork in three queries: every published assignment for the student today with its state as
    the student sees it (``student_state``), whether the latest hand-in was late and when it was handed in, built from
    an explicit list of keys: a score, feedback, rubric marks, their reason or who graded never leave (final-plan
    §1.10); the courses the student is in the audience of with their credits; the graded tests (no due time). The
    exams are not here: ``exam.service.dates_for_student`` reads the student's roster (STA-06)."""
    day, t_now = _today(), iso(now())
    items = []
    for w in repo.work_of(c, user["id"], day):
        sub = _sub_of_work(w)
        due = domain.effective_due(w["due_at"], w["group_due"], w["student_due"], w["revision_due"])
        items.append({**{k: w[k] for k in PLANNER_KEYS}, "due_at": due, "state": domain.student_state(sub, due, t_now),
                      "late": int(domain.late(sub, due)), "submitted_at": sub.get("submitted_at") if sub else None})
    courses = [{k: x[k] for k in ("id", "name", "code", "credits")} for x in repo.enrolled_courses(c, user["id"], day)]
    tests = repo.graded_quizzes(c, user["id"], [x["id"] for x in courses])
    return {"items": items, "courses": courses, "tests": tests}


def returned_scores(c, course_id: int) -> dict[int, list[tuple[int, float]]]:
    """Each student's returned work of a course as percents of its maximum, in the order it was returned (Task 54, W-02):
    a work counts only as ``domain.student_view`` shows its score (returned, not sent back for revision: STA-09), of a
    published, active assignment; never the score itself, the feedback or who graded it. {student: [(assignment, %)]}"""
    out: dict[int, list[tuple[int, float]]] = {}
    for r in repo.returned_of_course(c, course_id):
        out.setdefault(r["student_id"], []).append((r["assignment_id"], round(100 * r["score"] / r["max_score"], 1)))
    return out


def reminder_tiers() -> list[tuple[str, timedelta]]:
    """The reminder tiers before a due time (48 h, 24 h, 2 h): the planner's urgency marks are these (final-plan §1.11)."""
    return [(name, gap) for name, gap in domain.TIERS if gap]


def days_ahead(n: int) -> list[str]:
    today = now().date()
    return [today.isoformat(), (today + timedelta(days=n)).isoformat()]


def to_do(c, uid: int) -> int:
    """The menu's count of "My work": assignments still to hand in before their due time, or sent back for revision."""
    t_now = iso(now())
    return sum(1 for w in repo.work_of(c, uid, _today()) if TABS[domain.student_state(
        _sub_of_work(w), domain.effective_due(w["due_at"], w["group_due"], w["student_due"], w["revision_due"]), t_now)] == "todo")


# ---------------------------------------------------------------- «Siniflərim» (CW-22)
REVIEW_PAGE = 50


def scopes(c, user) -> dict[int, list[tuple[list[int], int | None]]]:
    """``scope`` of every course the teacher teaches, in a fixed number of queries."""
    return _unit_scopes(c, user)[2]


def _unit_scopes(c, user) -> tuple[list[dict], dict, dict[int, list]]:
    """(the teacher's units, each unit's groups and subgroup, the scope by course)."""
    if user["role"] not in TEACHERS:
        return [], {}, {}
    units = repo.teacher_units(c, user["id"])
    aud = timetable.audience(c, [u["id"] for u in units]) if units else {}
    out: dict[int, list] = {}
    for u in units:
        out.setdefault(u["course_id"], []).append(aud[u["id"]])
    for cid in repo.lead_without_units(c, user["id"]):
        out[cid] = [([], None)]
    return units, aud, out


def _load(c, user) -> dict | None:
    """Everything the cards and the review queue read, for all the teacher's courses at once: the scopes, the students
    in force today, the published assignments with their targets, extensions and work."""
    units, aud, sc_by = _unit_scopes(c, user)
    if not sc_by:
        return None
    return _gather(c, sc_by, units, aud)


def _gather(c, sc_by: dict[int, list], units: list[dict] | None = None, aud: dict | None = None) -> dict:
    cids = sorted(sc_by)
    students = [s for s in repo.students_of(c, cids, _today()) if covers(sc_by[s["course_id"]], s)]
    assignments = [a for a in repo.assignments_of(c, cids) if a["published_at"]]
    aids = [a["id"] for a in assignments]
    return {"scopes": sc_by, "courses": {co["id"]: co for co in repo.courses(c, cids)}, "students": students,
            "assignments": assignments, "targets": repo.targets_of(c, aids), "exts": repo.extensions_of(c, aids),
            "work": repo.work_of_assignments(c, aids), "units": units or [], "aud": aud or {}}


def _states(d: dict, t_now: str):
    """(assignment, student, work, effective due, state) of every published assignment and each of its students the
    teacher covers."""
    by_course: dict[int, list[dict]] = {}
    for s in d["students"]:
        by_course.setdefault(s["course_id"], []).append(s)
    for a in d["assignments"]:
        for s in by_course.get(a["course_id"], []):
            if domain.in_targets(s, d["targets"][a["id"]]):
                w = d["work"].get((a["id"], s["id"]))
                due = _due(a, s, w, d["exts"][a["id"]])
                yield a, s, w, due, domain.state(w, due, t_now)


def classes(c, user) -> dict:
    """The teacher's classes: one card per course and group (a subgroup when only it is theirs) with today's students,
    its unit kinds and the counts of its published work: to check, missing, handed in late, graded and not returned;
    the nearest due time. A fixed number of queries however many cards (CW-22)."""
    d = _load(c, user)
    if not d:
        return {"cards": [], "to_review": 0}
    t_now, aud = iso(now()), d["aud"]
    cover: dict[tuple[int, int], set] = {}
    kinds: dict[tuple[int, int], set] = {}
    groups_of = {cid: sorted({s["group_id"] for s in d["students"] if s["course_id"] == cid and s["group_id"]}) for cid in d["scopes"]}
    for u in d["units"]:
        groups, sub = aud[u["id"]]
        for g in groups or groups_of[u["course_id"]]:
            cover.setdefault((u["course_id"], g), set()).add(sub)
            kinds.setdefault((u["course_id"], g), set()).add(u["kind"])
    for cid, sc in d["scopes"].items():
        if sc == [([], None)]:
            for g in groups_of[cid]:
                cover.setdefault((cid, g), set()).add(None)
    cards: dict[tuple, dict] = {}
    by_class: dict[tuple[int, int], list[dict]] = {}
    for s in d["students"]:
        by_class.setdefault((s["course_id"], s["group_id"]), []).append(s)
    for (cid, g), subs in cover.items():
        for sub in ([None] if None in subs else sorted(subs)):
            mine = [s for s in by_class.get((cid, g), ()) if sub is None or s["subgroup"] == sub]
            if mine:
                co = d["courses"][cid]
                cards[(cid, g, sub)] = {"course_id": cid, "course": co["name"], "code": co["code"], "group_id": g, "group": mine[0]["grp"],
                                        "subgroup": sub, "kinds": sorted(kinds.get((cid, g), [])), "students": len(mine),
                                        "assignments": set(), "ungraded": 0, "missing": 0, "late": 0, "unreturned": 0, "next_due": None}
    review = 0
    for a, s, w, due, st in _states(d, t_now):
        card = cards.get((a["course_id"], s["group_id"], None)) or cards.get((a["course_id"], s["group_id"], s["subgroup"]))
        if not card:
            continue
        card["assignments"].add(a["id"])
        card["ungraded"] += st == "submitted"
        card["missing"] += st == "missing"
        card["unreturned"] += st == "graded"
        card["late"] += domain.late(w, due) and st != "revision"
        review += st == "submitted"
        if a["due_at"] > t_now[:16] and (not card["next_due"] or a["due_at"] < card["next_due"]):
            card["next_due"] = a["due_at"]
    out = sorted(cards.values(), key=lambda x: (x["course"], x["group"] or "", x["subgroup"] or 0))
    for x in out:
        x["assignments"] = len(x["assignments"])
    return {"cards": out, "to_review": review}


def review_queue(c, user, page: int) -> dict:
    """«Yoxlama növbəsi»: the work handed in and not graded yet in all the teacher's classes, the oldest first."""
    d = _load(c, user)
    items = []
    if d:
        for a, s, w, due, st in _states(d, iso(now())):
            if st == "submitted":
                items.append({"submission_id": w["id"], "assignment_id": a["id"], "title": a["title"], "course_id": a["course_id"],
                              "course": d["courses"][a["course_id"]]["name"], "student_id": s["id"], "student": s["full_name"],
                              "group": s["grp"], "subgroup": s["subgroup"], "submitted_at": w["submitted_at"], "late": int(domain.late(w, due)),
                              "version_no": w["version_no"], "due_at": due})
    items.sort(key=lambda x: (x["submitted_at"], x["submission_id"]))
    pages = max(1, -(-len(items) // REVIEW_PAGE))
    page = min(max(page, 1), pages)
    return {"items": items[(page - 1) * REVIEW_PAGE:page * REVIEW_PAGE], "total": len(items), "page": page, "pages": pages}


def class_page(c, user, course_id: int, group_id: int, subgroup: int | None) -> dict | None:
    """One class (a course's group, or a subgroup of it) of the teacher: its students today, its assignments (drafts too)
    with each student's state, and the archived ones. 404 for a class the teacher's units do not reach whole."""
    t = _teaching(c, user, course_id)
    if not t:
        return None
    co, sc = t
    if not domain.reaches(sc, repo.course_groups(c, course_id), group_id, subgroup):
        return None
    day, t_now = _today(), iso(now())
    students = [s for s in repo.audience(c, course_id, day) if s["group_id"] == group_id and (subgroup is None or s["subgroup"] == subgroup)]
    if not students:
        return None
    all_a = repo.assignments_of(c, [course_id])
    tg = repo.targets_of(c, [a["id"] for a in all_a])
    shown = [a for a in all_a if not tg[a["id"]] or any(x["group_id"] == group_id and (subgroup is None or x["subgroup"] in (None, subgroup))
                                                           for x in tg[a["id"]])]
    aids = [a["id"] for a in shown]
    work, exts = repo.work_of_assignments(c, aids), repo.extensions_of(c, aids)
    out = []
    for a in shown:
        cells, states = {}, []
        for s in students:
            if not domain.in_targets(s, tg[a["id"]]):
                continue
            w = work.get((a["id"], s["id"]))
            due = _due(a, s, w, exts[a["id"]])
            st = domain.state(w, due, t_now) if a["published_at"] else "assigned"
            states.append(st)
            cells[s["id"]] = {"state": st, "score": w["score"] if w else None, "late": domain.late(w, due),
                              "submission_id": w["id"] if w else None}
        out.append({**a, "targets": tg[a["id"]], "counts": domain.counts(states), "cells": cells,
                    "can_edit": user["id"] in (a["created_by"], co["teacher_id"])})
    return {"course": {k: co[k] for k in ("id", "name", "code", "teacher_id")}, "group_id": group_id, "group": students[0]["grp"],
            "subgroup": subgroup, "students": [{k: s[k] for k in ("id", "full_name", "student_no", "subgroup")} for s in students],
            "assignments": out, "archived": repo.archived_of(c, course_id), "groups": _groups_of(c, co, sc),
            "components": _component_list(c, co)}


def status(c, user, aid: int, group_id: int | None, subgroup: int | None) -> dict | None:
    """The assignment's status page: each of the teacher's students in its audience today (of one class when given), with
    their state, work, effective due time and extension; a work of a student who has left since is listed too."""
    view = teacher_view(c, user, aid)
    if not view:
        return None
    a = repo.assignment(c, aid, archived=True)
    co = repo.course(c, a["course_id"])
    sc = scope(c, user, co)
    day, t_now = _today(), iso(now())
    students = [s for s in repo.audience(c, co["id"], day, aid) if covers(sc, s)]
    work = {w["student_id"]: w for w in repo.submissions_of(c, aid)}
    here = {s["id"] for s in students}
    left = [s for s in repo.students_ever(c, co["id"], [u for u in work if u not in here]) if covers(sc, s)]
    exts = repo.extensions(c, aid)
    reminded = repo.manual_reminders(c, aid, [s["id"] for s in students]) if students else {}
    flagged = repo.flagged_of(c, aid)
    recent = iso(now() - domain.MANUAL_EVERY)
    rows_ = []
    for s in students + left:
        if group_id is not None and (s["group_id"] != group_id or (subgroup is not None and s["subgroup"] != subgroup)):
            continue
        w = work.get(s["id"])
        due = _due(a, s, w, exts)
        rows_.append({"student_id": s["id"], "full_name": s["full_name"], "student_no": s["student_no"], "group_id": s["group_id"],
                      "group": s["grp"], "subgroup": s["subgroup"], "left": s["id"] not in here, "due_at": due,
                      "extended": next((x["due_at"] for x in exts if x["student_id"] == s["id"]), None), "reminded_at": reminded.get(s["id"]),
                      "reminded_recently": (reminded.get(s["id"]) or "") > recent,
                      "state": domain.state(w, due, t_now) if a["published_at"] else "assigned",
                      **({k: w[k] for k in ("submitted_at", "version_no", "score", "feedback", "returned_at", "revision_at")}
                         | {"late": int(domain.late(w, due)), "submission_id": w["id"], "flagged": w["id"] in flagged} if w
                         else {"submission_id": None, "version_no": 0, "score": None})})
    return {**view, "rows": rows_, "group_extensions": [x for x in exts if x["group_id"]], "counts": domain.counts([r["state"] for r in rows_]),
            "components": _component_list(c, co)}


# ---------------------------------------------------------------- the demo (CW-53)
def seed_demo(c, course_id: int, student_id: int, spec: dict, at: datetime, ungraded: set[int] | None = None) -> None:
    """The demo's classwork (content/classwork.json), called by ``store.seed`` only (prod never seeds; SA-60): in one
    course, assignments whose work is in every state, as the services leave it: each version with its receipt and queued
    for the similarity job, scores and rubric levels, returns, a return for revision with its row, the scores' component
    totals in the journal through journal.service, a draft scheduled for later, a post, the demo student's
    notifications and the hint between two alike essays. ``student_id`` is the demo student, whose own state each
    assignment names; the work of ``ungraded`` (the Zəka Radar storylines' students, whose journal tells their story) is
    handed in and not graded yet. Deterministic: random.Random(42), times from ``at``."""
    import random
    rng = random.Random(42)
    co = repo.course(c, course_id)
    teacher = repo.person(c, co["teacher_id"])
    day = at.date().isoformat()
    students = repo.audience(c, course_id, day)
    stamp = lambda d: iso(at + d)                                               # noqa: E731
    # a student scores as their published journal says they do (the demo's Zəka Radar storylines stay as they are)
    ratio = {}
    for st in students:
        got = [(i["score"], i["max"]) for i in journal.student_grades(c, st["id"], co)["items"]
               if i["name"] in ("Sərbəst iş 1", "Laboratoriya / məşğələ") and i["score"] is not None]
        ratio[st["id"]] = sum(g for g, _ in got) / sum(m for _, m in got) if got else 0.75
    graded_by_component: dict[str, tuple[dict, set[int]]] = {}
    mine: dict[str, int] = {}
    for x in spec["assignments"]:
        due = (at + timedelta(days=x["due"])).strftime("%Y-%m-%dT23:59")
        values = {"title": x["title"], "body": x["body"], "due_at": due, "max_score": x["max"], "component": x["component"],
                  "late_rule": "mark", "rubric": _rubric_text(domain.rubric_input(x.get("rubric"), x["max"])[0])}
        draft = "publish_at" in x
        made = stamp(timedelta(days=x.get("published", 0), hours=-3))
        aid = repo.insert(c, course_id, values, teacher["id"], made, not draft,
                          (at + timedelta(days=x["publish_at"])).strftime(MIN) if draft else None)
        mine[x["key"]] = aid
        if draft:
            continue
        a = repo.assignment(c, aid)
        opened, closes = datetime.fromisoformat(made), datetime.strptime(due, MIN)
        alike = 0
        for st in students:
            own = st["id"] == student_id
            want = x.get("aysel") if own else None
            if own and want in ("assigned", "missing") or not own and rng.random() >= x["handed"]:
                continue
            late = not own and closes < at and rng.random() < 0.08
            end = min(at, closes) if not late else min(at, closes + timedelta(hours=rng.randint(2, 30)))
            handed = iso(opened + (end - opened) * (0.35 + 0.6 * rng.random()) if not late else end)
            text = spec["alike"] if x.get("alike") and alike < x["alike"] and not own else rng.choice(spec["answers"])
            alike += text == spec["alike"]
            sid, no = repo.save_submission(c, aid, st["id"], handed, late) or (0, 0)
            vid = repo.add_version(c, sid, no, text, handed, late, domain.receipt(aid, st["id"], no, handed, text, []))
            repo.queue_text(c, vid, sid, aid, st["id"], handed)
            graded = want in ("returned", "graded", "revision") if own else closes < at and rng.random() < x["graded"] and st["id"] not in (ungraded or ())
            if not graded:
                continue
            rubric = domain.rubric_of(a["rubric"])
            r = min(1.0, max(0.0, ratio[st["id"]] + rng.uniform(-0.08, 0.08)))
            marks = (x.get("aysel_marks") if own else [_nearest_level(cr, r) for cr in rubric["criteria"]]) if rubric else None
            score = (round(sum(cr["levels"][i]["points"] for i, cr in zip(marks, rubric["criteria"], strict=True)), 2) if rubric and marks
                     else round(x["max"] * r * 4) / 4)
            when = iso(min(at - timedelta(hours=2), closes + timedelta(days=1, hours=rng.randint(0, 20))))
            repo.grade(c, sid, score, x.get("feedback") if own else None, json.dumps(marks) if marks is not None else None, None, teacher["id"], when)
            graded_by_component.setdefault(x["component"], (a, set()))[1].add(st["id"])
            if want == "revision" or (not own and rng.random() < x.get("revision", 0)):
                repo.revise(c, repo.submission(c, sid), x["note"], (at + timedelta(days=3)).strftime("%Y-%m-%dT23:59"), teacher["id"], when)
            elif want == "returned" or (not own and rng.random() < x["returned"]):
                repo.give_back(c, [sid], teacher["id"], when)
        _ledger(c, co, a, {s["id"]: None for s in repo.submissions_of(c, aid)}, _reason("grade", a))
    comps = _components(c, co)
    for a, uids in graded_by_component.values():
        _to_journal(c, teacher, co, a, sorted(uids), comps, _reason("grade", a), moved=uids)   # the demo's works make its totals
    repo.insert_post(c, course_id, teacher["id"], spec["post"], stamp(timedelta(days=-1, hours=-2)))
    new, back, again = (repo.assignment(c, mine[k]) for k in ("home3", "lab1", "lab2"))
    for kind, (title, body), a, d, read in (("assignment", (T3("Yeni tapşırıq: {title}", title=Lit(new["title"])), co["name"]), new,
                                              timedelta(days=-2, hours=-3), False),
                                             ("grade", _graded_notice("returned", co), back, timedelta(days=-9), True),
                                             ("grade", _graded_notice("revision", co), again, timedelta(days=-1, hours=-5), False)):
        notify(c, student_id, kind, title, body, f"/student/work/{a['id']}", at + d, read=read, email=False, push=False)
    for _ in range(20):                                 # every seeded version compared now: the job starts with an empty queue
        if not repo.queued_texts(c, 1) or similarity(c, at, commit=False).startswith(("waiting", "compared 0")):
            break


def _nearest_level(criterion: dict, share: float) -> int:
    """The level of a rubric criterion whose share of its highest points is nearest ``share`` (the demo's scores)."""
    top = max(lv["points"] for lv in criterion["levels"]) or 1
    return min(range(len(criterion["levels"])), key=lambda i: abs(criterion["levels"][i]["points"] / top - share))


# ---------------------------------------------------------------- a department head's counts (CW-45; SA-04)
def head_courses(c, user) -> list[int]:
    """The active courses a department head covers, by the journal's rule (``journal.head_covers``): a grant of the
    course, its department, its faculty or one without a scope; with no grant, the head's own department."""
    if user["role"] != "dept_head":
        return []
    grants = repo.head_grants(c, user["id"])
    if not grants:
        own = repo.own_department(c, user["id"])
        return repo.active_courses(c, [own] if own else [], [])
    if any(g["scope_type"] is None for g in grants):
        deps = repo.departments_of(c, None)
    else:
        deps = [g["scope_id"] for g in grants if g["scope_type"] == "department"]
        deps += repo.departments_of(c, [g["scope_id"] for g in grants if g["scope_type"] == "faculty"])
    return repo.active_courses(c, deps, [g["scope_id"] for g in grants if g["scope_type"] == "course"])


HEAD_COUNTS = {"submitted": "ungraded", "missing": "missing", "graded": "unreturned", "returned": "returned"}   # as a teacher's cards


def department(c, user) -> dict:
    """GET /api/classes/department: one card per course of the head's department with students today: its teachers, its
    published assignments and the counts of their work; numbers only, no student, text, file, score or hint (SA-04)."""
    cids = head_courses(c, user)
    if not cids:
        return {"courses": []}
    # the students of a course without published work are only counted; the others' work is read as a teacher's cards
    with_work = repo.published_courses(c, cids)
    d = _gather(c, {cid: [([], None)] for cid in cids if cid in with_work})
    t_now = iso(now())
    cards = {co["id"]: {"course_id": co["id"], "course": co["name"], "code": co["code"], "students": 0, "assignments": 0, "late": 0,
                        **dict.fromkeys(HEAD_COUNTS.values(), 0), "next_due": None} for co in repo.courses(c, cids)}
    for cid, n in repo.count_students(c, [x for x in cids if x not in with_work], _today()).items():
        cards[cid]["students"] = n
    for s in d["students"]:
        cards[s["course_id"]]["students"] += 1
    for a in d["assignments"]:
        cards[a["course_id"]]["assignments"] += 1
    for a, _, w, due, st in _states(d, t_now):
        x = cards[a["course_id"]]
        if st in HEAD_COUNTS:
            x[HEAD_COUNTS[st]] += 1
        x["late"] += domain.late(w, due) and st != "revision"
        if a["due_at"] > t_now[:16] and (not x["next_due"] or a["due_at"] < x["next_due"]):
            x["next_due"] = a["due_at"]
    names = repo.unit_teachers(c, [x["course_id"] for x in cards.values() if x["students"]])
    out = [{**x, "teachers": names.get(x["course_id"], [])} for x in cards.values() if x["students"]]
    return {"courses": sorted(out, key=lambda x: (x["course"], x["code"]))}


def department_course(c, user, course_id: int) -> dict | None:
    """GET /api/classes/department/{course}: the course's published assignments with the counts of their work by state
    (numbers only); None for a course the head does not cover."""
    if course_id not in head_courses(c, user):
        return None
    d = _gather(c, {course_id: [([], None)]})
    co, t_now = d["courses"][course_id], iso(now())
    names = {u["id"]: u["full_name"] for u in repo.users_named(c, sorted({a["created_by"] for a in d["assignments"]}))}
    out = {a["id"]: {"id": a["id"], "title": a["title"], "due_at": a["due_at"], "component": a["component"], "max_score": a["max_score"],
                     "week": a["week"], "author": names.get(a["created_by"]), "students": 0, "late": 0, **dict.fromkeys(domain.STATES, 0)}
           for a in d["assignments"]}
    for a, _, w, due, st in _states(d, t_now):
        x = out[a["id"]]
        x["students"] += 1
        x[st] += 1
        x["late"] += domain.late(w, due) and st != "revision"
    return {"course_id": course_id, "course": co["name"], "code": co["code"], "students": len(d["students"]),
            "teachers": repo.unit_teachers(c, [course_id]).get(course_id, []), "assignments": list(out.values()),
            "components": _component_list(c, repo.course(c, course_id))}


# ---------------------------------------------------------------- class posts (CW-24)
def _post_reader(c, user, course_id: int):
    """('teacher', course, scope) for a teacher of the course, ('student', course, None) for a student of it today."""
    t = _teaching(c, user, course_id)
    if t:
        return "teacher", t[0], t[1]
    if user["role"] == "student" and repo.audience(c, course_id, _today(), None, user["id"]):
        return "student", repo.course(c, course_id), None
    return None


def posts(c, user, course_id: int, before: int | None) -> dict | None:
    """The class feed: a teacher reads every post of the course, a student the posts that are for them today."""
    r = _post_reader(c, user, course_id)
    if not r:
        return None
    who, co, sc = r
    items = repo.posts_of(c, course_id, before) if who == "teacher" else repo.student_posts(c, course_id, user["id"], _today(), before)
    pids = [p["id"] for p in items]
    files = repo.post_files(c, pids)
    tg = repo.targets_of(c, pids, "class_post_targets", "post_id") if who == "teacher" else {}
    out = []
    for p in items:
        x = {**p, "files": files[p["id"]]}
        if who == "teacher":
            x.update(targets=tg[p["id"]], can_edit=user["id"] in (p["author_id"], co["teacher_id"]))
        out.append(x)
    return {"items": out, "more": len(items) == repo.FEED, "can_post": who == "teacher",
            "groups": _groups_of(c, co, sc) if who == "teacher" else []}


def post_create(c, user, course_id: int, body, gate=None) -> tuple[str, object]:
    """A teacher's announcement to their own groups by default (chosen ones within them with ``targets``), with their
    files; its students are told with its first 140 characters (SA-33)."""
    t = _teaching(c, user, course_id)
    if not t:
        return "missing", None
    co, sc = t
    text, problem = domain.text_input(body.get("body"), "body", domain.POST_MAX)
    if problem or not text:
        return "invalid", problem or E("Elanın mətnini yazın")
    targets, problem = _targets(c, co, sc, body.get("targets"))
    if problem:
        return "invalid", problem
    files, problem = _materials(c, user, body.get("file_ids"), 0)
    if problem:
        return "invalid", problem
    if gate:
        gate()
    pid = repo.insert_post(c, course_id, user["id"], text, iso(now()))
    repo.set_targets(c, pid, _own_groups(c, co, sc) if targets is None else targets, "class_post_targets", "post_id")
    repo.attach(c, "class_post_files", "post_id", pid, files)
    audit(c, user["id"], "post_create", "course", f"#{course_id} · post #{pid}")
    short = text if len(text) <= 140 else text[:139].rstrip() + "…"
    comms.notify_many(c, [s["id"] for s in repo.post_readers(c, course_id, pid, _today())], "announcement",
                      T3("Yeni elan: {course}", course=co["name"]), Lit(short), f"/student/course/{course_id}")
    return "ok", _one_post(c, user, pid)


def _one_post(c, user, pid: int) -> dict:
    p = repo.post(c, pid)
    return {**p, "files": repo.post_files(c, [pid])[pid], "targets": repo.targets_of(c, [pid], "class_post_targets", "post_id")[pid],
            "can_edit": True}


def _post_mine(c, user, pid: int):
    """(post, course, scope) for its author or the course's lead teacher; 'forbidden' for another teacher of the course."""
    p = repo.post(c, pid)
    t = _teaching(c, user, p["course_id"]) if p else None
    if not t:
        return None
    return (p, *t) if user["id"] in (p["author_id"], t[0]["teacher_id"]) else "forbidden"


def post_edit(c, user, pid: int, body) -> tuple[str, object]:
    """The text, the targets and the files of a post (its readers are not told again)."""
    m = _post_mine(c, user, pid)
    if m is None:
        return "missing", None
    if m == "forbidden":
        return "forbidden", E("Elanı yalnız onun müəllifi və fənnin rəhbər müəllimi dəyişir")
    p, co, sc = m
    text, problem = domain.text_input(body.get("body", p["body"]), "body", domain.POST_MAX)
    if problem or not text:
        return "invalid", problem or E("Elanın mətnini yazın")
    targets, problem = _targets(c, co, sc, body.get("targets"))
    if problem:
        return "invalid", problem
    files, kept = None, {f["id"] for f in repo.post_files(c, [pid])[pid]}
    if body.get("file_ids") is not None:                  # the whole list: the post's own files stay, new ones are the editor's
        files, problem = domain.ids_input(body.get("file_ids"), "file_ids", domain.MAX_FILES)
        new = [f for f in files if f not in kept]
        if not problem and new and len(repo.own_materials(c, user["id"], new)) != len(new):
            problem = E("Fayl tapılmadı və ya bu işə aid deyil")
        if problem:
            return "invalid", problem
    repo.update_post(c, pid, text, iso(now()))
    if targets is not None:
        repo.set_targets(c, pid, targets, "class_post_targets", "post_id")
    if files is not None:
        for fid in kept - set(files):
            repo.detach(c, "class_post_files", "post_id", pid, fid)
        repo.attach(c, "class_post_files", "post_id", pid, [f for f in files if f not in kept])
    audit(c, user["id"], "post_edit", "course", f"#{p['course_id']} · post #{pid}")
    return "ok", _one_post(c, user, pid)


def post_delete(c, user, pid: int) -> tuple[str, object]:
    m = _post_mine(c, user, pid)
    if m is None:
        return "missing", None
    if m == "forbidden":
        return "forbidden", E("Elanı yalnız onun müəllifi və fənnin rəhbər müəllimi dəyişir")
    repo.delete_post(c, pid)
    audit(c, user["id"], "post_delete", "course", f"#{m[0]['course_id']} · post #{pid}")
    return "ok", {"deleted": True}


# ---------------------------------------------------------------- files (CW-10)
def file_for(c, user, fid: int) -> dict | None:
    """A classwork file to its owner; a submission's file to the teachers who cover its student (SA-02); a teacher's file
    of an assignment or a post to the course's teachers and to the students it is for today, checked at every download
    (SA-08: an ended enrolment or another group reads nothing). An archived assignment's files stay with its teachers."""
    f = repo.file(c, fid)
    if not f or f["scan"] == "purged":                  # its retention period is over (CW-50): as no such file
        return None
    if f["owner_id"] == user["id"]:
        return f
    teacher = user["role"] in TEACHERS
    if f["purpose"] == "submission":
        ok = teacher and any(_reads_work(c, user, s["course_id"], s["student_id"]) for s in repo.file_submissions(c, fid))
        return f if ok else None
    day = _today()
    for a in repo.file_assignments(c, fid):
        if teacher and _teaching(c, user, a["course_id"]):
            return f
        if user["role"] == "student" and a["active"] and a["published_at"] and repo.audience(c, a["course_id"], day, a["id"], user["id"]):
            return f
    for p in repo.file_posts(c, fid):
        if teacher and _teaching(c, user, p["course_id"]):
            return f
        if user["role"] == "student" and repo.post_readers(c, p["course_id"], p["id"], day, user["id"]):
            return f
    return None


def uploads_on(c) -> bool:
    """SA-60: the administrator's switch of classwork uploads (an incident stops them without a redeploy); on by default."""
    return (store.setting(c, "classwork") or {}).get("uploads", True) is not False


def set_uploads(c, user, on: bool) -> bool:
    store.set_setting(c, "classwork", {**(store.setting(c, "classwork") or {}), "uploads": on})
    audit(c, user["id"], "classwork_uploads_on" if on else "classwork_uploads_off", "settings", "")
    return on


def upload_tmp() -> Path:
    return store.UPLOADS / "tmp"


def disk_ok() -> bool:
    try:
        u = shutil.disk_usage(store.DATA)
    except OSError:
        return True                                  # no answer from the disk is not a reason to refuse
    return u.free >= DISK_FREE[0] and u.free >= DISK_FREE[1] * u.total


def keep_upload(c, user, up: dict, purpose: str | None = None) -> dict:
    """Move a checked upload into the content-addressed store and give it its row (SA-17: the blob is in place before the
    row that names it, under the write lock the clean-up job also takes). ``purpose``: another module's constant (Task 52:
    'message'), never a request's value; by default a teacher's material or a student's work."""
    repo.lock(c)
    dest = store.UPLOADS / f"{up['sha256']}.bin"
    try:
        os.replace(up["path"], dest)
    except PermissionError:                          # Windows: the same bytes are open for a download; they are already there
        os.utime(dest)
    if os.name == "posix":
        os.chmod(dest, 0o600)
    purpose = purpose or ("material" if user["role"] in TEACHERS else "submission")
    fid = repo.add_file(c, user["id"], up["name"], filecheck.MIME[up["kind"]], up["size"], up["sha256"], dest.name, purpose,
                        "basic", iso(now()))
    return {"id": fid, "filename": up["name"], "size": up["size"], "scan": "basic"}


# ---------------------------------------------------------------- who teaches whom, for messaging (Task 52, MSG-02)
FILE_MAX = filecheck.MAX_FILE


def fold(text: str) -> str:
    """A name case-folded as Azerbaijani (İ/i, I/ı) for a search by name."""
    return domain.fold(text)


def check_name(name: str) -> tuple[str, dict | None]:
    """The classwork file checks for another module (Task 52): a name's type, or why it is refused."""
    return filecheck.name_problem(name)


def check_file(fp, name: str, size: int) -> tuple[str, dict | None]:
    """The spooled file's content against its name (SA-14), for another module's upload stream."""
    return filecheck.check(fp, name, size)


def teachers_of(c, student: dict) -> list[dict]:
    """The people who teach this student today, one row per teacher and course: the teacher of each active unit of the
    student's courses in force today whose groups and subgroup the student attends (a unit without a teacher is the course
    teacher's), and a course's teacher when the course has no unit. The same S1 rule as ``scope``, seen from the student;
    an inactive account teaches nobody. [{id, full_name, role, course_id, course, code}]"""
    if student.get("role") != "student":
        return []
    ens = {e["course_id"]: e for e in repo.enrolments_of(c, student["id"], _today())}
    if not ens:
        return []
    units = repo.course_units(c, sorted(ens))
    aud = timetable.audience(c, [u["id"] for u in units]) if units else {}
    courses = {co["id"]: co for co in repo.courses(c, sorted(ens))}
    pairs = {(u["teacher_id"], u["course_id"]) for u in units if u["teacher_id"] and covers([aud[u["id"]]], ens[u["course_id"]])}
    held = {u["course_id"] for u in units}
    pairs |= {(co["teacher_id"], cid) for cid, co in courses.items() if cid not in held and co["teacher_id"]}
    people = repo.active_people(c, [t for t, _ in pairs])
    return sorted(({**people[t], "course_id": cid, "course": courses[cid]["name"], "code": courses[cid]["code"]}
                   for t, cid in pairs if t in people), key=lambda x: (x["full_name"], x["id"], x["course_id"]))


def teaches(c, user, student_id: int) -> bool:
    """Whether the user, in the session's role, teaches this student today (``scope`` of some course covers them)."""
    sc_by = scopes(c, user)
    return bool(sc_by) and any(e["course_id"] in sc_by and covers(sc_by[e["course_id"]], e)
                               for e in repo.enrolments_of(c, student_id, _today()))


def students_of_teacher(c, user, q: str = "", limit: int = 20) -> list[dict]:
    """The students the user teaches today (``scope``), whose name holds ``q`` (case-folded), at most ``limit``, each once
    with the courses they are taught: [{id, full_name, grp, courses: [{id, name, code}]}]."""
    sc_by = scopes(c, user)
    if not sc_by:
        return []
    courses = {co["id"]: co for co in repo.courses(c, sorted(sc_by))}
    want, out = domain.fold(q), dict[int, dict]()
    for s in repo.students_of(c, sorted(sc_by), _today()):
        if covers(sc_by[s["course_id"]], s) and want in domain.fold(s["full_name"] or ""):
            if s["id"] not in out and len(out) >= limit:
                continue
            co = courses[s["course_id"]]
            out.setdefault(s["id"], {"id": s["id"], "full_name": s["full_name"], "grp": s["grp"], "courses": []})["courses"].append(
                {"id": co["id"], "name": co["name"], "code": co["code"]})
    return list(out.values())


def course_students(c, course_id: int, student_id: int | None = None) -> list[dict]:
    """The course's students today (one of them with ``student_id``): id, full_name, group_id (effective), subgroup, grp."""
    return repo.audience(c, course_id, _today(), None, student_id)


def unit_teachers(c, course_id: int) -> list[tuple[int, list[int], int | None]]:
    """(teacher, groups, subgroup) of each active unit of the course with an active teacher; the course's teacher with every
    group when it has no unit: who teaches which class of it (``scope`` of each teacher)."""
    units = repo.course_units(c, [course_id])
    aud = timetable.audience(c, [u["id"] for u in units]) if units else {}
    if units:
        out = [(u["teacher_id"], *aud[u["id"]]) for u in units if u["teacher_id"]]
    else:
        co = repo.course(c, course_id)
        out = [(co["teacher_id"], [], None)] if co and co["teacher_id"] else []
    people = repo.active_people(c, [t for t, _, _ in out])
    return [x for x in out if x[0] in people]


def clean_files(c) -> str:
    """Hourly: classwork uploads never handed in within a day, their blobs when no row names them and nothing wrote them in
    the last day, and spooled bodies older than a day (SA-17)."""
    before = iso(now() - ORPHAN_AFTER)
    old = time.time() - ORPHAN_AFTER.total_seconds()
    rows_ = blobs = parts = 0
    for purpose in PURPOSES:
        repo.lock(c)
        for f in repo.orphan_files(c, purpose, before, 500):
            repo.drop_file(c, f["id"])
            rows_ += 1
            p = store.UPLOADS / f["path"]
            if not repo.path_used(c, f["path"]) and p.is_file() and p.stat().st_mtime < old:
                p.unlink()
                blobs += 1
        c.commit()
    tmp = upload_tmp()
    for p in tmp.glob("*.part") if tmp.is_dir() else ():
        try:
            if p.stat().st_mtime < old:
                p.unlink()
                parts += 1
        except FileNotFoundError:
            pass
    return f"files {rows_} · blobs {blobs} · parts {parts}"


KEEP_FLAGS = timedelta(days=365)        # a similarity hint, from its assignment's due time (SA-50)


def purge_old(c, keep_years: int) -> tuple[int, int]:
    """retention.purge (CW-50, SA-50): the similarity hints of assignments due more than KEEP_FLAGS ago, and, once the
    university sets ``classwork_keep_years`` (0 keeps them), the files of the work handed in to assignments due more than
    that many years ago: their bytes go, their rows stay marked 'purged' (a version's text, receipt and file list are
    append-only, and the receipt stays checkable), and a download answers as for no such file. (hints, files) deleted."""
    flags = repo.purge_flags(c, (now() - KEEP_FLAGS).strftime(MIN))
    files = 0
    if keep_years > 0:
        before = (now() - timedelta(days=365 * keep_years)).strftime(MIN)
        while True:
            batch = repo.old_work_files(c, before, 500)       # read outside the write lock: the walk can be long
            repo.lock(c)
            for f in batch:
                repo.purge_file(c, f["id"])
                p = store.UPLOADS / f["path"] if f["path"] else None
                if p and not repo.blob_kept(c, f["path"]) and p.is_file():
                    p.unlink()
            c.commit()
            files += len(batch)
            if len(batch) < 500:
                break
    return flags, files


jobs.periodic("classwork.files", timedelta(hours=1), clean_files)
jobs.periodic("classwork.remind", timedelta(minutes=5), remind)
jobs.periodic("classwork.digest", timedelta(hours=1), digest)
jobs.periodic("classwork.publish", timedelta(minutes=1), publish_due)
jobs.periodic("classwork.similarity", timedelta(minutes=2), similarity)
