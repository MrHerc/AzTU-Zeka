"""Corrections of a closed statement and the academic office's registry of orders (Task 49, I-14; V4, SA-16, SA-17).

A cell a closed statement locks changes only by a correction: requested by the course's teacher or a department head
covering it, with a reason and an order the academic office's registry holds (entered by someone else, dated today or
earlier, with its scanned file); approved by the dean's office of the statement's faculty (``office_ok``); applied by a
university-wide academic office with the second factor's code (SA-24). The requester, the two approvers and whoever
entered the order are compared by account (never by role): the requester is none of the others, the approvers differ,
and neither approver teaches the course. Applying happens in one transaction: the lock is lifted (the database allows
it only for an ``office_ok`` correction, SA-10), the score is written as the request saw it or not at all (``stale``,
SA-16), the final grade follows, the statement's row gets its next revision, the lock comes back, the statement's QR
document is replaced (the old one says so on /verify, SA-19) and the student is told. A request not applied within
EXPIRY_DAYS expires (the job ``corrections.expire``).
"""
from __future__ import annotations

import json
from datetime import date, timedelta

from ...core import ledger
from ...core.i18n import E, Lit, T3
from ...core.web import HTTPError
from ...legacy.store import audit, iso, notify, now
from ..integrity import service as integrity
from . import domain, repo, service, statements

EXPIRY_DAYS = 30
REUSE = 5                     # SA-16: an order behind more corrections than this is an alert
PAGE = 50
ORDER_KINDS = ("grade_correction", "appeal", "other")
ORDER_FILES = ("application/pdf", "image/png", "image/jpeg")
FINAL = ("applied", "rejected", "cancelled", "expired", "stale")


# ---------------------------------------------------------------- the registry of orders
def enter_order(c, user, body) -> tuple[str, object]:
    no = " ".join(str(body.get("order_no") or "").split())[:40]
    day = str(body.get("order_date") or "")
    kind = body.get("kind") or "grade_correction"
    subject = " ".join(str(body.get("subject") or "").split())[:300]
    fid = body.get("file_id")
    if not no or not any(ch.isdigit() for ch in no):
        return "invalid", E("Əmrin nömrəsini yazın")
    try:
        if len(day) != 10 or date.fromisoformat(day) > now().date():
            raise ValueError(day)
    except ValueError:
        return "invalid", E("Əmrin tarixi İİİİ-AA-GG formatında, bu gündən gec olmayan tarix olmalıdır")
    if kind not in ORDER_KINDS:
        return "invalid", E("Əmrin növü düzgün deyil")
    if len(subject) < 3:
        return "invalid", E("Əmrin mövzusunu yazın")
    f = repo.file_row(c, fid) if isinstance(fid, int) and not isinstance(fid, bool) else None
    if not f or f["owner_id"] != user["id"] or f["mime"] not in ORDER_FILES:     # SA-17: the enterer's own upload, a PDF or a scan
        return "invalid", E("Əmrin skan faylını (PDF, JPG və ya PNG) özünüz yükləyin")
    repo.begin(c)
    if repo.order_by_number(c, no, day):
        return "conflict", E("Bu nömrə və tarixli əmr reyestrdə artıq var")
    oid = repo.add_order(c, {"order_no": no, "order_date": day, "kind": kind, "subject": subject, "file_id": f["id"], "file_sha256": f["sha256"],
                             "entered_by": user["id"], "entered_at": iso(now())})
    audit(c, user["id"], "order_entered", "academic_order", f"#{oid} · {no} · {day}")
    return "ok", repo.order(c, oid)


def orders(c, page: int) -> dict:
    items, total = repo.orders(c, PAGE, (page - 1) * PAGE)
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // PAGE))}


def order_file(c, user, oid: int) -> dict | None:
    """The order's scanned file (SA-17): the academic office of the whole university, leadership and the administrator
    (who read the integrity reports), and the parties of a correction made on it; anyone else: not found."""
    o = repo.order(c, oid)
    if not o:
        return None
    if user["role"] in ("leader", "admin") or (user["role"] == "academic_office" and repo.university_office(c, user["id"])):
        return repo.file_row(c, o["file_id"])
    return repo.file_row(c, o["file_id"]) if repo.order_party(c, oid, user["id"]) else None


# ---------------------------------------------------------------- requesting
def request(c, user, body) -> tuple[str, object]:
    repo.begin(c)
    sid, uid, comp = body.get("statement_id"), body.get("student_id"), body.get("component")
    st = repo.statement(c, sid) if isinstance(sid, int) and not isinstance(sid, bool) else None
    co = repo.course(c, st["course_id"]) if st else None
    if not st or not co or not (repo.teaches(c, user["id"], co["id"]) or service.may_correct(c, user, co)):
        return "missing", None
    if st["status"] != "closed":
        return "conflict", E("Düzəliş yalnız bağlanmış cədvələ verilir: açıq cədvəldə balı müəllim jurnalda dəyişir")
    row_ = next((r for r in repo.statement_rows(c, st["id"]) if r["user_id"] == uid), None) if isinstance(uid, int) else None
    scope = service.scope_students(c, user, co["id"])                 # a seminar teacher: its own group's students (S1)
    if not row_ or (scope is not None and uid not in scope):
        return "missing", None
    col = next((x for x in service.columns(c, co) if x["key"] == comp and x["kind"] != "attendance"), None)
    if not col:
        return "invalid", E("Belə tələbə və ya komponent yoxdur")
    if repo.locked(c, uid, co["id"], col["key"]) != st["id"]:
        return "conflict", E("Bu xana indi başqa cədvəldədir (təkrar imtahan): düzəliş o cədvələ verilir")
    new, problem = domain.cell_value(body.get("new"), col["max"])
    if problem or new is None:
        return "invalid", problem or E("Yeni balı yazın")
    cur = repo.grade_rows(c, co["id"], uid).get((uid, col["key"]))
    old = cur["score"] if cur else None
    if old == new:
        return "invalid", E("Yeni bal indiki balla eynidir")
    reason = " ".join(str(body.get("reason") or "").split())[:500]
    problem = domain.reason_problem(reason)
    if problem:
        return "invalid", problem
    o = repo.order_by_number(c, " ".join(str(body.get("order_no") or "").split())[:40], str(body.get("order_date") or ""))
    if not o:
        return "invalid", E("Bu nömrə və tarixli əmr tədris hissəsinin reyestrində yoxdur")
    if o["order_date"] > now().date().isoformat():
        return "invalid", E("Əmrin tarixi gələcəkdədir")
    if o["entered_by"] == user["id"]:
        return "invalid", E("Əmri reyestrə daxil edən şəxs onunla düzəliş istəyə bilməz")
    appeal = body.get("appeal_id")
    if appeal is not None:
        a = repo.appeal(c, appeal, uid) if isinstance(appeal, int) and not isinstance(appeal, bool) else None
        if not a or a["status"] in ("rejected", "cancelled") or repo.appeal_used(c, appeal):
            return "invalid", E("Bu apellyasiya rədd edilib, ləğv olunub, artıq istifadə olunub və ya bu tələbənin deyil")
    if repo.open_correction(c, st["id"], uid, col["key"]):
        return "conflict", E("Bu xana üçün gözləyən düzəliş sorğusu var")
    t = now()
    kid = repo.add_correction(c, {"statement_id": st["id"], "user_id": uid, "component": col["key"], "old": old, "new": new, "reason": reason,
                                  "order_id": o["id"], "appeal_id": appeal, "requested_by": user["id"], "requested_at": iso(t),
                                  "expires_at": iso(t + timedelta(days=EXPIRY_DAYS))})
    audit(c, user["id"], "correction_requested", "grade_correction", f"#{kid} · {co['code']} · #{uid} · {col['key']} · {old} → {new}")
    integrity.alert(c, "after_close", "high", actor_id=user["id"], course_id=co["id"], subject_id=uid, detail=f"correction#{kid} requested")
    if repo.order_uses(c, o["id"]) > REUSE:
        integrity.alert(c, "order_reuse", "high", actor_id=user["id"], course_id=co["id"], detail=f"order#{o['id']}")
    offices = repo.office_users(c, st["faculty_id"])
    if offices:
        notify(c, offices, "correction", T3("Düzəliş sorğusu: {course}", course=Lit(co["code"])), "", "/office/corrections")
    return "ok", view(c, user, kid)


# ---------------------------------------------------------------- approving
def _approver_problem(c, user, k: dict) -> dict | None:
    """SA-16: the requester, the two approvers and whoever entered the order are compared by account."""
    if user["id"] in (k["requested_by"], k["office_by"]) or (user["role"] == "office" and user["id"] == k["order_entered_by"]):
        return E("Düzəlişi sorğunu verən və ya əvvəlki addımı təsdiqləyən şəxs təsdiqləyə bilməz")
    if repo.teaches(c, user["id"], k["course_id"]) or user["id"] == k["user_id"]:
        return E("Fənnin müəllimi düzəlişi təsdiqləyə bilməz")
    return None


def _scoped(c, user, kid: int) -> dict | None:
    """The correction, when this approver's scope covers it (SA-18: otherwise "not found")."""
    k = repo.correction(c, kid)
    if not k:
        return None
    if user["role"] == "office" and repo.office_covers_faculty(c, user["id"], k["faculty_id"]):
        return k
    if user["role"] == "academic_office" and repo.university_office(c, user["id"]):
        return k
    return None


def approve(c, user, kid: int) -> tuple[str, object]:
    """The dean's office's approval (``requested`` -> ``office_ok``), or the academic office's (``office_ok`` -> applied)."""
    repo.begin(c)
    k = _scoped(c, user, kid)
    if not k:
        return "missing", None
    problem = _approver_problem(c, user, k)
    if problem:
        return "forbidden", problem
    if user["role"] == "office":
        if not repo.move_correction(c, kid, ("requested",), status="office_ok", office_by=user["id"], office_at=iso(now())):
            return "conflict", E("Bu düzəliş artıq bu addımdan keçib")
        audit(c, user["id"], "correction_office_ok", "grade_correction", f"#{kid} · {k['course_code']} · #{k['user_id']}")
        integrity.alert(c, "after_close", "high", actor_id=user["id"], course_id=k["course_id"], subject_id=k["user_id"],
                        detail=f"correction#{kid} office_ok")
        wide = [u for u in repo.university_offices(c) if u not in (k["requested_by"],)]
        if wide:
            notify(c, wide, "correction", T3("Düzəliş sorğusu dekanlıqdan keçdi: {course}", course=Lit(k["course_code"])), "",
                   "/academic/records")
        return "ok", view(c, user, kid)
    if k["status"] != "office_ok":
        return "conflict", E("Düzəliş əvvəlcə dekanlıqda təsdiqlənməlidir") if k["status"] == "requested" else E("Bu düzəliş artıq bu addımdan keçib")
    return apply(c, user, k)


def apply(c, user, k: dict) -> tuple[str, object]:
    """Apply an ``office_ok`` correction, all of it in the caller's transaction (any error: nothing changes)."""
    kid, uid, cid, comp = k["id"], k["user_id"], k["course_id"], k["component"]
    st = repo.statement(c, k["statement_id"])
    co = repo.course(c, cid)
    cur = repo.grade_rows(c, cid, uid).get((uid, comp))
    if (cur["score"] if cur else None) != k["old"] or repo.locked(c, uid, cid, comp) != st["id"]:
        # SA-16: the score is no longer the one the request saw; the request ends (returned, not raised: it commits)
        repo.move_correction(c, kid, ("office_ok",), status="stale", note="stale")
        audit(c, user["id"], "correction_stale", "grade_correction", f"#{kid}")
        return "stale", E("Bal sorğudan sonra dəyişib: düzəliş köhnəlib, yeni sorğu lazımdır")
    t = iso(now())
    o = repo.order(c, k["order_id"])
    exam_key = service.exam_column(c, cid)["key"]
    # INT-R3: the final and the exam cell may be a later attempt's (a retake): their locks stay with that statement, and
    # stay lifted while that sheet is open
    holder = {"final": repo.locked(c, uid, cid, "final"), "exam": repo.locked(c, uid, cid, exam_key)}
    repo.unlock(c, uid, cid, [comp, "final"])                   # the trigger allows it for this office_ok correction only
    events = [{"kind": "unlock", "user_id": uid, "course_id": cid, "component": comp, "ref": f"correction#{kid}",
               "new": ledger.canonical({"components": [comp, "final"]})}]
    repo.put_corrected(c, uid, cid, comp, k["new"], next(x["max"] for x in service.columns(c, co) if x["key"] == comp), user["id"], t)
    reason = f"{k['reason']} · #{o['order_no']} {o['order_date']}"
    repo.add_change(c, uid, cid, comp, k["old"], k["new"], user["id"], reason, t)
    events.append({"kind": "correct", "user_id": uid, "course_id": cid, "component": comp, "old": service._cell_of(cur),
                   "new": service._cell(k["new"], "published", cur and cur["exam_id"], cur and cur["attempt_no"]), "reason": k["reason"],
                   "ref": f"correction#{kid}:order#{o['id']}:sha256:{o['file_sha256']}"})
    service._events(c, events)
    service.refresh_finals(c, cid, [uid])
    if cur and cur["exam_id"]:                                   # the online exam's chain hears of it too (as an appeal did)
        from ..exam import service as exam
        exam.score_corrected(c, user, cur["exam_id"], uid, k["new"], k["reason"], kid)
    student = next(iter(repo.enrolments(c, cid, uid)), None) or {"id": uid, "full_name": k["student"], "student_no": k["student_no"],
                                                                   "group_id": st["group_id"]}
    # each closed statement with the student's row gets its next revision; one whose exam cell has moved on to a later
    # attempt keeps the exam it froze, never the later attempt's (I-12: attempt 1's row stays attempt 1's)
    sheets = repo.statements_with_row(c, cid, uid)
    for sheet in sheets:
        last = repo.latest_row(c, sheet["id"], uid)
        own = None if sheet["id"] == holder["exam"] else {uid: last["exam"]}
        item = statements.frozen(c, co, [student], set(json.loads(sheet["absent"] or "[]")), sheet["attempt_no"], own)[0]
        repo.add_rows(c, [{**{x: item[x] for x in ("user_id", "cells", "attendance", "semester", "exam", "total", "letter", "passed", "result")},
                           "group_id": last["group_id"], "statement_id": sheet["id"], "rev": last["rev"] + 1, "ref": f"correction#{kid}", "at": t}])
    relock = [comp, *(["final"] if holder["final"] else [])]
    repo.lock(c, [(uid, cid, comp, st["id"]), *([(uid, cid, "final", holder["final"])] if holder["final"] else [])], t)
    service._events(c, [{"kind": "lock", "user_id": uid, "course_id": cid, "component": comp, "ref": f"correction#{kid}",
                         "new": ledger.canonical({"components": relock})}])
    docs = {sheet["id"]: _reissue(c, user, sheet, co) for sheet in sheets}
    doc = docs.get(st["id"]) or _reissue(c, user, st, co)
    _reissue_transcripts(c, user, uid, t)
    if not repo.move_correction(c, kid, ("office_ok",), status="applied", applied_by=user["id"], applied_at=t, document_id=doc["id"]):
        raise HTTPError(409, E("Bu düzəliş artıq bu addımdan keçib"))       # rolls the whole application back
    head = repo.event_head(c)
    integrity.anchor(c, "correct", head["seq"], head["mac"])
    integrity.alert(c, "after_close", "high", actor_id=user["id"], course_id=cid, subject_id=uid, detail=f"correction#{kid} applied")
    audit(c, user["id"], "correction_applied", "grade_correction", f"#{kid} · {co['code']} · #{uid} · {comp} · {k['old']} → {k['new']} · "
                                                                    f"{o['order_no']} · {doc['reg_no']}")
    notify(c, [uid], "grade_change", T3("{code} fənnində balınıza düzəliş tətbiq olundu", code=Lit(co["code"])),
           T3("Sistemə daxil olub baxın."), f"/student/grades?course={cid}")
    notify(c, sorted({x for x in (k["requested_by"], k["office_by"]) if x}), "correction",
           T3("Düzəliş tətbiq olundu: {course}", course=Lit(co["code"])), "", "/academic/records")
    return "ok", view(c, user, kid)


def _reissue(c, user, st: dict, co: dict) -> dict:
    """The statement's document again, with each student's latest row; the old one is marked replaced (SA-19)."""
    items = [dict(r) for r in repo.statement_rows(c, st["id"])]
    from ..exam import service as exam
    doc = statements.issue(c, user, st, co, items, exam.statement_anchors(c, st["course_id"], st["group_id"], st["attempt_no"]))
    if st["document_id"]:
        repo.supersede(c, st["document_id"], doc["id"], iso(now()))
    repo.set_statement(c, st["id"], document_id=doc["id"])
    return doc


def _reissue_transcripts(c, user, uid: int, at: str) -> None:
    """INT-R5 (E10, B3): a transcript in force that no longer shows the student's final grades is replaced by one issued
    now, for the same request; /verify of the old one says «əvəz olunub» with the new one's number."""
    from ...legacy.store import issue_document
    old = [d for d in repo.transcripts_in_force(c, uid) if (json.loads(d["payload"] or "{}").get("transcript")) != service.transcript(c, uid)]
    if not old:
        return
    last = old[-1]
    data = json.loads(last["data"] or "{}")
    new = issue_document(c, "request", uid, last["title"], data, user["id"], repo.request_prefix(c, "transcript") or "TR", last["request_id"])
    for d in old:
        repo.supersede(c, d["id"], new["id"], at)


def apply_many(c, user, ids) -> tuple[str, object]:
    """SA-24: one code for several corrections; each one applies or not on its own (a savepoint each)."""
    if not isinstance(ids, list) or not ids or len(ids) > 100 or not all(isinstance(x, int) and not isinstance(x, bool) for x in ids):
        return "invalid", E("Düzəlişləri seçin")
    repo.begin(c)
    out = []
    for kid in ids:
        c.execute("SAVEPOINT correction")
        try:
            status, value = approve(c, user, kid)
        except HTTPError as ex:
            status, value = "conflict", ex.message
        if status in ("ok", "stale"):
            c.execute("RELEASE SAVEPOINT correction")
        else:
            c.execute("ROLLBACK TO SAVEPOINT correction")
            c.execute("RELEASE SAVEPOINT correction")
        out.append({"id": kid, "status": status, **({"error": value} if status != "ok" else {})})
    return "ok", {"items": out}


# ---------------------------------------------------------------- refusing, withdrawing, expiring
def reject(c, user, kid: int, body) -> tuple[str, object]:
    repo.begin(c)
    k = _scoped(c, user, kid)
    if not k:
        return "missing", None
    note = " ".join(str(body.get("note") or "").split())[:500]
    if len(note) < 3:
        return "invalid", E("Rədd etmənin səbəbini yazın")
    expect = ("requested",) if user["role"] == "office" else ("office_ok",)
    if not repo.move_correction(c, kid, expect, status="rejected", rejected_by=user["id"], rejected_at=iso(now()), note=note):
        return "conflict", E("Bu düzəliş artıq bu addımdan keçib")
    audit(c, user["id"], "correction_rejected", "grade_correction", f"#{kid} · {note}")
    integrity.alert(c, "after_close", "high", actor_id=user["id"], course_id=k["course_id"], subject_id=k["user_id"],
                    detail=f"correction#{kid} rejected")
    notify(c, [k["requested_by"]], "correction", T3("Düzəliş sorğusu rədd edildi: {course}", course=Lit(k["course_code"])), Lit(note),
           "/journal/corrections")
    return "ok", view(c, user, kid)


def cancel(c, user, kid: int) -> tuple[str, object]:
    repo.begin(c)
    k = repo.correction(c, kid)
    if not k or k["requested_by"] != user["id"]:
        return "missing", None
    if not repo.move_correction(c, kid, ("requested", "office_ok"), status="cancelled", note="cancelled"):
        return "conflict", E("Bu düzəliş artıq bu addımdan keçib")
    audit(c, user["id"], "correction_cancelled", "grade_correction", f"#{kid}")
    return "ok", view(c, user, kid)


def expire(c) -> str:
    """The job ``corrections.expire``: a request not applied within EXPIRY_DAYS ends; its author is told."""
    done = 0
    for k in repo.expired_corrections(c, iso(now())):
        if repo.move_correction(c, k["id"], ("requested", "office_ok"), status="expired", note="expired"):
            audit(c, None, "correction_expired", "grade_correction", f"#{k['id']}")
            notify(c, [k["requested_by"]], "correction", T3("Düzəliş sorğusunun müddəti bitdi"), "", "/journal/corrections")
            done += 1
    return f"expired {done}"


# ---------------------------------------------------------------- reading
def _scope(c, user) -> tuple[str, tuple]:
    """The corrections a user lists, as a condition over the correction, its statement and its course (SA-18)."""
    uid, role = user["id"], user["role"]
    if role in ("academic_office", "leader", "admin"):
        return repo.CORRECTION_SCOPES["all"], ()
    if role == "office":
        return repo.CORRECTION_SCOPES["office"], (uid,)
    if role in ("teacher", "dept_head"):
        return repo.CORRECTION_SCOPES["teacher"], (uid, uid)
    return repo.CORRECTION_SCOPES["none"], ()


def view(c, user, kid: int) -> dict | None:
    scope, args = _scope(c, user)
    items, _ = repo.corrections(c, f"k.id=? AND {scope}", (kid, *args), None, 1, 0)
    if not items:
        return None
    return _public(c, user, items[0])


def _public(c, user, k: dict) -> dict:
    role = user["role"]
    mine = k["requested_by"] == user["id"]
    return {**{x: k[x] for x in ("id", "statement_id", "user_id", "student", "student_no", "component", "old", "new", "reason", "status",
                                 "course_id", "course_code", "course_name", "group_id", "attempt_no", "order_id", "order_no", "order_date",
                                 "appeal_id", "requested_by", "requested_by_name", "requested_at", "office_by", "office_by_name", "office_at",
                                 "applied_by_name", "applied_at", "rejected_at", "note", "expires_at", "document_id")},
            "component": T3(k["component"]),
            "can_approve": (role == "office" and k["status"] == "requested") or (role == "academic_office" and k["status"] == "office_ok"),
            "can_cancel": mine and k["status"] in ("requested", "office_ok")}


def listing(c, user, status: str | None, page: int) -> dict:
    scope, args = _scope(c, user)
    if status is not None and status not in ("requested", "office_ok", *FINAL):
        status = None
    items, total = repo.corrections(c, scope, args, status, PAGE, (page - 1) * PAGE)
    return {"items": [_public(c, user, k) for k in items], "total": total, "page": page, "pages": max(1, -(-total // PAGE))}
