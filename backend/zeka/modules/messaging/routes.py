"""HTTP routes of messaging (Task 52). Only the roles of the inbox reach them (decision 27: a student, a teacher, a
department head, a dean's office); the administrator and the leadership are refused by role before any object is read
(MSA-02), and every object outside the caller's reach is the same 404 as one that does not exist (MSA-01). A handler
reads its body before anything else, so a refusal never differs by how the connection ends. No route is an exam page's
(MSA-02) and none waits on the network."""
from __future__ import annotations

import functools
import math
import urllib.parse

from ...core.i18n import E, lit3, localize
from ...core.security import LIMITS
from ...core.web import HTTPError, Response, Upload, json_resp
from ...legacy import common, store
from . import service

INBOX, TEACHING = service.INBOX, service.TEACHING
TYPED = frozenset({"text", "filename", "note", "before_edit"})            # what a person typed: shown as written in every language (CR-ACC-1)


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
        return common.R(method, pattern, **kw)(handler)
    return deco


def _created(req, value, created: bool = True):
    """201 for a new object (200 for the one there was), localised like any answer."""
    return json_resp(localize(as_typed(value), req.lang), 201 if created else 200)


def _memory_limit(name: str, req):
    """MSA-51: a read's limit in the process's memory (no write transaction per poll)."""
    if not LIMITS[name].hit(f"u{req.user['id']}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")


@R("GET", "/api/messaging/people", roles=INBOX)
def people(req):
    _memory_limit("msg_people", req)
    q = (req.query.get("q") or "").strip()
    if not 2 <= len(q) <= 100:
        raise HTTPError(400, E("Axtarış sözü {lo}–{hi} simvol olmalıdır", lo=2, hi=100))
    return {"items": service.people(req.db, req.user, q)}


@R("GET", "/api/messaging/conversations", roles=INBOX)
def inbox(req):
    at, cid = req.query.get("before_at"), req.qint("before_id", None, 1, 2 ** 62)
    if at is not None and (len(at) > 32 or cid is None):
        raise HTTPError(400, E("Yanlış dəyər: {field}", field="before_at"))
    return service.inbox(req.db, req.user, (at, cid) if at is not None and cid is not None else None)


@R("POST", "/api/messaging/conversations", roles=INBOX)
def start(req):
    cid, created = service.start(req.db, req.user, req.json().get("user_id"))
    return _created(req, {"id": cid, "created": created}, created)


@R("GET", "/api/messaging/conversations/{id:int}", roles=INBOX)
def conversation(req):
    _memory_limit("msg_poll", req)
    return service.view(req.db, req.user, req.params["id"], req.qint("before", None, 1, 2 ** 62), req.qint("after", None, 0, 2 ** 62))


@R("POST", "/api/messaging/conversations/{id:int}/messages", roles=INBOX)
def send(req):
    body = req.json()
    msg, created = service.send(req.db, req.user, req.params["id"], body)
    return _created(req, msg, created)


@R("POST", "/api/messaging/conversations/{id:int}/read", roles=INBOX)
def read(req):
    return service.read(req.db, req.user, req.params["id"], req.json().get("up_to"))


@R("PUT", "/api/messaging/conversations/{id:int}/mute", roles=INBOX)
def mute(req):
    return service.mute(req.db, req.user, req.params["id"], req.json().get("muted"))


@R("PUT", "/api/messaging/conversations/{id:int}/state", roles=TEACHING)
def state(req):
    return service.set_state(req.db, req.user, req.params["id"], req.json().get("state"))


@R("GET", "/api/messaging/conversations/{id:int}/members", roles=INBOX)
def members(req):
    return {"items": service.members(req.db, req.user, req.params["id"])}


@R("PUT", "/api/messaging/messages/{id:int}", roles=INBOX)
def edit(req):
    return service.edit(req.db, req.user, req.params["id"], req.json())


@R("DELETE", "/api/messaging/messages/{id:int}", roles=INBOX)
def delete(req):
    return service.delete(req.db, req.user, req.params["id"])


@R("GET", "/api/messaging/channels/options", roles=TEACHING)
def channel_options(req):
    return {"items": service.channel_options(req.db, req.user)}


@R("POST", "/api/messaging/channels", roles=TEACHING)
def open_channel(req):
    return _created(req, {"id": service.open_channel(req.db, req.user, req.json())})


@R("GET", "/api/messaging/search", roles=INBOX)
def search(req):
    _memory_limit("msg_search", req)
    return service.search(req.db, req.user, req.query.get("q"))


# ---------------------------------------------------------------- files (MSG-06, MSA-52)
def _admit(req):
    """Before a byte of the body is read: the incident switches (messaging's and the administrator's uploads), the name's
    type, the count and size limits, free disk space; the same gates as a classwork upload (MSA-52)."""
    service.check_exam(req.db, req.user)
    if not service.settings(req.db)["enabled"] or not service.classwork.uploads_on(req.db):
        raise HTTPError(503, "Fayl yükləmə müvəqqəti dayandırılıb. Bir az sonra yenidən cəhd edin.")
    name = store.clean_name(req.query.get("name") or "")
    kind, problem = service.classwork.check_name(name)
    if problem:
        raise HTTPError(400, problem)
    if not req.length:
        raise HTTPError(400, "Fayl boşdur")
    uid = req.user["id"]
    if not LIMITS["upload"].hit(f"u{uid}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    quota = "msg_upload_mb" if req.user["role"] == "student" else "msg_upload_mb_staff"
    if not LIMITS[quota].hit(f"u{uid}", cost=math.ceil(req.length / 2 ** 20)):
        raise HTTPError(429, "Bu gün üçün fayl yükləmə həddinə çatdınız. Sabah yenidən cəhd edin.")
    if not service.classwork.disk_ok():
        raise HTTPError(503, "Serverdə yer azdır: fayl qəbul olunmur. Bir az sonra yenidən cəhd edin.")
    req.upload = {"name": name, "kind": kind}


def _inspect(path, req) -> dict:
    with open(path, "rb") as fp:
        kind, problem = service.classwork.check_file(fp, req.upload["name"], req.length)
    if problem:
        raise HTTPError(400, problem)
    return {"kind": kind}


@R("POST", "/api/messaging/files", roles=INBOX, upload=Upload(service.classwork.FILE_MAX, service.classwork.upload_tmp, _admit, _inspect))
def upload(req):
    """The raw body of one file (application/octet-stream, ?name=), checked as a classwork file; it is the uploader's until
    a message of theirs takes it (an hour's job drops it after a day)."""
    return service.keep_upload(req.db, req.user, req.upload)


def _download(f: dict) -> Response:
    """Always a download marked unchecked by any antivirus (SA-15 of classwork): never shown in the portal's origin."""
    try:
        data = (store.UPLOADS / f["path"]).read_bytes()
    except OSError:
        raise HTTPError(404, service.GONE_FILE) from None
    return Response(data, 200, "application/octet-stream",
                    [("Content-Disposition", f"attachment; filename*=UTF-8''{urllib.parse.quote(f['filename'])}"),
                     ("Content-Security-Policy", "sandbox; default-src 'none'"), ("Cache-Control", "private, no-store")])


@R("GET", "/api/messaging/files/{id:int}", roles=INBOX)
def file_get(req):
    """Not an audited read: the other member reading it is its purpose (MSA-15)."""
    return _download(service.file_for(req.db, req.user, req.params["id"]))


# ---------------------------------------------------------------- reports and moderation (MSG-12..14)
@R("POST", "/api/messaging/messages/{id:int}/report", roles=INBOX)
def report(req):
    body = req.json()
    out, created = service.report(req.db, req.user, req.params["id"], body)
    return _created(req, out, created)


@R("POST", "/api/messaging/messages/{id:int}/hide", roles=TEACHING)
def hide(req):
    req.json()
    return service.hide(req.db, req.user, req.params["id"])


@R("POST", "/api/messaging/conversations/{id:int}/silence", roles=TEACHING)
def silence(req):
    return service.silence(req.db, req.user, req.params["id"], req.json())


MODERATE = "messaging.moderate"                    # the academic office, the reports only (decision 21, MSA-02)


@R("GET", "/api/messaging/reports", perm=MODERATE)
def reports(req):
    before = req.query.get("before")
    if before is not None and len(before) > 32:
        raise HTTPError(400, E("Yanlış dəyər: {field}", field="before"))
    return service.reports(req.db, req.user, req.query.get("status") == "closed", before)


@R("GET", "/api/messaging/reports/{id:int}", perm=MODERATE)
def report_get(req):
    return service.report_view(req.db, req.user, req.params["id"])


@R("POST", "/api/messaging/reports/{id:int}/open", perm=MODERATE, stepup=True)
def report_open(req):
    return service.open_report(req.db, req.user, req.params["id"], req.json())


@R("POST", "/api/messaging/reports/{id:int}/decide", perm=MODERATE)
def report_decide(req):
    return service.decide(req.db, req.user, req.params["id"], req.json())


@R("POST", "/api/messaging/reports/{id:int}/incident", perm=MODERATE, stepup=True)
def report_incident(req):
    return service.incident(req.db, req.user, req.params["id"], req.json())


@R("GET", "/api/messaging/reports/{id:int}/files/{fid:int}", perm=MODERATE)
def report_file(req):
    return _download(service.report_file(req.db, req.user, req.params["id"], req.params["fid"]))


@R("GET", "/api/admin/messaging", roles=("admin",))
def admin_totals(req):
    """MSA-33: the university's totals, numbers only."""
    return service.totals(req.db)
