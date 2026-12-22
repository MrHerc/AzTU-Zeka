"""A teaching document's review and publication (Task 53, batch C: C-20, C-21, C-22, C-24; decisions, sections 4-5).

The chain is on versions, like the syllabus's: the course's head teacher submits the newest version (a new version,
reason ``submit``, its title page with the authors' names: SA-C10) and may withdraw it before a decision; a department
head whose scope covers the course (``syllabus.service.covers``) approves it (the meeting's protocol: required for a
guide and for one's own document, SA-C07, D-28, D-29) or returns it with a reason; the head teacher publishes an approved
version; the head teacher or the department head retracts the live one. A newer submission withdraws an earlier
submitted or approved version. Every step names its version in the path (SA-C06), reads the reach, the role, the body
and the state in that order (SA-C02), then takes the write lock, reads them again and moves the status only from the one
it read (a second click: 409). The gate runs on the stored version at submission, approval and publication (SA-C14).

A publication makes the version the course's one material of the document (F5, D-38): ``to_markdown`` of the version's
text (never the working copy), the earlier material removed and the new one added without ``replaces_id`` in the same
transaction, both logged for every worker's index; a retraction removes it. Notices (``content``, F18): never the
actor's own; a student hears of a first publication, one with a change note or one after a retraction, at most once a day a document (SA-C37);
no notice holds a note's or a reason's text.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from ...core.i18n import E, S_, T3, Lit
from ...core.web import HTTPError
from ...legacy import store
from ...legacy.store import J, audit, iso, notify, now
from ..ai import service as ai
from ..qa import service as qa
from ..comms import service as comms
from ..syllabus import service as syllabus
from . import domain, draft, repo, service

PROTOCOL_MAX, REASON = 40, (3, 1000)
NOTE_TEXT, OPEN_NOTES = (2, 2000), 200
QUEUE_PAGE = 50
TOLD_EVERY = timedelta(hours=24)        # a document's students hear of a publication at most this often (SA-C37)
FILE = "tədris-sənədi-{id}.md"          # the published material's name is the server's (SA-C23)


class Blocked(Exception):
    """The gate's blocking items: the route answers 409 with them (``checks``, each with its ``where``)."""

    def __init__(self, items: list[dict]):
        super().__init__("gate")
        self.items = items


def _stale(message=None):
    return HTTPError(409, message or "Sənədin vəziyyəti artıq dəyişib: səhifəni yeniləyin", code="stale")


def _head(ctx: dict, message: str):
    if ctx["role"] != "teacher" or not ctx["head"]:
        raise HTTPError(403, message)


def _text(body, key: str, lo: int, hi: int, message: dict) -> str:
    raw = body.get(key)
    if raw is not None and not isinstance(raw, str):
        raise domain.Refused(E("Yanlış dəyər: {field}", field=key), key)
    text = (raw or "").replace("\r\n", "\n").strip()
    if ai.HIDDEN.search(text):
        raise domain.Refused(E("Mətndə gizli və ya istiqamət simvolu var"), key)
    if not lo <= len(text) <= hi:
        raise domain.Refused(message, key)
    return text


def _protocol(body) -> dict:
    """{protocol_no, protocol_date} or {} (both or neither; SA-C07: at most 40 characters, a real date, not a future one)."""
    no, day = body.get("protocol_no"), body.get("protocol_date")
    if not isinstance(no, (str, type(None))) or not isinstance(day, (str, type(None))):
        raise domain.Refused(E("Protokolun nömrəsi və tarixi mətn olmalıdır"), "protocol_no")
    no, day = " ".join((no or "").split()), (day or "").strip()
    if ai.HIDDEN.search(no):
        raise domain.Refused(E("Mətndə gizli və ya istiqamət simvolu var"), "protocol_no")
    if not no and not day:
        return {}
    if not no or not day:
        raise domain.Refused(E("Protokolun nömrəsini və tarixini birlikdə yazın"), "protocol_no" if not no else "protocol_date")
    if len(no) > PROTOCOL_MAX:
        raise domain.Refused(E("Protokolun nömrəsi ən çox {n} simvoldur", n=PROTOCOL_MAX), "protocol_no")
    try:
        when = date.fromisoformat(day) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None
    except ValueError:
        when = None
    if when is None:
        raise domain.Refused(E("Protokolun tarixi düzgün deyil"), "protocol_date")
    if when > now().date():
        raise domain.Refused(E("Protokolun tarixi bu gündən sonra ola bilməz"), "protocol_date")
    return {"protocol_no": no, "protocol_date": when.isoformat()}


def _gate(v: dict):
    """SA-C14: the stored version's text decides, never the client's or the working copy's."""
    meta = J(v["meta"], {})
    items = [x for x in domain.gate(meta.get("kind", ""), J(v["data"], {"sections": []}), domain.required(meta.get("kind", ""), meta.get("weeks", [])))
             if x["level"] == "block"]
    if items:
        raise Blocked(items)


def _current(c, did: int, v: dict):
    """The version a decision acts on is the newest one past saved (a newer submission withdrew this one)."""
    if repo.newer_decided(c, did, v["version"]):
        raise _stale(E("Bu sənədin yeni versiyası var"))


def _own(c, ctx: dict, v: dict, user) -> bool:
    """SA-C07: the approver wrote, heads or is named on the document (by the person, whatever the session's role)."""
    d = ctx["doc"]
    return user["id"] in {d["created_by"], ctx["course"]["teacher_id"], v["author_id"], *J(d["authors"], []), *J(v["meta"], {}).get("authors", [])}


def _tell(c, user, ctx: dict, who, title: dict, link: str, body="", quiet: bool = False):
    """``quiet``: in the portal only, no e-mail and no push."""
    ids = sorted({x for x in who if x and x != user["id"]})
    if ids:
        notify(c, ids, "content", title, body, link, email=not quiet, push=not quiet)


def _title(v: dict) -> str:
    return J(v["meta"], {}).get("title", "")


def _named(ctx: dict, v: dict) -> dict:
    """A notice's parameters: the course's code and the title the version was submitted with (SA-C37): never the working
    copy's, which may be renamed since."""
    return {"course": Lit(ctx["course"]["code"]), "title": Lit(_title(v))}


def _editors(ctx: dict) -> list[int]:
    return [ctx["course"]["teacher_id"], ctx["doc"]["created_by"]]


# ---------------------------------------------------------------- the steps (C-20)
def submit(c, user, did: int, vid: int, body) -> dict:
    """The newest version, as the course's head teacher saved it, goes to the department: a new version of its text and
    the document's title page now (with the authors' names), its digest in the step and the audit (SA-C12). The page saves
    the working copy as a version first («Versiya saxla»: the same text makes none) and submits that one, so the
    department reads exactly what the teacher last saw (SA-C06)."""
    def authors(ctx: dict) -> dict[int, str]:
        """SA-C08: the title page's authors are the course's teachers now; {id: name} of them."""
        teachers = {t["id"]: t["full_name"] for t in repo.course_teachers(c, ctx["course"]["id"])}
        ids = J(ctx["doc"]["authors"], [])
        if not ids or any(a not in teachers for a in ids):
            raise domain.Refused(E("Müəlliflər fənnin müəllimlərindən seçilir"), "authors")
        return {a: teachers[a] for a in ids}

    ctx = service.reach(c, user, did)
    _head(ctx, S_("Sənədi kafedraya fənnin rəhbər müəllimi təqdim edir"))
    v = service._readable_version(c, ctx, vid)
    authors(ctx)

    def state(ctx, v):
        newest = repo.newest(c, did)
        if newest is None or newest["id"] != v["id"]:
            raise _stale(E("Yalnız son versiya təqdim olunur: əvvəlcə versiyanı saxlayın"))
        if v["status"] in ("submitted", "approved"):
            raise _stale(E("Bu versiya artıq təqdim olunub"))
        if service.same_as_live(repo.live(c, did), J(v["data"], {}), service._meta(ctx["doc"])):
            raise HTTPError(409, "Dərc olunmuş versiyadan fərqi yoxdur", code="unchanged")
        _gate(v)
    state(ctx, v)
    service._limit("content_step", user)
    repo.lock(c)
    ctx = service.reach(c, user, did)                  # SA-C05: the reach, the role and the authors again under the lock
    _head(ctx, S_("Sənədi kafedraya fənnin rəhbər müəllimi təqdim edir"))
    v = service._readable_version(c, ctx, vid)
    named = authors(ctx)
    state(ctx, v)
    d, at = ctx["doc"], iso(now())
    data = J(v["data"], {"sections": []})
    meta = service._meta(d) | {"author_names": list(named.values())}
    dig = domain.digest(data, meta)
    new = repo.add_version(c, did, "submit", domain.canonical(data), domain.canonical(meta), d["llm"], d["assisted"], dig, user["id"], at,
                           status="submitted")
    for old in repo.waiting(c, did, new):
        prev = repo.version(c, did, old)
        if prev and repo.set_status(c, old, prev["status"], "withdrawn"):
            repo.add_step(c, old, "withdraw", user["id"], at, "superseded")
    repo.add_step(c, new, "submit", user["id"], at, f"sha256:{dig}")
    audit(c, user["id"], "content_submit", "content_doc", f"#{did} · v{v['version']} → #{new} · sha256 {dig}")
    _tell(c, user, ctx, syllabus.heads_of(c, ctx["course"]["id"]), T3("Tədris sənədi təsdiq gözləyir: {course} · {title}", **_named(ctx, {"meta": domain.canonical(meta)})),
          f"/dept/doc/{did}")
    return service.view(c, user, did)


def withdraw(c, user, did: int, vid: int, body) -> dict:
    """F15: the head teacher takes a submitted version back before the department decides; the working copy stays."""
    ctx = service.reach(c, user, did)
    _head(ctx, S_("Təqdimatı fənnin rəhbər müəllimi geri çəkir"))
    v = service._readable_version(c, ctx, vid)
    if v["status"] != "submitted":
        raise _stale(E("Yalnız qərar gözləyən təqdimat geri çəkilir"))
    service._limit("content_step", user)
    repo.lock(c)
    ctx = service.reach(c, user, did)
    _head(ctx, S_("Təqdimatı fənnin rəhbər müəllimi geri çəkir"))
    if not repo.set_status(c, vid, "submitted", "withdrawn"):
        raise _stale()
    repo.add_step(c, vid, "withdraw", user["id"], iso(now()), "author")
    audit(c, user["id"], "content_withdraw", "content_doc", f"#{did} · #{vid}")
    return service.view(c, user, did)


def approve(c, user, did: int, vid: int, body) -> dict:
    """A department head approves the submitted version they read: with the meeting's protocol for a guide (D-29) and
    for a document they wrote, head or are named on (SA-C07); the gate again on the stored text."""
    ctx = service.reach(c, user, did)
    if ctx["role"] != "dept_head":
        raise HTTPError(403, "Sənədi kafedra müdiri təsdiqləyir")
    v = service._readable_version(c, ctx, vid)
    seal = _protocol(body)

    def sealed(ctx: dict) -> bool:
        """The protocol where it is required; whether the approver wrote, heads or is named on the document."""
        own = _own(c, ctx, v, user)
        if not seal and ctx["doc"]["kind"] == "guide":
            raise domain.Refused(E("Metodik vəsait kafedra iclasının protokolu ilə təsdiqlənir: protokolun nömrəsini və tarixini yazın"), "protocol_no")
        if not seal and own:
            raise domain.Refused(E("Öz sənədinizi yalnız kafedra iclasının protokolu ilə təsdiqləyə bilərsiniz: protokolun nömrəsini və tarixini yazın"),
                                 "protocol_no")
        return own
    sealed(ctx)
    if v["status"] != "submitted":
        raise _stale()
    _current(c, did, v)
    _gate(v)
    service._limit("content_step", user)
    repo.lock(c)
    ctx = service.reach(c, user, did)
    own = sealed(ctx)                                  # the course's head or its authors may have changed meanwhile
    _current(c, did, v)
    at = iso(now())
    if not repo.set_status(c, vid, "submitted", "approved", decided_by=user["id"], decided_at=at, **seal):
        raise _stale()
    repo.add_step(c, vid, "approve", user["id"], at, f"protocol {seal['protocol_no']} ({seal['protocol_date']})" if seal else None)
    audit(c, user["id"], "content_approve", "content_doc", f"#{did} · v{v['version']} · sha256 {v['digest']}" +
          (f" · protocol {seal['protocol_no']} ({seal['protocol_date']})" if seal else ""))
    if own:
        audit(c, user["id"], "content_self_approve", "content_doc", f"#{did} · v{v['version']} · protocol {seal['protocol_no']} ({seal['protocol_date']})")
    _tell(c, user, ctx, _editors(ctx), T3("Tədris sənədi kafedrada təsdiqləndi: {course} · {title}", **_named(ctx, v)), f"/teacher/doc/{did}")
    return service.view(c, user, did)


def give_back(c, user, did: int, vid: int, body) -> dict:
    """A department head returns a submitted or approved version with a reason (never in a notice: the editor shows it)."""
    ctx = service.reach(c, user, did)
    if ctx["role"] != "dept_head":
        raise HTTPError(403, "Sənədi kafedra müdiri qaytarır")
    v = service._readable_version(c, ctx, vid)
    note = _text(body, "note", *REASON, E("Qaytarmanın səbəbini yazın (3–{n} simvol)", n=REASON[1]))
    if v["status"] not in ("submitted", "approved"):
        raise _stale()
    _current(c, did, v)
    service._limit("content_step", user)
    repo.lock(c)
    ctx = service.reach(c, user, did)
    _current(c, did, v)
    at = iso(now())
    if not repo.set_status(c, vid, v["status"], "returned", decided_by=user["id"], decided_at=at, note=note):
        raise _stale()
    repo.add_step(c, vid, "return", user["id"], at, note)
    audit(c, user["id"], "content_return", "content_doc", f"#{did} · v{v['version']}")
    _tell(c, user, ctx, _editors(ctx), T3("Tədris sənədi geri qaytarıldı: {course} · {title}", **_named(ctx, v)), f"/teacher/doc/{did}")
    return service.view(c, user, did)


def publish(c, user, did: int, vid: int, body) -> dict:
    """D-32: the head teacher publishes an approved version: it becomes the course's material of the document (the
    earlier one removed), its students and units' teachers are told. ``note``: what changed (a later publication tells
    the students with one or after a retraction)."""
    ctx = service.reach(c, user, did)
    _head(ctx, S_("Sənədi fənnin rəhbər müəllimi dərc edir"))
    v = service._readable_version(c, ctx, vid)
    note = _text(body, "note", 0, REASON[1], E("Dəyişiklik qeydi ən çox {n} simvoldur", n=REASON[1]))
    if v["status"] != "approved":
        raise _stale(E("Yalnız kafedrada təsdiqlənmiş versiya dərc olunur"))
    _current(c, did, v)
    _gate(v)
    service._limit("content_step", user)
    repo.lock(c)
    ctx = service.reach(c, user, did)
    _head(ctx, S_("Sənədi fənnin rəhbər müəllimi dərc edir"))
    _current(c, did, v)
    first = not any(x["status"] in ("published", "retracted") for x in repo.versions(c, did, True))
    back = not first and repo.live_head(c, did) is None              # after a retraction, which withdrew the students' notices
    at = iso(now())
    if not repo.set_status(c, vid, "approved", "published"):
        raise _stale()
    v = repo.version(c, did, vid)
    meta, data = J(v["meta"], {}), J(v["data"], {"sections": []})
    cid = ctx["course"]["id"]
    old = repo.material_of(c, did)
    if old:
        store.delete_material(c, old)
    try:
        mid = store.add_material(c, cid, meta["title"], FILE.format(id=did), domain.to_markdown(meta["title"], data), user["id"], doc_id=did)["id"]
    except ValueError:
        raise HTTPError(409, "Sənəddə dərc olunacaq mətn yoxdur", code="empty") from None
    repo.set_material(c, did, mid)
    students = repo.students(c, cid, now().date().isoformat())
    lately = repo.told(c, did, iso(now() - TOLD_EVERY))
    tell = bool(students) and (first or back or bool(note)) and not lately
    repo.add_step(c, vid, "publish", user["id"], at, note, tell)
    audit(c, user["id"], "content_publish", "content_doc", f"#{did} · v{v['version']} · material #{mid} · sha256 {v['digest']}")
    link = f"/teaching-doc/{did}"
    _tell(c, user, ctx, [*_editors(ctx), *repo.unit_teachers(c, cid)], T3("Tədris sənədi dərc olundu: {course} · {title}", **_named(ctx, v)), link)
    if tell or back:                                   # told already today: only the withdrawn notice comes back, in the portal
        _tell(c, user, ctx, students,
              (T3("Yeni tədris materialı: {course} · {title}", **_named(ctx, v)) if first
               else T3("Tədris materialı yeniləndi: {course} · {title}", **_named(ctx, v))), link, quiet=lately)
    return service.view(c, user, did) | {"material_id": mid}


def retract(c, user, did: int, vid: int, body) -> dict:
    """The head teacher or the department head takes the live version back with a reason: its material and its index
    entries go in every worker (SA-C33); assignments linked to it stay (F21: the answer counts them)."""
    ctx = service.reach(c, user, did)
    if not (ctx["head"] or ctx["role"] == "dept_head"):
        raise HTTPError(403, "Sənədi fənnin rəhbər müəllimi və ya kafedra müdiri dərcdən çıxarır")
    v = service._readable_version(c, ctx, vid)
    note = _text(body, "note", *REASON, E("Dərcdən çıxarmanın səbəbini yazın (3–{n} simvol)", n=REASON[1]))

    def state():
        live = repo.live(c, did)
        if live is None or live["id"] != vid:
            raise _stale(E("Bu versiya indi dərcdə deyil"))
    state()
    service._limit("content_step", user)
    repo.lock(c)
    ctx = service.reach(c, user, did)
    state()
    at = iso(now())
    if not repo.set_status(c, vid, "published", "retracted", note=note):
        raise _stale()
    mid = repo.material_of(c, did)
    if mid:
        store.delete_material(c, mid)
    repo.set_material(c, did, None)
    repo.add_step(c, vid, "retract", user["id"], at, note)
    audit(c, user["id"], "content_retract", "content_doc", f"#{did} · v{v['version']} · material #{mid}")
    _tell(c, user, ctx, [*_editors(ctx), *syllabus.heads_of(c, ctx["course"]["id"])],
          T3("Tədris sənədi dərcdən çıxarıldı: {course} · {title}", **_named(ctx, v)), f"/teacher/doc/{did}")
    comms.withdraw(c, f"/teaching-doc/{did}", repo.students(c, ctx["course"]["id"], now().date().isoformat()), ("content",))   # its page is gone
    return service.view(c, user, did) | {"assignments": len(repo.linked(c, did, "assignment"))}


STEPS = {"submit": submit, "withdraw": withdraw, "approve": approve, "return": give_back, "publish": publish, "retract": retract}


# ---------------------------------------------------------------- review notes (C-21)
def _titles(c, did: int, vids: set[int]) -> dict[tuple[int, str], str]:
    out = {}
    for vid in vids:
        v = repo.version(c, did, vid)
        for s in J(v["data"], {}).get("sections", []) if v else []:
            out[(vid, s["id"])] = s["title"]
    return out


def notes(c, user, did: int) -> dict:
    """A document's review notes, open ones first, with the section's title as the noted version names it; who may write
    (a department head covering it) and resolve (its head teacher)."""
    ctx = service.reach(c, user, did)
    items = repo.notes(c, did)
    titles = _titles(c, did, {n["version_id"] for n in items})
    return {"items": [n | {"section_title": titles.get((n["version_id"], n["section"]))} for n in items],
            "open": sum(n["resolved_at"] is None for n in items), "can_write": ctx["role"] == "dept_head",
            "can_resolve": ctx["role"] == "teacher" and ctx["head"]}


def add_note(c, user, did: int, body) -> dict:
    """C1: a department head comments on a section of a version they read (never an edit, never a withdrawn one). The
    head teacher and the creator hear of it once until they read it, by the section's name; the audit names the note,
    never its text. A note on one's own document tells nobody (the actor is never told)."""
    ctx = service.reach(c, user, did)
    if ctx["role"] != "dept_head":
        raise HTTPError(403, "Rəy qeydini kafedra müdiri yazır")
    vid = body.integer("version", None, lo=1)
    v = service._readable_version(c, ctx, vid) if vid else None
    if v is None:
        raise service._gone()
    sid = body.get("section")
    section = next((s for s in J(v["data"], {}).get("sections", []) if s["id"] == sid), None) if isinstance(sid, str) else None
    if section is None:
        raise service._gone()
    text = _text(body, "text", *NOTE_TEXT, E("Qeyd {lo}–{hi} simvol olmalıdır", lo=NOTE_TEXT[0], hi=NOTE_TEXT[1]))

    def state(v: dict):
        if v["status"] == "withdrawn":
            raise _stale(E("Qeyd geri götürülmüş versiyaya yazılmır"))
        if repo.open_notes(c, did) >= OPEN_NOTES:
            raise HTTPError(409, "Bu sənədin açıq qeydləri çoxdur: əvvəlcə müəllim onlara baxmalıdır", code="full")
    state(v)
    service._limit("content_note", user)
    repo.lock(c)
    ctx = service.reach(c, user, did)
    state(service._readable_version(c, ctx, v["id"]))
    at = iso(now())
    nid = repo.add_note(c, did, vid, sid, text, user["id"], at)
    audit(c, user["id"], "content_note", "content_doc", f"#{did} · v{v['version']} · {sid} · note #{nid}")
    link = f"/teacher/doc/{did}?notes=1"
    who = [x for x in _editors(ctx) if x and x != user["id"] and not repo.unread_notice(c, x, link)]
    _tell(c, user, ctx, who, T3("Tədris sənədinə rəy qeydi yazılıb: {course} · {title}", **_named(ctx, v)), link,
          T3("Bölmə: {section}", section=Lit(section["title"])))
    return notes(c, user, did)


def resolve_note(c, user, did: int, nid: int) -> dict:
    """The head teacher closes a note, once (a second time: 409)."""
    ctx = service.reach(c, user, did)
    if repo.note(c, did, nid) is None:
        raise service._gone()
    _head(ctx, S_("Qeydi fənnin rəhbər müəllimi həll edir"))
    service._limit("content_note", user)
    repo.lock(c)
    _head(service.reach(c, user, did), S_("Qeydi fənnin rəhbər müəllimi həll edir"))
    if not repo.resolve_note(c, did, nid, user["id"], iso(now())):
        raise _stale(E("Bu qeyd artıq həll olunub"))
    audit(c, user["id"], "content_note_resolved", "content_doc", f"#{did} · note #{nid}")
    return notes(c, user, did)


# ---------------------------------------------------------------- the department head's queue (C-21)
def queue(c, user, page: int) -> dict:
    """The submitted versions of the courses the department head's scope covers, oldest first: {items, total, page,
    pages}; two queries a page whatever its length (SA-C44: the scope is a condition of the query)."""
    total, part = repo.queue(c, syllabus.scope_of(c, user), (page - 1) * QUEUE_PAGE, QUEUE_PAGE)
    today = now().date()
    items = []
    for r in part:
        meta = J(r.pop("meta"), {})
        items.append(r | {"title": meta.get("title") or r["title"], "authors": meta.get("author_names", []),
                          "waiting_days": max(0, (today - date.fromisoformat(r["submitted_at"][:10])).days)})
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // QUEUE_PAGE)), "page_size": QUEUE_PAGE}


# ---------------------------------------------------------------- the demo (C-40)
def seed_demo(c, cid: int, spec: list[dict], svid: int, head: int, at) -> None:
    """The demo's documents (content/teaching-docs.json) of a course whose syllabus ``svid`` is published, called by
    ``store.seed_content`` only (prod never seeds): each made from its kind's template by the course's teacher and left in
    its state as the flow leaves it (a published one is a course material). A block with a citation is the material's, word
    for word; one of a submitted document is confirmed. No notice, e-mail, push or audit row."""
    syl, uid = syllabus.version_data(c, svid) or {}, repo.course(c, cid)["teacher_id"]
    chunks = {(h["material"], h["heading"]): h for h in repo.source_chunks(c, cid, qa.FAQ_FILE)}
    for d in spec:
        when = {k: iso(at - timedelta(days=n)) for k, n in d["days"].items()}
        work = domain.template(d["kind"], d["weeks"], syl)
        taken, ready = domain.taken_ids(work), d["state"] != "draft"
        for s in work["sections"]:
            for raw in d["fill"].get(s["key"], []):
                x = {k: v for k, v in raw.items() if k not in ("type", "cite", "checked", "replace")}
                h = chunks[tuple(raw["cite"])] if raw.get("cite") else None
                b = (domain.gap(taken) if raw["type"] == "gap" else
                     domain.block(taken, raw["type"], "material" if h else "teacher", draft.cite_of(h) if h else None, **x))
                b["checked"] = bool(raw.get("checked"))
                s["blocks"] = [b] if raw.get("replace") else [*s["blocks"], b]
        for b in domain.blocks_of(work).values():
            b["checked"] = b["checked"] or (ready and b["origin"] in domain.MARKED)
        did = repo.add_doc(c, cid, d["kind"], d["title"], domain.canonical(d["weeks"]), d["lab_no"], uid, domain.canonical([uid]), svid,
                           domain.canonical(work), when["write"])
        repo.mark_drafted(c, did, False)
        doc = repo.doc(c, did)
        service._version(c, doc, work, "manual", uid, when["write"])
        if not ready:
            continue
        meta = service._meta(doc) | {"author_names": list(repo.names(c, [uid]).values())}
        dig = domain.digest(work, meta)
        vid = repo.add_version(c, did, "submit", domain.canonical(work), domain.canonical(meta), 0, 1, dig, uid, when["submit"], status="submitted")
        repo.add_step(c, vid, "submit", uid, when["submit"], f"sha256:{dig}")
        if d["state"] != "published":
            continue
        repo.set_status(c, vid, "submitted", "approved", decided_by=head, decided_at=when["approve"], protocol_no=d["protocol_no"],
                        protocol_date=when["approve"][:10])
        repo.add_step(c, vid, "approve", head, when["approve"], f"protocol {d['protocol_no']} ({when['approve'][:10]})")
        repo.set_status(c, vid, "approved", "published")
        repo.set_material(c, did, store.add_material(c, cid, d["title"], FILE.format(id=did), domain.to_markdown(d["title"], work), uid,
                                                     when["publish"], doc_id=did)["id"])
        repo.add_step(c, vid, "publish", uid, when["publish"])
