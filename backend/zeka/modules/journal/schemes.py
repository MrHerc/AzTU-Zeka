"""Grading schemes (Task 49, I-15; V5, N1).

The university's grading and attendance rules a term is computed by are frozen in ``grading_snapshots`` (course 0) when
the term's first score is published, and a course's whole effective scheme (its syllabus's components and exam over the
term's rules, and its attendance limit) when the course's own first score is. A final grade is always computed from
them: a later change of the settings never moves a term that has scores, and a syllabus published again over scores goes
through ``service.rescheme`` (refused once a statement of the course is closed).

A change of the grading or attendance settings is a proposal (the whole section: a partial value is refused, V5) that a
university-wide academic office other than its author approves, with the second factor's code (SA-24); it takes effect
from a term without published scores and never reaches a closed one.
"""
from __future__ import annotations

import hashlib
import json

from ...core import ledger, tenant
from ...core.i18n import E, Lit, T3
from ...legacy.store import J, audit, iso, notify, now
from ..integrity import service as integrity
from . import repo

SECTIONS = ("grading", "attendance")
PAGE = 50


def _text(v: dict) -> str:
    return json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def term_rules(c, term_id: int | None) -> dict:
    """Every tenant section, the grading and attendance rules being the term's frozen ones once it has them."""
    live = tenant.load(c)
    snap = repo.snapshot(c, term_id, 0) if term_id else None
    return {**live, **json.loads(snap["scheme"])} if snap else live


def course_snapshot(c, co: dict) -> dict | None:
    """The course's frozen scheme {"grading", "attendance_limit"}, or None before its first published score."""
    snap = repo.snapshot(c, co["term_id"], co["id"]) if co.get("term_id") else None
    return json.loads(snap["scheme"]) if snap else None


def live_grading(c, co: dict) -> dict:
    """The scheme the course would be marked by now: its published syllabus's components and exam over its term's rules."""
    grading = term_rules(c, co.get("term_id"))["grading"]
    own = J(co.get("grading"), None) if co.get("grading") else None
    return {**grading, **own} if isinstance(own, dict) else grading


def _course_scheme(c, co: dict) -> dict:
    return {"grading": live_grading(c, co), "attendance_limit": co.get("attendance_limit")}


def _take(c, term_id: int, course_id: int, scheme: dict, by: int | None) -> dict | None:
    """Insert a snapshot unless one exists; the ledger event of a new one."""
    text = _text(scheme)
    if not repo.add_snapshot(c, term_id, course_id, text, hashlib.sha256(text.encode()).hexdigest(), iso(now()), by):
        return None
    return {"kind": "scheme", "course_id": course_id or None, "component": "snapshot", "ref": f"term#{term_id}",
            "new": ledger.canonical({"sha256": hashlib.sha256(text.encode()).hexdigest()})}


def ensure(c, co: dict, by: int | None = None) -> None:
    """Freeze the course's term rules and its own scheme if they are not yet (a first published score, a closing)."""
    if not co.get("term_id"):
        return
    from . import service                                     # here: the service reads this module
    rules = term_rules(c, co["term_id"])
    events = [e for e in (_take(c, co["term_id"], 0, {k: rules[k] for k in SECTIONS}, by),
                          _take(c, co["term_id"], co["id"], _course_scheme(c, co), by)) if e]
    service._events(c, events)


def replace_course(c, co: dict) -> None:
    """A course's frozen scheme follows its syllabus published again (``service.rescheme`` checked that no statement is
    closed): the old and new value go to the grade ledger."""
    old = repo.snapshot(c, co["term_id"], co["id"]) if co.get("term_id") else None
    if not old:
        return
    text = _text(_course_scheme(c, co))
    if text == old["scheme"]:
        return
    from . import service
    sha = hashlib.sha256(text.encode()).hexdigest()
    repo.replace_snapshot(c, co["term_id"], co["id"], text, sha, iso(now()), None)
    service._events(c, [{"kind": "scheme", "course_id": co["id"], "component": "course", "ref": f"term#{co['term_id']}",
                         "old": ledger.canonical({"sha256": old["sha256"]}), "new": ledger.canonical({"sha256": sha})}])


# ---------------------------------------------------------------- proposals
def _first_open_term(c) -> dict | None:
    today = now().date().isoformat()
    return next((t for t in repo.terms(c) if not t["closed_at"] and not t["published"] and t["teaching_end"] >= today), None)


def propose(c, user, section: str, value: dict, effective_term_id) -> tuple[str, object]:
    """('ok', proposal) | ('invalid', reason) | ('conflict', reason): the settings' grading or attendance section as a
    proposal (I-15); a value that is not the whole section is refused (V5)."""
    problem = tenant.problem(section, value)
    if problem:
        return "invalid", problem
    if effective_term_id is None:
        term = _first_open_term(c)
    elif isinstance(effective_term_id, int) and not isinstance(effective_term_id, bool):
        term = repo.term(c, effective_term_id)
    else:
        return "invalid", E("Semestri seçin")
    if not term:
        return "conflict", E("Dəyişikliyin qüvvəyə minəcəyi semestr yoxdur: hələ balı dərc olunmamış açıq semestr lazımdır")
    if term.get("closed_at") or repo.term_published(c, term["id"]):
        return "conflict", E("Bu semestrdə artıq dərc olunmuş bal var və ya o bağlanıb: dəyişiklik yalnız növbəti semestrə aid ola bilər")
    pid = repo.add_proposal(c, {"section": section, "value": _text({**tenant.DEFAULTS[section], **value}), "effective_term_id": term["id"],
                                "proposed_by": user["id"], "proposed_at": iso(now())})
    audit(c, user["id"], "scheme_proposed", "settings", f"{section} · #{pid} · {term['code']}")
    office = [u for u in repo.university_offices(c) if u != user["id"]]
    if office:
        notify(c, office, "scheme", T3("Qiymətləndirmə ayarının dəyişməsi təklif olunub: {term}", term=Lit(term["name"])), "", "/academic/records")
    return "ok", view(c, pid)


def view(c, pid: int) -> dict | None:
    p = repo.proposal(c, pid)
    if not p:
        return None
    return {**{k: p[k] for k in ("id", "section", "effective_term_id", "term_name", "status", "proposed_by", "proposed_by_name", "proposed_at",
                                 "decided_by", "decided_at", "note")}, "value": json.loads(p["value"])}


def listing(c, page: int) -> dict:
    items, total = repo.proposals(c, PAGE, (page - 1) * PAGE)
    for x in items:
        x["value"] = json.loads(x["value"])
    return {"items": items, "total": total, "page": page, "pages": max(1, -(-total // PAGE))}


def approve(c, user, pid: int) -> tuple[str, object]:
    """A university-wide academic office other than the author approves; the code was checked by the route (SA-24). The
    terms the change must not reach are frozen first with the rules they have now: every term with a published score
    and every term before the effective one."""
    repo.begin(c)
    p = repo.proposal(c, pid)
    if not p or not repo.university_office(c, user["id"]):
        return "missing", None
    if p["status"] != "pending":
        return "conflict", E("Bu təklif artıq həll olunub")
    if p["proposed_by"] == user["id"]:
        return "forbidden", E("Öz təklifinizi təsdiqləyə bilməzsiniz: bunu başqa əməkdaş edir")
    term = repo.term(c, p["effective_term_id"])
    if not term or term.get("closed_at") or repo.term_published(c, term["id"]):
        return "conflict", E("Bu semestrdə artıq dərc olunmuş bal var və ya o bağlanıb: dəyişiklik yalnız növbəti semestrə aid ola bilər")
    from . import service
    from ..tenant import service as settings                   # the settings module saves its own section
    old = tenant.load(c)
    events = []
    for t in repo.terms(c):
        if not t["snapped"] and t["id"] != term["id"] and (t["published"] or t["closed_at"] or t["teaching_start"] < term["teaching_start"]):
            e = _take(c, t["id"], 0, {k: old[k] for k in SECTIONS}, user["id"])
            if e:
                events.append(e)
    value = json.loads(p["value"])
    settings.save(c, user, p["section"], value)
    events.append({"kind": "scheme", "component": p["section"], "ref": f"proposal#{pid}", "old": _text(old[p["section"]]), "new": _text(value)})
    service._events(c, events)
    if not repo.decide_proposal(c, pid, "approved", user["id"], iso(now()), None):
        return "conflict", E("Bu təklif artıq həll olunub")
    integrity.alert(c, "scheme_change", "high", actor_id=user["id"], detail=f"{p['section']} · {term['code']}")
    audit(c, user["id"], "scheme_approved", "settings", f"{p['section']} · #{pid} · {term['code']}")
    notify(c, [p["proposed_by"]], "scheme", T3("Qiymətləndirmə ayarının dəyişməsi təsdiqləndi: {term}", term=Lit(term["name"])), "",
           "/admin/settings")
    return "ok", view(c, pid)


def reject(c, user, pid: int, body) -> tuple[str, object]:
    repo.begin(c)
    p = repo.proposal(c, pid)
    if not p or not repo.university_office(c, user["id"]):
        return "missing", None
    note = " ".join(str(body.get("note") or "").split())[:500]
    if len(note) < 3:
        return "invalid", E("Rədd etmənin səbəbini yazın")
    if not repo.decide_proposal(c, pid, "rejected", user["id"], iso(now()), note):
        return "conflict", E("Bu təklif artıq həll olunub")
    audit(c, user["id"], "scheme_rejected", "settings", f"{p['section']} · #{pid} · {note}")
    notify(c, [p["proposed_by"]], "scheme", T3("Qiymətləndirmə ayarının dəyişməsi rədd edildi"), Lit(note), "/admin/settings")
    return "ok", view(c, pid)
