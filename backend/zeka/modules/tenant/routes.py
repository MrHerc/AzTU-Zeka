"""HTTP routes of the university settings (tasks/todo.md, Task 17): the administrator reads them and saves one section."""
from __future__ import annotations

from ...core import config
from ...core.i18n import localize
from ...core.web import HTTPError, json_resp
from ...legacy.common import R, second_admin_response
from . import service

PROPOSED = ("grading", "attendance")          # Task 49 (I-15): a change of these is a proposal the academic office approves


@R("GET", "/api/admin/settings", roles=("admin",))
def settings(req):
    req.raw_i18n = True                       # the form sends these values back: never a translation of them (LANG-1)
    return service.read(req.db)


@R("PUT", "/api/admin/settings/{section}", roles=("admin",), stepup=True)
def save_section(req):
    req.raw_i18n = True                       # the form is drawn again from the answer
    section = req.params["section"]
    if section not in service.SECTIONS:
        raise HTTPError(404, "Tapılmadı")
    b = req.json()
    value = b.get("value")
    problem = service.problem(section, value)
    if problem:
        raise HTTPError(400, problem)
    if section == "sso" and config.prod():     # Task 49 (N2): the provider decides who every SSO account is: two administrators
        return second_admin_response(req, [{"kind": "sso_settings", "user_id": None, "payload": {"value": value}}])
    if section in PROPOSED:                   # never saved here: a proposal, effective from a term without published scores
        from ..journal import service as journal
        status, out = journal.propose_scheme(req.db, req.user, section, value, b.get("effective_term_id"))
        if status != "ok":
            raise HTTPError(409 if status == "conflict" else 400, out)
        return json_resp(localize({"proposal": out}, req.lang), 202)
    service.save(req.db, req.user, section, value)
    if section == "journal":                  # the cut-over date moves the standing; a closed statement's final never moves
        from ..journal import service as journal
        journal.refresh_all_finals(req.db)
    return service.read(req.db)
