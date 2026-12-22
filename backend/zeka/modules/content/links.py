"""A published teaching document linked to the class (Task 53, batch C: C-26, C-27; D-39, D-40, F14, F21).

- A lab work becomes an assignment (SA-C39): a new **draft** assignment of the caller's own students
  (``classwork.service.create``, its own rules: the teacher's units, the scheme's component, the maximum, the due time)
  or the rubric of an existing one the caller may edit and nobody has a score on (``classwork.service.edit``: after a
  score it answers 409). The rubric is the lab work's assessment block, its points scaled to the assignment's maximum
  (the top levels add up to it exactly). Only the document's live version, and only an assignment of the same course.
  A link is answered only where the assignment is readable (classwork's audience; else 404) and the document is live; a
  retraction keeps the assignment and drops the link from the answer (F21).
- Control questions go to the Test studio as drafts (SA-C40): ``legacy/questions.add_generated`` over the passages the
  live version cites that are still in the course's source set (SA-C29), within the studio's own limit (``LIMITS["ai"]``)
  and at most 20 a call; the teacher approves them in the studio.
"""
from __future__ import annotations

from ...core.i18n import E, S_
from ...core.web import HTTPError
from ...legacy import engine, questions
from ...legacy.store import J, audit, iso, now
from ..classwork import service as classwork
from ..qa import service as qa
from . import domain, repo, service

QUESTIONS_MAX = 20
TYPES = ("mcq", "tf", "numeric")
BODY = "Laboratoriya işinin məqsədi, gedişi, təhlükəsizlik qaydaları və hesabata tələblər tədris sənədindədir: «{title}»."


def _live(c, ctx: dict) -> dict:
    v = repo.live(c, ctx["doc"]["id"])
    if v is None:
        raise HTTPError(409, "Sənəd dərc olunmayıb: bağlantı yalnız dərc olunmuş sənədə qurulur", code="not_published")
    return v


def _rubric(data: dict) -> dict | None:
    """The lab work's assessment rubric: the first rubric block of its assessment section."""
    return next((b for s in data.get("sections", []) if s.get("key") == "assessment" for b in s["blocks"] if b["type"] == "rubric"), None)


def _classwork(status: str, value, missing: str):
    """classwork's answer as this module's refusal (its own rules decide)."""
    if status == "missing":
        raise HTTPError(409, missing, code="no_students")
    if status == "forbidden":
        raise HTTPError(403, value)
    if status == "conflict":
        raise HTTPError(409, value, code="graded")
    if status != "ok":
        raise domain.Refused(value, "assignment")
    return value


def assignment(c, user, did: int, body) -> dict:
    """POST /{id}/assignment: ``{due_at, component, max_score}`` for a new draft assignment, or ``{assignment_id}`` for
    an existing one; the scaled rubric is in the answer, so the page shows the points that changed."""
    ctx = service.reach(c, user, did)
    aid = body.integer("assignment_id", None, lo=1)
    if ctx["doc"]["kind"] != "lab_work":
        raise HTTPError(409, "Tapşırığa yalnız laboratoriya işi bağlanır", code="not_lab")
    repo.lock(c)                                 # the live version, the assignment and its scores stay what is read here
    ctx = service.reach(c, user, did)
    live = _live(c, ctx)
    data, meta = J(live["data"], {"sections": []}), J(live["meta"], {})
    rubric = _rubric(data)
    if rubric is None:
        raise HTTPError(409, "Laboratoriya işinin qiymətləndirmə bölməsində rubrika yoxdur", code="no_rubric")
    cid = ctx["course"]["id"]
    if aid is not None:
        a = classwork.reached(c, user, aid)
        if a is None or a["course_id"] != cid:
            raise service._gone()
        if a["ever_graded"]:                     # D-39: only an assignment nobody has a score on takes the lab's rubric
            raise HTTPError(409, "Bu tapşırıqda artıq bal var: rubrikası dəyişmir", code="graded")
        maximum = a["max_score"]
    else:
        maximum = body.get("max_score")
        if isinstance(maximum, bool) or not isinstance(maximum, (int, float)) or not 0.5 <= maximum <= 1000:
            raise domain.Refused(E("Dəyər {lo} ilə {hi} arasında olmalıdır", lo="0,5", hi="1000"), "max_score")
    scaled = domain.scaled_rubric(rubric, float(maximum))
    if problem := classwork.rubric_problem(scaled, float(maximum)):
        raise domain.Refused(problem, "rubric")
    gate = lambda: service._limit("content_step", user, conn=c)       # noqa: E731 (classwork counts it for a valid assignment only)
    if aid is not None:
        gate()
        out = _classwork(*classwork.edit(c, user, aid, {"rubric": scaled}), missing=service.GONE)
    else:
        weeks = meta.get("weeks") or []
        payload = {"title": meta.get("title") or ctx["doc"]["title"], "body": BODY.format(title=meta.get("title") or ctx["doc"]["title"]),
                   "due_at": body.get("due_at"), "max_score": maximum, "component": body.get("component"), "late_rule": "mark",
                   "rubric": scaled, "draft": True, **({"week": weeks[0]} if weeks else {})}
        out = _classwork(*classwork.create(c, user, cid, payload, gate=gate),
                         missing=S_("Bu fəndə sizin dərs dediyiniz tələbə yoxdur: tapşırığı həmin tələbələrə dərs deyən müəllim yaradır"))
    repo.add_link(c, did, live["id"], "assignment", out["id"], user["id"], iso(now()))
    audit(c, user["id"], "content_link", "content_doc", f"#{did} · v{live['version']} → assignment #{out['id']}")
    return {"assignment": out, "rubric": scaled, "scaled": abs(float(maximum) - rubric["max_score"]) > 0.005, "doc_id": did}


def assignment_doc(c, user, aid: int) -> dict:
    """GET /assignment/{aid}: the live lab work linked to an assignment the caller reads (its audience, classwork's rule);
    ``doc_id`` None when none is (never linked, another course's, retracted: F21). An assignment the caller does not read
    (another course's, a student outside the audience, a draft for a student) is the 404 of a missing one (SA-C39). An
    assignment page asks on every view, so an unlinked one answers 200, not a 404 the browser would log."""
    a = classwork.reached(c, user, aid)
    if a is None:
        raise service._gone()
    did = repo.doc_of_assignment(c, aid)
    d = repo.doc_head(c, did) if did else None
    live = repo.live_head(c, did) if did and d and d["course_id"] == a["course_id"] else None
    if d is None or live is None:
        return {"doc_id": None}
    meta = J(live["meta"], {})
    return {"doc_id": did, "title": meta.get("title") or d["title"], "kind": d["kind"], "version": live["version"], "url": f"/teaching-doc/{did}"}


def send_questions(c, user, did: int, body) -> dict:
    """POST /{id}/questions: ``{count?, types?}``; draft questions of the passages the live version cites (each one's
    ``chunk_id`` is one of them), 422 when they give none."""
    ctx = service.reach(c, user, did)
    count = body.integer("count", 6, lo=1)
    if count > QUESTIONS_MAX:
        raise domain.Refused(E("Bir dəfəyə ən çox {n} sual", n=QUESTIONS_MAX), "count")
    raw = body.get("types")
    if raw is not None and (not isinstance(raw, list) or not raw or any(t not in TYPES for t in raw)):
        raise domain.Refused(E("Yanlış dəyər: {field}", field="types"), "types")
    types = list(dict.fromkeys(raw or TYPES))
    live = _live(c, ctx)
    cid = ctx["course"]["id"]
    chunks = [h for i in domain.cited_chunks(J(live["data"], {"sections": []})) if (h := repo.source_chunk(c, cid, i, qa.FAQ_FILE))]
    if not chunks:
        raise HTTPError(422, "Sənədin istinad etdiyi material hissələri fənnin materiallarında artıq yoxdur", code="no_sources")
    service._limit("ai", user)
    glossary = [g for h in repo.source_chunks(c, cid, qa.FAQ_FILE) for g in engine.glossary(h["text"])]
    repo.lock(c)
    if _live(c, service.reach(c, user, did))["id"] != live["id"]:            # retracted or published again meanwhile
        raise HTTPError(409, "Sənədin vəziyyəti artıq dəyişib: səhifəni yeniləyin", code="stale")
    made = questions.add_generated(c, user, ctx["course"], [{"id": h["id"], "heading": h["heading"] or "", "text": h["text"]} for h in chunks],
                                   glossary, count, types)
    at = iso(now())
    for q in made:
        repo.add_link(c, did, live["id"], "questions", q["id"], user["id"], at)
    audit(c, user["id"], "content_questions", "content_doc", f"#{did} · v{live['version']} · {len(made)} sual")
    return {"questions": [{k: q[k] for k in ("id", "qtype", "text", "status", "origin", "chunk_id")} for q in made],
            "studio": f"/teacher/studio?course={cid}"}
