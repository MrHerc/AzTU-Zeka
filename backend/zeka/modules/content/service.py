"""A course's teaching documents (Task 53, docs/plans/content/): who reaches a document, the lists, a new document from
the published syllabus, its title page, autosave under a revision, versions, their comparison and restore, figures.

Reach (F9, SA-C01): by the session's role, never ``course_access``: a teacher who teaches the course (its head or an
active unit's teacher, learning's rule), a department head whose scope covers it (syllabus's rule) and only for a
document with a submitted or later version, never the working copy (SA-C04); every other role and every id outside the
reach answers the same 404 as one that does not exist (SA-C02). Only the document's creator and the course's head write
it. Every write takes the write lock and reads the reach again inside it (SA-C05).
"""
from __future__ import annotations

import hashlib
import os
import time
from datetime import datetime, timedelta

from ...core import jobs
from ...core.i18n import S_, E
from ...core.security import LIMITS
from ...core.web import HTTPError
from ...legacy import store
from ...legacy.store import J, audit, iso, now
from ..ai import service as ai
from ..classwork import service as classwork
from ..learning import service as learning
from ..syllabus import service as syllabus
from . import domain, images, repo

GONE = "Tapılmadı"                      # one 404 for every id outside the reach, byte for byte (SA-C02)
ROLES = ("teacher", "dept_head")        # the JSON API's roles (SA-C01); a student reaches only the print and its figures
FILE_ROLES = ("teacher", "dept_head", "student")
DOCS_MAX, MANUAL_MAX, AUTO_KEEP = 100, 50, 30
AUTO_EVERY = timedelta(minutes=10)      # an autosave makes a version when the newest is older than this (D-21)
ORPHAN_AFTER = timedelta(days=1)        # a figure no document holds is dropped after this (content.clean)
FIGURE_MAX = 5 * 1024 * 1024            # one figure's bytes (SA-C20)
FIGURE_KINDS = ("png", "jpg")


def _gone():
    return HTTPError(404, GONE)


def _limit(name: str, user, cost: int = 1):
    if not LIMITS[name].hit(f"u{user['id']}", cost=cost):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")


def read_limit(user):
    """SA-C35: comparisons (and the print and the source search later) in each process's memory: a GET writes nothing."""
    _limit("content_read", user)


# ---------------------------------------------------------------- reach (SA-C01, SA-C02, SA-C04)
def _course(c, user, cid: int) -> dict:
    co = repo.course(c, cid)
    if co and ((user["role"] == "teacher" and learning.may_teach(c, user, cid))
               or (user["role"] == "dept_head" and syllabus.covers(c, user, cid))):
        return co
    raise _gone()


def reach(c, user, did: int, work: bool = False) -> dict:
    """{doc, course, role, head, edit} of a document the caller reaches; 404 otherwise."""
    d = repo.doc(c, did) if work else repo.doc_head(c, did)
    if d is None:
        raise _gone()
    co = repo.course(c, d["course_id"])
    if co and user["role"] == "teacher" and learning.may_teach(c, user, co["id"]):
        head = co["teacher_id"] == user["id"]
        return {"doc": d, "course": co, "role": "teacher", "head": head, "edit": head or d["created_by"] == user["id"]}
    if co and user["role"] == "dept_head" and syllabus.covers(c, user, co["id"]) and repo.reviewed(c, did):
        return {"doc": d, "course": co, "role": "dept_head", "head": False, "edit": False}
    raise _gone()


def _editor(ctx: dict):
    if not ctx["edit"]:
        raise HTTPError(403, "Sənədi yalnız onu yaradan və fənnin rəhbər müəllimi dəyişir", code="not_editor")


def _locked(c, user, did: int, work: bool = False) -> dict:
    """The write lock, then the reach and the editor's right read again inside it (SA-C05)."""
    repo.lock(c)
    ctx = reach(c, user, did, work)
    _editor(ctx)
    return ctx


# ---------------------------------------------------------------- shapes
def _meta(d: dict) -> dict:
    """A document's title page and frame as a version keeps it (names come with a submission, batch C)."""
    return {"title": d["title"], "kind": d["kind"], "weeks": J(d["weeks"], []), "lab_no": d["lab_no"], "authors": J(d["authors"], []),
            "reviewers": J(d["reviewers"], []), "city": d["city"], "year": d["year"], "syllabus_version_id": d["syllabus_version_id"]}


def _doc_out(c, d: dict, current_syllabus: int | None) -> dict:
    authors = J(d["authors"], [])
    named = repo.names(c, authors)
    return {"id": d["id"], "course_id": d["course_id"], "kind": d["kind"], "title": d["title"], "weeks": J(d["weeks"], []),
            "lab_no": d["lab_no"], "created_by": d["created_by"], "authors": [{"id": a, "full_name": named.get(a)} for a in authors],
            "reviewers": J(d["reviewers"], []), "city": d["city"], "year": d["year"], "rev": d["rev"], "work_at": d["work_at"],
            "llm": bool(d["llm"]), "assisted": bool(d["assisted"]), "created_at": d["created_at"], "status": d.get("status"),
            "syllabus_changed": current_syllabus is not None and d["syllabus_version_id"] != current_syllabus}


def _versions_out(c, items: list[dict]) -> list[dict]:
    named = repo.names(c, sorted({v["author_id"] for v in items if v["author_id"]}))
    return [{k: v[k] for k in ("id", "version", "status", "reason", "created_at", "decided_at", "protocol_no", "protocol_date")}
            | {"author": named.get(v["author_id"])} for v in items]


def _current_syllabus(c, cid: int) -> dict | None:
    return syllabus.published_of_course(c, cid)


# ---------------------------------------------------------------- lists (C-03)
def courses(c, user) -> dict:
    """The teacher's courses with their documents' counts and whether a syllabus is published (2.1)."""
    items = repo.taught_courses(c, user["id"])
    counts = repo.doc_counts(c, [x["id"] for x in items])
    out = []
    for co in items:
        n = counts.get(co["id"]) or {}
        out.append({"id": co["id"], "code": co["code"], "name": co["name"], "head": co["teacher_id"] == user["id"],
                    "docs": n.get("docs", 0), "published": n.get("published") or 0,
                    "syllabus": _current_syllabus(c, co["id"]) is not None})
    return {"items": out}


def course_docs(c, user, cid: int) -> dict:
    """A course's documents (2.2) and what a new one is made from: the published syllabus's weeks (a lab work's weeks
    first, F1) and outcomes. A department head sees only the documents a version was submitted of (SA-C04)."""
    co = _course(c, user, cid)
    pub = _current_syllabus(c, cid)
    teacher = user["role"] == "teacher"
    docs = repo.course_docs(c, cid, reviewed_only=not teacher)
    out: dict = {"course": {"id": co["id"], "code": co["code"], "name": co["name"]},
                 "docs": [_doc_out(c, d, pub["id"] if pub else None) | {"open_notes": d["open_notes"]} for d in docs]}
    if teacher:
        labs = set(domain.lab_weeks(pub["data"])) if pub else set()
        out["syllabus"] = ({"version_id": pub["id"], "weeks": [{"week": w, "topic": t, "lab": w in labs}
                                                                for w, t in sorted(domain.week_topics(pub["data"]).items())]}
                           if pub else None)
        out["can_create"] = pub is not None
    return out


def view(c, user, did: int) -> dict:
    """A document as its reader sees it: a teacher its working copy, versions and what the gate finds; a department head
    the versions submitted for review and nothing of the working copy (SA-C04)."""
    ctx = reach(c, user, did, work=True)
    d, co = ctx["doc"], ctx["course"]
    pub = _current_syllabus(c, co["id"])
    out: dict = {"doc": _doc_out(c, d, pub["id"] if pub else None), "course": {"id": co["id"], "code": co["code"], "name": co["name"]},
                 "can_edit": ctx["edit"], "is_head": ctx["head"]}
    if ctx["role"] == "teacher":
        work = J(d["work"], {"sections": []})
        out |= {"sections": work["sections"], "rev": d["rev"], "versions": _versions_out(c, repo.versions(c, did, False)),
                "teachers": repo.course_teachers(c, co["id"]),
                "checks": domain.gate(d["kind"], work, domain.required(d["kind"], J(d["weeks"], [])))}
    else:
        out["versions"] = _versions_out(c, repo.versions(c, did, True))
    return out


# ---------------------------------------------------------------- a new document, its title page, deleting it (C-04)
def create(c, user, cid: int, body) -> dict:
    """D-4: only from a published syllabus (409 no_syllabus); its outcomes go in as written (origin syllabus)."""
    co = _course(c, user, cid)
    if body.get("kind") not in domain.KINDS:
        raise domain.Refused(E("Sənədin növünü seçin"), "kind")
    pub = _current_syllabus(c, cid)
    if pub is None:
        raise HTTPError(409, "Fənnin dərc olunmuş sillabusu yoxdur: sənəd sillabus əsasında hazırlanır", code="no_syllabus")
    clean, problem = domain.create_input(body, pub["data"])
    if problem or clean is None:
        raise domain.Refused(problem or E("Yanlış dəyər: {field}", field="kind"), "weeks")
    title = body.get("title")
    title = (domain.title_input(title, ai.HIDDEN) if title not in (None, "") else
             domain.default_title(clean["kind"], clean["weeks"], domain.week_topics(pub["data"]), co["name"], clean["lab_no"]))
    if repo.count_docs(c, cid) >= DOCS_MAX:
        raise HTTPError(409, E("Bir fəndə ən çox {n} sənəd ola bilər", n=DOCS_MAX), code="too_many")
    _limit("content_new", user)
    repo.lock(c)
    _course(c, user, cid)
    if repo.count_docs(c, cid) >= DOCS_MAX:
        raise HTTPError(409, E("Bir fəndə ən çox {n} sənəd ola bilər", n=DOCS_MAX), code="too_many")
    work = domain.template(clean["kind"], clean["weeks"], pub["data"])
    at = iso(now())
    did = repo.add_doc(c, cid, clean["kind"], title, domain.canonical(clean["weeks"]), clean["lab_no"], user["id"],
                       domain.canonical([user["id"]]), pub["id"], domain.canonical(work), at)
    audit(c, user["id"], "content_create", "content_doc", f"#{did} · {clean['kind']} · course #{cid}")
    return view(c, user, did)


def set_meta(c, user, did: int, body) -> dict:
    """The title page (SA-C08): authors are the course's teachers, chosen by its head; reviewers are a title-page field
    (a name, a degree, a workplace; never an e-mail or a phone)."""
    ctx = reach(c, user, did)
    _editor(ctx)
    meta = domain.meta_input(body, ai.HIDDEN)
    teachers = {t["id"] for t in repo.course_teachers(c, ctx["course"]["id"])}
    if any(a not in teachers for a in meta["authors"]):
        raise domain.Refused(E("Müəlliflər fənnin müəllimlərindən seçilir"), "authors")
    if not meta["authors"]:
        raise domain.Refused(E("Ən azı bir müəllif seçin"), "authors")
    if meta["authors"] != J(ctx["doc"]["authors"], []) and not ctx["head"]:
        raise HTTPError(403, "Müəllif siyahısını fənnin rəhbər müəllimi seçir", code="not_head")
    _limit("content_save", user)
    ctx = _locked(c, user, did)
    if meta["authors"] != J(ctx["doc"]["authors"], []) and not ctx["head"]:
        raise HTTPError(403, "Müəllif siyahısını fənnin rəhbər müəllimi seçir", code="not_head")
    repo.write_meta(c, did, meta, domain.canonical(meta["authors"]), domain.canonical(meta["reviewers"]))
    audit(c, user["id"], "content_meta", "content_doc", f"#{did}")
    return view(c, user, did)


def delete(c, user, did: int) -> dict:
    """Only a document never submitted (its versions are all saved ones); a submitted one is a record (409)."""
    ctx = reach(c, user, did)
    _editor(ctx)
    if repo.submitted_ever(c, did):
        raise HTTPError(409, "Təqdim olunmuş sənəd silinmir", code="submitted")
    ctx = _locked(c, user, did)
    if repo.submitted_ever(c, did):
        raise HTTPError(409, "Təqdim olunmuş sənəd silinmir", code="submitted")
    repo.delete_doc(c, did)
    audit(c, user["id"], "content_delete", "content_doc", f"#{did} · course #{ctx['course']['id']}")
    return {"deleted": True}


# ---------------------------------------------------------------- the working copy and versions (C-05)
def _check_figures(c, user, did: int, work: dict):
    """SA-C15: a figure block names a content file the caller uploaded or the document already holds (else the 400 of
    a missing file); SA-C20: at most FIGURES_MAX of them."""
    ids = domain.figure_ids(work)
    held = repo.figure_files(c, did)
    new = [f for f in ids if f not in held]
    if new and set(new) - repo.usable_files(c, did, user["id"], new):
        raise domain.Refused(E("Şəkil faylı tapılmadı"), "sections")
    if len(ids) > domain.FIGURES_MAX:
        raise HTTPError(409, E("Sənəddə ən çox {n} şəkil ola bilər", n=domain.FIGURES_MAX), code="figures")
    return new


def _version(c, d: dict, data: dict, reason: str, uid: int, at: str) -> int | None:
    """A version of ``data`` with the document's title page, unless the newest version holds exactly these (SA-C36)."""
    meta = _meta(d)
    dig = domain.digest(data, meta)
    last = repo.newest(c, d["id"])
    if last and last["digest"] == dig:
        return None
    return repo.add_version(c, d["id"], reason, domain.canonical(data), domain.canonical(meta), d["llm"], d["assisted"], dig, uid, at)


def _write(c, user, ctx: dict, rev: int, work: dict, new_files: list[int] | None = None) -> dict:
    """The working copy over ``rev`` (an older one writes nothing: 409), its figures bound, and every AUTO_EVERY a version."""
    did, at = ctx["doc"]["id"], iso(now())
    if not repo.write_work(c, did, rev, domain.canonical(work), user["id"], at):
        raise HTTPError(409, "Sənədi başqası dəyişib: yenidən yükləyin", code="stale")
    if new_files:
        repo.bind_figures(c, did, new_files, user["id"], at)
    third = [b["file_id"] for b in domain.blocks_of(work).values() if b["type"] == "figure" and b["rights"] == "third" and b["permission"]]
    if third:
        repo.confirm_figures(c, did, third, user["id"], at)
    last = repo.newest(c, did)
    vid = None
    if last is None or now() - datetime.fromisoformat(last["created_at"]) >= AUTO_EVERY:
        vid = _version(c, ctx["doc"], work, "auto", user["id"], at)
        if vid:
            repo.prune_auto(c, did, AUTO_KEEP)
    return {"rev": rev + 1, "work_at": at, "sections": work["sections"], "version_id": vid}


def _rev(body) -> int:
    rev = body.integer("rev", None, lo=0)
    if rev is None:
        raise domain.Refused(E("Yanlış dəyər: {field}", field="rev"), "rev")
    return rev


def _stale(ctx: dict, rev: int):
    if ctx["doc"]["rev"] != rev:
        raise HTTPError(409, "Sənədi başqası dəyişib: yenidən yükləyin", code="stale")


def save(c, user, did: int, body) -> dict:
    """Autosave (D-21): the client's sections merged with the stored copy outside the write lock (SA-C34), then written
    only over the revision it edited."""
    ctx = reach(c, user, did, work=True)
    _editor(ctx)
    rev = _rev(body)
    work = domain.merge(body.get("sections"), J(ctx["doc"]["work"], {"sections": []}), ai.HIDDEN, ai.LATEX_OK)
    new_files = _check_figures(c, user, did, work)
    _stale(ctx, rev)
    _limit("content_save", user)
    ctx = _locked(c, user, did)
    return _write(c, user, ctx, rev, work, _check_figures(c, user, did, work) if new_files else None)   # again under the lock: content.clean


def confirm(c, user, did: int, bid: str, body) -> dict:
    """«Təsdiq edirəm» (D-11, SA-C13): the teacher read a marked block and keeps it as it is; who and when go to the audit."""
    ctx = reach(c, user, did, work=True)
    _editor(ctx)
    rev = _rev(body)
    work = domain.confirm(J(ctx["doc"]["work"], {"sections": []}), bid)
    if work is None:
        raise _gone()
    _stale(ctx, rev)
    _limit("content_save", user)
    ctx = _locked(c, user, did)
    out = _write(c, user, ctx, rev, work)
    audit(c, user["id"], "content_confirm", "content_doc", f"#{did} · {bid}")
    return out


def save_version(c, user, did: int) -> tuple[dict, bool]:
    """«Versiya saxla»: the working copy as a version (at most MANUAL_MAX by hand); the same text twice makes none."""
    ctx = reach(c, user, did, work=True)
    _editor(ctx)
    if repo.count_versions(c, did, "manual") >= MANUAL_MAX:
        raise HTTPError(409, E("Əl ilə saxlanan versiyaların həddi ({n}) dolub", n=MANUAL_MAX), code="versions")
    _limit("content_save", user)
    ctx = _locked(c, user, did, work=True)
    if repo.count_versions(c, did, "manual") >= MANUAL_MAX:
        raise HTTPError(409, E("Əl ilə saxlanan versiyaların həddi ({n}) dolub", n=MANUAL_MAX), code="versions")
    vid = _version(c, ctx["doc"], J(ctx["doc"]["work"], {"sections": []}), "manual", user["id"], iso(now()))
    newest = repo.newest(c, did)
    return {"version": _versions_out(c, [newest])[0] if newest else None, "created": vid is not None}, vid is not None


def _readable_version(c, ctx: dict, vid: int) -> dict:
    v = repo.version(c, ctx["doc"]["id"], vid)
    if v is None or (ctx["role"] == "dept_head" and v["status"] not in repo.REVIEWED_STATUSES):
        raise _gone()
    return v


def version(c, user, did: int, vid: int) -> dict:
    ctx = reach(c, user, did)
    v = _readable_version(c, ctx, vid)
    out = _versions_out(c, [v])[0] | {"data": J(v["data"], {"sections": []}), "meta": J(v["meta"], {}), "llm": bool(v["llm"]),
                                      "assisted": bool(v["assisted"]), "digest": v["digest"]}
    if ctx["role"] == "teacher":
        out["note"] = v["note"]
    return out


def compare(c, user, did: int, a: int, b: int | None) -> dict:
    """Two versions (``b`` None: the working copy, a teacher's only), section by section and block by block."""
    ctx = reach(c, user, did, work=b is None)
    old = J(_readable_version(c, ctx, a)["data"], {"sections": []})
    if b is None:
        if ctx["role"] != "teacher":
            raise _gone()
        new = J(ctx["doc"]["work"], {"sections": []})
    else:
        new = J(_readable_version(c, ctx, b)["data"], {"sections": []})
    return {"a": a, "b": b, "sections": domain.diff(old, new)}


def restore(c, user, did: int, vid: int, body) -> dict:
    """«Bu versiyaya qayıt»: the working copy kept as a version first (reason restore), then the version's text becomes
    the working copy."""
    ctx = reach(c, user, did, work=True)
    _editor(ctx)
    v = _readable_version(c, ctx, vid)
    rev = _rev(body)
    _stale(ctx, rev)
    _limit("content_save", user)
    ctx = _locked(c, user, did, work=True)
    at = iso(now())
    _version(c, ctx["doc"], J(ctx["doc"]["work"], {"sections": []}), "restore", user["id"], at)
    out = _write(c, user, ctx, rev, J(v["data"], {"sections": []}))
    audit(c, user["id"], "content_restore", "content_doc", f"#{did} · v{v['version']}")
    return out


# ---------------------------------------------------------------- figures (C-06)
def upload_admit(c, user, name: str, length: int) -> dict:
    """Before a byte of a figure is read (SA-C20): the administrator's upload switch, the name's type (PNG or JPG), the
    limits and free disk space."""
    if not classwork.uploads_on(c):
        raise HTTPError(503, "Fayl yükləmə müvəqqəti dayandırılıb. Bir az sonra yenidən cəhd edin.")
    kind, problem = classwork.check_name(name)
    if problem:
        raise HTTPError(400, problem)
    if kind not in FIGURE_KINDS:
        raise HTTPError(400, "Şəkil PNG və ya JPG olmalıdır")
    if not length:
        raise HTTPError(400, "Fayl boşdur")
    _limit("upload", user)
    if not LIMITS["content_upload_mb"].hit(f"u{user['id']}", cost=max(1, -(-length // 2 ** 20))):
        raise HTTPError(429, "Bu gün üçün fayl yükləmə həddinə çatdınız. Sabah yenidən cəhd edin.")
    if not classwork.disk_ok():
        raise HTTPError(503, "Serverdə yer azdır: fayl qəbul olunmur. Bir az sonra yenidən cəhd edin.")
    return {"name": name, "kind": kind}


BAD_IMAGE = {"broken": S_("Şəkil faylı oxunmur və ya zədəlidir"), "animated": S_("Animasiyalı PNG qəbul olunmur"),
             "too_large": S_("Şəklin ölçüsü çox böyükdür (hər tərəf ən çox 6000 piksel, sahə ən çox 24 meqapiksel)")}


def inspect_upload(path, up: dict, length: int) -> dict:
    """The spooled figure: classwork's name and content checks, then its metadata cut (F11, SA-C18) and the cleaned
    bytes written back with their own SHA-256 and size (SA-C17: the stored name is the hash of what is stored)."""
    with open(path, "rb") as fp:
        kind, problem = classwork.check_file(fp, up["name"], length)
    if problem:
        raise HTTPError(400, problem)
    try:
        data = images.clean(kind, path.read_bytes())
    except images.Bad as ex:
        raise HTTPError(400, BAD_IMAGE[ex.code]) from None
    path.write_bytes(data)
    return {"kind": kind, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def keep_upload(c, user, up: dict) -> dict:
    out = classwork.keep_upload(c, user, up, purpose="content")
    audit(c, user["id"], "content_upload", "file", f"#{out['id']} · {out['size']} B")
    return out


def file_for(c, user, fid: int) -> dict:
    """SA-C16: reading a figure is reading a version that holds it. Its uploader; a teacher of a course whose document
    holds it; a department head covering such a course when a submitted or later version holds it; a student enrolled
    in such a course when its published version holds it. 404 otherwise."""
    f = repo.content_file(c, fid)
    if f is None:
        raise _gone()
    if f["owner_id"] == user["id"]:
        return f
    for d in repo.figure_docs(c, fid):
        cid = d["course_id"]
        if user["role"] == "teacher" and learning.may_teach(c, user, cid):
            return f
        if user["role"] == "dept_head" and syllabus.covers(c, user, cid) and repo.reviewed_holds(c, d["id"], fid):
            return f
        if user["role"] == "student" and learning.enrolled(c, user, cid) and repo.published_holds(c, d["id"], fid):
            return f
    raise _gone()


def file_bytes(f: dict) -> tuple[bytes, str]:
    try:
        data = (store.UPLOADS / f["path"]).read_bytes()
    except OSError:
        raise _gone() from None
    mime = images.mime(data)
    if mime is None:
        raise _gone()
    return data, mime


def clean(c) -> str:
    """Hourly (content.clean): figures no document holds within a day of their upload, and their bytes when no other row
    names them and nothing wrote them in the last day, under the write lock keep_upload also takes (SA-C20)."""
    before = iso(now() - ORPHAN_AFTER)
    old = time.time() - ORPHAN_AFTER.total_seconds()
    n = blobs = 0
    repo.lock(c)
    for f in repo.orphan_files(c, before, 500):
        repo.drop_file(c, f["id"])
        n += 1
        p = store.UPLOADS / f["path"]
        if not repo.path_used(c, f["path"]) and p.is_file() and p.stat().st_mtime < old:
            os.unlink(p)
            blobs += 1
    c.commit()
    return f"files {n} · blobs {blobs}"


jobs.periodic("content.clean", timedelta(hours=1), clean)
