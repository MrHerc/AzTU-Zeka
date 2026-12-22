"""HTTP routes of the teaching documents (Task 53). Only a teacher and a department head reach the JSON API (SA-C01); a
student reaches a published document's print (batch C) and its figures. A document is its teachers' text: it goes out as
written (never through the catalogue), the platform's own findings and the course's name in the page's language. A document route refuses a
body over BODY_MAX before reading it (SA-C34); a refused field answers 400 with its path (``where``) for the editor."""
from __future__ import annotations

import functools
import urllib.parse

from ...core.i18n import E, S, localize
from ...core.web import Response, Upload, html_resp, json_resp
from ...legacy import common, store
from . import domain, draft, flow, links, printing, service

BODY_MAX = 600 * 1024
TEACHER, READERS, FILE_READERS = ("teacher",), service.ROLES, service.FILE_ROLES


def _out(req, value, status: int = 200) -> Response:
    if isinstance(value, dict) and isinstance(value.get("course"), dict):
        value["course"] = value["course"] | {"name": localize(value["course"]["name"], req.lang)}
    if isinstance(value, dict) and "items" in value:                        # the courses' list (name), the queue (course)
        value["items"] = [x | {k: localize(x[k], req.lang) for k in ("name", "course") if isinstance(x.get(k), str)} for x in value["items"]]
    if isinstance(value, dict) and value.get("checks"):
        value["checks"] = [x | {"text": localize(x["text"], req.lang)} for x in value["checks"]]
    if isinstance(value, dict) and value.get("note"):
        value["note"] = localize(value["note"], req.lang)
    return json_resp(value, status)


def R(method: str, pattern: str, **kw):
    """The module's routes: a body limit on every write, a refused field as 400 + ``where``, the answer as written."""
    if method in ("POST", "PUT") and "upload" not in kw:
        kw.setdefault("body", BODY_MAX)

    def deco(fn):
        @functools.wraps(fn)
        def handler(req):
            try:
                out = fn(req)
            except domain.Refused as r:
                return json_resp({"error": localize(r.message, req.lang), "where": r.where}, 400)
            except flow.Blocked as b:           # the gate: what to fix, each with its place (never traced, SA-C42)
                return json_resp({"error": S("Sənəddə düzəldilməli problemlər var", req.lang), "code": "gate",
                                  "checks": [x | {"text": localize(x["text"], req.lang)} for x in b.items]}, 409)
            return out if isinstance(out, Response) else _out(req, out)
        return common.R(method, pattern, **kw)(handler)
    return deco


@R("GET", "/api/teaching-docs/courses", roles=READERS)
def courses(req):
    return service.courses(req.db, req.user)


@R("GET", "/api/teaching-docs/courses/{id:int}", roles=READERS)
def course(req):
    return service.course_docs(req.db, req.user, req.params["id"])


@R("POST", "/api/teaching-docs/courses/{id:int}/docs", roles=TEACHER)
def create(req):
    return _out(req, service.create(req.db, req.user, req.params["id"], req.json()), 201)


@R("GET", "/api/teaching-docs/{id:int}", roles=READERS)
def view(req):
    return service.view(req.db, req.user, req.params["id"])


@R("PUT", "/api/teaching-docs/{id:int}", roles=TEACHER)
def save(req):
    """Autosave: ``{rev, sections}``; an older ``rev`` writes nothing (409 ``stale``)."""
    return service.save(req.db, req.user, req.params["id"], req.json())


@R("PUT", "/api/teaching-docs/{id:int}/meta", roles=TEACHER)
def meta(req):
    return service.set_meta(req.db, req.user, req.params["id"], req.json())


@R("DELETE", "/api/teaching-docs/{id:int}", roles=TEACHER)
def delete(req):
    return service.delete(req.db, req.user, req.params["id"])


@R("POST", "/api/teaching-docs/{id:int}/blocks/{bid}/confirm", roles=TEACHER)
def confirm(req):
    return service.confirm(req.db, req.user, req.params["id"], str(req.params["bid"]), req.json())


@R("POST", "/api/teaching-docs/{id:int}/versions", roles=TEACHER)
def save_version(req):
    """``{rev, submit?}``: the working copy of that revision (``submit``: kept for the submission, not by hand);
    ``{sections}``: the text of a page whose save was refused as stale."""
    out, created = service.save_version(req.db, req.user, req.params["id"], req.json())
    return _out(req, out, 201 if created else 200)


@R("POST", "/api/teaching-docs/{id:int}/syllabus", roles=TEACHER)
def adopt(req):
    """«Yeni sillabusa uyğunlaşdır»: ``{rev}``, the document over to the course's syllabus published now."""
    return service.adopt(req.db, req.user, req.params["id"], req.json())


@R("GET", "/api/teaching-docs/{id:int}/versions/{vid:int}", roles=READERS)
def version(req):
    return service.version(req.db, req.user, req.params["id"], req.params["vid"])


@R("GET", "/api/teaching-docs/{id:int}/compare", roles=READERS)
def compare(req):
    """``?a=`` a version, ``&b=`` another (none: the working copy). Limited in each process's memory (SA-C35)."""
    service.read_limit(req.user)
    a = req.qint("a", None, 1, 2 ** 62)
    if a is None:
        raise domain.Refused(E("Yanlış dəyər: {field}", field="a"), "a")
    return service.compare(req.db, req.user, req.params["id"], a, req.qint("b", None, 1, 2 ** 62))


@R("POST", "/api/teaching-docs/{id:int}/versions/{vid:int}/restore", roles=TEACHER)
def restore(req):
    return service.restore(req.db, req.user, req.params["id"], req.params["vid"], req.json())


# ---------------------------------------------------------------- drafting (C-10, C-11, C-13)
@R("GET", "/api/teaching-docs/{id:int}/sources", roles=TEACHER)
def sources(req):
    """The source panel: ``?q=`` searched in the course's own current materials (no FAQ, no document's material)."""
    service.read_limit(req.user)
    return draft.sources(req.db, req.user, req.params["id"], req.query.get("q") or "")


@R("POST", "/api/teaching-docs/{id:int}/sections/{sid}/quote", roles=TEACHER)
def quote(req):
    """«Əlavə et»: ``{rev, chunk_id}``; the section's sentences as a cited block at the end of the section."""
    return draft.quote(req.db, req.user, req.params["id"], str(req.params["sid"]), req.json())


@R("POST", "/api/teaching-docs/{id:int}/draft", roles=TEACHER)
def draft_doc(req):
    """«Materialdan qaralama»: ``{rev, section?}`` (a section's id; none: the whole document), offline."""
    return draft.draft(req.db, req.user, req.params["id"], req.json())


@R("POST", "/api/teaching-docs/{id:int}/sections/{sid}/assist", roles=TEACHER, slow=True)
def assist(req):
    """«AI ilə yaz»: ``{rev, ack?}``, one section, one model call; refused or closed: the offline result and why."""
    return draft.assist(req.db, req.user, req.params["id"], str(req.params["sid"]), req.json())


# ---------------------------------------------------------------- review, publication (C-20, C-21, C-22)
def _step(action: str):
    def handler(req):
        return flow.STEPS[action](req.db, req.user, req.params["id"], req.params["vid"], req.json())
    handler.__name__ = f"step_{action}"
    handler.__doc__ = (f"The «{action}» step of the version named in the path (SA-C06): 404 out of reach, 403 for another role, "
                       "400 for a bad body, 409 for another state or the gate's items, 429 over the limit, in that order (SA-C02).")
    return handler


for _action, _roles in (("submit", TEACHER), ("withdraw", TEACHER), ("approve", ("dept_head",)), ("return", ("dept_head",)),
                        ("publish", TEACHER), ("retract", READERS)):
    R("POST", f"/api/teaching-docs/{{id:int}}/versions/{{vid:int}}/{_action}", roles=_roles)(_step(_action))


@R("GET", "/api/teaching-docs/queue", roles=("dept_head",))
def queue(req):
    """«Materialların təsdiqi»: ``?page=``, the submitted versions of the caller's scope ({items, total, page, pages})."""
    return flow.queue(req.db, req.user, req.qint("page", 1, lo=1, hi=100000))


@R("GET", "/api/teaching-docs/{id:int}/notes", roles=READERS)
def notes(req):
    return flow.notes(req.db, req.user, req.params["id"])


@R("POST", "/api/teaching-docs/{id:int}/notes", roles=("dept_head",))
def add_note(req):
    """``{version, section, text}``: a department head's note on a section of a version they read."""
    return _out(req, flow.add_note(req.db, req.user, req.params["id"], req.json()), 201)


@R("POST", "/api/teaching-docs/{id:int}/notes/{nid:int}/resolve", roles=TEACHER)
def resolve_note(req):
    req.json()
    return flow.resolve_note(req.db, req.user, req.params["id"], req.params["nid"])


# ---------------------------------------------------------------- links (C-26, C-27) and copies (C-28)
@R("POST", "/api/teaching-docs/{id:int}/assignment", roles=TEACHER)
def link_assignment(req):
    """A published lab work as a draft assignment (``{due_at, component, max_score}``) or an ungraded one's rubric
    (``{assignment_id}``)."""
    return _out(req, links.assignment(req.db, req.user, req.params["id"], req.json()), 201)


@R("GET", "/api/teaching-docs/assignment/{aid:int}", roles=("teacher", "student"))
def assignment_doc(req):
    """«Lab işini aç»: the live lab work an assignment the caller reads is linked to."""
    return links.assignment_doc(req.db, req.user, req.params["aid"])


@R("POST", "/api/teaching-docs/{id:int}/questions", roles=TEACHER)
def send_questions(req):
    """«Test studiyasına göndər»: ``{count?, types?}``, draft questions of the passages the live version cites."""
    return _out(req, links.send_questions(req.db, req.user, req.params["id"], req.json()), 201)


@R("GET", "/api/teaching-docs/courses/{id:int}/copy-sources", roles=TEACHER)
def copy_sources(req):
    return service.copy_sources(req.db, req.user, req.params["id"])


@R("POST", "/api/teaching-docs/courses/{id:int}/copy", roles=TEACHER)
def copy(req):
    """«Əvvəlki semestrdən köçür»: ``{from, weeks?, lab_no?}``, the caller's own earlier document as a new draft."""
    return _out(req, service.copy(req.db, req.user, req.params["id"], req.json()), 201)


# ---------------------------------------------------------------- the official look (C-25)
@common.R("GET", "/teaching-doc/{id:int}", roles=FILE_READERS)
def print_page(req):
    """The printable document (``?v=``: a version, staff only): every value escaped, labels in Azerbaijani (C8)."""
    service.read_limit(req.user)
    return html_resp(printing.page(req.db, req.user, req.params["id"], req.qint("v", None, lo=1, hi=2 ** 62)))


# ---------------------------------------------------------------- figures (C-06)
def _admit(req):
    req.upload = service.upload_admit(req.db, req.user, store.clean_name(req.query.get("name") or ""), req.length)


def _inspect(path, req) -> dict:
    return service.inspect_upload(path, req.upload, req.length)


@R("POST", "/api/teaching-docs/files", roles=TEACHER, upload=Upload(service.FIGURE_MAX, service.classwork.upload_tmp, _admit, _inspect))
def upload(req):
    """One PNG or JPG figure as the raw body (application/octet-stream, ``?name=``), its metadata cut before it is kept;
    the uploader's until a document's save holds it (content.clean drops it after a day otherwise)."""
    return _out(req, service.keep_upload(req.db, req.user, req.upload), 201)


@R("GET", "/api/teaching-docs/files/{id:int}", roles=service.FILE_ROLES)
def file_get(req):
    """Shown in a page (inline) with the type its bytes have, never sniffed and never run (SA-C16)."""
    f = service.file_for(req.db, req.user, req.params["id"])
    data, mime = service.file_bytes(f)
    return Response(data, 200, mime, [("Content-Disposition", f"inline; filename*=UTF-8''{urllib.parse.quote(f['filename'])}"),
                                      ("Content-Security-Policy", "sandbox; default-src 'none'"), ("X-Content-Type-Options", "nosniff"),
                                      ("Cache-Control", "private, no-store")])
