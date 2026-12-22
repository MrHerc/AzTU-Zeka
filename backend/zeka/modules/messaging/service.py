"""Messaging (Task 52): direct conversations between a teacher and the students they teach and between members of staff
whose work meets, and class conversations a teacher opens for their classes (docs/plans/messaging/).

Who reaches what. A direct conversation is read by its two members (``conversation_members``), whatever happened since;
writing in it needs the relation today, in the role the session acts in (MSA-03): a student writes to the people who
teach them (``classwork.service.teachers_of``), a teacher to the students they teach (``teaches``), staff by
``domain.staff_pair``. A class conversation's members are computed at every request: the students of its classes today
and the teachers whose scope holds one of them. Anything outside that, and an id that does not exist, is the same 404
(MSA-01). The administrator and the leadership reach nothing here (the routes refuse their roles); the academic office
only the reports (B2). Every write takes the write lock before it reads the state it checks (MSA-06); no read writes
(MSA-50). A message's text never goes to an index of the AI, an LLM or a webhook (MSA-32): the search here is its own.
"""
from __future__ import annotations

import json
import os
import time
from datetime import timedelta

from ...core import jobs
from ...core import tenant as tenant_rules
from ...core.i18n import S_, E, T3, Lit, date3, lit3
from ...core.security import LIMITS
from ...core.web import HTTPError
from ...legacy import engine, store
from ...legacy.store import iso, now
from ..classwork import service as classwork
from ..comms import service as comms
from . import domain, repo

INBOX = ("student", "teacher", "dept_head", "office")
TEACHING = domain.TEACHING
GONE, GONE_MESSAGE, GONE_FILE = S_("Söhbət tapılmadı"), S_("Mesaj tapılmadı"), S_("Fayl tapılmadı")
GONE_REPORT = S_("Şikayət tapılmadı")
KINDS = ("dm", "channel")                           # the notices of a conversation (comms.domain.KINDS)
ORPHAN_AFTER = timedelta(hours=24)
MAX_TERMS = 200                                     # the distinct terms one message is found by


def _today() -> str:
    return now().date().isoformat()


def settings(c) -> dict:
    """The university's messaging settings (``core.tenant``, section ``messaging``)."""
    return tenant_rules.load(c)["messaging"]


def check_open(c):
    """MSG-16: the incident switch. Writing stops at once in every worker (a setting row); reading goes on."""
    if not settings(c)["enabled"]:
        raise HTTPError(503, "Mesajlaşma müvəqqəti dayandırılıb. Bir az sonra yenidən cəhd edin.")


def check_exam(c, user):
    """MSA-09: a student taking an exam reaches nothing of messaging (reading too) until it ends, whatever session they
    use: the exam page's own session reaches no route here, a second device's ordinary one is refused here."""
    if user["role"] == "student":
        from ..exam import service as exam                     # here: the exam module imports the legacy layer
        if exam.taking(c, [user["id"]]):
            _refuse("exam")


def _limit(c, name: str, uid: int):
    """A named limit counted in the request's own write transaction: rolled back with a refused write (MSG-08)."""
    if not LIMITS[name].hit(f"u{uid}", conn=c):
        raise HTTPError(429, "Çox sayda mesaj. Bir az sonra yenidən cəhd edin.")


def _refuse(code: str):
    raise HTTPError(403, domain.why(code), code=code)


# ---------------------------------------------------------------- who meets whom
def _facts(c, person: dict, session_role: str | None = None) -> dict:
    grants = repo.grants(c, person["id"])
    deps: dict[int, list[int]] = {}
    if any(g["role"] == "dept_head" and g["scope_type"] == "faculty" for g in grants):
        for d in repo.departments(c):
            deps.setdefault(d["faculty_id"], []).append(d["id"])
    return domain.facts(person, grants, repo.faculty_of(c, person.get("department_id")), deps, repo.taught(c, person["id"]), session_role)


def _pair_why(c, user, other: dict | None) -> str | None:
    """Why ``user`` (in the session's role) may not write to ``other`` today, or None."""
    if not other or other["id"] == user["id"]:
        return "no_scope"
    if other["status"] != "active":
        return "inactive"
    if user["role"] == "student":
        return None if other["id"] in {t["id"] for t in classwork.teachers_of(c, user)} else "not_taught"
    if other["role"] == "student":
        return None if user["role"] in TEACHING and classwork.teaches(c, user, other["id"]) else "not_taught"
    if user["role"] not in domain.STAFF_PAIR_ROLES:
        return "no_scope"
    return None if domain.staff_pair(_facts(c, user, user["role"]), _facts(c, other)) else "no_scope"


def people(c, user, q: str) -> list[dict]:
    """Whom the user may start a conversation with, by name (MSA-51: at least 2 characters, 20 people, a name and the
    course or group only): a student their teachers today; a teacher their students and the staff their work meets; a dean's
    office the teachers and heads of its faculty."""
    check_exam(c, user)
    want = classwork_fold(q)
    out: dict[int, dict] = {}
    if user["role"] == "student":
        for t in classwork.teachers_of(c, user):
            if want in classwork_fold(t["full_name"]):
                out.setdefault(t["id"], {"id": t["id"], "full_name": t["full_name"], "role": "teacher", "group": None,
                                         "courses": []})["courses"].append(t["course"])
        return list(out.values())[:20]
    if user["role"] in TEACHING:
        for s in classwork.students_of_teacher(c, user, q, 20):
            out[s["id"]] = {"id": s["id"], "full_name": s["full_name"], "role": "student", "group": s["grp"],
                            "courses": [x["name"] for x in s["courses"]]}
    if user["role"] in domain.STAFF_PAIR_ROLES and len(out) < 20:
        for p in _colleagues(c, user, want, 20 - len(out)):
            out.setdefault(p["id"], p)
    return list(out.values())[:20]


def classwork_fold(text: str) -> str:
    return classwork.fold(text or "")


def _colleagues(c, user, want: str, limit: int) -> list[dict]:
    """The staff ``staff_pair`` lets the user write to, in a fixed number of queries: every member of staff with the
    grants of the staff roles, the departments' faculties and the teachers of the user's own courses."""
    me = _facts(c, user, user["role"])
    grants: dict[int, list[dict]] = {}
    for g in repo.staff_grants(c):
        grants.setdefault(g.pop("user_id"), []).append(g)
    deps = repo.departments(c)
    fac = {d["id"]: d["faculty_id"] for d in deps}
    by_fac: dict[int, list[int]] = {}
    for d in deps:
        by_fac.setdefault(d["faculty_id"], []).append(d["id"])
    shared: dict[int, set[int]] = {}
    for t in repo.teachers_of_courses(c, sorted(me["courses"])):
        shared.setdefault(t["teacher_id"], set()).add(t["course_id"])
    head_courses = set(me["head_courses"])
    if head_courses:
        for t in repo.teachers_of_courses(c, sorted(head_courses)):
            shared.setdefault(t["teacher_id"], set()).add(t["course_id"])
    out = []
    for p in repo.staff(c):
        if p["id"] == user["id"] or want not in classwork_fold(p["full_name"] or ""):
            continue
        other = domain.facts(p, grants.get(p["id"], []), fac.get(p["department_id"]), by_fac, shared.get(p["id"], set()))
        if domain.staff_pair(me, other):
            out.append({"id": p["id"], "full_name": p["full_name"], "role": p["role"], "group": None, "courses": []})
            if len(out) >= limit:
                break
    return out


# ---------------------------------------------------------------- reaching a conversation (MSA-01)
def _channel(c, user, conv: dict) -> dict | None:
    """A class conversation as its member reads it (its course, classes and the member's side), or None."""
    tg = repo.targets(c, [conv["id"]])[conv["id"]]
    co = repo.course(c, conv["course_id"])
    if not co:
        return None
    base = {**conv, "direct": False, "targets": tg, "course": co}
    if user["role"] == "student":
        me = classwork.course_students(c, co["id"], user["id"])
        return {**base, "teacher": False, "me": me[0]} if me and domain.in_target(me[0], tg) else None
    if user["role"] in TEACHING:
        sc = classwork.scope(c, user, co)
        return {**base, "teacher": True, "scope": sc} if domain.teacher_covers(sc, tg) else None
    return None


def reach(c, user, cid: int) -> dict:
    """The conversation ``cid`` as the user reads it, or 404: a member of a direct one, a member today of a class one."""
    if user["role"] not in INBOX:
        raise HTTPError(404, GONE)
    check_exam(c, user)
    d = repo.direct_of(c, cid, user["id"])
    if d:
        return {**d, "direct": True}
    conv = repo.conversation(c, cid)
    ch = _channel(c, user, conv) if conv and conv["kind"] == "channel" else None
    if not ch:
        raise HTTPError(404, GONE)
    return ch


def _restricted(c, user) -> str | None:
    """Until when a moderator restricted this student's writing (MSG-13), or None."""
    return repo.restricted_until(c, user["id"], iso(now())) if user["role"] == "student" else None


def _write_why(c, user, ctx: dict) -> str | None:
    if _restricted(c, user):
        return "restricted"
    if ctx["direct"]:
        return _pair_why(c, user, {"id": ctx["other_id"], "role": ctx["other_role"], "status": ctx["other_status"],
                                   "department_id": ctx["other_department_id"]})
    ended = bool(ctx["course"]["exam_end"] and ctx["course"]["exam_end"] < _today())
    read = repo.channel_read(c, ctx["id"], user["id"]) if not ctx["teacher"] else None
    silenced = bool(read and read["silenced_until"] and read["silenced_until"] > iso(now()))
    guarded = ctx["teacher"] or _guarded(c, ctx)
    return domain.channel_why(ctx["state"], ended, ctx["teacher"], guarded, silenced)


def _guarded(c, ctx: dict) -> bool:
    """MSA-05: a teacher with an active account still covers one of the classes."""
    return any(domain.target_covered((t["group_id"], t["subgroup"]), [(groups, sub)])
               for _, groups, sub in classwork.unit_teachers(c, ctx["course"]["id"]) for t in ctx["targets"])


# ---------------------------------------------------------------- direct conversations (MSG-03)
def start(c, user, other_id) -> tuple[int, bool]:
    """The direct conversation with ``other_id``: the one there is (False: the user is its member), or a new one (True).
    Someone the user may not write to today is 404, as no such person (MSA-01); a student starts none while the university
    turned that off (dm_off)."""
    if not isinstance(other_id, int) or isinstance(other_id, bool) or not 0 < other_id < 2 ** 63:
        raise HTTPError(400, E("Yanlış dəyər: {field}", field="user_id"))
    check_open(c)
    check_exam(c, user)
    repo.lock(c)
    a, b = domain.pair(user["id"], other_id)
    old = repo.direct_between(c, a, b) if user["role"] in INBOX else None
    if old:                                     # a member's own conversation, whether they may write in it today or not
        return old["id"], False
    if user["role"] not in INBOX or _pair_why(c, user, repo.person(c, other_id)):
        raise HTTPError(404, S_("Şəxs tapılmadı"))
    if user["role"] == "student" and not settings(c)["student_dm"]:
        _refuse("dm_off")
    if _restricted(c, user):
        _refuse("restricted")
    _limit(c, "msg_start", user["id"])
    return repo.add_direct(c, a, b, user["id"], iso(now())), True


def _course_view(co: dict) -> dict:
    return {"id": co["id"], "name": co["name"], "code": co["code"]}


def inbox(c, user, before: tuple[str, int] | None) -> dict:
    """The person's direct conversations, 30 a page, the latest first, and their class conversations."""
    check_exam(c, user)
    items = repo.directs(c, user["id"], before, domain.PAGE + 1)
    more = len(items) > domain.PAGE
    items = items[:domain.PAGE]
    return {"items": [{"id": x["id"], "kind": "direct", "other": {"id": x["other_id"], "full_name": x["other_name"], "role": x["other_role"]},
                       "last_at": x["last_at"], "unread": x["unread"], "muted": bool(x["muted"])} for x in items],
            "more": more, "channels": channels(c, user) if before is None else []}


def _my_channels(c, user) -> list[dict]:
    """The class conversations the user is in today, each with the read row (fixed number of queries)."""
    if user["role"] == "student":
        return repo.student_channels(c, user["id"], _today())
    if user["role"] not in TEACHING:
        return []
    sc_by = classwork.scopes(c, user)
    rows_ = repo.course_channels(c, sorted(sc_by), user["id"])
    tg = repo.targets(c, [r["id"] for r in rows_])
    return [r for r in rows_ if domain.teacher_covers(sc_by[r["course_id"]], tg[r["id"]])]


def channels(c, user) -> list[dict]:
    mine = _my_channels(c, user)
    tg = repo.targets(c, [r["id"] for r in mine])
    cos = repo.courses(c, [r["course_id"] for r in mine])
    groups = repo.group_names(c, [t["group_id"] for ts in tg.values() for t in ts if t["group_id"]])
    return [{"id": r["id"], "kind": "channel", "course": _course_view(cos[r["course_id"]]), "state": r["state"], "last_at": r["last_at"],
             "unread": r["last_id"] > (r["last_read_id"] or 0), "muted": bool(r["muted"]),
             "targets": [{**t, "group": groups.get(t["group_id"])} for t in tg[r["id"]]]} for r in mine]


def _show(c, user, msgs: list[dict], ctx: dict) -> list[dict]:
    """Messages as the user sees them: a deleted one without its text and files (MSG-04), one a teacher hid with them to
    its author only; never the text before an edit (MSA-10), never a client key."""
    visible = {m["id"] for m in msgs if not m["deleted_at"] and (not m["hidden_at"] or m["author_id"] == user["id"])}
    files = repo.files_of(c, sorted(visible))
    minutes, at = settings(c)["edit_minutes"], now()
    out = []
    for m in msgs:
        shown, mine = m["id"] in visible, m["author_id"] == user["id"]
        out.append({"id": m["id"], "author_id": m["author_id"], "author": m["author"], "mine": mine,
                    "text": m["text"] if shown else None, "files": files.get(m["id"], []) if shown else [],
                    "editable": mine and shown and not m["hidden_at"] and domain.edit_open(m["created_at"], at, minutes),   # the page's «Redaktə et» (UI-02)
                    "created_at": m["created_at"], "edited": bool(m["edited_at"]), "deleted": bool(m["deleted_at"]),
                    "hidden": bool(m["hidden_at"]), "mentions": json.loads(m["mentions"]) if m["mentions"] and not ctx["direct"] else []})
    return out


def _receipt(c, ctx: dict) -> int | None:
    """In a direct conversation, how far the other member has read (decision 10), when the university keeps receipts on."""
    return ctx["other_read"] if ctx["direct"] and settings(c)["read_receipts"] else None


def view(c, user, cid: int, before: int | None = None, after: int | None = None) -> dict:
    """A conversation's page. ``after``: the poll (decision 25), only what came after the message the page holds, the
    revision (an edit or a deletion makes the page read itself again) and the read mark; nothing is written (MSA-50)."""
    ctx = reach(c, user, cid)
    if after is not None:
        new = repo.page(c, cid, None, after, domain.POLL_MAX) if ctx["last_id"] > after else []
        last = new[-1]["id"] if len(new) == domain.POLL_MAX else ctx["last_id"]     # a full page: the next poll goes on from it
        return {"id": cid, "last_id": last, "rev": ctx["rev"], "messages": _show(c, user, new, ctx), "read_up_to": _receipt(c, ctx)}
    msgs = repo.page(c, cid, before, None, domain.PAGE + 1)
    more = len(msgs) > domain.PAGE
    msgs = msgs[-domain.PAGE:] if more else msgs
    why = _write_why(c, user, ctx)
    out = {"id": cid, "kind": "direct" if ctx["direct"] else "channel", "state": ctx["state"], "last_id": ctx["last_id"],
           "rev": ctx["rev"], "messages": _show(c, user, msgs, ctx), "more": more, "can_write": why is None, "why": why,
           "why_text": domain.why(why) if why else None, "read_up_to": _receipt(c, ctx)}
    if ctx["direct"]:
        out.update(other={"id": ctx["other_id"], "full_name": ctx["other_name"], "role": ctx["other_role"]}, muted=bool(ctx["muted"]))
    else:
        read = repo.channel_read(c, cid, user["id"])
        groups = repo.group_names(c, [t["group_id"] for t in ctx["targets"] if t["group_id"]])
        out.update(course=_course_view(ctx["course"]), targets=[{**t, "group": groups.get(t["group_id"])} for t in ctx["targets"]],
                   teacher=ctx["teacher"], muted=bool(read and read["muted"]))
    return out


# ---------------------------------------------------------------- messages (MSG-04, MSG-05, MSG-08)
def _terms(text: str) -> list[str]:
    out: list[str] = []
    for t in engine.tokens(text):
        s = engine.stem(t)
        if len(s) >= domain.TERM_MIN and s not in out:
            out.append(s)
    return out[:MAX_TERMS]


def _member_ids(c, ctx: dict, ids: list[int]) -> bool:
    """Whether each id is a member of the class conversation today (a mention names members only, MSA-23)."""
    teachers: dict[int, list] = {}
    for t, groups, sub in classwork.unit_teachers(c, ctx["course"]["id"]):
        teachers.setdefault(t, []).append((groups, sub))
    for uid in ids:
        if uid in teachers and domain.teacher_covers(teachers[uid], ctx["targets"]):
            continue
        s = classwork.course_students(c, ctx["course"]["id"], uid)
        if not (s and domain.in_target(s[0], ctx["targets"])):
            return False
    return True


def send(c, user, cid: int, body) -> tuple[dict, bool]:
    """A new message (True), or the one this client key already wrote (False, MSA-08). The order of the checks is the
    order of MSA-01: the conversation (404), whether the user may write (403 with the reason), the body (400), the limits
    (429); all under the write lock (MSA-06)."""
    check_open(c)
    repo.lock(c)
    ctx = reach(c, user, cid)
    key, problem = domain.key_input(body.get("key"))
    old = repo.by_key(c, user["id"], key) if key and not problem else None
    if old:
        if old["conversation_id"] != cid:
            raise HTTPError(400, E("Yanlış dəyər: {field}", field="key"))
        return _one(c, user, old["id"], ctx), False
    why = _write_why(c, user, ctx)
    if why:
        _refuse(why)
    if problem:
        raise HTTPError(400, problem)
    fids, problem = domain.ids_input(body.get("file_ids"), "file_ids", domain.MAX_FILES)
    if problem:
        raise HTTPError(400, problem)
    text, problem = domain.text_input(body.get("text"), len(fids))
    if problem:
        raise HTTPError(400, problem)
    mentions, problem = domain.ids_input(body.get("mentions"), "mentions", domain.MAX_MENTIONS)
    if problem:
        raise HTTPError(400, problem)
    mentions = [m for m in mentions if m != user["id"]]
    if mentions and (ctx["direct"] or not _member_ids(c, ctx, mentions)):
        raise HTTPError(400, S_("Yalnız bu söhbətin üzvünü qeyd etmək olar"))
    if fids and len(repo.own_free_files(c, user["id"], fids)) != len(fids):
        raise HTTPError(400, S_("Fayl tapılmadı və ya artıq başqa mesajdadır"))      # someone else's id reads the same (MSA-15)
    if ctx["direct"] and user["role"] == "student" and domain.wait_reply(repo.recent_authors(c, cid, domain.WAIT_REPLY), user["id"]):
        _refuse("wait_reply")
    if domain.repeated(repo.recent_texts(c, cid, domain.REPEATS), user["id"], text):
        raise HTTPError(400, S_("Eyni mesajı təkrar-təkrar göndərmək mümkün deyil"))
    _limit(c, "msg_send", user["id"])
    _limit(c, "msg_day", user["id"])
    at = iso(now())
    mid = repo.add_message(c, cid, user["id"], text, json.dumps(mentions) if mentions else None, key, at)
    repo.attach(c, mid, fids)
    repo.set_terms(c, cid, mid, _terms(text))
    repo.sent(c, cid, mid, user["id"], at, ctx["direct"])
    comms.withdraw_own(c, link(cid), user["id"], KINDS)          # MSG-R4: who answers has read what came before
    if ctx["direct"]:
        if repo.notice_direct(c, cid, ctx["other_id"], mid):     # decision 14: one notice until they read (MSG-10)
            store.notify(c, ctx["other_id"], "dm", T3("{name} sizə yazdı", name=Lit(user["full_name"] or "")), "", link(cid), email=False)
    else:                                                        # MSA-22: one row, the job tells the members
        repo.add_notice(c, cid, mid, user["id"], json.dumps(mentions) if mentions else None, ctx["teacher"], at)
    return _one(c, user, mid, ctx), True


def link(cid: int) -> str:
    return f"/messages/{cid}"


def _one(c, user, mid: int, ctx: dict) -> dict:
    return _show(c, user, [repo.message(c, mid)], ctx)[0]


def _mine(c, user, mid: int) -> tuple[dict, dict]:
    """(message, conversation) of a message the user reads; 404 otherwise. The conversation is found from the message and
    the membership checked after (MSA-01); only its author changes it. An exam answers 403 ``exam`` first (MSA-09)."""
    check_exam(c, user)
    m = repo.message(c, mid)
    if not m:
        raise HTTPError(404, GONE_MESSAGE)
    try:
        ctx = reach(c, user, m["conversation_id"])
    except HTTPError:
        raise HTTPError(404, GONE_MESSAGE) from None
    if m["author_id"] != user["id"]:
        _refuse("not_author")
    return m, ctx


def edit(c, user, mid: int, body) -> dict:
    """The author's new text within the university's edit window (decision 9: «redaktə olunub», the earlier text kept for
    a report only, MSA-10)."""
    check_open(c)
    repo.lock(c)
    m, ctx = _mine(c, user, mid)
    if m["deleted_at"] or m["hidden_at"]:
        _refuse("gone")
    if not domain.edit_open(m["created_at"], now(), settings(c)["edit_minutes"]):
        _refuse("edit_window")
    if len(domain.earlier(m["first_text"])) >= domain.MAX_EDITS:
        _refuse("edit_limit")
    why = _write_why(c, user, ctx)
    if why:
        _refuse(why)
    text, problem = domain.text_input(body.get("text"), len(repo.files_of(c, [mid]).get(mid, [])))
    if problem:
        raise HTTPError(400, problem)
    if text != m["text"]:
        repo.edit(c, mid, text, iso(now()))
        repo.set_terms(c, m["conversation_id"], mid, _terms(text))
        repo.bump(c, m["conversation_id"])
    return _one(c, user, mid, ctx)


def delete(c, user, mid: int) -> dict:
    """The author's message, at any time: «silinib» to everyone, its text and files no longer given (the text stays on the
    server for the report window, final plan §1.6), out of the search."""
    check_open(c)
    repo.lock(c)
    m, ctx = _mine(c, user, mid)
    if not m["deleted_at"]:
        repo.delete(c, mid, iso(now()))
        repo.set_terms(c, m["conversation_id"], mid, [])
        repo.bump(c, m["conversation_id"])
    return _one(c, user, mid, ctx)


def read(c, user, cid: int, upto) -> dict:
    """The read mark up to ``upto`` (default: the last message); written only when it moves forward (MSA-50)."""
    ctx = reach(c, user, cid)
    if upto is not None and (not isinstance(upto, int) or isinstance(upto, bool) or upto < 0):
        raise HTTPError(400, E("Yanlış dəyər: {field}", field="up_to"))
    mark = ctx["last_id"] if upto is None else min(upto, ctx["last_id"])
    if mark:
        told = ctx["notified_id"] if ctx["direct"] else ((repo.channel_read(c, cid, user["id"]) or {}).get("notified_id") or 0)
        moved = (repo.read_direct if ctx["direct"] else repo.read_channel)(c, cid, user["id"], mark)
        if moved and mark >= told:                               # MSA-21: their own notice only, the class's others stay
            comms.withdraw_own(c, link(cid), user["id"], KINDS)
    return {"id": cid, "read_up_to": mark}


def mute(c, user, cid: int, muted) -> dict:
    ctx = reach(c, user, cid)
    if not isinstance(muted, bool):
        raise HTTPError(400, E("Yanlış dəyər: {field}", field="muted"))
    (repo.mute_direct if ctx["direct"] else repo.mute_channel)(c, cid, user["id"], muted)
    return {"id": cid, "muted": muted}


# ---------------------------------------------------------------- class conversations (MSG-05)
def channel_options(c, user) -> list[dict]:
    """The classes a teacher may open a conversation for (their scope: a group, a subgroup, the whole course for the course's
    teacher without units), each with the conversation it already has."""
    sc_by = classwork.scopes(c, user)
    if not sc_by:
        return []
    cos = repo.courses(c, sorted(sc_by))
    held = {(t["course_id"], t["group_id"], t["subgroup"]): t["conversation_id"] for t in repo.course_targets(c, sorted(sc_by))}
    opts: list[tuple[int, int, int | None]] = []
    for cid, sc in sc_by.items():
        for groups, sub in sc:
            if not groups and sub is None:
                opts.append((cid, 0, None))
                groups = sorted({s["group_id"] for s in classwork.course_students(c, cid) if s["group_id"]})
            opts += [(cid, g, sub) for g in groups]
    names = repo.group_names(c, [g for _, g, _ in opts if g])
    seen, out = set(), []
    for cid, g, sub in opts:
        if (cid, g, sub) in seen:
            continue
        seen.add((cid, g, sub))
        out.append({"course": _course_view(cos[cid]), "group_id": g, "group": names.get(g), "subgroup": sub,
                    "conversation_id": held.get((cid, g, sub))})
    return sorted(out, key=lambda x: (x["course"]["code"] or "", x["group"] or "", x["subgroup"] or 0))


def open_channel(c, user, body) -> int:
    """A class conversation of the teacher's own classes (MSA-04: every class inside their scope; another's is 404); a
    class already in a conversation is 409."""
    check_open(c)
    repo.lock(c)
    course_id = body.get("course_id")
    co = repo.course(c, course_id) if isinstance(course_id, int) and not isinstance(course_id, bool) and 0 < course_id < 2 ** 63 else None
    sc = classwork.scope(c, user, co) if co and co["active"] else None
    if not co or not sc:
        raise HTTPError(404, S_("Fənn tapılmadı"))
    targets, problem = domain.targets_input(body.get("targets"))
    if problem:
        raise HTTPError(400, problem)
    known = {s["group_id"] for s in classwork.course_students(c, co["id"])}
    if not all(domain.target_covered(t, sc) and (t[0] == 0 or t[0] in known or any(t[0] in g for g, _ in sc)) for t in targets):
        raise HTTPError(404, S_("Sinif tapılmadı"))
    if repo.taken(c, co["id"], targets):
        raise HTTPError(409, S_("Bu sinfin söhbəti artıq var"))
    return repo.add_channel(c, co["id"], user["id"], iso(now()), targets)


def set_state(c, user, cid: int, state) -> dict:
    """A class conversation's teacher pauses it (only teachers write), opens it again or archives it (read-only for good)."""
    check_open(c)
    repo.lock(c)
    ctx = reach(c, user, cid)
    if ctx["direct"]:
        raise HTTPError(404, GONE)
    if not ctx["teacher"]:
        raise HTTPError(403, "Bu bölməyə giriş icazəniz yoxdur")
    if state not in domain.STATES:
        raise HTTPError(400, E("Yanlış dəyər: {field}", field="state"))
    if state != ctx["state"]:
        if (ctx["state"], state) not in domain.MOVES:
            raise HTTPError(409, S_("Arxivlənmiş söhbət yenidən açılmır"))
        repo.set_state(c, cid, state)
    return {"id": cid, "state": state}


def _people_of(c, course_id: int, targets: list[dict]) -> tuple[list[int], list[dict]]:
    """A class conversation's members today: (the teachers whose scope holds one of its classes, its classes' students)."""
    teachers: dict[int, list] = {}
    for t, groups, sub in classwork.unit_teachers(c, course_id):
        teachers.setdefault(t, []).append((groups, sub))
    return ([t for t, sc in teachers.items() if domain.teacher_covers(sc, targets)],
            [s for s in classwork.course_students(c, course_id) if domain.in_target(s, targets)])


def members(c, user, cid: int) -> list[dict]:
    """A class conversation's members today (the mention list): its teachers and its students, a name and a role each; its
    teachers also see whom they silenced here and until when (MSG-14)."""
    ctx = reach(c, user, cid)
    if ctx["direct"]:
        raise HTTPError(404, GONE)
    ids, students = _people_of(c, ctx["course"]["id"], ctx["targets"])
    names = repo.names(c, ids)
    quiet = repo.silenced(c, cid, iso(now())) if ctx["teacher"] else {}
    out = [{"id": t, "full_name": names[t]["full_name"], "role": "teacher"} for t in sorted(ids, key=lambda x: names[x]["full_name"] or "")]
    return out + [{"id": s["id"], "full_name": s["full_name"], "role": "student",
                   **({"silenced_until": quiet.get(s["id"])} if ctx["teacher"] else {})} for s in students]


# ---------------------------------------------------------------- search (MSG-07)
def search(c, user, q) -> dict:
    """The user's own conversations' visible messages holding every term of ``q`` (a stem: «imtahan» finds «imtahanda»),
    the newest 30 (MSA-51). Another's conversation never: the conversations are the user's, read now."""
    check_exam(c, user)
    q, problem = domain.query_input(q)
    if problem:
        raise HTTPError(400, problem)
    terms = domain.query_terms([engine.stem(t) for t in engine.tokens(q)])
    cids = repo.direct_ids(c, user["id"]) + [r["id"] for r in _my_channels(c, user)]
    found = repo.search(c, cids, terms, 30)
    return {"items": [{**x, "conversation_id": m["conversation_id"]} for m, x in zip(found, _show(c, user, found, {"direct": True}), strict=True)]}


# ---------------------------------------------------------------- files (MSG-06)
def keep_upload(c, user, up: dict) -> dict:
    check_exam(c, user)
    return classwork.keep_upload(c, user, up, purpose="message")


def file_for(c, user, fid: int) -> dict:
    """A message file: an upload not sent to its owner only; a sent one to the conversation's members today, never once
    its message is deleted, to its author only while a teacher hides it (MSA-15). 404 otherwise."""
    check_exam(c, user)
    f = repo.file(c, fid)
    if not f or (f["message_id"] is None and f["owner_id"] != user["id"]):
        raise HTTPError(404, GONE_FILE)
    if f["message_id"] is not None:
        if f["deleted_at"] or (f["hidden_at"] and f["author_id"] != user["id"]):
            raise HTTPError(404, GONE_FILE)
        try:
            reach(c, user, f["conversation_id"])
        except HTTPError:
            raise HTTPError(404, GONE_FILE) from None
    return f


def clean_files(c) -> str:
    """Hourly: message uploads never sent within a day; their blobs when no row names them and nothing wrote them in the
    last day (classwork's rule, SA-17)."""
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


# ---------------------------------------------------------------- the badge (MSG-09)
def unread(c, user) -> int:
    """The badge: the unread messages of the person's direct conversations and the class conversations with something
    unread, the muted ones left out; a fixed number of queries, whatever the number of conversations."""
    if user["role"] not in INBOX:
        return 0
    return repo.unread_direct(c, user["id"]) + sum(1 for r in _my_channels(c, user) if r["last_id"] > (r["last_read_id"] or 0) and not r["muted"])


# ---------------------------------------------------------------- notifications (MSG-10, MSG-11)
NOTIFY_PART = 200                                   # members told in one transaction of messaging.notify
NOTIFY_RUN = 20                                     # conversations per run


def notify_channels(c) -> str:
    """Every 30 s: the class conversations with new messages, the one waiting longest first. Each member who has read
    what they were last told of, who is not muting it (a teacher's mention reaches them anyway) and did not write the
    messages is told once (MSA-22, MSA-23), NOTIFY_PART members a transaction; the push says only «Sinif söhbətləri» and
    the e-mail never goes (MSA-20). A member read now is told no more (the marks are read in each part)."""
    told = 0
    for _ in range(NOTIFY_RUN):
        head = repo.notice_head(c)
        if not head:
            break
        cid, upto = head["conversation_id"], head["upto"]
        conv = repo.conversation(c, cid)
        co = repo.course(c, conv["course_id"]) if conv else None
        if co:
            found = [{**n, "mentions": json.loads(n["mentions"]) if n["mentions"] else []} for n in repo.notices(c, cid, upto)]
            teachers, students = _people_of(c, co["id"], repo.targets(c, [cid])[cid])
            people = sorted({*teachers, *(x["id"] for x in students)})
            for i in range(0, len(people), NOTIFY_PART):
                repo.lock(c)
                reads = repo.channel_reads_of(c, cid)
                plain: list[int] = []
                named: list[int] = []
                marks: list[tuple[int, int]] = []
                for uid in people[i:i + NOTIFY_PART]:
                    tell, mentioned, top = domain.channel_tell(uid, found, reads.get(uid))
                    if tell:
                        (named if mentioned else plain).append(uid)
                        marks.append((uid, top))
                code = Lit(co["code"] or co["name"] or "")
                if plain:
                    store.notify(c, plain, "channel", T3("{code}: sinif söhbətində yeni mesaj", code=code), "", link(cid), email=False)
                if named:
                    store.notify(c, named, "channel", T3("{code}: sinif söhbətində sizi qeyd etdilər", code=code), "", link(cid), email=False)
                repo.mark_notified(c, cid, marks)
                told += len(marks)
                c.commit()
        repo.lock(c)
        repo.drop_notices(c, cid, upto)
        c.commit()
    return f"told {told}"


DIGEST_HOUR = 8                                     # the digest goes from 08:00 local time, once a day


def digest(c) -> str:
    """Hourly, once a day per person from DIGEST_HOUR: to whoever chose e-mail for «Şəxsi mesajlar», the numbers of their
    unread direct messages and of the class conversations told and not read, when something came since the last one
    (MSG-11). Numbers and a link only: no name, course or text leaves the server (MSA-24); an inactive account gets none
    (comms.email_wanted), and none goes while messaging is switched off."""
    t = now()
    if t.hour < DIGEST_HOUR:
        return "waiting for the morning"
    if not settings(c)["enabled"]:
        return "messaging is off"
    day = t.date().isoformat()
    found = {x["user_id"]: x for x in repo.unread_people(c)}
    wanted = comms.email_wanted(c, sorted(found), "dm")
    last = repo.digests(c, [w["id"] for w in wanted])
    sent = 0
    repo.lock(c)
    for w in wanted:
        x, d = found[w["id"]], last.get(w["id"])
        if d and (d["day"] == day or d["upto"] >= x["top"]):
            continue
        params = {"title": T3("Zəka: oxunmamış mesajlarınız var"),
                  "body": T3("Oxunmamış şəxsi mesajlar: {direct}. Yeni mesajı olan sinif söhbətləri: {channels}.",
                             direct=x["direct"], channels=x["channels"]), "link": "/messages"}
        if comms.queue_to(c, w["email"], "dm", "notification", params, w["lang"], user_id=w["id"]):
            repo.digest_sent(c, w["id"], day, x["top"])
            sent += 1
    c.commit()
    return f"digests {sent}"


# ---------------------------------------------------------------- reports (MSG-12)
def report(c, user, mid: int, body) -> tuple[dict, bool]:
    """A member's report of a message in a conversation they read (another's message only; a deleted one while its text
    is kept). The copy is frozen now: the message as it is, with the text before an edit, and AROUND messages before and
    after it (MSA-14); a repeat is the report there is (False). The academic offices that may review it are told."""
    repo.lock(c)
    m = repo.message(c, mid)
    if not m:
        raise HTTPError(404, GONE_MESSAGE)
    try:
        ctx = reach(c, user, m["conversation_id"])
    except HTTPError as ex:
        if ex.code == "exam":
            raise
        raise HTTPError(404, GONE_MESSAGE) from None
    old = repo.report_of(c, mid, user["id"])
    if old:
        return {"id": old["id"], "status": old["status"]}, False
    if m["author_id"] == user["id"]:
        raise HTTPError(400, S_("Öz mesajınızdan şikayət etmək mümkün deyil"))
    if m["blanked_at"]:                                          # SEC-MSG-2: a deleted message of files only is reported too
        raise HTTPError(409, S_("Bu mesajın mətni artıq saxlanmır"))
    reason = body.get("reason")
    if reason not in domain.REASONS:
        raise HTTPError(400, E("Yanlış dəyər: {field}", field="reason"))
    note, problem = domain.note_input(body.get("note"), 0, domain.NOTE_MAX, "note")
    if problem:
        raise HTTPError(400, problem)
    _limit(c, "msg_report", user["id"])
    cid = m["conversation_id"]
    near = repo.around(c, cid, mid, domain.AROUND)
    files = [{"id": f["id"], "filename": f["filename"], "size": f["size"]} for f in repo.files_of(c, [mid]).get(mid, [])]
    copy = domain.snapshot(near, mid, user["id"], m["author_id"], ctx["direct"], files)
    members_ = [ctx["other_id"], user["id"]] if ctx["direct"] else _people_of(c, ctx["course"]["id"], ctx["targets"])[0]
    facs = repo.faculties_of(c, [user["id"], m["author_id"]])
    author = repo.person(c, m["author_id"])
    r = {"message_id": mid, "conversation_id": cid, "kind": "direct" if ctx["direct"] else "channel", "reporter_id": user["id"],
         "author_id": m["author_id"], "reason": reason, "note": note, "snapshot": json.dumps(copy, ensure_ascii=False),
         "parties": json.dumps(domain.parties(user["id"], m["author_id"], members_, [x["author_id"] for x in near])),
         "faculties": json.dumps(sorted(set(facs.values()))), "author_student": int(bool(author and author["role"] == "student")),
         "created_at": iso(now())}
    rid = repo.add_report(c, r)
    told = [x["id"] for x in repo.moderators(c) if domain.moderator_sees(_parsed(r), x["id"], *_scope_of(x))]
    if told:
        store.notify(c, told, "moderation", T3("Yeni mesaj şikayəti"), "", QUEUE)
    return {"id": rid, "status": "open"}, True


QUEUE = "/staff/messages/reports"


def _parsed(r: dict) -> dict:
    return {**r, "parties": json.loads(r["parties"]), "faculties": json.loads(r["faculties"])}


def _scope_of(m: dict) -> tuple[bool, set[int]]:
    """(university-wide, faculties) of an academic office: its primary role or a grant without a scope is the whole
    university, a faculty grant that faculty (legacy.common.covers' rule)."""
    return (m["primary"] or any(g["scope_type"] is None for g in m["grants"]),
            {g["scope_id"] for g in m["grants"] if g["scope_type"] == "faculty"})


def _moderator(c, user) -> tuple[bool, set[int]]:
    grants = [g for g in repo.grants(c, user["id"]) if g["role"] == "academic_office"]
    return _scope_of({"primary": user.get("primary_role", user["role"]) == "academic_office", "grants": grants})


# ---------------------------------------------------------------- the review (MSG-13)
def _report_for(c, user, rid: int) -> dict:
    """A report the academic office reviews, or 404 like one that does not exist: one of its parties never sees it
    (MSA-11), a faculty's office only those of its faculty's students."""
    r = repo.report(c, rid)
    if not r or not domain.moderator_sees(_parsed(r), user["id"], *_moderator(c, user)):
        raise HTTPError(404, GONE_REPORT)
    return r


def _report_view(r: dict, user) -> dict:
    """A report without its copy, its note or anyone's id (MSA-12, MSA-19)."""
    return {"id": r["id"], "kind": r["kind"], "reason": r["reason"], "reason_label": domain.REASONS[r["reason"]], "status": r["status"],
            "created_at": r["created_at"], "opened_at": r["opened_at"], "mine": r["opened_by"] == user["id"], "outcome": r["outcome"],
            "restrict_days": r["restrict_days"], "decided_at": r["decided_at"], "student": bool(r["author_student"])}


def reports(c, user, closed: bool, before: str | None) -> dict:
    """The queue of the reports the user reviews: those open or under review, the oldest first, or the closed ones, 50 a
    page, the newest first. No text, no copy, no person (decision 21)."""
    me, scope = user["id"], _moderator(c, user)
    found = repo.closed_reports(c, before, 200) if closed else repo.reports(c, ("open", "reviewing"))
    mine = [r for r in found if domain.moderator_sees(_parsed(r), me, *scope)]
    page = mine[:50]
    return {"items": [_report_view(r, user) for r in page], "more": closed and len(found) == 200 or len(mine) > 50}


def report_view(c, user, rid: int) -> dict:
    return _report_view(_report_for(c, user, rid), user)


def report_badge(c, user) -> int:
    """The academic office's badge: the open reports it reviews (MSA-11: one it is a party of is not counted)."""
    me, scope = user["id"], _moderator(c, user)
    return sum(1 for r in repo.reports(c, ("open",)) if domain.moderator_sees(_parsed(r), me, *scope))


def _copy_view(snapshot: str | None) -> list[dict]:
    out = []
    for x in json.loads(snapshot) if snapshot else []:
        who = T3("Üzv {n}", n=x["n"]) if x["who"] == "member" else lit3(x["name"] or "")
        out.append({**{k: v for k, v in x.items() if k not in ("name", "n")}, "who": who, "party": x["who"]})
    return out


def _review_alert(c, user):
    """MSA-12: a moderator past the hourly number of readings: the university-wide academic office and the administrators
    are told, once an hour, without the text, the report or the person."""
    at = now()
    if not repo.once(c, "msg_review", user["id"], at.strftime("%Y-%m-%dT%H"), iso(at)):
        return
    office = [m["id"] for m in repo.moderators(c) if _scope_of(m)[0] and m["id"] != user["id"]]
    title = T3("Mesaj şikayətlərinin saatlıq açılma həddi aşıldı")
    if office:
        store.notify(c, office, "moderation", title, "", QUEUE)
    admins = repo.admins(c)
    if admins:
        store.notify(c, admins, "security", title, "", "/admin/audit")


def _reviewing(c, user, rid: int, step: str) -> dict:
    """The report under the write lock, open or under review by the user; closed is 409, another's review 409."""
    r = _report_for(c, user, rid)
    if r["status"] == "closed":
        raise HTTPError(409, S_("Şikayət artıq bağlanıb"))
    if r["status"] == "reviewing" and r["opened_by"] != user["id"]:
        raise HTTPError(409, S_("Bu şikayətə başqa moderator baxır"))
    if step != "open" and r["status"] != "reviewing":
        raise HTTPError(409, S_("Əvvəlcə şikayəti səbəb yazaraq açın"))
    return r


def _read_limit(c, user):
    if not LIMITS["msg_review"].hit(f"u{user['id']}", conn=c):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.", kept=lambda c2: _review_alert(c2, user))


def open_report(c, user, rid: int, body) -> dict:
    """The copy, to the moderator who opens it with a reason (decision 21: at least 10 characters), each reading an audit
    row (MSA-12; the reason and the report's number only, MSA-13); the rest of the conversation is never read."""
    repo.lock(c)
    r = _reviewing(c, user, rid, "open")
    reason, problem = domain.note_input(body.get("reason"), *domain.OPEN_REASON, "reason")
    if problem:
        raise HTTPError(400, problem)
    _read_limit(c, user)
    if r["status"] == "open":
        repo.review(c, rid, user["id"], iso(now()), reason or "")
        r = repo.report(c, rid)
    store.audit(c, user["id"], "messaging_review", "message_report", f"#{rid} · {reason}")
    copy = repo.report_copy(c, rid)
    return {**_report_view(r, user), "note": copy["note"], "copy": _copy_view(copy["snapshot"])}


def decide(c, user, rid: int, body) -> dict:
    """The moderator's decision on the report they opened (MSG-13): unfounded, a warning, or a restriction of a student's
    writing for 7 or 30 days (MSA-18: never a teacher, never automatic). The reporter hears «baxıldı», the author only
    of a measure, without the reporter, the message or its time (MSA-19, decision 22)."""
    repo.lock(c)
    r = _reviewing(c, user, rid, "decide")
    outcome, days = body.get("outcome"), body.get("days")
    if outcome not in domain.OUTCOMES:
        raise HTTPError(400, E("Yanlış dəyər: {field}", field="outcome"))
    if outcome == "restrict" and not r["author_student"]:
        raise HTTPError(400, S_("Yazma məhdudiyyəti yalnız tələbəyə tətbiq olunur"))
    if outcome == "restrict" and days not in domain.RESTRICT_DAYS:
        raise HTTPError(400, E("Yanlış dəyər: {field}", field="days"))
    note, problem = domain.note_input(body.get("note"), 0, domain.NOTE_MAX, "note")
    if problem:
        raise HTTPError(400, problem)
    t = now()
    repo.decide(c, rid, user["id"], iso(t), outcome, days if outcome == "restrict" else None, note, None)
    store.audit(c, user["id"], "messaging_decision", "message_report", f"#{rid} · {outcome}")
    store.notify(c, r["reporter_id"], "moderation", T3("Şikayətinizə baxıldı"), "", "/messages")
    if outcome == "warning":
        store.notify(c, r["author_id"], "moderation", T3("Mesajlaşma qaydalarının pozulmasına görə xəbərdarlıq aldınız"), "", "/messages")
    elif outcome == "restrict":
        until = t + timedelta(days=days)
        repo.add_restriction(c, r["author_id"], iso(until), rid, user["id"], iso(t))
        store.notify(c, r["author_id"], "moderation", T3("Mesaj yazmaq hüququnuz {date} tarixinədək məhdudlaşdırılıb", date=date3(until)),
                     "", "/messages")
    return _report_view(repo.report(c, rid), user)


def incident(c, user, rid: int, body) -> dict:
    """An incident (MSA-16; the second factor in prod): the report is closed as one, its conversation kept from the purge
    for a year (HOLD), and only the command `manage.py messaging-extract` reads beyond the copy, audited."""
    repo.lock(c)
    r = _reviewing(c, user, rid, "incident")
    note, problem = domain.note_input(body.get("note"), 0, domain.NOTE_MAX, "note")
    if problem:
        raise HTTPError(400, problem)
    t = now()
    repo.decide(c, rid, user["id"], iso(t), "incident", None, note, iso(t + domain.HOLD))
    store.audit(c, user["id"], "messaging_incident", "message_report", f"#{rid}")
    store.notify(c, r["reporter_id"], "moderation", T3("Şikayətinizə baxıldı"), "", "/messages")
    return _report_view(repo.report(c, rid), user)


def report_file(c, user, rid: int, fid: int) -> dict:
    """A file of the reported message, to the moderator reviewing it, each download a reading (MSA-17); a file of another
    message, of a report closed or not opened by the user: 404."""
    repo.lock(c)
    r = _report_for(c, user, rid)
    f = repo.file(c, fid)
    if r["status"] != "reviewing" or r["opened_by"] != user["id"] or not f or f["message_id"] != r["message_id"]:
        raise HTTPError(404, GONE_FILE)
    _read_limit(c, user)
    store.audit(c, user["id"], "messaging_review", "message_report", f"#{rid} · file")
    return f


# ---------------------------------------------------------------- a teacher's moderation (MSG-14)
def _class_teacher(c, user, cid: int, gone: str) -> dict:
    ctx = reach(c, user, cid)
    if ctx["direct"]:
        raise HTTPError(404, gone)
    if not ctx["teacher"]:
        raise HTTPError(403, "Bu bölməyə giriş icazəniz yoxdur")
    return ctx


def hide(c, user, mid: int) -> dict:
    """A class conversation's teacher hides a student's message: «müəllim gizlətdi» to the members, its text to its author
    (decision 19); never a teacher's, never in a direct conversation (404)."""
    repo.lock(c)
    m = repo.message(c, mid)
    if not m:
        raise HTTPError(404, GONE_MESSAGE)
    try:
        ctx = _class_teacher(c, user, m["conversation_id"], GONE_MESSAGE)
    except HTTPError as ex:
        if ex.status == 404 and ex.code != "exam":
            raise HTTPError(404, GONE_MESSAGE) from None
        raise
    author = repo.person(c, m["author_id"])
    if not author or author["role"] != "student":
        raise HTTPError(403, S_("Yalnız tələbənin mesajını gizlətmək olar"), code="not_student")
    if m["deleted_at"]:
        _refuse("gone")
    if repo.hide(c, mid, user["id"], iso(now())):
        repo.set_terms(c, m["conversation_id"], mid, [])
        repo.bump(c, m["conversation_id"])
    return _one(c, user, mid, ctx)


def silence(c, user, cid: int, body) -> dict:
    """A class conversation's teacher stops a student's writing in it for 7 days (0: lifts it); the student reads on and
    still writes to the teacher directly and reports (MSA-18)."""
    repo.lock(c)
    ctx = _class_teacher(c, user, cid, GONE)
    sid, days = body.get("user_id"), body.get("days")
    if days not in domain.SILENCE_DAYS or isinstance(days, bool):
        raise HTTPError(400, E("Yanlış dəyər: {field}", field="days"))
    one = classwork.course_students(c, ctx["course"]["id"], sid) if isinstance(sid, int) and not isinstance(sid, bool) and 0 < sid < 2 ** 63 else []
    if not (one and domain.in_target(one[0], ctx["targets"])):
        raise HTTPError(404, S_("Şəxs tapılmadı"))
    until = iso(now() + timedelta(days=days)) if days else None
    repo.silence(c, cid, sid, until, user["id"])
    return {"user_id": sid, "silenced_until": until}


# ---------------------------------------------------------------- retention and erasure (MSG-15)
PURGE_BATCH = 500


def _batches(c, find, act) -> int:
    """Each batch in its own short write transaction (the purge never holds the write lock for long)."""
    n = 0
    while True:
        repo.lock(c)
        ids = find()
        if ids:
            act(ids)
        c.commit()
        n += len(ids)
        if len(ids) < PURGE_BATCH:
            return n


def purge(c, keep_days: int) -> str:
    """retention.purge (decision 23, MSA-37): messages older than the university's period with their terms and files'
    links; a deleted message's text and the text before an edit after KEEP_GONE; a closed report's copy KEEP_COPY after
    its decision (an incident's when its hold ends) and the report after the period; ended restrictions; direct
    conversations left empty. A report under review keeps its message, an incident its conversation (MSA-16, MSA-17).
    Then the files no message holds any more go with their blobs (messaging.files)."""
    t = now()
    at, cutoff, gone = iso(t), iso(t - timedelta(days=keep_days)), iso(t - domain.KEEP_GONE)
    held_, kept = repo.held(c, at), repo.under_review(c)
    c.commit()
    old = _batches(c, lambda: repo.old_messages(c, cutoff, held_, kept, PURGE_BATCH), lambda ids: repo.drop_messages(c, ids))
    blank = _batches(c, lambda: repo.gone_messages(c, gone, held_, kept, PURGE_BATCH), lambda ids: repo.blank_messages(c, ids, at))
    first = _batches(c, lambda: repo.edited_messages(c, gone, held_, kept, PURGE_BATCH), lambda ids: repo.forget_first(c, ids))
    repo.lock(c)
    copies = repo.drop_copies(c, iso(t - domain.KEEP_COPY), at)
    reports_ = repo.drop_reports(c, cutoff, at)
    ended = repo.drop_restrictions(c, cutoff)
    c.commit()
    empty = _batches(c, lambda: repo.empty_directs(c, cutoff, held_, PURGE_BATCH), lambda ids: repo.drop_conversations(c, ids))
    files = clean_files(c)
    return (f"messages {old} · deleted texts {blank} · earlier texts {first} · report copies {copies} · reports {reports_} "
            f"· restrictions {ended} · conversations {empty} · {files}")


def erase(c, uid: int) -> int:
    """An approved erasure (MSA-36): the person's messages in class conversations become «silinib» (text, the text before
    an edit, mentions, terms and files, which messaging.files deletes); in a direct conversation they stay, the author
    anonymised with the users row (the other member's record). A message under report or in an incident's conversation is
    «silinib» to the members at once, its text and files kept for the report (MSG-R3); the purge blanks it once the report
    closes or the hold ends. Called by identity.privacy in the erasure's transaction."""
    at = iso(now())
    kept, held_ = set(repo.under_review(c)), set(repo.held(c, at))
    mine = repo.channel_messages_of(c, uid)
    ids = [m["id"] for m in mine if m["id"] not in kept and m["conversation_id"] not in held_]
    keep = [m["id"] for m in mine if m["id"] in kept or m["conversation_id"] in held_]
    for i in range(0, len(ids), PURGE_BATCH):
        repo.blank_messages(c, ids[i:i + PURGE_BATCH], at)
    for i in range(0, len(keep), PURGE_BATCH):
        repo.retire(c, keep[i:i + PURGE_BATCH], at)
    for cid in sorted({m["conversation_id"] for m in mine}):     # a member's open page reads itself again
        repo.bump(c, cid)
    return len(ids) + len(keep)


# ---------------------------------------------------------------- the administrator, ops (MSG-16, MSA-11, MSA-33)
def totals(c) -> dict:
    """The university's totals only (MSA-33): no person, pair, course or group."""
    t = now()
    return {k: int(v) for k, v in repo.totals(c, iso(t), iso(t - timedelta(days=30))).items()}


def unseen(c) -> int:
    """MSA-11: the reports under review or waiting that no active academic office may review (all of them are parties,
    or no office covers the faculty): ops.check names their number, never one of them."""
    mods = [(m["id"], _scope_of(m)) for m in repo.moderators(c)]
    return sum(1 for r in repo.reports(c, ("open", "reviewing"))
               if not any(domain.moderator_sees(_parsed(r), uid, *scope) for uid, scope in mods))


def extract(c, rid: int, by: int, reason: str) -> tuple[int, dict | None]:
    """MSA-16: `manage.py messaging-extract`: an incident's conversation, only the messages of its reporter and its
    author, for the person the academic office's head named in writing (docs/runbooks/messaging-moderation.md); audited
    with who, the report, the reason and the number of rows. (exit code, the extract)."""
    r = repo.report(c, rid)
    if not r or r["outcome"] != "incident" or not (r["hold_until"] and r["hold_until"] > iso(now())):
        return 2, None
    msgs = repo.conversation_rows(c, r["conversation_id"], [r["reporter_id"], r["author_id"]])
    store.audit(c, by, "messaging_extract", "message_report", f"#{rid} · {reason} · {len(msgs)}")
    return 0, {"report": rid, "kind": r["kind"], "generated_at": iso(now()), "messages": [
        {"id": m["id"], "who": "reporter" if m["author_id"] == r["reporter_id"] else "author", "name": m["author"], "at": m["created_at"],
         "text": m["text"], "before_edit": domain.earlier(m["first_text"]), "edited_at": m["edited_at"], "deleted_at": m["deleted_at"],
         "hidden_at": m["hidden_at"]} for m in msgs]}


# ---------------------------------------------------------------- the demo (SC-03)
def seed_demo(c, spec: dict, at) -> None:
    """The demo's conversations (content/messaging.json), called by ``store.seed_messaging`` only (prod never seeds): each
    message written as ``send`` leaves it (the conversation's marks, the search terms, the author's own read mark) with
    the page's read before each reply, then every member's read mark as the file says. No notice, e-mail or push
    (``channel_notices`` stays empty, ``notified_id`` 0). Deterministic: times from ``at``."""
    people = [p for d in spec["direct"] for p in d["people"]] + [m["from"] for m in spec["channel"]["messages"]] + [spec["channel"]["by"]]
    people += [n for m in spec["channel"]["messages"] for n in m.get("mentions", [])] + list(spec["channel"]["read"])
    uid = repo.ids_by_username(c, people)
    stamp = lambda m: iso(at + timedelta(minutes=m))                         # noqa: E731

    def write(cid: int, direct: bool, msgs: list[dict]) -> list[int]:
        ids: list[int] = []
        for m in msgs:
            who = uid[m["from"]]
            if ids:                                                      # the page the author answers from was read
                (repo.read_direct if direct else repo.read_channel)(c, cid, who, ids[-1])
            mentions = json.dumps([uid[n] for n in m["mentions"]]) if m.get("mentions") else None
            mid = repo.add_message(c, cid, who, m["text"], mentions, None, stamp(m["minutes"]))
            repo.set_terms(c, cid, mid, _terms(m["text"]))
            repo.sent(c, cid, mid, who, stamp(m["minutes"]), direct)
            ids.append(mid)
        return ids

    for d in spec["direct"]:
        a, b = domain.pair(uid[d["people"][0]], uid[d["people"][1]])
        first = d["messages"][0]
        cid = repo.add_direct(c, a, b, uid[first["from"]], stamp(first["minutes"]))
        ids = write(cid, True, d["messages"])
        for name, n in d["read"].items():
            repo.read_direct(c, cid, uid[name], ids[n - 1])
    ch = spec["channel"]
    cls = repo.class_of(c, ch["course"], ch["group"])
    cid = repo.add_channel(c, cls["course_id"], uid[ch["by"]], stamp(ch["minutes"]), [(cls["group_id"], None)])
    ids = write(cid, False, ch["messages"])
    for name, n in ch["read"].items():
        repo.read_channel(c, cid, uid[name], ids[n - 1])


jobs.periodic("messaging.files", timedelta(hours=1), clean_files)
jobs.periodic("messaging.notify", timedelta(seconds=30), notify_channels)
jobs.periodic("messaging.digest", timedelta(hours=1), digest)
