"""HTTP routes of the structured syllabus (tasks/todo.md, Task 23)."""
from __future__ import annotations

from ...core.i18n import S, localize
from ...core.perms import STAFF_ROLES
from ...core.security import LIMITS
from ...core.web import HTTPError, Response, json_resp
from ...legacy.common import R
from . import frameworks, service


def _checks(out: dict | None, lang: str) -> dict | None:
    """A state's or a version's checks with each finding's text in the page's language: the syllabus itself is the
    teacher's text and goes out as written (raw_i18n), its findings are the platform's."""
    if out and out.get("checks"):
        out["checks"]["items"] = [x | {"text": localize(x["text"], lang)} for x in out["checks"]["items"]]
    for v in (out, (out or {}).get("latest"), (out or {}).get("published")):
        _names(v, lang)
    if out and isinstance(out.get("course"), dict):
        out["course"] = out["course"] | {"name": localize(out["course"]["name"], lang)}
    return out


def _names(v: dict | None, lang: str) -> dict | None:
    """A prerequisite's name is the registry's course name (F4): translated as that course is everywhere else, while the
    syllabus around it goes out as the teacher wrote it. A save keeps the code only, so the name never goes back."""
    pre = ((v or {}).get("data") or {}).get("prerequisites")
    if pre:
        v["data"]["prerequisites"] = [x | {"name": localize(x["name"], lang)} if isinstance(x, dict) and x.get("name") else x  # type: ignore[index]
                                      for x in pre]
    return v


def _generator(req):
    """The syllabus assistant runs per request: a user's calls are limited like the tutor's (SA-14)."""
    if not LIMITS["ai"].hit(f"u{req.user['id']}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")


@R("GET", "/api/syllabi/{id:int}", roles=STAFF_ROLES)
def get(req):
    req.raw_i18n = True                                 # a syllabus is the teacher's text: never translated on the way out
    out = service.state(req.db, req.user, req.params["id"])
    if out is None:
        raise HTTPError(404, "Fənn tapılmadı")
    return _checks(out, req.lang)


@R("POST", "/api/syllabi/{id:int}/draft", roles=("teacher",))
def draft(req):
    """The assistant's first draft, not saved: the course's head only; a unit's teacher reads the syllabus (403)."""
    req.raw_i18n = True                                 # the first draft keeps the assistant's Azerbaijani text
    status = service.writable(req.db, req.user, req.params["id"])
    if status == "missing":
        raise HTTPError(404, "Fənn tapılmadı")
    if status == "forbidden":
        raise HTTPError(403, "Sillabusu fənnin rəhbər müəllimi yazır")
    _generator(req)
    return _names({"data": service.draft(req.db, req.user, req.params["id"])}, req.lang)


def _invalid(req, value, where):
    """A refused save: the reason and the field it is about (``where``: a path, never a value) for the editor (K9)."""
    return json_resp({"error": localize(value, req.lang), "where": where}, 400)


@R("PUT", "/api/syllabi/{id:int}", roles=("teacher",))
def save(req):
    req.raw_i18n = True
    status, value = service.save(req.db, req.user, req.params["id"], req.json())
    if status == "missing":
        raise HTTPError(404, "Fənn tapılmadı")
    if status == "invalid":
        return _invalid(req, *value)
    if status in ("forbidden", "stale"):
        raise HTTPError({"forbidden": 403, "stale": 409}[status], value)
    return _checks(value, req.lang)


@R("GET", "/api/syllabi/{id:int}/versions/{vid:int}", roles=STAFF_ROLES)
def version(req):
    req.raw_i18n = True
    out = service.version(req.db, req.user, req.params["id"], req.params["vid"])
    if out is None:
        raise HTTPError(404, "Versiya tapılmadı")
    return _checks(out, req.lang) | {"tags": localize(out["tags"], req.lang)}   # the built-in frameworks' items are translated, the text is not


# ---------------------------------------------------------------- approval and publication (Task 25)
def _step(req, action):
    """A step of the chain. 409: a later version is decided on, the version changed meanwhile, the scores need a
    permission, or the checks block (``items``: what to fix, C2)."""
    req.raw_i18n = True
    status, value = service.act(req.db, req.user, req.params["id"], req.params["vid"], action, req.json())
    if status == "missing":
        raise HTTPError(404, "Versiya tapılmadı")
    if status == "gate":
        return json_resp({"error": S("Sillabusda düzəldilməli problemlər var", req.lang),
                          "items": [x | {"text": localize(x["text"], req.lang)} for x in value["items"]]}, 409)
    if status in ("forbidden", "invalid", "blocked", "stale"):
        raise HTTPError({"forbidden": 403, "invalid": 400, "blocked": 409, "stale": 409}[status], value)
    return _checks(value, req.lang)


@R("POST", "/api/syllabi/{id:int}/versions/{vid:int}/submit", roles=("teacher",))
def submit(req):
    return _step(req, "submit")


@R("POST", "/api/syllabi/{id:int}/versions/{vid:int}/approve", roles=("dept_head",))
def approve(req):
    return _step(req, "approve")


@R("POST", "/api/syllabi/{id:int}/versions/{vid:int}/publish", roles=("academic_office",))
def publish(req):
    return _step(req, "publish")


@R("POST", "/api/syllabi/{id:int}/versions/{vid:int}/return", roles=("dept_head", "academic_office"))
def give_back(req):
    return _step(req, "return")


@R("GET", "/api/syllabi/queue", roles=("dept_head", "academic_office", "admin"))
def queue(req):
    """``?page=``: a page of the waiting versions (AR-11); ``&course=``: one course's waiting version only."""
    req.raw_i18n = True
    out = service.queue(req.db, req.user, req.qint("page", 1, lo=1, hi=100000), req.qint("course", 0, lo=0) or None)
    return out | {"items": [x | {"name": localize(x["name"], req.lang)} for x in out["items"]]}


@R("POST", "/api/syllabi/drafts", roles=service.DRAFT_ROLES)
def prepare_drafts(req):
    """``{term}``: queue the assistant's first draft for every course of the term the caller covers that has no syllabus;
    the job syllabus.drafts saves them for the head teachers. A course never gets a second draft. Unknown term: 404."""
    rep = service.prepare_term(req.db, req.user, req.json().integer("term", 0, lo=0) or None)
    if rep is None:
        raise HTTPError(404, "Semestr tapılmadı")
    return rep


@R("GET", "/api/syllabi/overview", roles=service.OVERVIEW_ROLES)
def overview(req):
    """A term's courses by the state of their syllabus: ``?term=&state=&department=&q=&page=``; ``&format=csv`` for every
    filtered course as a spreadsheet. An unknown term is 404."""
    args = (req.qint("term", 0, lo=0) or None, req.query.get("state") or None, req.qint("department", 0, lo=0) or None,
            (req.query.get("q") or "")[:100] or None)
    if req.query.get("format") == "csv":
        out = service.overview_csv(req.db, req.user, *args, req.lang)
        if out is None:
            raise HTTPError(404, "Semestr tapılmadı")
        return Response(out[1], 200, "text/csv; charset=utf-8",
                        [("Content-Disposition", f'attachment; filename="{out[0]}"'), ("Cache-Control", "private, no-store")])
    rep = service.overview(req.db, req.user, *args, req.qint("page", 1, lo=1, hi=100000))
    if rep is None:
        raise HTTPError(404, "Semestr tapılmadı")
    return rep


@R("GET", "/api/syllabi/{id:int}/sources", roles=("teacher",))
def copy_sources(req):
    """The published syllabi a new draft of this course can be copied from."""
    req.raw_i18n = True
    out = service.sources(req.db, req.user, req.params["id"])
    if out is None:
        raise HTTPError(404, "Fənn tapılmadı")
    return out


@R("GET", "/api/syllabi/{id:int}/prerequisites", roles=("teacher",))
def prerequisites(req):
    """``?q=``: registry courses whose code or name starts with it, code and name only, for the course's author."""
    req.raw_i18n = True                                 # course names are as written
    out = service.prerequisite_search(req.db, req.user, req.params["id"], (req.query.get("q") or "")[:100])
    if out is None:
        raise HTTPError(404, "Fənn tapılmadı")
    return {"items": out}


@R("POST", "/api/syllabi/{id:int}/copy", roles=("teacher",))
def copy(req):
    """``{"from": <course id>}``: a new draft version copied from that course's published syllabus."""
    req.raw_i18n = True
    if service.writable(req.db, req.user, req.params["id"]) == "ok":
        _generator(req)
    status, value = service.copy_from(req.db, req.user, req.params["id"], req.json())
    if status == "missing":
        raise HTTPError(404, "Fənn tapılmadı")
    if status in ("forbidden", "invalid"):
        raise HTTPError({"forbidden": 403, "invalid": 400}[status], value)
    return _checks(value, req.lang)


@R("GET", "/api/syllabi/{id:int}/diff", roles=STAFF_ROLES)
def diff(req):
    req.raw_i18n = True
    out = service.compare(req.db, req.user, req.params["id"], req.qint("a", 0, lo=1), req.qint("b", 0, lo=1))
    if out is None:
        raise HTTPError(404, "Versiya tapılmadı")
    return out


# ---------------------------------------------------------------- section notes (S4, SA-9)
@R("GET", "/api/syllabi/{id:int}/notes", roles=STAFF_ROLES)
def notes(req):
    req.raw_i18n = True                                 # a note is the reviewer's text: shown as written in every language
    out = service.notes(req.db, req.user, req.params["id"])
    if out is None:
        raise HTTPError(404, "Fənn tapılmadı")
    return out


@R("POST", "/api/syllabi/{id:int}/notes", roles=service.SCOPED)
def add_note(req):
    """``{version, section, item?, text}``: a comment on a section of a version; the course's head teacher resolves it."""
    req.raw_i18n = True
    body = req.json()
    if not LIMITS["syllabus_note"].hit(f"u{req.user['id']}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    status, value = service.add_note(req.db, req.user, req.params["id"], body)
    if status == "missing":
        raise HTTPError(404, "Fənn tapılmadı")
    if status != "ok":
        raise HTTPError({"invalid": 400, "full": 409}[status], value)
    return value


@R("POST", "/api/syllabi/{id:int}/notes/{nid:int}/resolve", roles=("teacher",))
def resolve_note(req):
    req.raw_i18n = True
    req.json()
    status, value = service.resolve_note(req.db, req.user, req.params["id"], req.params["nid"])
    if status == "missing":
        raise HTTPError(404, "Şərh tapılmadı")
    if status != "ok":
        raise HTTPError({"forbidden": 403, "stale": 409}[status], value)
    return value


@R("GET", "/api/courses/{id:int}/syllabus")
def course_syllabus(req):
    """The course's published syllabus: its students see only this version (Task 25)."""
    req.raw_i18n = True
    return {"published": _names(service.published_for(req.db, req.user, req.params["id"]), req.lang)}


# ---------------------------------------------------------------- frameworks and the outcome map (Task 24)
@R("GET", "/api/frameworks", roles=STAFF_ROLES)
def framework_list(req):
    return frameworks.listing(req.db)


@R("GET", "/api/frameworks/{id:int}/items", roles=STAFF_ROLES)
def framework_items(req):
    """The picker's search: ``?q=&kind=&role=<work role code>&page=&size=``, server side and paged."""
    out = frameworks.search(req.db, req.params["id"], req.query.get("q"), req.query.get("kind"), req.query.get("role"),
                            req.qint("page", 1, lo=1, hi=100000), req.qint("size", 20, lo=1, hi=100))
    if out is None:
        raise HTTPError(404, "Çərçivə tapılmadı")
    return out


@R("GET", "/api/syllabi/{id:int}/frameworks", roles=STAFF_ROLES)
def outcome_map(req):
    out = frameworks.course_map(req.db, req.user, req.params["id"])
    if out is None:
        raise HTTPError(404, "Fənn tapılmadı")
    return out


@R("PUT", "/api/syllabi/{id:int}/outcomes/{oid}/items", roles=("teacher",))
def map_outcome(req):
    """Replace one outcome's framework items: ``{"items": [<item id>, ...]}``."""
    status, value = frameworks.set_outcome(req.db, req.user, req.params["id"], req.params["oid"], req.json())
    if status != "ok":
        raise HTTPError({"missing": 404, "forbidden": 403}.get(status, 400), value)
    return value


@R("GET", "/api/frameworks/programmes", roles=frameworks.COVERAGE_ROLES)
def framework_programmes(req):
    return frameworks.programmes(req.db, req.user)


@R("GET", "/api/frameworks/coverage", roles=frameworks.COVERAGE_ROLES)
def framework_coverage(req):
    """``?programme=<specialty id>&framework=<id, default the newest NICE>&role=<work role code>``; ``&format=csv``
    for the whole report as a spreadsheet. A programme outside the caller's scope is 404."""
    req.raw_i18n = True                                 # course names and outcomes are the teachers' text, NICE is English
    sid, fid = req.qint("programme", 0, lo=0), req.qint("framework", 0, lo=0) or None
    if req.query.get("format") == "csv":
        out = frameworks.coverage_csv(req.db, req.user, sid, fid, req.lang)
        if out is None:
            raise HTTPError(404, "İxtisas tapılmadı")
        return Response(out[1], 200, "text/csv; charset=utf-8",
                        [("Content-Disposition", f'attachment; filename="{out[0]}"'), ("Cache-Control", "private, no-store")])
    rep = frameworks.coverage(req.db, req.user, sid, fid, req.query.get("role") or None)
    if rep is None:
        raise HTTPError(404, "İxtisas tapılmadı")
    return localize({k: rep[k] for k in ("framework", "labels")}, req.lang) | {k: v for k, v in rep.items() if k not in ("framework", "labels")}
