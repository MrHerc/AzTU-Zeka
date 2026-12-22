"""HTTP routes of the student's planner (Task 54). Every route is the student's own (STA-15: the session's role, no
exam page); the student is the session's, never a body's or a query's (STA-02), and a write's body is read before
anything else, with its keys named (an unknown key is a 400). An item or a block that is not the student's answers
the same 404 as one that does not exist (STA-01); a refused write leaves an audit trace only for that (STA-05)."""
from __future__ import annotations

import functools

from ...core.i18n import E, lit3, localize
from ...core.security import LIMITS
from ...core.web import HTTPError, Response, json_resp
from ...legacy import common
from ..exam import service as exam
from . import chat, domain, service

STUDENT = ("student",)
TYPED = frozenset({"title", "place"})     # what a teacher typed: shown as written in every language


def as_typed(v, key: str = ""):
    if isinstance(v, dict):
        return {k: as_typed(x, k) for k, x in v.items()}
    if isinstance(v, list):
        return [as_typed(x, key) for x in v]
    return lit3(v) if key in TYPED else v


def R(method: str, pattern: str, **kw):
    def deco(fn):
        @functools.wraps(fn)
        def handler(req):
            out = fn(req)
            return out if isinstance(out, Response) else as_typed(out)
        return common.R(method, pattern, roles=STUDENT, **kw)(handler)
    return deco


@R("GET", "/api/planner/week")
def planner_week(req):
    return service.week(req.db, req.user, req.qint("offset", 0, -1, 4))


@R("GET", "/api/planner/today")
def planner_today(req):
    return service.today(req.db, req.user)


@R("GET", "/api/planner/deadlines")
def planner_deadlines(req):
    return service.deadlines(req.db, req.user, req.qint("course", None, 1, 2 ** 62), req.query.get("open") in ("1", "true"))


@R("GET", "/api/planner/warnings")
def planner_warnings(req):
    return service.warnings(req.db, req.user)


@R("POST", "/api/planner/blocks")
def planner_block_add(req):
    block, created = service.add_block(req.db, req.user, req.json())
    return json_resp(localize(block, req.lang), 201 if created else 200)


@R("PUT", "/api/planner/blocks/{id:int}")
def planner_block_move(req):
    return service.move_block(req.db, req.user, req.params["id"], req.json())


@R("DELETE", "/api/planner/blocks/{id:int}")
def planner_block_delete(req):
    return service.delete_block(req.db, req.user, req.params["id"])


@R("PUT", "/api/planner/skips")
def planner_skip(req):
    return service.skip(req.db, req.user, req.json())


@R("DELETE", "/api/planner/skips")
def planner_unskip(req):
    return service.unskip(req.db, req.user, req.json())


@R("GET", "/api/planner/prefs")
def planner_prefs(req):
    return service.prefs(req.db, req.user["id"])


@R("PUT", "/api/planner/prefs")
def planner_prefs_put(req):
    return service.put_prefs(req.db, req.user, req.json())


@R("POST", "/api/planner/ask", slow=True)
def planner_ask(req):
    """The assistant (B3, STA-33's order): the body, an exam in progress (refused like the tutor and the conversations),
    the per-minute limit (in memory: a question writes nothing), then the offline rules and, only when everything allows
    it, a model (``chat.ask``). The question is kept nowhere (STA-35)."""
    body = req.json()
    for k in body:
        if k != "question":
            raise HTTPError(400, E("Yanlış dəyər: {field}", field=str(k)[:40]))
    question = body.text("question")
    if not question:
        raise HTTPError(400, "Sual boşdur")
    if len(question) > domain.ASK_MAX:
        raise HTTPError(400, E("Sual ən çox {n} simvol ola bilər", n=domain.ASK_MAX))
    if exam.taking(req.db, [req.user["id"]]):
        raise HTTPError(403, "İmtahan davam edərkən köməkçi bağlıdır.", code="exam")
    if not LIMITS["planner_ask"].hit(f"u{req.user['id']}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    return chat.ask(req.db, req.user, question, req.lang)
