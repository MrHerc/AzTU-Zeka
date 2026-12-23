"""The structured syllabus (tasks/todo.md, Task 23): read, a first draft, a new version on every save; a copy of another
course's published syllabus; the approval queue and a term's overview."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import secrets
import sqlite3
from datetime import date, timedelta

from ...core import ledger
from ...core.i18n import E, S, S_, T3, Lit, tr
from ...legacy.store import J, audit, iso, notify, now, set_setting, setting
from ..integration.domain import csv_cell, norm
from . import domain, repo


SCOPED = ("dept_head", "office", "academic_office")      # roles that read and decide within their scope (SA-3)
VERSIONS_SHOWN = 50                                        # the newest versions a state lists (SA-14)


def covers(c, user, cid: int) -> bool:
    """The session's role covers the course: its scope as the timetable builder reads it (a grant of the course's faculty,
    department or the course; an academic office's grant without one: the whole university, a department head's or dean's
    office's: nothing, Task 49). One rule for reading a syllabus, deciding a step and «Cədvəlim», the same for a
    department head, the dean's office and the academic office (S5, SA-3)."""
    sc = repo.course_scope(c, cid)
    if not sc:
        return False
    from ..timetable import builder                    # here: the builder imports modules that load after this one
    return builder.covers(builder.scope_of(c, user), sc)


def may_read(c, user, cid: int) -> bool:
    """Every version of a course's syllabus: its teachers (the head and its units' teachers), a department head, dean's
    office or academic office whose scope covers it, leadership and the administrator. Outside the scope a published
    syllabus is still readable (``published_for``); a draft is not (SA-3)."""
    if user["role"] in ("leader", "admin") or repo.teaches(c, user["id"], cid):
        return True
    return user["role"] in SCOPED and covers(c, user, cid)


def may_write(user, co: dict) -> bool:
    """The syllabus is the course head's: one author per course, the department head approves it (Task 25)."""
    return user["role"] == "teacher" and co["teacher_id"] == user["id"]


def _rules(c, co: dict) -> dict:
    """The university's rules a course's syllabus is checked and published by: its term's frozen grading and attendance
    rules once the term has a published score (Task 49, I-15: a later change reaches only a term without one), the
    settings as they are until then. The gate and the editor read the same rules (C2)."""
    from ..journal import service as journal     # here: journal imports the legacy layer this module is loaded from
    return journal.term_rules(c, co)


def _prereq(c, co: dict) -> list:
    """The course's prerequisite field (Task 17) as the syllabus's first list: a part that names a registry course
    exactly, by its code or its name, becomes that course; the rest stays text."""
    texts = [p.strip() for p in str(co.get("prereq") or "").split(",") if p.strip() and p.strip() != "—"]
    found = repo.registry_match(c, texts)
    for t in texts:      # "Fizika I" names "Fizika I: Mexanika" when exactly one registry course's name extends it
        if t not in found:
            hits = [r for r in repo.registry_search(c, [t], co["code"], 3) if re.match(re.escape(t) + r"(\s*[:(—–-]|$)", r["name"])]
            if len(hits) == 1:
                found[t] = hits[0]["code"]
    return [{"code": found[t]} if found.get(t) not in (None, co["code"]) else t for t in texts]


def named(c, data: dict) -> dict:
    """The syllabus with its registry prerequisites named ({code, name}); a code the registry no longer has, no name."""
    codes = domain.prereq_codes(data)
    if not codes:
        return data
    names = repo.registry_names(c, codes)
    return data | {"prerequisites": [x | {"name": names.get(x["code"])} if isinstance(x, dict) else x for x in data["prerequisites"]]}


def _registry_problem(c, co: dict, data: dict) -> dict | None:
    codes = domain.prereq_codes(data)
    if co["code"] in codes:
        return E("Fənn özünün prerekviziti ola bilməz")
    known = repo.registry_names(c, codes) if codes else {}
    missing = [x for x in codes if x not in known]
    return E("Prerekvizit fənn reyestrdə tapılmadı: {code}", code=Lit(missing[0])) if missing else None


def imported(c, cid: int) -> dict[str, float]:
    return domain.workload_from_units(repo.units(c, cid))


def _version(c, v) -> dict | None:
    """A version as the API gives it: its verification code once published (printed on the page, never a secret, SA-6)
    and the protocol of its approval (S14)."""
    return ({"id": v["id"], "version": v["version"], "status": v["status"], "created_at": v["created_at"], "data": named(c, J(v["data"], {})),
             "source": J(v["source"], None), "verify_code": v["verify_code"] if v["status"] == "published" else None,
             "protocol_no": v["protocol_no"], "protocol_date": v["protocol_date"]} if v else None)


def _noted(c, cid: int, checks: dict | None) -> dict | None:
    """The checks with the course's open review notes as a warning (S4): never a block."""
    if checks is not None and (n := repo.open_notes(c, cid)):
        checks["items"].append({"id": "open_notes", "level": domain.CHECK_LEVELS["open_notes"], "where": "notes",
                                "text": E("Açıq şərhlər: {n}", n=n)})
    return checks


def state(c, user, cid: int) -> dict | None:
    co = repo.course(c, cid)
    if not co or not may_read(c, user, cid):
        return None
    row, forma3, rules = repo.latest(c, cid), imported(c, cid), _rules(c, co)
    latest, waits = _version(c, row), repo.waiting(c, cid)
    from . import frameworks                     # here: frameworks imports this module
    return {"checks": _noted(c, cid, domain.checks(latest["data"], frameworks.outcome_items(c, cid), co["credits"], rules, forma3) if latest else None),
            "course": {k: co[k] for k in ("id", "code", "name", "credits")}, "latest": latest,
            "versions": [x | {"source": J(x["source"], None)} for x in repo.versions(c, cid, VERSIONS_SHOWN)],
            "versions_total": repo.version_count(c, cid),
            "published": _version(c, repo.published(c, cid)), "imported": forma3,
            "diff": domain.workload_diff(latest["data"].get("workload", {}), forma3) if latest else [],
            "can_edit": may_write(user, co), "limit_percent": rules["attendance"]["limit_percent"],
            "actions": actions(c, user, co, row), "steps": repo.steps(c, latest["id"]) if latest else [],
            # the version waiting for a decision and this user's steps on it: a newer draft does not hide it (SYL-W2, E2)
            "pending_id": waits["id"] if waits else None, "pending_actions": actions(c, user, co, waits),
            "placeholders": sorted(domain.PLACEHOLDERS)}  # the editor's own check of a week's topic while it is edited (S12)


def writable(c, user, cid: int) -> str:
    """'ok': the course's head writes its syllabus; 'forbidden': a reader who is not (a unit's teacher); 'missing'."""
    co = repo.course(c, cid)
    if not co or not may_read(c, user, cid):
        return "missing"
    return "ok" if may_write(user, co) else "forbidden"


def draft(c, user, cid: int) -> dict | None:
    """A first draft, not saved: from a syllabus saved before Task 23, else from the syllabus assistant."""
    co = repo.course(c, cid)
    if not co or not may_write(user, co):
        return None
    old = repo.legacy(c, cid)
    gen = J(old["data"], None) if old else None
    if not isinstance(gen, dict):
        from ...legacy import r_academy         # the assistant stays as the first fill (Task 23)
        gen = r_academy.build_syllabus(c, co)
    return named(c, domain.initial(gen, _rules(c, co), imported(c, cid), _prereq(c, co)))


def _store(c, user, co: dict, clean: dict, source: dict | None = None) -> tuple[str, object]:
    blob = json.dumps(clean, ensure_ascii=False)
    if len(blob) > 200_000:
        return "invalid", E("Sillabus çox böyükdür")
    return "ok", repo.add_version(c, co["id"], blob, user["id"], iso(now()), json.dumps(source, ensure_ascii=False) if source else None)


def save(c, user, cid: int, body) -> tuple[str, object]:
    """('ok', state) | ('missing', None) | ('forbidden', reason) | ('invalid', (reason, the field's path)) | ('stale', reason)."""
    repo.lock(c)
    co = repo.course(c, cid)
    if not co or not may_read(c, user, cid):
        return "missing", None
    if not may_write(user, co):
        return "forbidden", E("Sillabusu fənnin rəhbər müəllimi yazır")
    base, latest = body.get("base"), repo.latest(c, cid)
    if isinstance(base, int) and not isinstance(base, bool) and (latest["version"] if latest else 0) != base:
        return "stale", E("Bu müddətdə sillabusun yeni versiyası saxlanıb: səhifəni yeniləyin")
    clean, problem, where = domain.validate_where(body.get("data"), _rules(c, co))
    if not problem and (problem := _registry_problem(c, co, clean)):
        where = "prerequisites"
    if problem:
        return "invalid", (problem, where)
    status, value = _store(c, user, co, clean)
    if status != "ok":
        return status, (value, None)
    repo.unmap_gone(c, cid, [o["id"] for o in clean["outcomes"]])
    audit(c, user["id"], "syllabus_saved", "course", f"{co['code']} · v{(latest['version'] if latest else 0) + 1}")
    return "ok", state(c, user, cid)


def version(c, user, cid: int, vid: int) -> dict | None:
    """A version with its outcome map (a submitted one's own, frozen at submission; a draft's the course's current one)
    and the approver's warnings (``domain.checks``)."""
    v = repo.version(c, cid, vid) if may_read(c, user, cid) else None
    if not v:
        return None
    from . import frameworks
    out, co = _version(c, v) or {}, repo.course(c, cid)
    tags = frameworks.outcome_items(c, cid, [o["id"] for o in out["data"].get("outcomes", [])], v["tags"])
    return out | {"tags": tags, "steps": repo.steps(c, vid),
                  "checks": _noted(c, cid, domain.checks(out["data"], tags, co["credits"], _rules(c, co), imported(c, cid)))}


def print_view(c, user, cid: int, vid: int | None) -> tuple[str, object]:
    """('ok', what the printed syllabus shows) | ('missing', reason). Within the reader's scope: the asked version
    (``?v=``), else the latest one; out of it, and for a student, the published version only (SA-3). A course with no
    version prints the unsaved first draft for its head teacher only, never for a reader (SA-5: no generator run, no
    invented text under the university's name). ``mark``: what the page says the version is (SA-7); ``verify``: the
    code and the digest's start, only on a published version whose digest holds (SA-4)."""
    co = repo.course(c, cid)
    if not co:
        return "missing", E("Fənn tapılmadı")
    if user["role"] == "student" or not may_read(c, user, cid):
        pub = published_for(c, user, cid)
        v = repo.version(c, cid, pub["id"]) if pub else None
    elif vid:
        if not (v := repo.version(c, cid, vid)):
            return "missing", E("Versiya tapılmadı")
    else:
        v = repo.latest(c, cid)
    teacher = repo.user(c, co["teacher_id"]) if co["teacher_id"] else None
    view = {"course": co, "teacher": teacher["full_name"] if teacher else "", "header": repo.print_header(c, cid), "version": None,
            "steps": {}, "verify": None, "replaced_by": None, "exam_min": _rules(c, co)["grading"]["exam"]["min"]}
    if not v:
        if user["role"] == "student" or not may_write(user, co):
            return "missing", E("Sillabus hələ hazırlanmayıb")
        old = repo.legacy(c, cid)
        gen = J(old["data"], None) if old else None
        if not isinstance(gen, dict):
            from ...legacy import r_academy
            gen = r_academy.build_syllabus(c, co)
        data = named(c, domain.initial(gen, _rules(c, co), imported(c, cid), _prereq(c, co)))
        from . import frameworks
        return "ok", view | {"data": data, "mark": "unsaved", "tags": frameworks.outcome_items(c, cid, [o["id"] for o in data.get("outcomes", [])], None)}
    data = named(c, J(v["data"], {}))
    from . import frameworks                            # the outcomes' framework items: a submitted version's own map (Task 24)
    view |= {"data": data, "version": v, "tags": frameworks.outcome_items(c, cid, [o["id"] for o in data.get("outcomes", [])], v["tags"])}
    for s in repo.steps(c, v["id"]):
        view["steps"].setdefault(s["action"], s)
    if v["status"] == "withdrawn":
        return "ok", view | {"mark": "withdrawn"}
    if v["status"] != "published":
        return "ok", view | {"mark": "draft"}
    newer = repo.newer_published(c, cid, v["version"])
    view["replaced_by"] = newer["version"] if newer else None
    grading = J(co["grading"], None) if not newer else None
    if isinstance(grading, dict) and isinstance(grading.get("exam"), dict):
        view["exam_min"] = grading["exam"].get("min", view["exam_min"])      # what the publication configured
    if not intact(c, co, v):
        return "ok", view | {"mark": "integrity"}
    return "ok", view | {"mark": "replaced" if newer else "current",
                         "verify": {"code": v["verify_code"], "sha": v["digest"][:16]} if v["verify_code"] else None}


# ---------------------------------------------------------------- approval and publication (Task 25)
def actions(c, user, co: dict, v: dict | None) -> list[str]:
    """The steps this user may take on this version now."""
    if not v:
        return []
    current = not repo.newer_decided(c, co["id"], v["version"])
    return _actions(user, co, v, current, user["role"] not in SCOPED or covers(c, user, co["id"]))


def _actions(user, co: dict, v: dict, current: bool, covered: bool) -> list[str]:
    """``current``: no later version of the course was submitted, approved or published (S1); ``covered``: the
    caller's scope covers the course (S5). A withdrawn version has no step; nobody publishes a syllabus they wrote or
    head, and approves one only with the department meeting's protocol (SA-1)."""
    if v["status"] == "withdrawn" or not covered:
        return []
    out = []
    for action in domain.STEPS:
        if domain.step(v["status"], action, user["role"]) is None:
            continue
        if user["role"] == "teacher" and not may_write(user, co):
            continue
        if action != "submit" and not current:
            continue                                     # Checkpoint D, CR-5: an older version never replaces a newer one
        if action == "publish" and user["id"] in (v.get("author_id"), co.get("teacher_id")):
            continue                                     # an approval of one's own needs the meeting's protocol (S14)
        out.append(action)
    return out


def gate(c, co: dict, v) -> dict:
    """The checks of a stored version with today's rules (``domain.checks`` and ``validate``: a rule changed since the
    save is a block, ``rule``): submit, approve and publish stop on a block (C2, K16). Only the stored data and tags are
    read, nothing the request sends (SA-12)."""
    from . import frameworks
    rules, data = _rules(c, co), J(v["data"], {})
    _, problem, where = domain.validate_where(data, rules)
    tags = frameworks.outcome_items(c, co["id"], [o["id"] for o in data.get("outcomes", [])], v["tags"])
    out = domain.checks(data, tags, co["credits"], rules, imported(c, co["id"]))
    if problem:
        out["items"].insert(0, {"id": "rule", "level": domain.CHECK_LEVELS["rule"], "where": where, "text": problem})
        out["blocked"] = True
    return out


def _sha(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _lit3(text: str) -> dict:
    """A person's text in a notification: the same in every language, never looked up in the catalogue (SA-8)."""
    return {"az": text, "en": text, "ru": text}


# ---------------------------------------------------------------- the seal of a publication (SA-4, SA-6)
CODE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"      # Crockford's base32: no I, L, O or U to misread on paper
CODE = re.compile(r"^[0-9A-Z]{12}$")                     # a new code (60 bits) and one 0251 gave (12 hex digits, 48 bits)


def _new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(12))


def digest(c, v) -> str:
    """The SHA-256 of what a publication puts in force, over canonical JSON: the course and the version, its text, its
    frozen tags, the protocol of its approval and the submission's and approval's (action, person, time). Written once
    at publication (0251), recomputed by every print and verification (SA-4). The course is its id: a later change of
    the course's code in the directory is not a change of the syllabus."""
    body = {"course_id": v["course_id"], "version": v["version"], "data": J(v["data"], {}), "tags": J(v["tags"], None),
            "protocol_no": v["protocol_no"], "protocol_date": v["protocol_date"], "steps": repo.sealed_steps(c, v["id"])}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _sealed(c, v) -> dict:
    return {"syllabus_version": v["id"], "digest": v["digest"], "verify_code": v["verify_code"], "published": repo.publish_step(c, v["id"])}


def _sign(c, cid: int, vid: int):
    """After the publish step: the digest, the code and that step under the key the database does not hold."""
    repo.set_seal(c, vid, ledger.sign(_sealed(c, repo.version(c, cid, vid))))


def sign_published(c) -> int:
    """store.seal_registry(): the versions published before 0550, once; one whose digest no longer holds is left out."""
    done = [v for v in repo.published_all(c) if v["digest"] == digest(c, v)]
    for v in done:
        _sign(c, v["course_id"], v["id"])
    return len(done)


def intact(c, co: dict, v) -> bool:
    """A published version's stored digest is what its rows give now, and it is signed (R2). A failure is audited once a day per version
    (``syllabus_integrity``, for the operators): the page then says so, prints no QR and confirms nothing."""
    if v["digest"] and v["digest"] == digest(c, v) and ledger.signed(_sealed(c, v), v["seal"]):
        return True
    day = now().date().isoformat()
    if repo.warn_once(c, v["id"], day):
        audit(c, None, "syllabus_integrity", "course", f"{co['code']} · v{v['version']}")
    return False


def seal_published(c) -> int:
    """store.init(): a version published before 0251 gets its digest once, from its rows as they are, audited."""
    done = 0
    for v in repo.unsealed(c):
        d = digest(c, v)
        repo.seal(c, v["id"], d)
        audit(c, None, "syllabus_sealed", "course", f"#{v['course_id']} · v{v['version']} · sha256 {d}")
        done += 1
    return done


def withdraw_superseded(c) -> int:
    """store.init(): a version submitted or approved before the program and replaced by a later submitted, approved or
    published one waited in a queue where nobody could decide on it (SYL-R3). It is withdrawn once, as that later
    submission does now (S1): the ``withdraw`` step by its author, at its submission; audited. Nothing to do: no write."""
    done = 0
    for n in repo.superseded(c):
        for old in repo.withdraw(c, n["course_id"], n["version"]):
            repo.add_step(c, old, "withdraw", n["by_id"] or 0, "", n["at"])
            done += 1
        audit(c, None, "syllabus_withdrawn_superseded", "course", f"#{n['course_id']} · v{n['version']}")
    return done


def verified(c, code: str) -> dict | None:
    """What the public verification page shows of a published version (C12, SA-6): the course's code and name, the term,
    the version, the day of publication, the digest's start and whether it is in force or replaced; never its text, a
    person or a department. None: no such code. A code of another shape never reaches the database."""
    code = code.strip().upper()
    if not CODE.match(code):
        return None
    v = repo.by_code(c, code)
    if not v:
        return None
    ok = intact(c, {"code": v["code"]}, v)
    newer = repo.newer_published(c, v["course_id"], v["version"])
    return {"code": code, "course_code": v["code"], "course_name": v["name"], "term": v["term"], "version": v["version"],
            "published_at": v["published_at"] or v["decided_at"], "intact": ok, "sha": v["digest"][:16] if ok else None,
            "replaced_by": newer["version"] if newer else None}


def _clean(v) -> str | None:
    """A person's one-line text: control and direction characters become spaces, runs of spaces one; None: not text."""
    if v is None:
        return ""
    if isinstance(v, bool) or not isinstance(v, (str, int, float)):
        return None
    return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", " ", str(v)).split())


def _protocol(body) -> tuple[dict, dict | None]:
    """({protocol_no, protocol_date} or {}, problem): the department meeting's protocol an approval may name (C9, S14),
    both or neither; a date not in the future."""
    no, day = _clean(body.get("protocol_no")), body.get("protocol_date")
    if no is None or not isinstance(day, (str, type(None))):
        return {}, E("Protokolun nömrəsi və tarixi mətn olmalıdır")
    day = (day or "").strip()
    if not no and not day:
        return {}, None
    if not no or not day:
        return {}, E("Protokolun nömrəsini və tarixini birlikdə yazın")
    if len(no) > 40:
        return {}, E("Protokolun nömrəsi ən çox 40 simvoldur")
    try:
        when = date.fromisoformat(day[:10]) if len(day) == 10 else None
    except ValueError:
        when = None
    if when is None:
        return {}, E("Protokolun tarixi düzgün deyil")
    if when > now().date():
        return {}, E("Protokolun tarixi bu gündən sonra ola bilməz")
    return {"protocol_no": no, "protocol_date": when.isoformat()}, None


def act(c, user, cid: int, vid: int, action: str, body) -> tuple[str, object]:
    """('ok', state) | ('missing', None) | ('forbidden'|'invalid'|'blocked'|'stale', reason) | ('gate', checks).
    The write lock is taken first and the status is changed before anything it causes (SA-2): a step that lost a race
    changes nothing. An approval may name the department meeting's protocol, and needs it when the approver wrote or
    heads the syllabus (SA-1: the meeting is the second pair of eyes); a publication writes the version's verification
    code and digest with its status (SA-4)."""
    repo.lock(c)
    co, v = repo.course(c, cid), repo.version(c, cid, vid)
    if not co or not v or not may_read(c, user, cid) or (user["role"] in SCOPED and not covers(c, user, cid)):
        return "missing", None                           # K2: out of scope a step is 404, as reading it is
    if v["status"] == "withdrawn":
        return "stale", E("Bu sillabusun yeni versiyası var")
    new = domain.step(v["status"], action, user["role"])
    if user["role"] == "teacher" and not may_write(user, co):
        return "forbidden", E("Bu addım sizin rolunuza aid deyil")
    if new is None and domain.moved_on(v["status"], action, user["role"]):
        return "stale", E("Bu sillabusun vəziyyəti artıq dəyişib: səhifəni yeniləyin")
    if new is None:
        return "forbidden", E("Bu addım sizin rolunuza aid deyil")
    if action == "submit" and repo.latest(c, cid)["id"] != vid:
        return "invalid", E("Yalnız son versiya təqdim olunur")
    if action != "submit" and repo.newer_decided(c, cid, v["version"]):
        return "stale", E("Bu sillabusun yeni versiyası var")
    seal: dict = {}
    own = user["id"] in (v["author_id"], co["teacher_id"])
    if action == "approve":
        seal, problem = _protocol(body)
        if problem:
            return "invalid", problem
        if own and not seal:
            return "invalid", E("Öz sillabusunuzu yalnız kafedra iclasının protokolu ilə təsdiqləyə bilərsiniz: protokolun nömrəsini və tarixini yazın")
    if action == "publish" and own:
        return "forbidden", E("Öz sillabusunuzu dərc edə bilməzsiniz")
    note = " ".join(str(body.get("note") or "").split())[:1000]
    if action == "return" and len(note) < 3:
        return "invalid", E("Geri qaytarmanın səbəbini yazın")
    if action != "return" and (checks := gate(c, co, v))["blocked"]:
        return "gate", checks
    at, before, data = iso(now()), repo.published(c, cid), J(v["data"], {})
    from ..journal import service as journal     # here: journal imports the legacy layer this module is loaded from
    changed = graded = False
    if action == "publish":
        rules = _rules(c, co)
        grading, limit = domain.course_grading(data, rules["grading"]), data["rules"]["attendance_limit"]
        changed = _rescheme(co, data, rules)
        graded = changed and journal.has_scores(c, cid)
        if graded and body.get("override") is True and len(note) < 3:      # the box is ticked: only the reason is missing (D7)
            return "blocked", E("Xüsusi icazənin səbəbini şərhdə yazın")
        if graded and body.get("override") is not True:
            return "blocked", E("Bu fəndə artıq bal yazılıb: dərc etmək üçün tədris hissəsinin xüsusi icazəsi və səbəbin göstərilməsi lazımdır")
        if graded:                              # MRG-SEC-5 (SA-13, I-19): a new scheme over entered scores moves every final grade
            from ...legacy.common import require_stepup     # here: the common layer reads the modules
            require_stepup(c, user, f"/api/syllabi/{cid}/versions/{vid}/publish")
    kept = "" if action == "publish" else note           # a publication's note is its permission's reason: the audit's only
    if action == "publish":
        seal = {"digest": digest(c, v)}
    if not _set_status(c, v, new, kept, user["id"], at, seal):
        return "stale", E("Bu sillabusun vəziyyəti artıq dəyişib: səhifəni yeniləyin")
    if action == "submit":
        repo.freeze_tags(c, vid, cid)                    # what is approved and published is this map, not a later one
        for old in repo.withdraw(c, cid, v["version"]):  # S1: only the current version is decided on
            repo.add_step(c, old, "withdraw", user["id"], "", at)
    if action == "publish":
        modes, locked = _tutor_after(co, before, data["rules"]["ai_policy"])
        repo.publish_course(c, cid, json.dumps(grading, ensure_ascii=False), limit, json.dumps(modes), locked)
        if changed:
            students = repo.students(c, cid)
            # Task 49 (I-15, N1): the frozen scheme and the final grades follow, or 409 (the whole publication with it)
            # once a statement of the course is closed; a publication that keeps the scheme changes nothing (SA-13)
            journal.rescheme(c, cid)
        if graded:
            audit(c, user["id"], "syllabus_publish_override", "course",
                  f"{co['code']} · v{v['version']} · {note} · grading {_sha(J(co['grading'], None))} → {_sha(grading)} · "
                  f"limit {co['attendance_limit']} → {limit} · students {len(students)}")
    # the publish step keeps the digest, as the version and the audit row do (SA-4: three places to change, not one)
    repo.add_step(c, vid, action, user["id"], f"sha256:{seal['digest']}" if action == "publish" else kept, at)
    if action == "publish":
        _sign(c, cid, vid)
    audit(c, user["id"], f"syllabus_{action}", "course", f"{co['code']} · v{v['version']}" + (f" · {note}" if note else "") +
          (f" · protocol {seal['protocol_no']} ({seal['protocol_date']})" if seal.get("protocol_no") else "") +
          (f" · sha256 {seal['digest']}" if seal.get("digest") else ""))
    if action == "approve" and own:
        audit(c, user["id"], "syllabus_self_approve", "course", f"{co['code']} · v{v['version']} · protocol {seal['protocol_no']} ({seal['protocol_date']})")
    _tell(c, user, co, v, action, note, before is not None)
    return "ok", state(c, user, cid)


def _rescheme(co: dict, data: dict, rules: dict) -> bool:
    """SA-13: the publication changes the course's grading scheme or attendance limit. One that keeps both needs no
    permission over scores and recomputes nothing; the decision window shows the permission only when this holds."""
    try:
        return (J(co["grading"], None) != domain.course_grading(data, rules["grading"])
                or co["attendance_limit"] != data["rules"]["attendance_limit"])
    except (KeyError, StopIteration, TypeError):         # a stored version without an exam or rules: ask, as the gate refuses it
        return True


def _tutor_after(co: dict, before, policy: str) -> tuple[list[str], int]:
    """The tutor's modes and lock a publication leaves (S6, SYL-W4): the policy is a ceiling, not a reset. The teacher's
    modes within it stay (all it allows when none does, or when the policy that forced the Socratic mode alone is
    replaced); the teacher's own lock (a class test) stays, set while the policy forbids AI, lifted only when the
    published policy that forced it no longer does."""
    allowed, forced = domain.tutor_modes(policy)
    was = domain.tutor_modes(J(before["data"], {}).get("rules", {}).get("ai_policy"))[1] if before else 0
    cur = J(co["tutor_modes"], None)
    mine = [m for m in cur if m in allowed] if isinstance(cur, list) and not was else []
    return mine or list(allowed), 1 if forced else 0 if was else int(bool(co["tutor_locked"]))


def _set_status(c, v, new: str, note: str, by: int, at: str, seal: dict) -> bool:
    """``repo.set_status`` with what the step seals; a publication draws its verification code here, again on the
    (60-bit, so practically never) chance that another version holds it (SA-6)."""
    if "digest" not in seal:
        return repo.set_status(c, v["id"], v["status"], new, note, by, at, **seal)
    for draw in range(5):
        try:
            return repo.set_status(c, v["id"], v["status"], new, note, by, at, **seal, verify_code=_new_code())
        except sqlite3.IntegrityError as ex:
            if "verify_code" not in str(ex) or draw == 4:
                raise
    return False


def _tell(c, user, co: dict, v: dict, action: str, note: str, replaces: bool):
    """Who hears of a step (S2): a submission the department heads covering the course, an approval the academic office
    covering it and the author, a return the author with its note, a publication the author, the head and the units'
    teachers, and the course's students when it replaces a published version with a note (C6). Never the actor; only a
    return carries a person's text, as written (SA-8)."""
    from ..timetable import service as timetable        # here: the timetable module loads after this one
    sc, name, mine = repo.course_scope(c, co["id"]), Lit(co["name"]), f"/teacher/syllabus?course={co['id']}"
    sends: list[tuple[list, dict, object, str]] = []
    if action == "submit":
        sends.append((timetable.heads_of(c, sc["department_id"], sc["faculty_id"], co["id"]),
                      T3("Sillabus təsdiq gözləyir: {course}", course=name), "", "/syllabi"))
    elif action == "approve":
        sends.append((timetable.academic_offices_of(c, sc["faculty_id"], sc["department_id"], co["id"]),
                      T3("Sillabus dərc gözləyir: {course}", course=name), "", "/syllabi"))
        sends.append(([v["author_id"]], T3("Sillabus kafedrada təsdiqləndi: {course}", course=name), "", mine))
    elif action == "return":
        sends.append(([v["author_id"]], T3("Sillabus geri qaytarıldı: {course}", course=name), _lit3(note), mine))
    elif action == "publish":
        sends.append(([v["author_id"], co["teacher_id"], *repo.unit_teachers(c, co["id"])],
                      T3("Sillabus dərc olundu: {course}", course=name), "", mine))
        if replaces and note:
            sends.append((repo.active_students(c, co["id"], now().date().isoformat()),
                          T3("Fənnin sillabusu yeniləndi: {course}", course=name), "", f"/student/course/{co['id']}"))
    for who, title, body, link in sends:
        ids = sorted({x for x in who if x and x != user["id"]})
        if ids:
            notify(c, ids, "syllabus", title, body, link)


QUEUE_PAGE = 50


def queue(c, user, page: int = 1, course: int | None = None) -> dict:
    """The versions waiting for this user, a page at a time: submitted ones for a department head (of the courses the
    grant covers), approved ones for the academic office; an administrator sees both. A page costs the same few queries
    whatever its length (AR-11): the waiting versions without their data, then the page's data, decisions and units.
    ``course``: that course's waiting version only (the read screen's «Qərar ver», S16)."""
    statuses = {"dept_head": ("submitted",), "academic_office": ("approved",), "admin": ("submitted", "approved")}.get(user["role"], ())
    found = [v for v in repo.pending(c, statuses) if course in (None, v["course_id"])] if statuses else []
    if user["role"] in SCOPED:
        from ..timetable import builder                # the grant's scope, as the journal and the timetable builder read it
        scope = builder.scope_of(c, user)
        found = [v for v in found if builder.covers(scope, v)]
    part = found[(page - 1) * QUEUE_PAGE:page * QUEUE_PAGE]
    cids = sorted({v["course_id"] for v in part})
    decided: dict[int, list[dict]] = {}
    for d in repo.decided(c, cids):
        decided.setdefault(d["course_id"], []).append(d)
    pubs = {k: max((d for d in ds if d["status"] == "published"), key=lambda d: d["version"], default=None) for k, ds in decided.items()}
    backs = {v["id"]: domain.answered_return(decided.get(v["course_id"], []), v["version"]) for v in part}   # a resubmission (D5)
    ids = {v["id"] for v in part} | {d["id"] for d in [*pubs.values(), *backs.values()] if d}
    data = {k: J(x, {}) for k, x in repo.data_of(c, sorted(ids)).items()}
    units: dict[int, list[dict]] = {}
    for u in repo.units_of(c, cids):
        units.setdefault(u["course_id"], []).append(u)
    from ..journal import service as journal
    graded, today, terms = journal.graded_of(c, cids), now().date(), {}
    items = []
    for v in part:
        d, pub, back = data[v["id"]], pubs.get(v["course_id"]), backs[v["id"]]
        # SYL-W1: the publication's permission is asked only for a course with scores whose scheme it changes (SA-13)
        if v["term_id"] not in terms:                    # the rules of each term on the page, read once
            terms[v["term_id"]] = _rules(c, v)
        over = v["status"] == "approved" and v["course_id"] in graded and _rescheme(v, d, terms[v["term_id"]])
        current = not any(x["version"] > v["version"] and x["status"] in ("submitted", "approved", "published") for x in decided.get(v["course_id"], []))
        items.append({k: v[k] for k in ("id", "course_id", "version", "status", "created_at", "code", "name", "author")} |
                     {"actions": _actions(user, {"id": v["course_id"], "teacher_id": v["teacher_id"]}, v, current, True),
                      "graded": v["course_id"] in graded, "override": over, "waiting_days": _days(v["decided_at"] or v["created_at"], today),
                      "published_id": pub["id"] if pub else None,
                      "forma3": domain.workload_diff(d.get("workload", {}), domain.workload_from_units(units.get(v["course_id"], []))),
                      "changes": len(domain.diff(data[pub["id"]], d)) if pub else None,
                      "returned_id": back["id"] if back else None, "returned_version": back["version"] if back else None,
                      "returned_note": back["note"] if back else None,
                      "changes_returned": len(domain.diff(data[back["id"]], d)) if back else None})
    return {"items": items, "total": len(found), "page": page, "pages": max(1, -(-len(found) // QUEUE_PAGE)), "page_size": QUEUE_PAGE}


def _days(at: str | None, today: date) -> int | None:
    """Whole days a version has waited since the step that put it where it is (C7: shown, never a deadline)."""
    try:
        return max(0, (today - date.fromisoformat(str(at)[:10])).days) if at else None
    except ValueError:
        return None


def compare(c, user, cid: int, a: int, b: int) -> list[dict] | None:
    va, vb = repo.version(c, cid, a), repo.version(c, cid, b)
    if not va or not vb or not may_read(c, user, cid):
        return None
    return domain.diff(J(va["data"], {}), J(vb["data"], {}))


# ---------------------------------------------------------------- section notes (S4, C1, SA-9)
NOTE_ITEM, NOTE_TEXT, OPEN_NOTES = 100, (2, 1000), 200


def notes(c, user, cid: int) -> dict | None:
    """A course's review notes, open ones first, for whoever reads its syllabus (SA-3); None out of the reader's scope.
    ``can_write``: a department head, dean's office or academic office whose scope covers it; ``can_resolve``: its head
    teacher. A note's text is the reviewer's, as written."""
    co = repo.course(c, cid)
    if not co or not may_read(c, user, cid):
        return None
    items = repo.notes(c, cid)
    return {"items": items, "open": sum(x["resolved_at"] is None for x in items),
            "can_write": user["role"] in SCOPED and covers(c, user, cid), "can_resolve": may_write(user, co)}


def add_note(c, user, cid: int, body) -> tuple[str, object]:
    """('ok', notes) | ('missing', None) | ('invalid'|'full', reason). A department head, dean's office or academic office
    comments on a section of a version of a course its scope covers (C1: a comment, never an edit); the head teacher hears
    of it once until it is read (SA-9), by the section's name, never the text; the audit row names the note, not its text."""
    co = repo.course(c, cid)
    if not co or user["role"] not in SCOPED or not covers(c, user, cid):
        return "missing", None
    vid = body.get("version")
    v = repo.version(c, cid, vid) if isinstance(vid, int) and not isinstance(vid, bool) else None
    if not v or v["status"] == "withdrawn":
        return "invalid", E("Şərh bu fənnin geri götürülməmiş versiyasına yazılır")
    section = body.get("section")
    if not isinstance(section, str) or section not in domain.SECTIONS:
        return "invalid", E("Sillabusun belə bölməsi yoxdur")
    item, text = _clean(body.get("item")), _clean(body.get("text"))
    if item is None or len(item) > NOTE_ITEM:
        return "invalid", E("Bənd ən çox 100 simvoldur")
    if text is None or not NOTE_TEXT[0] <= len(text) <= NOTE_TEXT[1]:
        return "invalid", E("Şərh 2–1000 simvol olmalıdır")
    if repo.open_notes(c, cid) >= OPEN_NOTES:
        return "full", E("Bu fənnin açıq şərhləri çoxdur: əvvəlcə müəllim onlara baxmalıdır")
    nid = repo.add_note(c, cid, v["id"], section, item or None, user["id"], user["role"], text, iso(now()))
    audit(c, user["id"], "syllabus_note", "course", f"{co['code']} · v{v['version']} · {section} · #{nid}")
    link = f"/teacher/syllabus?course={cid}&notes=1"
    head = co["teacher_id"]
    if head and head != user["id"] and not repo.unread_note_notice(c, head, link):
        notify(c, [head], "syllabus", T3("Sillabusa şərh yazılıb: {course}", course=Lit(co["name"])),
               T3("Bölmə: {section}", section=domain.SECTION_LABEL[section]), link)
    return "ok", notes(c, user, cid)


def resolve_note(c, user, cid: int, nid: int) -> tuple[str, object]:
    """('ok', notes) | ('missing', None) | ('forbidden'|'stale', reason): the head teacher closes a note, once."""
    co = repo.course(c, cid)
    if not co or not may_read(c, user, cid) or not repo.note(c, cid, nid):
        return "missing", None
    if not may_write(user, co):
        return "forbidden", E("Şərhi fənnin rəhbər müəllimi həll edir")
    if not repo.resolve_note(c, cid, nid, user["id"], iso(now())):
        return "stale", E("Bu şərh artıq həll olunub")
    audit(c, user["id"], "syllabus_note_resolved", "course", f"{co['code']} · #{nid}")
    return "ok", notes(c, user, cid)


def published_for(c, user, cid: int) -> dict | None:
    """The published syllabus of a course: what its students see (only that version), and its staff."""
    if user["role"] == "student":
        if not repo.enrolled(c, cid, user["id"]):
            return None
    elif not (may_read(c, user, cid) or user["role"] in ("office", "academic_office") or _earlier_offering(c, user, cid)):
        return None                  # SA-3: out of their scope the dean's office and the academic office read the published one
    return _version(c, repo.published(c, cid))


def published_of_course(c, cid: int) -> dict | None:
    """The course's newest published version, read without a reader's check (Task 53, C-03): the teaching documents'
    service checks its own reach first. {id, version, data, created_at} or None."""
    v = repo.published(c, cid)
    return {"id": v["id"], "version": v["version"], "data": J(v["data"], {}), "created_at": v["created_at"]} if v else None


def version_data(c, svid: int | None) -> dict | None:
    """A syllabus version's text by its id, read without a reader's check (Task 53, C-25: the literature a teaching
    document's version was written against; the document's own reach is checked first)."""
    v = repo.version_by_id(c, svid) if svid else None
    return J(v["data"], {}) if v else None


def heads_of(c, cid: int) -> list[int]:
    """The department heads whose scope covers the course (Task 53, C-24: who hears of a teaching document's submission),
    the timetable's rule, as a submitted syllabus's notice reads it."""
    from ..timetable import service as timetable        # here: the timetable module loads after this one
    sc = repo.course_scope(c, cid)
    return timetable.heads_of(c, sc["department_id"], sc["faculty_id"], cid) if sc else []


def scope_of(c, user) -> dict:
    """What the session's role covers ({all, faculties, departments, courses}), the rule ``covers`` reads (Task 53, C-21:
    a teaching document's review queue filters by it in SQL)."""
    from ..timetable import builder
    return builder.scope_of(c, user)


def _earlier_offering(c, user, cid: int) -> bool:
    """SEC-8D5-1: a course's author reads the published syllabus of an earlier offering of the same course, the one
    ``sources`` offers to copy: what a copy brings into the draft is readable before it is copied."""
    co = repo.course(c, cid) if user["role"] == "teacher" else None
    return co is not None and any(any(x["course_id"] == cid for x in sources(c, user, m) or [])
                                  for m in repo.authored(c, co["code"], user["id"], cid))


def tutor_policy(c, cid: int) -> tuple[tuple[str, ...], int] | None:
    """(the tutor modes, the lock) the course's published syllabus allows (S6, SA-18); None before a publication."""
    pub = repo.published(c, cid)
    return domain.tutor_modes(J(pub["data"], {}).get("rules", {}).get("ai_policy")) if pub else None


def exam_defaults(c, cid: int) -> dict | None:
    """What the course's published syllabus sets for a new exam (plan A12, Task 25); None before a publication."""
    pub = repo.published(c, cid)
    return (domain.exam_defaults(J(pub["data"], {})) or None) if pub else None


# ---------------------------------------------------------------- a copy of another course's published syllabus
def sources(c, user, cid: int) -> list[dict] | None:
    """The published syllabi a draft of this course can start from: another offering of the same course (its code) in an
    earlier term, or any course the teacher heads or teaches. None: not the course's author."""
    co = repo.course(c, cid)
    if not co or not may_write(user, co):
        return None
    start = repo.term_start(c, co["term_id"])
    return [{k: x[k] for k in ("course_id", "code", "name", "term", "version_id", "version", "decided_at")}
            for x in repo.copy_sources(c, cid, co["code"], user["id"])
            if x["mine"] or (start and x["teaching_start"] and x["teaching_start"] < start)]   # no term: nothing is earlier


def prerequisite_search(c, user, cid: int, q: str) -> list[dict] | None:
    """The editor's prerequisite lookup: up to 10 registry courses whose code or name starts with ``q``, their code and
    name only, never the course itself. None: not the course's author (the directory's full rows are not the editor's)."""
    co = repo.course(c, cid)
    if not co or not may_write(user, co):
        return None
    return repo.registry_search(c, domain.prefixes(q), co["code"], 10)


def _copy(c, teacher, co: dict, found: dict, rules: dict | None = None) -> tuple[dict, dict | None, list[tuple[str, int]]]:
    """(clean data, None, tag pairs) of a draft of ``co`` copied from ``found`` (a published version: its course_id and
    version_id), or ({}, the reason, []): its outcomes, plan, assessment, rules, prerequisites and literature; the
    contact hours from this course's Forma №3; the source's frozen tags, its working map only for a course the author
    reads (SEC-8D5-1, SA-11). ``rules``: what the copy is validated with (a batch draft's, ``_batch_draft``)."""
    v = repo.version(c, found["course_id"], found["version_id"])
    rules = rules or _rules(c, co)
    data = domain.copied(J(v["data"], {}), imported(c, co["id"]), float(rules["attendance"]["limit_percent"]))
    data["prerequisites"] = [x for x in data.get("prerequisites", []) if x != {"code": co["code"]}]   # the course itself is not its own
    clean, problem = domain.validate(data, rules)
    problem = problem or _registry_problem(c, co, clean)
    if problem:
        return {}, problem, []
    tags = J(v["tags"], None) if v["tags"] else repo.live_map(c, found["course_id"]) if may_read(c, teacher, found["course_id"]) else {}
    keep = {o["id"] for o in clean["outcomes"]}
    return clean, None, [(o, i) for o, ids in (tags or {}).items() if o in keep for i in ids]


def copy_from(c, user, cid: int, body) -> tuple[str, object]:
    """A new draft version from a source of ``sources``: its outcomes, plan, assessment, rules, prerequisites, literature
    and outcome tags; the contact hours from this course's Forma №3. ('ok', state) | ('missing'|'forbidden'|'invalid', …)."""
    co = repo.course(c, cid)
    if not co or not may_read(c, user, cid):
        return "missing", None
    if not may_write(user, co):
        return "forbidden", E("Sillabusu fənnin rəhbər müəllimi yazır")
    src = body.get("from")
    found = next((x for x in sources(c, user, cid) or [] if x["course_id"] == src), None)
    if not found:
        return "invalid", E("Bu sillabusu köçürmək mümkün deyil: bu fənnin əvvəlki semestrdəki və ya tədris etdiyiniz fənnin dərc olunmuş sillabusunu seçin")
    clean, problem, pairs = _copy(c, user, co, found)
    if problem:
        return "invalid", problem
    source = {k: found[k] for k in ("course_id", "code", "name", "term", "version")}
    status, value = _store(c, user, co, clean, source)
    if status != "ok":
        return status, value
    repo.replace_map(c, cid, pairs, user["id"], iso(now()))
    audit(c, user["id"], "syllabus_copied", "course", f"{co['code']} · v{repo.latest(c, cid)['version']} · {found['code']} v{found['version']}")
    return "ok", state(c, user, cid)


# ---------------------------------------------------------------- the overview of a term
OVERVIEW_ROLES = ("office", "academic_office", "dept_head", "leader")
OVERVIEW_PAGE = 100
STATE_LABEL = {"none": S_("Sillabus yoxdur"), "content": S_("Məzmun gözlənilir"), "draft": S_("Qaralama"), "submitted": S_("Təqdim olunub"),
               "approved": S_("Kafedra təsdiqləyib"), "published": S_("Dərc olunub"), "revising": S_("Dərc olunub, yeni versiya hazırlanır")}
OVERVIEW_CSV = (S_("Kafedra"), S_("Fənnin kodu"), S_("Fənn"), S_("Müəllim"), S_("Vəziyyət"), S_("Son versiya"), S_("Dərc olunmuş versiya"))


def _overview(c, user, term_id: int | None, state_: str | None, department_id: int | None, q: str | None):
    """(term, terms, departments, counts, rows, queued) or None for an unknown term. Leadership reads every course; the
    academic office, the dean's office and a department head those their scope covers, as the timetable builder reads it.
    The counts follow the department and the search, not the state filter; ``queued``: the scope's courses waiting for
    a batch draft."""
    terms = repo.terms(c)
    if not term_id:
        from ..directory import service as directory
        cur = directory.current_term(c)
        term_id = cur["id"] if cur else (terms[0]["id"] if terms else None)
    term = next((t for t in terms if t["id"] == term_id), None)
    if term is None:
        return None
    found = repo.term_courses(c, term["id"])
    if user["role"] != "leader":
        from ..timetable import builder
        scope = builder.scope_of(c, user)
        found = [r for r in found if builder.covers(scope, r)]
    waiting = set(_queued(c))
    queued = sum(r["id"] in waiting for r in found)
    deps = sorted({(r["department_id"], r["department"] or "") for r in found if r["department_id"]}, key=lambda d: norm(d[1]))
    if department_id:
        found = [r for r in found if r["department_id"] == department_id]
    if q and (needle := norm(q)):
        found = [r for r in found if needle in norm(r["code"]) or needle in norm(r["name"])]
    counts = dict.fromkeys(domain.OVERVIEW, 0)
    for r in found:
        r["state"] = domain.overview_state(r["status"], r["published"], r["told"] is not None and r["told"] == r["mark"])
        counts[r["state"]] += 1
    if state_ in domain.OVERVIEW:
        found = [r for r in found if r["state"] == state_]
    return term, terms, [{"id": i, "name": n} for i, n in deps], counts, found, queued


ROW = ("id", "code", "name", "department_id", "department", "teacher", "state", "status", "latest", "published")


def overview(c, user, term_id: int | None, state_: str | None, department_id: int | None, q: str | None, page: int = 1) -> dict | None:
    got = _overview(c, user, term_id, state_, department_id, q)
    if got is None:
        return None
    term, terms, deps, counts, found, queued = got
    from ..timetable import service as timetable
    ready, today = timetable.availability_approved(c, term["id"]), now().date()
    return {"term": term, "terms": terms, "departments": deps, "counts": counts, "total": len(found), "page": page,
            "pages": max(1, -(-len(found) // OVERVIEW_PAGE)), "page_size": OVERVIEW_PAGE, "drafts_pending": queued,
            "items": [{k: r[k] for k in ROW} | {"waiting_days": _days(r["decided_at"], today) if r["state"] in ("submitted", "approved") else None,
                                                "availability_approved": bool(r["teacher_id"]) and r["teacher_id"] in ready}
                      for r in found[(page - 1) * OVERVIEW_PAGE:page * OVERVIEW_PAGE]]}


def overview_csv(c, user, term_id: int | None, state_: str | None, department_id: int | None, q: str | None, lang: str) -> tuple[str, str] | None:
    """(file name, CSV text): every filtered course, UTF-8 with a BOM so that a spreadsheet reads the letters; a cell a
    spreadsheet would run as a formula starts with a quote."""
    got = _overview(c, user, term_id, state_, department_id, q)
    if got is None:
        return None
    term, found = got[0], got[4]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([S(h, lang) for h in OVERVIEW_CSV])
    for r in found:
        w.writerow([csv_cell(x) for x in (tr(r["department"], lang), r["code"], tr(r["name"], lang), r["teacher"], S(STATE_LABEL[r["state"]], lang),
                                          r["latest"], r["published"])])
    safe = re.sub(r"[^A-Za-z0-9.-]+", "-", str(term["code"]))
    return f"syllabus-overview-{safe}.csv", "\ufeff" + buf.getvalue()


# The assistant's first drafts (2026-12-04): a course that got Forma №3 units, or one the academic office or department
# head names on the overview, and has no syllabus yet gets a draft saved for its head teacher by the job syllabus.drafts,
# one course per short transaction: no request computes them.
DRAFT_QUEUE = "syllabus_draft_queue"
DRAFT_BATCHES = "syllabus_draft_batches"                 # who started which batch and its courses still queued (Q-1)
DRAFT_CHUNK = 5
DRAFT_SOURCE = {"kind": "assistant", "from": "forma3"}
DRAFT_ROLES = ("academic_office", "dept_head")


def _queued(c) -> list[int]:
    return [x for x in setting(c, DRAFT_QUEUE, []) or [] if isinstance(x, int)]


def _queue(c, cids) -> dict[int, bool]:
    """Queue the courses of ``cids`` that have a head teacher and no syllabus version, except one whose head was told it
    needs content while nothing a draft starts from changed since (Q-1): {newly queued course: has something to draft
    from (an earlier term's syllabus of its code, a material, a description or a syllabus saved before Task 23)}."""
    repo.lock(c)
    from ...legacy.syllabus_gen import _phrases
    waiting = _queued(c)
    ids = [x for x in repo.draftless(c, sorted({int(x) for x in cids})) if x not in waiting]
    new = {}
    for r in repo.contents(c, ids):
        if r["told"] != r["mark"]:
            material, earlier, _ = r["mark"].split(":")
            new[r["id"]] = bool(r["legacy"] or material != "0" or earlier != "0" or _phrases(r["description"] or ""))
    if new:
        set_setting(c, DRAFT_QUEUE, waiting + list(new))
    return new


def queue_drafts(c, cids) -> int:
    """The number of ``cids`` newly queued (``_queue``): a Forma №3 import's courses."""
    return len(_queue(c, cids))


def prepare_term(c, user, term_id: int | None) -> dict | None:
    """The overview's "Layihələri hazırla": queue every course of the term the caller covers that has no syllabus. The
    answer says what will happen (Q-1): ``drafts`` get one from an earlier syllabus or material, ``content`` have nothing
    to start from and their heads will be asked for it, ``unchanged`` already wait for content with nothing new since and
    are neither queued nor told again. The job tells the caller the outcome once it has worked every queued course."""
    got = _overview(c, user, term_id, "none", None, None)
    if got is None:
        return None
    term, counts, found = got[0], got[3], got[4]
    new = _queue(c, [r["id"] for r in found])
    if new:
        set_setting(c, DRAFT_BATCHES, _batches(c) + [{"by": user["id"], "term": term["id"], "name": term["name"], "left": list(new),
                                                       "made": 0, "content": 0, "refused": 0}])
    audit(c, user["id"], "syllabus_drafts_queued", "term", f"{term['id']} · {len(new)}")
    drafts = sum(new.values())
    return {"queued": len(new), "drafts": drafts, "content": len(new) - drafts, "unchanged": counts["content"]}


def _batches(c) -> list[dict]:
    return [b for b in setting(c, DRAFT_BATCHES, []) or [] if isinstance(b, dict) and isinstance(b.get("left"), list)]


def _settle(c, cid: int, outcome: str | None):
    """The course left the queue with ``outcome`` (``made``, ``content``, ``refused``, or None: it needed no draft any
    more). Each batch that held it counts it; a batch with no course left tells the person who started it (Q-1)."""
    batches = _batches(c)
    if not any(cid in b["left"] for b in batches):
        return
    keep = []
    for b in batches:
        if cid in b["left"]:
            b["left"].remove(cid)
            if outcome:
                b[outcome] = b.get(outcome, 0) + 1
            if not b["left"]:
                _report(c, b)
                continue
        keep.append(b)
    set_setting(c, DRAFT_BATCHES, keep)


def _report(c, b: dict):
    body = T3("{term}: hazırlanmış layihələr: {n}.", term=Lit(b.get("name") or ""), n=b.get("made", 0))
    if b.get("content"):
        body = T3("{text} Məzmun gözləyən fənlər: {n}. Onların rəhbər müəllimlərinə layihə üçün mühazirə materiallarının və ya fənnin təsvirinin lazım olduğu bildirilib.",
                  text=body, n=b["content"])
    if b.get("refused"):
        body = T3("{text} Layihəsi universitetin qaydalarına uyğun gəlməyən fənlər: {n}. Onların rəhbər müəllimlərinə bildirilib.", text=body, n=b["refused"])
    notify(c, [b["by"]], "syllabus", T3("Sillabus layihələrinin hazırlanması başa çatdı"), body,
           f"/syllabi/overview?term={b['term']}" + ("&state=content" if b.get("content") else ""))


def _batch_draft(c, teacher, co: dict) -> tuple[dict | None, list[tuple[str, int]], dict | None, bool, dict | None]:
    """(clean data, tag pairs, source, nothing to draft from, why it was refused) of a course's batch draft: the same
    course's (its code) latest published syllabus of the latest earlier term (C5), chosen by that rule alone (SA-11), else
    the assistant's draft. The university's minimum numbers of outcomes and sources (C4) do not refuse a draft: it is
    saved and the gate's ``rule`` block names the shortfall at submission (S10, SYL-R1). Reads only: the job computes it
    outside the write lock (S10)."""
    rules = _rules(c, co)
    lax = rules | {"syllabus": (rules.get("syllabus") or {}) | {"min_outcomes": 1, "min_literature": 0}}
    start = repo.term_start(c, co["term_id"])
    src = repo.earlier_published(c, co["id"], co["code"], start) if start else None
    if src:
        clean, problem, pairs = _copy(c, teacher, co, src, lax)
        if not problem:
            return clean, pairs, {"kind": "copy", **{k: src[k] for k in ("course_id", "code", "name", "term", "version")}}, False, None
    gen = draft(c, teacher, co["id"])
    if not gen:
        return None, [], None, False, None
    if not gen.get("outcomes"):
        return None, [], DRAFT_SOURCE, True, None
    clean, problem = domain.validate(gen, lax)
    return (None if problem else clean), [], DRAFT_SOURCE, False, problem


def drafts_work(c) -> str:
    """The job: draft up to DRAFT_CHUNK queued courses. Each draft is computed with no transaction open, then saved in a
    short write transaction that checks again that the course is still queued and has no version (S10): a course never
    gets a second draft, and a course that has a version by then (or lost its head) is only dropped from the queue."""
    made = 0
    for _ in range(DRAFT_CHUNK):
        c.commit()
        waiting = _queued(c)
        if not waiting:
            break
        cid = waiting[0]
        co = repo.course(c, cid)
        teacher = repo.user(c, co["teacher_id"]) if co and co["teacher_id"] and repo.draftless(c, [cid]) else None
        # what there is to draft from, read before the draft: content added after it changes the mark (Q-1)
        mark = next((r["mark"] for r in repo.contents(c, [cid])), "") if teacher and co else ""
        clean, pairs, source, empty, refused = _batch_draft(c, teacher, co) if teacher and co else (None, [], None, False, None)
        c.execute("BEGIN IMMEDIATE")
        waiting = _queued(c)
        if cid not in waiting:                           # another runner took it meanwhile
            c.commit()
            continue
        set_setting(c, DRAFT_QUEUE, [x for x in waiting if x != cid])
        fresh = bool(co and teacher and repo.draftless(c, [cid]) and (repo.course(c, cid) or {}).get("teacher_id") == teacher["id"])
        if not (co and teacher and fresh):
            _settle(c, cid, None)
            c.commit()
            continue
        outcome = None
        if clean and source and _store(c, teacher, co, clean, source)[0] == "ok":
            copied = source["kind"] == "copy"
            if pairs:
                repo.replace_map(c, cid, pairs, teacher["id"], iso(now()))
            audit(c, None, "syllabus_drafted", "course", f"{co['code']} · v1 · " +
                  (f"{source['code']} v{source['version']} ({source['term']})" if copied else "assistant"))
            course = Lit(f"{co['code']} · {co['name']}")
            notify(c, [teacher["id"]], "syllabus", T3("Sillabus layihəsi hazırdır"),
                   T3("{course}: əvvəlki semestrin dərc olunmuş sillabusundan köçürüldü. Yoxlayın və yeniləyin.", course=course) if copied else
                   T3("{course}: köməkçi nəticələr, plan və qiymətləndirmə ilə ilk layihəni hazırladı. Yoxlayın və tamamlayın.", course=course),
                   f"/teacher/syllabus?course={cid}")
            made, outcome = made + 1, "made"
        elif empty:
            # nothing to draft from (no lectures, no description): the assistant invents no outcome; the teacher is told,
            # never twice while the notice is unread, and a later batch queues the course again only once what there is to
            # draft from changed (Q-1: the overview shows it waiting for content meanwhile)
            outcome = "content"
            repo.wait_for_content(c, cid, mark)
            audit(c, None, "syllabus_draft_needs_content", "course", co["code"])
            if not repo.unread_notice(c, teacher["id"], f"/teacher/syllabus?course={cid}"):
                notify(c, [teacher["id"]], "syllabus", T3("Sillabus üçün məzmun lazımdır"),
                       T3("{course}: layihə üçün mühazirə materiallarını yükləyin və ya fənnin təsvirini yazın.",
                          course=Lit(f"{co['code']} · {co['name']}")), f"/teacher/syllabus?course={cid}")
        elif refused:
            # a draft the university's rules refuse is never dropped silently (SYL-R1): audited, its head told as above
            outcome = "refused"
            audit(c, None, "syllabus_draft_refused", "course", f"{co['code']} · {refused.get('az', '')}")
            if not repo.unread_notice(c, teacher["id"], f"/teacher/syllabus?course={cid}"):
                notify(c, [teacher["id"]], "syllabus", T3("Sillabus layihəsi hazırlanmadı"),
                       T3("{course}: köməkçinin layihəsi universitetin qaydalarına uyğun gəlmədi ({reason}). Sillabusu redaktorda hazırlayın.",
                          course=Lit(f"{co['code']} · {co['name']}"), reason=refused), f"/teacher/syllabus?course={cid}")
        _settle(c, cid, outcome)
        c.commit()
    return f"drafts {made}"


# ---------------------------------------------------------------- the demo (Task 53, C-40, F8)
def seed_demo(c, cid: int, spec: dict, head: int, office: int, at) -> int:
    """The demo's published syllabus (content/teaching-docs.json), called by ``store.seed_content`` only (prod never
    seeds): written and submitted by the course's teacher, approved by ``head`` with its protocol, published by ``office``,
    each step as ``act`` leaves it, with its digest and code. Its scheme is the one the course already has, so no final
    grade is recomputed; no notice and no audit row. Answers the version's id."""
    co = repo.course(c, cid)
    rules = _rules(c, co)
    data, problem = domain.validate(spec["data"], rules)
    if problem:
        raise AssertionError(problem)                     # content/teaching-docs.json is broken: a developer's error, never a user's
    when = {k: iso(at - timedelta(days=n)) for k, n in spec["days"].items()}
    vid = repo.add_version(c, cid, json.dumps(data, ensure_ascii=False), co["teacher_id"], when["write"])
    protocol = {"protocol_no": spec["protocol_no"], "protocol_date": when["approve"][:10]}
    for action, was, new, by, seal in (("submit", "draft", "submitted", co["teacher_id"], {}),
                                       ("approve", "submitted", "approved", head, protocol)):
        repo.set_status(c, vid, was, new, "", by, when[action], **seal)
        repo.add_step(c, vid, action, by, "", when[action])
    repo.freeze_tags(c, vid, cid)
    v = repo.version(c, cid, vid)
    dig = digest(c, v)
    _set_status(c, v, "published", "", office, when["publish"], {"digest": dig})
    repo.add_step(c, vid, "publish", office, f"sha256:{dig}", when["publish"])
    _sign(c, cid, vid)
    modes, locked = _tutor_after(co, None, data["rules"]["ai_policy"])
    repo.publish_course(c, cid, json.dumps(domain.course_grading(data, rules["grading"]), ensure_ascii=False),
                        data["rules"]["attendance_limit"], json.dumps(modes), locked)
    return vid
