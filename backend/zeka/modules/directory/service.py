"""Directory changes: validation, references, uniqueness and the audit log (tasks/todo.md, Task 15)."""
from __future__ import annotations

from typing import Any

from ...core.i18n import E, Lit, T3
from ...legacy.docs import az_upper
from ...legacy.engine import az_lower
from ...legacy.store import audit, begin, iso, notify, now
from ..comms import service as comms
from ..identity import domain as identity_rules
from ..identity import service as identity
from ..integrity import domain as integrity_rules
from ..integrity import service as integrity
from . import domain, repo


def today() -> str:
    return now().date().isoformat()


def get(c, entity: str, rid: int):
    """For other modules: one directory row (its public columns)."""
    return repo.get(c, entity, rid, public=True)


def _check_refs(c, entity: str, values: dict) -> dict | None:
    roles = domain.ENTITIES[entity].get("ref_roles", {})
    for field, target in domain.refs(entity).items():
        rid = values.get(field)
        if rid is None:
            continue
        ref = repo.get(c, target, rid)
        if not ref:
            return E("«{field}» sahəsində seçilən sətir tapılmadı", field=domain.label(field))
        if field in roles and ref["role"] not in roles[field]:
            return E("«{field}» sahəsində müəllim seçin", field=domain.label(field))
    return None


def _group_faculty(c, entity: str, record: dict) -> dict | None:
    if entity != "groups":
        return None
    spec, fac = repo.get(c, "specialties", record["specialty_id"]), repo.get(c, "faculties", record["faculty_id"])
    return domain.group_faculty_problem(fac["id"], spec["faculty_id"], fac["name"]) if spec and fac else None


def groups_follow(c, user_id: int | None, specialty_id: int, faculty_id: int) -> None:
    """A group's faculty is its specialty's: a specialty that changed its faculty takes its groups with it, in the same
    transaction. The directory screen and the import call it."""
    for g in repo.groups_elsewhere(c, specialty_id, faculty_id):
        repo.update(c, "groups", g["id"], {"faculty_id": faculty_id})
        audit(c, user_id, "directory_update", "groups", f"{g['id']} · faculty_id: {g['faculty_id']} → {faculty_id}")


def find_person(c, text: str, among: set[int] | None = None) -> int:
    """The id of the person a filter names: a student number, a user name, an id, or a name that fits one person. ValueError
    with the message otherwise. ``among``: whom the caller reads; anyone else answers as a person who does not exist."""
    text = text.strip()
    if len(text) > 200:                                         # SQLite and int() refuse a much longer one with an error of their own
        raise ValueError(E("Şəxs tapılmadı: adı, istifadəçi adını və ya tələbə bileti nömrəsini yoxlayın"))
    number = text.isascii() and text.isdigit() and int(text) < 2 ** 63
    for col in ("student_no", "username", *(("id",) if number else ())):
        hit = repo.person_by(c, col, int(text) if col == "id" else text.lower() if col == "username" else text)
        if hit and (among is None or hit["id"] in among):
            return hit["id"]
    if number:
        return int(text)                                        # a number names an id; whether it is read, the route says
    named = repo.people_named(c, list({text, " ".join(az_upper(w[:1]) + az_lower(w[1:]) for w in text.split())}), among, 6) if len(text) > 1 else []
    exact = [x for x in named if x["full_name"] == text]
    if len(exact) == 1 or len(named) == 1:
        return (exact or named)[0]["id"]
    if named:
        raise ValueError(E("İstifadəçi adını yazın, bir neçə nəfər uyğun gəlir: {names}",
                           names=Lit(", ".join(f"{x['full_name']} ({x['username']})" for x in named[:5]) + (", …" if len(named) > 5 else ""))))
    raise ValueError(E("Şəxs tapılmadı: adı, istifadəçi adını və ya tələbə bileti nömrəsini yoxlayın"))


def find_courses(c, text: str) -> list[int]:
    """The courses a filter names, the newest first: every offering of a code, else the id."""
    text = text.strip()[:200]
    found = repo.courses_coded(c, {text, text.upper(), az_upper(text)})
    return found or ([int(text)] if text.isascii() and text.isdigit() and int(text) < 2 ** 63 else [])


def _taken(c, entity: str, values: dict, exclude: int | None = None) -> bool:
    return any(values.get(col) is not None and repo.taken(c, entity, col, values[col], exclude) for col in domain.unique(entity))


def _label(entity: str, values: dict) -> str:
    keys = domain.unique(entity)
    return str(values.get(keys[0]) if keys else values.get("name") or values.get("course_id") or "")


def _staff_alert(c, user, rid: int, roles: set, what: str):
    """Task 49 (N10, SA-27): a new staff account or a change of one is an alert; of an account that is told of alerts
    (the academic office, leadership, an administrator) a critical one, so leadership and the security contact hear it."""
    oversight = bool(roles & set(identity_rules.OVERSIGHT_ROLES))
    integrity.alert(c, "oversight_account" if oversight else "staff_account", "critical" if oversight else "info", actor_id=user["id"],
                    subject_id=rid, detail=what)


def _teaching_began(c, course_id: int) -> bool:
    co = repo.get(c, "courses", course_id)
    term = repo.get(c, "terms", co["term_id"]) if co and co.get("term_id") else None
    return bool(term and term["teaching_start"] and term["teaching_start"] <= today())


def teacher_changed(c, actor_id: int | None, course_id: int, old, new, what: str) -> None:
    """Task 49 (I-23, N6): a course's or a unit's teacher changed once the term's teaching began: another account then
    writes its scores, so the academic office hears of it. The directory screen and every import call it (SEC-INT-5)."""
    if integrity_rules.teacher_reassigned(_teaching_began(c, course_id), old, new):
        integrity.alert(c, "teacher_reassigned", actor_id=actor_id, course_id=course_id, subject_id=new, detail=f"{what} · {old} → {new}")


def unit_scope_changed(c, actor_id: int | None, course_id: int, old, new, what: str) -> None:
    """MRG-SEC-2 (N6, SA-63): a unit's groups, subgroup, course or active flag changed once the term's teaching began: whose
    scores its teacher writes and whose classwork they read changes with it (a unit without groups covers every group of
    the course), so the academic office hears of it as of a new teacher. The directory screen and every import call it."""
    if integrity_rules.teacher_reassigned(_teaching_began(c, course_id), old, new):
        integrity.alert(c, "unit_scope_changed", actor_id=actor_id, course_id=course_id, detail=f"{what} · {old} → {new}")


def _teacher_alert(c, user, course_id: int, old, new, what: str):
    teacher_changed(c, user["id"], course_id, old, new, what)


TERM_DATES = ("teaching_start", "teaching_end", "exam_start", "exam_end")
UNIT_SCOPE = ("course_id", "kind", "subgroup")         # with its groups and active flag: whose scores the unit's teacher writes


def term_dates_held(c, term_id: int) -> bool:
    """A term whose scores are published or whose exam session ended: its dates decide the lessons a final counts and the
    deadline after which a published score waits for a correction (SA-15), so only the academic office moves them, with
    its second factor (Task 49 review, SEC-INT-4); a closed term's never move."""
    from ..journal import service as journal            # here: the journal reads the directory
    t = repo.get(c, "terms", term_id)
    return bool(t) and (bool(t.get("closed_at")) or (t.get("exam_end") or "9999") < today() or journal.term_has_scores(c, term_id))


def create(c, user, entity: str, body: dict):
    """('ok', id) | ('invalid', reason) | ('taken', None). A new account has no password: its first way in is an
    activation code (a student) or, for staff in prod, a temporary password two administrators approve (Task 49)."""
    begin(c)
    values, problem = domain.clean(entity, body)
    problem = problem or domain.record_problem(entity, values) or _check_refs(c, entity, values) or _group_faculty(c, entity, values)
    if problem:
        return "invalid", problem
    if _taken(c, entity, values):
        return "taken", None
    if entity == "users" and values.get("email"):
        values = {**values, "email_changed_at": iso(now()), "email_changed_by": user["id"]}      # SA-03: a new address settles first
    rid = repo.insert(c, entity, values)
    audit(c, user["id"], "directory_create", entity, f"{rid} · {_label(entity, values)}")
    if entity == "units" and values.get("teacher_id"):
        _teacher_alert(c, user, values["course_id"], None, values["teacher_id"], f"unit {rid}")
    if entity == "users" and values.get("role") in identity_rules.MFA_ROLES:
        _staff_alert(c, user, rid, {values["role"]}, f"create · {values['role']}")
    return "ok", rid


def check(c, entity: str, rid: int, body: dict) -> tuple[str, Any]:
    """('ok', {changed values}) | ('missing'|'invalid'|'taken', reason): an update's checks without writing it (a request
    two administrators approve is checked when it is asked, Task 49)."""
    current = repo.get(c, entity, rid)
    if not current:
        return "missing", None
    values, problem = domain.clean(entity, body, partial=True)
    merged = {**current, **values}
    problem = problem or domain.record_problem(entity, merged) or _check_refs(c, entity, values) or _group_faculty(c, entity, merged)
    if problem:
        return "invalid", problem
    if _taken(c, entity, values, exclude=rid):
        return "taken", None
    return "ok", {k: v for k, v in values.items() if current[k] != v}


def update(c, user, entity: str, rid: int, body: dict, approved: bool = False):
    """('ok', None) | ('missing', None) | ('invalid', reason) | ('taken', None) | ('self', None) | ('last_admin', None) |
    ('mixed', None) | ('exam', None) | ('second_admin', [requests]). Task 49 (SA-01): in prod one administrator does not
    change a staff account's role, address or department, nor make an account staff: the answer names the requests to open, and
    ``approved`` is the second administrator's approval of one. A student's new address is refused while the student sits
    an exam (N7); the old address hears of every change."""
    begin(c)
    status, changed = check(c, entity, rid, body)
    if status != "ok":
        return status, changed
    current = repo.get(c, entity, rid)
    if entity == "terms" and current.get("closed_at") and changed.keys() & set(TERM_DATES):
        return "invalid", E("Semestr bağlanıb: onun balları, davamiyyəti və dərsləri dəyişmir")      # Task 49 (I-15): its dates too
    dates = entity == "terms" and bool(changed.keys() & set(TERM_DATES)) and term_dates_held(c, rid)
    if dates:
        if user["role"] != "academic_office":           # the administrator is a technical role (decision 2): not the calendar
            return "forbidden", E("Balları dərc olunmuş və ya imtahan sessiyası bitmiş semestrin tarixlərini yalnız tədris hissəsi dəyişir")
        from ...legacy.common import require_stepup     # here: the common layer reads the modules
        require_stepup(c, user, f"/api/directory/terms/{rid}")
    if entity == "users":
        if "role" in changed:
            if rid == user["id"]:
                return "self", None                 # nobody takes their own administrator role away by accident
            if current["role"] == "admin" and identity.last_admin(c, rid):
                return "last_admin", None
            if identity.role_mix(c, rid, primary=changed["role"]):
                return "mixed", None                # Task 49 (SA-02): the administrator's role never with an academic one
        asked = [k for k in identity_rules.TWO_ADMIN_FIELDS if k in changed]
        if asked and not approved and identity.needs_second_admin(c, current, changed.get("role")):
            return "second_admin", [{"kind": identity_rules.FIELD_KIND[k], "user_id": rid, "payload": {k: changed[k]}} for k in asked]
        if "email" in changed and current["role"] == "student" and not approved and identity.student_guard(c, user, current):
            return "exam", None
        if "role" in changed:
            identity.end_all_sessions(c, rid)       # a new role starts from a new sign-in
        if "email" in changed:
            changed |= {"email_changed_at": iso(now()), "email_changed_by": user["id"]}
            _tell_old_address(c, current)
    if changed:
        repo.update(c, entity, rid, changed)
        audit(c, user["id"], "directory_update", entity, f"{rid} · " + ", ".join(f"{k}: {current[k]} → {v}" for k, v in changed.items()))
        if entity == "specialties" and "faculty_id" in changed:
            groups_follow(c, user["id"], rid, changed["faculty_id"])
        if dates and (current.get("exam_end") or "9999") < today():      # SA-15's deadline moved after it: told at once
            integrity.alert(c, "after_close", "high", actor_id=user["id"], detail=f"term {rid} · " + ", ".join(
                f"{k}: {current[k]} → {changed[k]}" for k in TERM_DATES if k in changed))
        if entity in ("courses", "units") and "teacher_id" in changed:
            _teacher_alert(c, user, rid if entity == "courses" else current["course_id"], current["teacher_id"], changed["teacher_id"],
                           f"{entity[:-1]} {rid}")
        if entity == "units" and changed.keys() & set(UNIT_SCOPE):     # a lecture reads the whole course (S1)
            for cid in {current["course_id"], changed.get("course_id", current["course_id"])}:
                unit_scope_changed(c, user["id"], cid, {k: current[k] for k in UNIT_SCOPE}, {k: changed.get(k, current[k]) for k in UNIT_SCOPE},
                                   f"unit {rid}")
        if entity == "users" and changed.keys() & {"role", "email", "department_id"}:
            roles = identity.held_roles(c, current) | {changed.get("role") or current["role"]}
            if roles & set(identity_rules.MFA_ROLES):
                _staff_alert(c, user, rid, roles, "update · " + ", ".join(k for k in changed if k in identity_rules.TWO_ADMIN_FIELDS))
    return "ok", None


def _tell_old_address(c, u):
    """SA-01: the address an account had hears that it was replaced (the new one hears through the owner's notice)."""
    if u["email"]:
        comms.queue_to(c, u["email"], "security", "notification",
                       {"title": T3("Hesabınızın e-poçt ünvanı dəyişdirildi"),
                        "body": T3("Bunu siz istəməmisinizsə, dərhal universitetin İT xidmətinə xəbər verin."), "link": "/profile"})
    notify(c, u["id"], "security", T3("Hesabınızın e-poçt ünvanı dəyişdirildi"),
           T3("Bunu siz istəməmisinizsə, dərhal universitetin İT xidmətinə xəbər verin."), "/profile")


def set_active(c, user, entity: str, rid: int, active: bool, approved: bool = False):
    """'ok' | 'missing' | 'self' | 'last_admin' | ('second_admin', [request]). A deactivated account can no longer sign in; its
    sessions end at once. Task 49 (SA-01): in prod a staff account is reactivated only with a second administrator's approval."""
    begin(c)
    current = repo.get(c, entity, rid)
    if not current:
        return "missing"
    if entity == "users" and not active:
        if rid == user["id"]:
            return "self"
        if identity.last_admin(c, rid):             # two administrators deactivating each other: one stays
            return "last_admin"
        identity.end_all_sessions(c, rid)
    if entity == "users" and active and current["status"] != "active" and not approved and identity.needs_second_admin(c, current):
        return "second_admin", [{"kind": "reactivate", "user_id": rid, "payload": {}}]
    repo.set_active(c, entity, rid, active)
    audit(c, user["id"], "directory_activate" if active else "directory_deactivate", entity, str(rid))
    if entity == "units" and bool(current["active"]) != active:
        unit_scope_changed(c, user["id"], current["course_id"], {"active": bool(current["active"])}, {"active": active}, f"unit {rid}")
    if entity == "users" and current["status"] != ("active" if active else "disabled") and identity.has_staff_role(c, current):
        _staff_alert(c, user, rid, identity.held_roles(c, current), "activate" if active else "deactivate")
    return "ok"


def set_unit_groups(c, user, unit_id: int, group_ids) -> tuple[str, dict | None]:
    if not repo.get(c, "units", unit_id):
        return "missing", None
    if not isinstance(group_ids, list) or len(group_ids) > 50 or \
            any(isinstance(g, bool) or not isinstance(g, int) or g < 1 for g in group_ids):
        return "invalid", E("Qrupların siyahısı düzgün deyil")
    ids = sorted(set(group_ids))
    if ids and repo.existing_groups(c, ids) != set(ids):
        return "invalid", E("«{field}» sahəsində seçilən sətir tapılmadı", field=domain.label("group_ids"))
    old = repo.unit_groups(c, unit_id)
    repo.set_unit_groups(c, unit_id, ids)
    audit(c, user["id"], "directory_update", "units", f"{unit_id} · groups: {ids}")
    unit_scope_changed(c, user["id"], repo.get(c, "units", unit_id)["course_id"], old, ids, f"unit {unit_id} groups")
    return "ok", None


# ---------------------------------------------------------------- enrolments (slice 2)
def enroll(c, user, course_id: int, body: dict) -> tuple[str, dict | None]:
    """'ok' | 'missing' | 'invalid' | 'taken'. Only an active student is enrolled; an enrolment is ended, never deleted."""
    begin(c)
    if not repo.get(c, "courses", course_id):
        return "missing", None
    values, problem = domain.enrollment(body)
    if problem:
        return "invalid", problem
    student = repo.get(c, "users", values["user_id"])
    if not student or student["role"] != "student" or student["status"] != "active":
        return "invalid", E("Yalnız aktiv tələbə qeydiyyata alınır")
    if values["group_id"] and not repo.get(c, "groups", values["group_id"]):
        return "invalid", E("«{field}» sahəsində seçilən sətir tapılmadı", field=domain.label("group_id"))
    if repo.enrollment(c, course_id, values["user_id"]):
        return "taken", None
    repo.enroll(c, course_id, values)
    audit(c, user["id"], "enrollment_create", "course", f"{course_id} · {student['username']}")
    return "ok", None


def end_enrollment(c, user, course_id: int, user_id: int, end_date) -> tuple[str, dict | None]:
    e = repo.enrollment(c, course_id, user_id)
    if not e:
        return "missing", None
    problem = domain.date_problem("end_date", end_date)
    if problem:
        return "invalid", problem
    if e["begin_date"] and end_date <= e["begin_date"]:
        return "invalid", E("Bitmə tarixi başlanğıc tarixindən sonra olmalıdır")
    repo.end_enrollment(c, course_id, user_id, end_date)
    audit(c, user["id"], "enrollment_end", "course", f"{course_id} · #{user_id} · {end_date}")
    return "ok", None


# ---------------------------------------------------------------- status orders (slice 2)
def status_of(c, student_id: int) -> dict:
    events = repo.status_events(c, student_id)
    return {"status": domain.academic_status(events, today()), "events": events}


def record_status(c, user, student, values: dict, history: bool = False) -> tuple[str, object]:
    """Write one status order: ('ok', event id) | ('invalid', reason). Leave, expulsion, transfer out and graduation end
    the student's open enrolments on the effective date: earlier attendance and grades stay; the account stays active,
    so a student on leave still signs in and sees their own documents. Only the student's newest order (by effective
    date) acts: a back-dated one is history. ``history``: an order of the old system (Task 38), written as a record only,
    into a group that may since have closed; ``apply_newest`` acts once every order of the file is in (Checkpoint F,
    AR-F1, AR-F7)."""
    if student["role"] != "student":
        return "invalid", E("Status əmri yalnız tələbə barəsində verilir")
    if values["to_group_id"]:
        group = repo.get(c, "groups", values["to_group_id"])
        if not group or not (group["active"] or history):
            return "invalid", E("«{field}» sahəsində seçilən sətir tapılmadı", field=domain.label("to_group_id"))
    eid = repo.add_status_event(c, student["id"], values, student["group_id"], user["id"])
    if not history:
        apply_newest(c, student["id"], only=eid)
    audit(c, user["id"], "status_" + values["kind"], "user",
          f"{student['username']} · №{values['order_no']} · {values['order_date']} → {values['effective_date']}")
    return "ok", eid


def apply_newest(c, student_id: int, only: int | None = None):
    """The effects of the student's newest order: one that ends study ends the open enrolments on its effective date; one
    into an active group moves the student (also for a later effective date: a dated move waits for a scheduler). An
    older order is history and changes nothing. ``only``: act only when that order is the newest."""
    events = repo.status_events(c, student_id)          # by effective date, then id
    if not events or (only is not None and events[-1]["id"] != only):
        return
    newest = events[-1]
    if newest["kind"] in domain.ENDS_STUDY:
        repo.end_open_enrollments(c, student_id, newest["effective_date"])
    group = repo.get(c, "groups", newest["to_group_id"]) if newest["to_group_id"] else None
    if group and group["active"]:
        repo.move_to_group(c, student_id, newest["to_group_id"])


def current_term(c) -> dict | None:
    """For other modules (attendance limits, Radar, the syllabus): the term in progress or the last one begun."""
    return repo.current_term(c, today())


def student_term(c, student_id: int, day: str) -> dict | None:
    """For an official document: the term running on ``day`` the student studies in."""
    return repo.student_term(c, student_id, day)


def term_course_ids(c, term_id: int, after: int, limit: int) -> list[int]:
    """For the planner's daily sweep (Task 54, W-03): a term's course ids after ``after``, in order, at most ``limit``."""
    return repo.term_course_ids(c, term_id, after, limit)


def courses_of_term(c, term_id: int, cids: list[int]) -> set[int]:
    """Which of these courses are the term's (the planner warns only of a term in progress)."""
    return repo.courses_of_term(c, term_id, cids)


# ---------------------------------------------------------------- a group's monitor (the owner, 2026-12-04)
def group_monitor(c, user, group_id: int) -> dict | None:
    """A group of the dean's office's faculty: its active students and its monitor; None outside the office's scope."""
    g = repo.office_group(c, group_id, user["id"])
    if not g:
        return None
    students = sorted(repo.group_students(c, group_id), key=lambda s: (domain.az_key(s["full_name"] or ""), s["id"]))
    mon = g["monitor_user_id"] if any(s["id"] == g["monitor_user_id"] for s in students) else None
    return {"group": {"id": g["id"], "name": g["name"]}, "monitor_id": mon, "items": students}


def set_monitor(c, user, group_id: int, student_id: int | None) -> tuple[str, dict | None]:
    """The dean's office names one student of the group as its monitor, or none: ("ok", the group) or (an error, None)."""
    g = group_monitor(c, user, group_id)
    if not g:
        return "missing", None
    if student_id is not None and student_id not in {s["id"] for s in g["items"]}:
        return "bad", None
    repo.set_monitor(c, group_id, student_id)
    audit(c, user["id"], "group_monitor", "study_group", f"{group_id} · {student_id or '-'}")
    if student_id and student_id != g["monitor_id"]:
        notify(c, student_id, "request", T3("Siz {group} qrupunun starostası təyin olundunuz", group=Lit(g["group"]["name"])),
               T3("Qrupun adından «Cədvəl dəyişikliyi» müraciəti verə bilərsiniz."), "/student/services")
    return "ok", group_monitor(c, user, group_id)


def monitored_group(c, student_id: int) -> dict | None:
    """For the e-services and the timetable: the group this student is the monitor of, or None."""
    return repo.monitored_group(c, student_id)


def monitors(c, group_ids: list[int]) -> dict[int, str]:
    return repo.monitors(c, group_ids)
