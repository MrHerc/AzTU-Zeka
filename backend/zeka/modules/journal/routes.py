"""HTTP routes of the attendance journal (tasks/todo.md, Task 20)."""
from __future__ import annotations

import csv
import io
from datetime import timedelta

import urllib.parse

from ...core.i18n import S, localize
from ...core.perms import STAFF_ROLES
from ...core.web import HTTPError, Response, json_resp
from ...legacy import store
from ...legacy.common import R, confirm_code, scope_sql, serves
from ...legacy.store import now
from ..directory import domain as directory_rules
from ..integration.domain import csv_cell
from . import corrections, repo, schemes, service, statements


def _answer(status, value):
    if status == "missing":
        raise HTTPError(404, "Dərs tapılmadı")
    if status == "forbidden":
        raise HTTPError(403, value)
    if status == "invalid":
        raise HTTPError(400, value)
    return value


@R("GET", "/api/journal/lessons", roles=STAFF_ROLES)
def my_lessons(req):
    day = req.query.get("day") or None
    if day and directory_rules.date_problem("day", day):
        raise HTTPError(400, directory_rules.date_problem("day", day))
    return service.teacher_lessons(req.db, req.user, day)


@R("GET", "/api/journal/courses/{id:int}/lessons", roles=STAFF_ROLES)
def course_lessons(req):
    if not service.can_read_course(req.db, req.user, req.params["id"]):
        raise HTTPError(404, "Fənn tapılmadı")
    return repo.lessons_of_course(req.db, req.params["id"], (now().date() + timedelta(days=14)).isoformat())   # upcoming: to substitute


@R("GET", "/api/journal/lessons/{id:int}", roles=STAFF_ROLES)
def lesson(req):
    view = service.lesson_view(req.db, req.user, req.params["id"])
    if not view:
        raise HTTPError(404, "Dərs tapılmadı")
    return view


@R("PUT", "/api/journal/lessons/{id:int}/attendance", roles=STAFF_ROLES)
def save_attendance(req):
    return _answer(*service.save_marks(req.db, req.user, req.params["id"], req.json()))


@R("POST", "/api/journal/lessons/{id:int}/teacher", perm="journal.correct")
def substitute(req):
    return _answer(*service.substitute(req.db, req.user, req.params["id"], req.json()))


@R("GET", "/api/journal/courses/{id:int}/standing", roles=STAFF_ROLES)
def standing(req):
    c, u = req.db, req.user
    if not service.can_read_course(c, u, req.params["id"]):
        raise HTTPError(404, "Fənn tapılmadı")
    scope = service.scope_students(c, u, req.params["id"])          # Task 49 (S1): a seminar teacher, its own group
    out = [x for x in service.course_standing(c, req.params["id"]) if scope is None or x["student_id"] in scope]
    return [x for x in out if serves(c, u, x["student_id"])] if u["role"] == "office" else out


@R("PUT", "/api/journal/openings/{id:int}", perm="journal.correct", stepup=True)
def correct_opening(req):
    status, value = service.correct_opening(req.db, req.user, req.params["id"], req.json())
    if status == "missing":
        raise HTTPError(404, "Tapılmadı")
    return _answer(status, value)


# ---------------------------------------------------------------- grades (Task 21)
def _table(req, table):
    if not table:
        raise HTTPError(404, "Fənn tapılmadı")
    if req.user["role"] == "office":                   # a dean's office: its own faculty's students
        table["students"] = [s for s in table["students"] if serves(req.db, req.user, s["id"])]
    return table


@R("GET", "/api/journal/courses/{id:int}/grades", roles=STAFF_ROLES)
def grades(req):
    return _table(req, service.grade_table(req.db, req.user, req.params["id"]))


@R("PUT", "/api/journal/courses/{id:int}/grades", roles=STAFF_ROLES)
def save_grades(req):
    status, value = service.save_grades(req.db, req.user, req.params["id"], req.json())
    if status == "cells":
        return json_resp({"error": S("Bəzi xanalar saxlanmadı", req.lang), "cells": localize(value, req.lang)}, 400)   # reasons only: keys are kept
    if status == "missing":
        raise HTTPError(404, "Fənn tapılmadı")
    return _table(req, _answer(status, value))


@R("POST", "/api/journal/courses/{id:int}/grades/publish", roles=STAFF_ROLES, stepup=True)
def publish_grades(req):
    status, value = service.publish_grades(req.db, req.user, req.params["id"])
    if status == "missing":
        raise HTTPError(404, "Fənn tapılmadı")
    return _table(req, _answer(status, value))


@R("GET", "/api/journal/courses/{id:int}/grades/log", roles=STAFF_ROLES)
def grade_log(req):
    if not service.can_read_course(req.db, req.user, req.params["id"]):
        raise HTTPError(404, "Fənn tapılmadı")
    scope = service.scope_students(req.db, req.user, req.params["id"])          # Task 49 (S1)
    out = [x for x in repo.changes(req.db, req.params["id"]) if scope is None or x["user_id"] in scope]
    return [x for x in out if serves(req.db, req.user, x["user_id"])] if req.user["role"] == "office" else out


@R("GET", "/api/journal/debts", roles=("office", "academic_office", "admin", "leader"))
def debts(req):
    """The academic debts (final grades that did not pass); ``?format=csv`` for a spreadsheet."""
    c, u = req.db, req.user
    scope, args = scope_sql(u, "f.user_id")             # a dean's office: its faculties, in SQL before the page
    if req.query.get("format") != "csv":
        return service.debts(c, scope, args, req.qint("page", 1, lo=1, hi=100000))
    out = service.debts(c, scope, args)["items"]
    buf = io.StringIO()
    w = csv.writer(buf)
    cols = ("student_no", "full_name", "grp", "term_name", "course_code", "course_name", "credits", "score", "letter")
    w.writerow(cols)
    w.writerows([[csv_cell(x[k]) for k in cols] for x in out])
    return Response(buf.getvalue(), 200, "text/csv; charset=utf-8", [("Content-Disposition", 'attachment; filename="akademik-borclar.csv"')])


@R("POST", "/api/journal/students/{id:int}/reconcile", roles=("office", "academic_office"), stepup=True)     # never the administrator
def reconcile(req):
    c, u = req.db, req.user
    if (u["role"] == "office" and not serves(c, u, req.params["id"])) or not service.reconcile(c, u, req.params["id"]):
        raise HTTPError(404, "Tələbə tapılmadı")
    return {"ok": True}


# ---------------------------------------------------------------- statements (Task 49, I-11, I-12, I-15)
READ_STATEMENTS = ("teacher", "dept_head", "office", "academic_office", "admin", "leader")


def _done(req, status, value, missing="Tapılmadı"):
    """A service's answer: 'conflict' and 'stale' are 409 with their body (returned: a stale correction commits)."""
    if status == "missing":
        raise HTTPError(404, missing)
    if status in ("conflict", "stale"):
        body = value if isinstance(value, dict) and "error" in value else {"error": value}
        return json_resp(localize(body, req.lang), 409)
    return _answer(status, value)


@R("POST", "/api/journal/courses/{id:int}/groups/{gid:int}/submit", roles=("teacher", "dept_head"), stepup=True)
def submit_statement(req):
    """The teacher submits a group's statement: ``{"absent": [student ids]}`` names who did not sit the exam."""
    return _done(req, *statements.submit(req.db, req.user, req.params["id"], req.params["gid"], req.json()), missing="Qrup tapılmadı")


@R("GET", "/api/journal/statements", roles=READ_STATEMENTS)
def statement_list(req):
    term = req.query.get("term")
    status = req.query.get("status")
    return statements.listing(req.db, req.user, int(term) if term and term.isascii() and term.isdigit() and len(term) < 10 else None,
                              status if status in ("open", "submitted", "closed") else None, req.qint("page", 1, lo=1, hi=100000))


@R("GET", "/api/journal/statements/{id:int}", roles=READ_STATEMENTS)
def statement(req):
    out = statements.view(req.db, req.user, req.params["id"])
    if out is None:
        raise HTTPError(404, "Cədvəl tapılmadı")
    return out


@R("POST", "/api/journal/statements/{id:int}/close", perm="journal.close", stepup=True)
def close_statement(req):
    return _done(req, *statements.close(req.db, req.user, req.params["id"]), missing="Cədvəl tapılmadı")


@R("POST", "/api/journal/statements/{id:int}/return", perm="journal.close", stepup=True)
def return_statement(req):
    return _done(req, *statements.give_back(req.db, req.user, req.params["id"], req.json()), missing="Cədvəl tapılmadı")


@R("POST", "/api/journal/statements/{id:int}/retake", perm="journal.close", stepup=True)
def retake_sheet(req):
    return _done(req, *statements.retake(req.db, req.user, req.params["id"], req.json()), missing="Cədvəl tapılmadı")


@R("POST", "/api/academic/terms/{id:int}/close", roles=("academic_office",), stepup=True)
def close_term(req):
    refused = confirm_code(req)                           # SA-24: the code itself, not the step-up window
    if refused:
        return refused
    return _done(req, *statements.close_term(req.db, req.user, req.params["id"]), missing="Semestr tapılmadı")


# ---------------------------------------------------------------- the registry of orders and corrections (Task 49, I-14)
@R("GET", "/api/academic/orders", perm="orders.manage")
def orders(req):
    return corrections.orders(req.db, req.qint("page", 1, lo=1, hi=100000))


@R("POST", "/api/academic/orders", perm="orders.manage", stepup=True)
def enter_order(req):
    return _done(req, *corrections.enter_order(req.db, req.user, req.json()))


@R("GET", "/api/academic/orders/{id:int}/file", audit_read="file")
def order_file(req):
    """The order's scanned file (SA-17): its readers only; anyone else, a student too, gets "not found"."""
    f = corrections.order_file(req.db, req.user, req.params["id"])
    if not f:
        raise HTTPError(404, "Fayl tapılmadı")
    req.read_owner, req.read_object = f["owner_id"], f["id"]
    return Response((store.UPLOADS / f["path"]).read_bytes(), 200, f["mime"],
                    [("Content-Disposition", f"inline; filename*=UTF-8''{urllib.parse.quote(f['filename'])}"), ("Cache-Control", "private, no-store")])


@R("POST", "/api/journal/corrections", roles=("teacher", "dept_head"), stepup=True)
def request_correction(req):
    return _done(req, *corrections.request(req.db, req.user, req.json()), missing="Cədvəl və ya tələbə tapılmadı")


@R("GET", "/api/journal/corrections", roles=READ_STATEMENTS)
def correction_list(req):
    return corrections.listing(req.db, req.user, req.query.get("status") or None, req.qint("page", 1, lo=1, hi=100000))


@R("POST", "/api/journal/corrections/{id:int}/approve", perm="journal.approve", stepup=True)
def approve_correction(req):
    """The dean's office's approval, or the academic office's, which applies it with the code in its body (SA-24)."""
    if req.user["role"] == "academic_office":
        refused = confirm_code(req)
        if refused:
            return refused
    return _done(req, *corrections.approve(req.db, req.user, req.params["id"]), missing="Düzəliş tapılmadı")


@R("POST", "/api/journal/corrections/apply", roles=("academic_office",), stepup=True)
def apply_corrections(req):
    """Several corrections with one code (SA-24): ``{"ids": [...], "code": "..."}``; each one applies or not on its own."""
    refused = confirm_code(req)
    if refused:
        return refused
    return _done(req, *corrections.apply_many(req.db, req.user, req.json().get("ids")))


@R("POST", "/api/journal/corrections/{id:int}/reject", perm="journal.approve", stepup=True)
def reject_correction(req):
    return _done(req, *corrections.reject(req.db, req.user, req.params["id"], req.json()), missing="Düzəliş tapılmadı")


@R("POST", "/api/journal/corrections/{id:int}/cancel", roles=("teacher", "dept_head"), stepup=True)
def cancel_correction(req):
    return _done(req, *corrections.cancel(req.db, req.user, req.params["id"]), missing="Düzəliş tapılmadı")


# ---------------------------------------------------------------- grading scheme proposals (Task 49, I-15)
@R("GET", "/api/academic/schemes", roles=("academic_office", "admin"))
def scheme_list(req):
    return schemes.listing(req.db, req.qint("page", 1, lo=1, hi=100000))


@R("POST", "/api/academic/schemes/{id:int}/approve", roles=("academic_office",), stepup=True)
def approve_scheme(req):
    refused = confirm_code(req)                           # SA-24
    if refused:
        return refused
    return _done(req, *schemes.approve(req.db, req.user, req.params["id"]), missing="Təklif tapılmadı")


@R("POST", "/api/academic/schemes/{id:int}/reject", roles=("academic_office",), stepup=True)
def reject_scheme(req):
    return _done(req, *schemes.reject(req.db, req.user, req.params["id"], req.json()), missing="Təklif tapılmadı")
