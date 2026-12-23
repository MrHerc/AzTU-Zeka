"""Grade statements (Task 49, I-11, I-12; security amendments SA-10, SA-14, SA-15, SA-18).

A statement (vedomost) is one course x one group x one attempt. The group of a student is the enrolment's, else the
account's; a student with neither is on the course's group 0, "individual" (SA-14). The teacher submits it once no score
is a draft and every student has an exam result (a score, absent, or not admitted by attendance); the faculty's dean's
office closes it (a QR document, every student's row frozen, every cell of the course locked for the student in the
database) or returns it with a note. Only the dean's office of the group's faculty closes: never the academic office or
the administrator.

A later sheet (attempt 2, ...) is opened by the dean's office on a closed one: it names the students who failed or have
no result, and reopens only their exam cell and final grade; a student enrolled in the group after the close is named on
one the same way, with every cell open until it closes. Every write of the journal checks ``guard`` first.

After the term's last day plus OVERDUE_DAYS an unsubmitted statement's published values no longer change (SA-15): the
way is a correction; the dean's offices are reminded then, the academic office at ESCALATE_DAYS.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

from ...core import ledger
from ...core.i18n import E, Lit, T3
from ...core.web import HTTPError
from ...legacy.store import audit, iso, notify, now
from ..integrity import service as integrity
from . import domain, repo, schemes, service

OVERDUE_DAYS = 14
ESCALATE_DAYS = 30
TITLE = "İmtahan-qiymət cədvəli"
PAGE = 50
CLOSED = E("Cədvəl dekanlıqda bağlanıb: bu xana yalnız düzəliş sorğusu ilə (dekanlığın və tədris hissəsinin təsdiqi, əmrlə) dəyişir")
LATE = E("Tələbə bağlanmış cədvəldə yoxdur: əvvəlcə dekanlıq onun üçün əlavə vərəq açmalıdır")
SUBMITTED = E("Cədvəl dekanlığa təhvil verilib: dəyişmək üçün dekanlıq onu geri qaytarmalıdır")
TERM_CLOSED = E("Semestr bağlanıb: onun balları, davamiyyəti və dərsləri dəyişmir")
OVERDUE = E("Semestr bitdikdən {n} gün sonra təhvil verilməmiş cədvəldə dərc olunmuş bal dəyişmir: düzəliş sorğusu ilə dəyişir", n=OVERDUE_DAYS)


def group_of(s: dict) -> int:
    return s.get("group_id") or 0


def state(c, course_id: int) -> dict:
    """The course's statements, the students named on its later sheets (the latest attempt each) and its locks."""
    sheets = repo.statements_of(c, course_id)
    later: dict[int, dict] = {}
    for m in repo.later_members(c, course_id):              # by attempt: the latest one stays
        later[m["user_id"]] = m
    return {"first": {s["group_id"]: s for s in sheets if s["attempt_no"] == 1}, "sheets": sheets, "later": later,
            "locks": repo.locks_of(c, course_id)}


def blocked(st: dict, s: dict, component: str) -> str | None:
    """Why a cell of the student cannot be written now: 'statement_closed', 'statement_late', 'statement_submitted' or None."""
    if (s["id"], component) in st["locks"]:
        return "statement_closed"
    m = st["later"].get(s["id"])
    if m:
        return {"submitted": "statement_submitted", "closed": "statement_closed"}.get(m["status"])
    sheet = st["first"].get(group_of(s))
    if sheet and sheet["status"] == "submitted":
        return "statement_submitted"
    if sheet and sheet["status"] == "closed":
        return "statement_late"                                # enrolled after the close: a later sheet names the student
    return None


MESSAGES = {"statement_closed": CLOSED, "statement_late": LATE, "statement_submitted": SUBMITTED}


def term_closed(c, co: dict) -> bool:
    t = repo.term(c, co.get("term_id"))
    return bool(t and t.get("closed_at"))


def guard(c, co: dict, cells: list[tuple[dict, str]]) -> None:
    """Refuse (403 with its code) a write of these (student, component) cells of the course: a closed term, a locked
    cell, a submitted statement, a student enrolled after the close."""
    if not cells:
        return
    if term_closed(c, co):
        raise HTTPError(403, TERM_CLOSED, code="term_closed")
    st = state(c, co["id"])
    for s, comp in cells:
        why = blocked(st, s, comp)
        if why:
            raise HTTPError(403, MESSAGES[why], code="statement_closed" if why == "statement_late" else why)


def overdue(c, co: dict) -> bool:
    """SA-15: past the term's last day plus OVERDUE_DAYS."""
    t = repo.term(c, co.get("term_id"))
    return bool(t) and now().date() > date.fromisoformat(t["exam_end"]) + timedelta(days=OVERDUE_DAYS)


def retake_open(st: dict, uid: int, attempt_no: int | None) -> dict | None:
    """The student's open later sheet newer than the attempt a cell holds: the exam cell may be written by hand there."""
    m = st["later"].get(uid)
    return m if m and m["status"] == "open" and m["attempt_no"] > (attempt_no or 1) else None


# ---------------------------------------------------------------- who is on a statement, and what it says of them
def members(c, co: dict, sheet: dict | None, group_id: int) -> list[dict]:
    """The active students of the sheet: a first one's, the enrolments of its group (SA-14); a later one's, those named."""
    every = repo.enrolments(c, co["id"])
    if sheet and sheet["attempt_no"] > 1:
        named = set(repo.statement_students(c, sheet["id"]))
        return [s for s in every if s["id"] in named]
    return [s for s in every if group_of(s) == group_id]


def has_result(g: dict | None, attempt: int) -> bool:
    """A published exam score of this attempt or a later one: a later sheet's result is never an earlier attempt's cell
    (Task 49 review, INT-R1)."""
    return bool(g and g["status"] == "published" and g["score"] is not None and (g["attempt_no"] or 1) >= attempt)


def problems(c, co: dict, students: list[dict], absent: set[int], attempt: int = 1, earlier: set[int] | frozenset = frozenset()) -> list[dict]:
    """The students a statement cannot be submitted or closed with: a draft score, or no exam result of the sheet's attempt.
    A student whose other cells an earlier statement locks (a retake) is checked on the exam cell alone; one enrolled
    after the close, on every cell (INT-R6)."""
    cols = service.columns(c, co)
    exam_key = next(x["key"] for x in cols if x["kind"] == "exam")
    every = [x["key"] for x in cols if x["kind"] != "attendance"]
    grades = repo.grade_rows(c, co["id"])
    standing = {x["student_id"]: x["status"] for x in service.course_standing(c, co["id"])}
    out = []
    for s in students:
        cells = {k: grades.get((s["id"], k)) for k in ([exam_key] if s["id"] in earlier else every)}
        if any(r and r["status"] == "draft" for r in cells.values()):
            out.append({"student_id": s["id"], "full_name": s["full_name"], "problem": "draft"})
        elif not has_result(grades.get((s["id"], exam_key)), attempt) and s["id"] not in absent and standing.get(s["id"]) != "not_admitted":
            out.append({"student_id": s["id"], "full_name": s["full_name"], "problem": "no_result"})
    return out


def frozen(c, co: dict, students: list[dict], absent: set[int], attempt: int = 1, exams: dict[int, float | None] | None = None) -> list[dict]:
    """Each student's row as it is now: the published cells, the attendance points, the totals and the result. On a later
    sheet an exam cell of an earlier attempt is no result of this one (INT-R1); ``exams`` ({student: points}) stands for
    the exam cell (a correction's new revision of an earlier attempt's row keeps the exam that row froze, INT-R3)."""
    cols = service.columns(c, co)
    exam_key = next(x["key"] for x in cols if x["kind"] == "exam")
    grades = repo.grade_rows(c, co["id"])
    own = dict(exams or {})
    if attempt > 1:
        own |= {s["id"]: None for s in students if s["id"] not in own and not has_result(grades.get((s["id"], exam_key)), attempt)}
    standing = {x["student_id"]: x["status"] for x in service.course_standing(c, co["id"])}
    results = service.published_results(c, co, [s["id"] for s in students], own)
    out = []
    for s in students:
        att, res = results[s["id"]]
        cells = {x["key"]: ledger.num(grades[(s["id"], x["key"])]["score"]) if (s["id"], x["key"]) in grades else None
                 for x in cols if x["kind"] != "attendance"}
        if s["id"] in own:
            cells[exam_key] = ledger.num(own[s["id"]])
        out.append({"user_id": s["id"], "full_name": s["full_name"], "student_no": s["student_no"], "group_id": group_of(s),
                    "cells": ledger.canonical(cells), "attendance": att, "semester": res["semester"], "exam": res["exam"],
                    "total": res["total"], "letter": res["letter"], "passed": None if res["passed"] is None else int(bool(res["passed"])),
                    "result": domain.row_result(standing.get(s["id"]), s["id"] in absent and res["exam"] is None, res)})
    return out


def _doc_rows(items: list[dict]) -> list[dict]:
    return [{"full_name": r["full_name"], "student_no": r["student_no"], "semester": r["semester"], "points": r["exam"], "total": r["total"],
             "letter": r["letter"], "status": r["result"]} for r in items]


def issue(c, user, sheet: dict, co: dict, items: list[dict], exams: list[dict]) -> dict:
    """The statement's QR document (the exam documents' kind: who reads it is the exam module's rule) with its rows, the
    grade ledger's head and, for a group that sat an online exam, that exam's chain head (Checkpoint D, TM-16)."""
    from ...legacy.store import issue_document
    head = repo.event_head(c)
    exam_key = next(x for x in service.columns(c, co) if x["kind"] == "exam")["name"]
    data = {"type": "exam_statement", "statement_id": sheet["id"], "course_id": co["id"], "course": f"{co['code']} · {co['name']}",
            "title": exam_key, "kind": "statement", "attempt_no": sheet["attempt_no"], "group_id": sheet["group_id"],
            "group_name": sheet.get("group_name"), "rows": _doc_rows(items), "ledger": {"seq": head["seq"], "mac": head["mac"]} if head else None,
            "exams": exams, **({"seq": exams[0]["seq"], "root": exams[0]["root"]} if exams else {})}
    return issue_document(c, "exam_statement", co["teacher_id"], TITLE, data, user["id"], "IQC")


# ---------------------------------------------------------------- the teacher submits
def _sheet_for(c, course_id: int, group_id: int) -> dict | None:
    """The group's statement a submission is for: its oldest one not closed, else its newest (None: no first one yet)."""
    return current(repo.statements_of(c, course_id), group_id)


def current(sheets: list[dict], group_id: int) -> dict | None:
    mine = [s for s in sheets if s["group_id"] == group_id]           # by attempt
    return next((s for s in mine if s["status"] != "closed"), mine[-1] if mine else None)


def may_submit(c, user, co: dict, students: list[dict]) -> bool:
    """The course's own teacher, or a teacher whose units have a student of the group."""
    return user["role"] in ("teacher", "dept_head") and (co["teacher_id"] == user["id"] or bool(service.writable(c, user, co, students)))


def submit(c, user, course_id: int, group_id: int, body) -> tuple[str, object]:
    repo.begin(c)
    co = repo.course(c, course_id)
    if not co or not service.can_read_course(c, user, course_id):
        return "missing", None
    sheet = _sheet_for(c, course_id, group_id)
    students = members(c, co, sheet, group_id)
    if not students or not may_submit(c, user, co, students):
        return "missing", None
    if term_closed(c, co):
        raise HTTPError(403, TERM_CLOSED, code="term_closed")
    if sheet and sheet["status"] != "open":
        return "conflict", {"error": E("Bu cədvəl artıq təhvil verilib və ya bağlanıb")}
    raw = body.get("absent") or []
    ids = {s["id"] for s in students}
    if not isinstance(raw, list) or not all(isinstance(x, int) and not isinstance(x, bool) and x in ids for x in raw):
        return "invalid", E("«Gəlmədi» siyahısında bu cədvəlin tələbələri olmalıdır")
    absent = set(raw)
    attempt = sheet["attempt_no"] if sheet else 1
    earlier = {uid for uid, _ in repo.locks_of(c, course_id)} if attempt > 1 else set()   # a retake's students
    grades = repo.grade_rows(c, course_id)
    exam_key = service.exam_column(c, course_id)["key"]
    if any(has_result(grades.get((uid, exam_key)), attempt) for uid in absent):
        return "invalid", E("İmtahan balı olan tələbə «gəlmədi» kimi göstərilmir")
    wrong = problems(c, co, students, absent, attempt, earlier)
    if wrong:
        return "conflict", {"error": E("Cədvəl təhvil verilmədi: qaralama bal və ya imtahan nəticəsi olmayan tələbə var"), "students": wrong}
    at = iso(now())
    if sheet is None:
        sid = repo.add_statement(c, {"course_id": course_id, "group_id": group_id, "attempt_no": 1, "term_id": co["term_id"], "status": "open",
                                     "exam_component": None, "created_by": user["id"], "created_at": at})
    else:
        sid = sheet["id"]
    if not repo.set_statement(c, sid, "open", status="submitted", submitted_by=user["id"], submitted_at=at, absent=json.dumps(sorted(absent))):
        return "conflict", {"error": E("Bu cədvəl artıq təhvil verilib və ya bağlanıb")}
    st = repo.statement(c, sid)
    service._events(c, [{"kind": "submit", "course_id": course_id, "ref": f"statement#{sid}",
                         "new": ledger.canonical({"group": group_id, "attempt": st["attempt_no"], "students": sorted(ids), "absent": sorted(absent)})}])
    audit(c, user["id"], "statement_submitted", "course", f"{co['code']} · #{sid} · {st['group_name'] or group_id} · {st['attempt_no']}")
    offices = repo.office_users(c, st["faculty_id"])
    if offices:
        notify(c, offices, "statement", T3("Cədvəl təhvil verildi: {course}", course=Lit(co["code"])), "", "/office/statements")
    return "ok", view(c, user, sid)


# ---------------------------------------------------------------- the dean's office
def _office_sheet(c, user, sid: int) -> dict | None:
    """The statement, when this dean's office covers its group's faculty (SA-18: any other is "not found")."""
    st = repo.statement(c, sid)
    if not st or user["role"] != "office" or not repo.office_covers_faculty(c, user["id"], st["faculty_id"]):
        return None
    return st


def close(c, user, sid: int) -> tuple[str, object]:
    """Close a submitted statement: rows frozen, the QR document, every cell of its students locked; the online exams of
    the group and attempt record it in their chains (exam_statements)."""
    repo.begin(c)
    st = _office_sheet(c, user, sid)
    if not st:
        return "missing", None
    if st["status"] != "submitted":
        return "conflict", {"error": E("Yalnız təhvil verilmiş cədvəl bağlanır") if st["status"] == "open" else E("Bu qrupun cədvəli artıq bağlanıb")}
    co = repo.course(c, st["course_id"])
    students = members(c, co, st, st["group_id"])
    absent = set(json.loads(st["absent"] or "[]"))
    # a retake's students: their other cells stay locked (a student enrolled after the close holds no lock yet)
    on_earlier = {uid for uid, _ in repo.locks_of(c, co["id"])} if st["attempt_no"] > 1 else set()
    wrong = problems(c, co, students, absent, st["attempt_no"], on_earlier)
    if wrong:                                                   # a submitted statement takes no writes: never reached
        return "conflict", {"error": E("Cədvəl təhvil verilmədi: qaralama bal və ya imtahan nəticəsi olmayan tələbə var"), "students": wrong}
    schemes.ensure(c, co, user["id"])
    at = iso(now())
    items = frozen(c, co, students, absent, st["attempt_no"])
    every = [*(x["key"] for x in service.columns(c, co) if x["kind"] != "attendance"), "final", "attendance"]
    retaken = sorted(s["id"] for s in students if s["id"] in on_earlier)
    locks = []
    for s in students:
        mine = [st["exam_component"], "final"] if s["id"] in on_earlier else every
        locks += [(s["id"], co["id"], k, sid) for k in mine]
    repo.lock(c, locks, at)
    repo.add_rows(c, [{**{k: r[k] for k in ("user_id", "group_id", "cells", "attendance", "semester", "exam", "total", "letter", "passed", "result")},
                       "statement_id": sid, "rev": 1, "ref": None, "at": at} for r in items])
    # the components each student's lock covers are in the event: the nightly check replays the locks from the ledger (SEC-INT-1)
    service._events(c, [{"kind": "close", "course_id": co["id"], "ref": f"statement#{sid}",
                         "new": ledger.canonical({"group": st["group_id"], "attempt": st["attempt_no"], "students": [s["id"] for s in students],
                                                  "locks": len(locks), "components": every, "retake": retaken,
                                                  "retake_components": [st["exam_component"], "final"] if retaken else []})}])
    from ..exam import service as exam                          # here: the exam module reads the journal
    exams = exam.statement_exams(c, co["id"], st["group_id"], st["attempt_no"])
    doc = issue(c, user, st, co, items, exams)
    if not repo.set_statement(c, sid, "submitted", status="closed", closed_by=user["id"], closed_at=at, document_id=doc["id"]):
        raise HTTPError(409, "Bu qrupun cədvəli artıq bağlanıb")
    exam.statement_closed(c, user, exams, st["group_id"], doc)
    head = repo.event_head(c)
    integrity.anchor(c, "close", head["seq"], head["mac"])     # SA-07: a closing act's own root
    audit(c, user["id"], "statement_closed", "course", f"{co['code']} · #{sid} · {st['group_name'] or st['group_id']} · {doc['reg_no']}")
    teachers = sorted({x for x in (co["teacher_id"], st["submitted_by"]) if x})
    if teachers:
        notify(c, teachers, "statement", T3("Cədvəl bağlandı: {course}", course=Lit(co["code"])), "", f"/journal?view=grades&course={co['id']}")
    return "ok", view(c, user, sid)


def give_back(c, user, sid: int, body) -> tuple[str, object]:
    """Return a submitted statement to the teacher with a note."""
    repo.begin(c)
    st = _office_sheet(c, user, sid)
    if not st:
        return "missing", None
    note = " ".join(str(body.get("note") or "").split())[:500]
    if len(note) < 3:
        return "invalid", E("Qaytarmanın səbəbini yazın")
    if not repo.set_statement(c, sid, "submitted", status="open", returned_by=user["id"], returned_at=iso(now()), returned_note=note):
        return "conflict", {"error": E("Yalnız təhvil verilmiş cədvəl qaytarılır")}
    service._events(c, [{"kind": "return", "course_id": st["course_id"], "ref": f"statement#{sid}", "reason": note}])
    audit(c, user["id"], "statement_returned", "course", f"{st['course_code']} · #{sid} · {note}")
    if st["submitted_by"]:
        notify(c, [st["submitted_by"]], "statement", T3("Cədvəl geri qaytarıldı: {course}", course=Lit(st["course_code"])), Lit(note),
               f"/journal?view=grades&course={st['course_id']}")
    return "ok", view(c, user, sid)


def retake(c, user, sid: int, body) -> tuple[str, object]:
    """A later sheet on a closed statement (I-12): its students are those who failed or have no result, or who enrolled in
    the group after the close; only their exam cell and final grade open (the others' cells were never locked)."""
    repo.begin(c)
    st = _office_sheet(c, user, sid)
    if not st:
        return "missing", None
    if st["status"] != "closed":
        return "conflict", {"error": E("Təkrar imtahan vərəqi yalnız bağlanmış cədvəldən açılır")}
    co = repo.course(c, st["course_id"])
    raw = body.get("student_ids")
    if not isinstance(raw, list) or not raw or not all(isinstance(x, int) and not isinstance(x, bool) for x in raw) or len(raw) > 500:
        return "invalid", E("Tələbələri seçin")
    allowed = {x["id"] for x in eligible(c, co, st)}
    if set(raw) - allowed:
        return "invalid", E("Vərəqə yalnız imtahandan keçməyən, nəticəsi olmayan və ya bağlanmadan sonra yazılan tələbə düşür")
    cur = state(c, co["id"])
    if any((m := cur["later"].get(u)) and m["status"] != "closed" for u in raw):
        return "conflict", {"error": E("Tələbə artıq açıq təkrar imtahan vərəqindədir")}
    exam_key = service.exam_column(c, co["id"])["key"]
    attempt = max(s["attempt_no"] for s in cur["sheets"] if s["group_id"] == st["group_id"]) + 1
    at = iso(now())
    new = repo.add_statement(c, {"course_id": co["id"], "group_id": st["group_id"], "attempt_no": attempt, "term_id": co["term_id"],
                                 "status": "open", "exam_component": exam_key, "created_by": user["id"], "created_at": at})
    ids = sorted(set(raw))
    repo.add_members(c, new, ids)
    events = [{"kind": "retake", "course_id": co["id"], "ref": f"statement#{new}",
               "new": ledger.canonical({"from": sid, "group": st["group_id"], "attempt": attempt, "students": ids})}]
    for uid in ids:
        if (uid, "final") in cur["locks"]:
            repo.unlock(c, uid, co["id"], [exam_key, "final"])
            events.append({"kind": "unlock", "user_id": uid, "course_id": co["id"], "component": exam_key, "ref": f"statement#{new}",
                           "new": ledger.canonical({"components": [exam_key, "final"]})})
    service._events(c, events)
    audit(c, user["id"], "statement_retake", "course", f"{co['code']} · #{sid} → #{new} · {len(ids)}")
    notify(c, [co["teacher_id"]] if co["teacher_id"] else [], "statement", T3("Təkrar imtahan vərəqi açıldı: {course}", course=Lit(co["code"])),
           "", f"/journal?view=grades&course={co['id']}")
    return "ok", view(c, user, new)


def eligible(c, co: dict, st: dict) -> list[dict]:
    """Who a later sheet on this closed statement may name: its students who failed or have no result, and the group's
    students on no closed statement of the course (enrolled after the close)."""
    rows_ = {r["user_id"]: r for r in repo.statement_rows(c, st["id"])}
    locks = repo.locks_of(c, co["id"])
    out = []
    for s in repo.enrolments(c, co["id"]):
        r = rows_.get(s["id"])
        if r and r["result"] in domain.RETAKE_RESULTS and locks.get((s["id"], "final")) == st["id"]:
            out.append({"id": s["id"], "full_name": s["full_name"], "result": r["result"]})
        elif not r and group_of(s) == st["group_id"] and (s["id"], "final") not in locks:
            out.append({"id": s["id"], "full_name": s["full_name"], "result": "late"})
    return out


# ---------------------------------------------------------------- reading
def readable(c, user, st: dict) -> set[int] | None | bool:
    """Who opens a statement: the dean's office of its faculty, the academic office, leadership and the administrator, the
    course's teachers and a department head covering it. False: not this user; None: every row; a set: only these
    students' rows (a seminar teacher's own group, Task 49 S1)."""
    role = user["role"]
    if role in ("academic_office", "leader", "admin"):
        return None
    if role == "office":
        return None if repo.office_covers_faculty(c, user["id"], st["faculty_id"]) else False
    co = repo.course(c, st["course_id"])
    if not co or not (repo.teaches(c, user["id"], co["id"]) or service.may_correct(c, user, co)):
        return False
    return service.scope_students(c, user, co["id"])


def view(c, user, sid: int) -> dict | None:
    st = repo.statement(c, sid)
    scope = readable(c, user, st) if st else False
    if not st or scope is False:
        return None
    co = repo.course(c, st["course_id"])
    if st["status"] == "closed":
        items = [dict(r) for r in repo.statement_rows(c, sid)]
    else:
        absent = set(json.loads(st["absent"] or "[]"))
        items = frozen(c, co, members(c, co, st, st["group_id"]), absent, st["attempt_no"])
    if isinstance(scope, set):
        items = [r for r in items if r["user_id"] in scope]
        if not items:
            return None                                       # another group's statement: not found (SA-18)
    for r in items:
        r["cells"] = json.loads(r["cells"])
    office = user["role"] == "office"
    return {"statement": {k: st[k] for k in ("id", "course_id", "course_code", "course_name", "group_id", "group_name", "attempt_no", "status",
                                             "submitted_at", "closed_at", "returned_note", "document_id", "exam_component")},
            "overdue": st["status"] != "closed" and overdue(c, co),
            "rows": [{k: r[k] for k in ("user_id", "full_name", "student_no", "cells", "attendance", "semester", "exam", "total", "letter",
                                        "result")} for r in items],
            "eligible": eligible(c, co, st) if office and st["status"] == "closed" else [],
            "can_close": office and st["status"] == "submitted", "can_return": office and st["status"] == "submitted",
            "can_retake": office and st["status"] == "closed"}


def listing(c, user, term_id: int | None, status: str | None, page: int) -> dict:
    """The course x group x attempt rows of a term, a page at a time, filtered in SQL by who reads (SA-18)."""
    from ..timetable import service as timetable
    term = timetable.term(c, term_id)
    if not term:
        return {"items": [], "total": 0, "page": 1, "pages": 1, "term": None}
    role, uid = user["role"], user["id"]
    scope, args = {"office": (repo.OFFICE, (uid,)), "teacher": (repo.TEACHES, (uid, uid)),
                   "dept_head": (f"({repo.TEACHES} OR {repo.HEADS})", (uid,) * 7)}.get(role, ("1=1", ()))
    term = repo.term(c, term["id"])
    items, total = repo.pairs(c, term["id"], scope, args, status, PAGE, (page - 1) * PAGE)
    late = now().date() > date.fromisoformat(term["exam_end"]) + timedelta(days=OVERDUE_DAYS)
    for x in items:
        x["overdue"] = late and x["status"] != "closed"
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // PAGE)),
            "term": {k: term[k] for k in ("id", "code", "name", "exam_end", "closed_at")}}


def groups_view(c, co: dict, students: list[dict]) -> list[dict]:
    """The grade table's statement badges: each group of these students with its newest statement's state."""
    every = repo.statements_of(c, co["id"])
    sheets = {g: current(every, g) for g in {s["group_id"] for s in every}}
    out: dict[int, dict] = {}
    for s in students:
        g = group_of(s)
        x = out.setdefault(g, {"group_id": g, "group_name": s.get("grp"), "students": 0, **{
            k: (sheets.get(g) or {}).get(k) for k in ("id", "attempt_no", "returned_note")}, "status": (sheets.get(g) or {}).get("status") or "open"})
        x["students"] += 1
    return sorted(out.values(), key=lambda x: (x["group_name"] or "", x["group_id"]))


# ---------------------------------------------------------------- the term (I-15) and the reminders (SA-15)
def close_term(c, user, term_id: int) -> tuple[str, object]:
    """The academic office closes a term once every statement of it is closed: no score, mark or lesson changes after."""
    repo.begin(c)
    t = repo.term(c, term_id)
    if not t or not repo.university_office(c, user["id"]):
        return "missing", None
    if t.get("closed_at"):
        return "conflict", {"error": E("Semestr artıq bağlanıb")}
    left = repo.term_pairs_open(c, term_id)
    if left or repo.unlocked_finals(c, term_id):
        return "conflict", {"error": E("Semestr bağlanmadı: bağlanmamış cədvəllər var"),
                            "statements": [{k: x[k] for k in ("course_code", "group_name", "group_id", "attempt_no", "status")} for x in left]}
    at = iso(now())
    if not repo.close_term(c, term_id, user["id"], at):
        return "conflict", {"error": E("Semestr artıq bağlanıb")}
    service._events(c, [{"kind": "term_close", "ref": f"term#{term_id}", "new": ledger.canonical({"term": t["code"]})}])
    head = repo.event_head(c)
    integrity.anchor(c, "term_close", head["seq"], head["mac"])
    audit(c, user["id"], "term_closed", "term", f"{t['code']} · {t['name']}")
    return "ok", {"ok": True, "term_id": term_id, "closed_at": at}


def remind(c, once) -> str:
    """The job ``statements.remind`` (daily): OVERDUE_DAYS after a term's last day each dean's office hears of its open
    statements; ESCALATE_DAYS after it, the academic office (once each, ``once`` from legacy/periodic.py)."""
    today, sent = now().date(), 0
    for t in repo.terms_ended(c, (today - timedelta(days=OVERDUE_DAYS)).isoformat()):
        left = repo.overdue_by_faculty(c, t["id"])
        for fac, n in sorted(left.items()):
            office = repo.office_users(c, fac)
            if office and once(c, f"statements:{fac}", t["id"], "overdue"):
                notify(c, office, "statement", T3("Təhvil verilməmiş və ya bağlanmamış cədvəllər: {n}", n=n), Lit(t["name"]), "/office/statements")
                sent += 1
        late = date.fromisoformat(t["exam_end"]) + timedelta(days=ESCALATE_DAYS) < today
        wide = repo.university_offices(c)
        if left and late and wide and once(c, "statements", t["id"], "escalated"):
            notify(c, wide, "statement", T3("Təhvil verilməmiş və ya bağlanmamış cədvəllər: {n}", n=sum(left.values())), Lit(t["name"]),
                   "/office/statements")
            sent += 1
    return f"reminders {sent}"
