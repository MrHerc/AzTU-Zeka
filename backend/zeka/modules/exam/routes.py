"""HTTP routes of the exam core (tasks/todo.md, Task 26). A student's routes answer with the public keys of a question
only (``domain.PUBLIC``); tests/security/test_exam_item_leak.py checks every route a student can call."""
from __future__ import annotations

from ...core.i18n import localize
from ...core.web import HTTPError, json_resp
from ...legacy.common import R, start_session
import secrets

from ...core.web import Response
from ..identity import domain as identity
from . import repo, service

MANAGERS = ("teacher", "dept_head")
PROCTORS = ("proctor", "teacher", "dept_head", "academic_office", "admin")


def _answer(status, value, missing="İmtahan tapılmadı"):
    if status == "missing":
        raise HTTPError(404, missing)
    if status in ("invalid", "refused", "closed"):
        raise HTTPError({"invalid": 400, "refused": 403, "closed": 409}[status], value)
    return value


@R("POST", "/api/courses/{id:int}/exams", roles=MANAGERS)
def create(req):
    return _answer(*service.create(req.db, req.user, req.params["id"], req.json()), missing="Fənn tapılmadı")


@R("GET", "/api/courses/{id:int}/exam-defaults", roles=MANAGERS)
def exam_defaults(req):
    """What the course's published syllabus sets for a new exam (plan A12): ``{"defaults": {...} | null}``."""
    req.raw_i18n = True                                 # the component's name and the outcomes are the teacher's text
    return _answer(*service.defaults(req.db, req.user, req.params["id"]), missing="Fənn tapılmadı")


@R("GET", "/api/courses/{id:int}/exams")
def list_exams(req):
    out = service.list_for(req.db, req.user, req.params["id"])
    if out is None:
        raise HTTPError(404, "Fənn tapılmadı")
    return out


@R("GET", "/api/exams/{id:int}/manage", roles=("teacher", "dept_head", "office", "academic_office", "admin", "leader"))
def manage(req):
    out = service.manage(req.db, req.user, req.params["id"])
    if out is None:
        raise HTTPError(404, "İmtahan tapılmadı")
    return out


@R("POST", "/api/exams/{id:int}/open", roles=MANAGERS)
def open_exam(req):
    return _answer(*service.open_exam(req.db, req.user, req.params["id"]))


@R("POST", "/api/exams/{id:int}/close", roles=MANAGERS)
def close(req):
    return _answer(*service.close(req.db, req.user, req.params["id"]))


@R("GET", "/api/exam-exclusions", roles=("office", "academic_office"))
def exclusions(req):
    return service.exclusions(req.db, req.user)


@R("POST", "/api/exams/{id:int}/roster/{sid:int}/exception", roles=("office", "academic_office"))    # never the administrator (Task 49)
def exception(req):
    return _answer(*service.exception(req.db, req.user, req.params["id"], req.params["sid"], req.json()))


@R("GET", "/api/exams/{id:int}", roles=("student",), scope="exam")
def view(req):
    out = service.view(req.db, req.user, req.params["id"])
    if out is None:
        raise HTTPError(404, "İmtahan tapılmadı")
    return out


@R("POST", "/api/exams/{id:int}/start", roles=("student",), scope="exam")
def start(req):
    status, value = service.start(req.db, req.user, req.params["id"])
    if status == "refused":            # returned, not raised: the refusal's event in the exam log commits
        return json_resp({"error": localize(value, req.lang)}, 403)
    return _answer(status, value)


@R("PUT", "/api/exams/{id:int}/answers/{qid:int}", roles=("student",), scope="exam")
def answer(req):
    return _answer(*service.answer(req.db, req.user, req.params["id"], req.params["qid"], req.json()), missing="Sual tapılmadı")


@R("POST", "/api/exams/{id:int}/submit", roles=("student",), scope="exam")
def submit(req):
    return _answer(*service.submit(req.db, req.user, req.params["id"], req.json().get("auto") is True))


@R("POST", "/api/exams/{id:int}/enter", roles=("student",))
def enter(req):
    """Take an exam session (Task 27): every other session of the student ends in this request; an earlier exam
    session of the same exam is taken over. The new session reaches this exam's routes and nothing else."""
    c, u, eid = req.db, req.user, req.params["id"]
    status, value = service.may_enter(c, u, eid, req.ip)
    if status == "refused":                        # returned, not raised: the refusal's event in the exam log commits
        return json_resp({"error": localize(value, req.lang)}, 403)
    _answer(status, value)
    earlier = repo.has_session(c, u["id"], f"exam:{eid}")
    if value["protection"] == "seb":
        # an SEB-verified session ends only when the new one is verified too (Checkpoint D, TM-9): an entry from an
        # ordinary browser must not knock the student out of SEB
        repo.end_sessions_except(c, u["id"], f"exam:{eid}")
    else:
        repo.end_sessions(c, u["id"])
    service.note_session(c, eid, u["id"], "session.takeover" if earlier else "session.entered", {"ip": req.ip})
    sid, headers = start_session(req, u, f"imtahan #{eid}", scope=f"exam:{eid}")
    url = f"/static/exam.html?exam={eid}"
    if value["protection"] == "seb":                 # Task 28: the session's one-time value is part of the URL SEB hashes
        nonce = secrets.token_urlsafe(12)
        repo.set_seb_nonce(c, identity.session_hash(sid), nonce)
        url += f"&n={nonce}"
    return json_resp({"ok": True, "url": url, "seb": value["protection"] == "seb"}, headers=headers)


@R("POST", "/api/exams/{id:int}/leave", roles=("student",), scope="exam")
def leave(req):
    """End the exam session once the attempt is over. While it runs (or is paused) leaving is refused: a leave, an
    ordinary sign-in and a new entry would otherwise hide the sign-in from the exam's log (Checkpoint D, TM-7)."""
    from ...legacy.common import session_cookie
    a = repo.attempt(req.db, req.params["id"], req.user["id"])
    if a and a["status"] in service.LIVE:
        raise HTTPError(409, "Cəhd davam edir: imtahandan çıxmaq üçün əvvəlcə təslim edin")
    repo.end_sessions(req.db, req.user["id"], f"exam:{req.params['id']}")
    return json_resp({"ok": True}, headers=[session_cookie(expire=True)])


# ---------------------------------------------------------------- the proctor panel (Task 29)
@R("GET", "/api/proctor/exams", roles=PROCTORS)
def watch_list(req):
    return service.watch_list(req.db, req.user)


@R("GET", "/api/exams/{id:int}/board", roles=PROCTORS)
def board(req):
    after = req.query.get("after") or "0"
    out = service.board(req.db, req.user, req.params["id"], int(after) if after.isascii() and after.isdigit() and len(after) < 10 else 0)
    if out is None:
        raise HTTPError(404, "İmtahan tapılmadı")
    return out


@R("PUT", "/api/exams/{id:int}/proctors", roles=("teacher", "dept_head", "academic_office", "admin"))
def proctors(req):
    return _answer(*service.set_proctors(req.db, req.user, req.params["id"], req.json()))


@R("POST", "/api/exams/{id:int}/students/{sid:int}/{action}", roles=tuple(r for r in PROCTORS if r != "admin"))   # watches, never acts (Task 49)
def act(req):
    return _answer(*service.act(req.db, req.user, req.params["id"], req.params["sid"], str(req.params["action"]), req.json()),
                   missing="Tələbə bu imtahanın siyahısında tapılmadı")


@R("POST", "/api/exams/{id:int}/signals", roles=("student",), scope="exam")
def signal(req):
    return _answer(*service.signal(req.db, req.user, req.params["id"], req.json()))


# ---------------------------------------------------------------- release, results, statements (Task 30)
STAFF_READ = ("teacher", "dept_head", "office", "academic_office", "admin", "leader")


@R("POST", "/api/exams/{id:int}/release", roles=MANAGERS, stepup=True)    # Task 49 (I-19): it publishes the scores
def release(req):
    return _answer(*service.release(req.db, req.user, req.params["id"]))


@R("GET", "/api/exams/{id:int}/results", roles=STAFF_READ)
def results(req):
    out = service.results(req.db, req.user, req.params["id"])
    if out is None:
        raise HTTPError(404, "İmtahan tapılmadı")
    return out


@R("GET", "/api/courses/{id:int}/exam-results", roles=STAFF_READ)
def course_results(req):
    out = service.course_results(req.db, req.user, req.params["id"])
    if out is None:
        raise HTTPError(404, "Fənn tapılmadı")
    return out


@R("GET", "/api/exams/{id:int}/statements", roles=STAFF_READ)
def statements(req):
    out = service.statements(req.db, req.user, req.params["id"])
    if out is None:
        raise HTTPError(404, "İmtahan tapılmadı")
    return out


@R("GET", "/api/exam-statements", roles=("office", "academic_office", "admin"))
def statement_list(req):
    return service.statement_list(req.db, req.user)


# the faculty's dean's office closes a submitted statement; never the academic office or the administrator (Task 49, I-11)
@R("POST", "/api/exams/{id:int}/statements/{gid:int}/close", perm="journal.close", stepup=True)
def close_statement(req):
    return _answer(*service.close_statement(req.db, req.user, req.params["id"], req.params["gid"]), missing="Qrup tapılmadı")


# Task 49 (I-13, V1, V4): before the statement is closed the course's teacher grades a released score again here; after it,
# only a correction changes it (the dean's office's own "change the score" is gone)
@R("POST", "/api/exams/{id:int}/scores/{sid:int}/regrade", roles=MANAGERS, stepup=True)
def regrade(req):
    return _answer(*service.regrade(req.db, req.user, req.params["id"], req.params["sid"], req.json()), missing="Tələbə tapılmadı")


@R("GET", "/api/exams/{id:int}/analysis", roles=MANAGERS)
def analysis(req):
    out = service.analysis(req.db, req.user, req.params["id"])
    if out is None:
        raise HTTPError(404, "İmtahan tapılmadı")
    return out


# ---------------------------------------------------------------- Safe Exam Browser (Task 28)
@R("GET", "/exam/{id:int}/config.seb", auth=False)
def seb_config(req):
    """SEB fetches the configuration itself (sebs:// link), without the portal's session: the exam's token is the key."""
    body = service.seb_file(req.db, req.params["id"], req.query.get("k") or "")
    if body is None:
        raise HTTPError(404, "İmtahan tapılmadı")
    return Response(body, 200, "application/seb", [("Content-Disposition", f'attachment; filename="imtahan-{req.params["id"]}.seb"'),
                                                    ("Cache-Control", "no-store")])


@R("POST", "/api/exams/{id:int}/seb-verify", roles=("student",), scope="exam")
def seb_verify(req):
    status, value = service.seb_verify(req.db, req.user, req.params["id"], req.user["session_id"], req.user.get("session_seb_nonce"),
                                       req.handler.path, req.headers.get("X-SafeExamBrowser-ConfigKeyHash"), req.json())
    if status == "refused":                            # returned, not raised: the refusal's event in the exam log commits
        return json_resp({"error": localize(value, req.lang)}, 403)
    return _answer(status, value)
