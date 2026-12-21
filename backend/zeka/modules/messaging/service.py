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
from ...core.i18n import S_, E
from ...core.security import LIMITS
from ...core.web import HTTPError
from ...legacy import engine, store
from ...legacy.store import iso, now
from ..classwork import service as classwork
from . import domain, repo

INBOX = ("student", "teacher", "dept_head", "office")
TEACHING = domain.TEACHING
GONE, GONE_MESSAGE, GONE_FILE = S_("Söhbət tapılmadı"), S_("Mesaj tapılmadı"), S_("Fayl tapılmadı")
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
    d = repo.direct_of(c, cid, user["id"])
    if d:
        return {**d, "direct": True}
    conv = repo.conversation(c, cid)
    ch = _channel(c, user, conv) if conv and conv["kind"] == "channel" else None
    if not ch:
        raise HTTPError(404, GONE)
    return ch


def _write_why(c, user, ctx: dict) -> str | None:
    if ctx["direct"]:
        return _pair_why(c, user, {"id": ctx["other_id"], "role": ctx["other_role"], "status": ctx["other_status"]})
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
    repo.lock(c)
    a, b = domain.pair(user["id"], other_id)
    old = repo.direct_between(c, a, b) if user["role"] in INBOX else None
    if old:                                     # a member's own conversation, whether they may write in it today or not
        return old["id"], False
    if user["role"] not in INBOX or _pair_why(c, user, repo.person(c, other_id)):
        raise HTTPError(404, S_("Şəxs tapılmadı"))
    if user["role"] == "student" and not settings(c)["student_dm"]:
        _refuse("dm_off")
    _limit(c, "msg_start", user["id"])
    return repo.add_direct(c, a, b, user["id"], iso(now())), True


def _course_view(co: dict) -> dict:
    return {"id": co["id"], "name": co["name"], "code": co["code"]}


def inbox(c, user, before: tuple[str, int] | None) -> dict:
    """The person's direct conversations, 30 a page, the latest first, and their class conversations."""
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
    out = []
    for m in msgs:
        shown = m["id"] in visible
        out.append({"id": m["id"], "author_id": m["author_id"], "author": m["author"], "mine": m["author_id"] == user["id"],
                    "text": m["text"] if shown else None, "files": files.get(m["id"], []) if shown else [],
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
        return {"id": cid, "last_id": ctx["last_id"], "rev": ctx["rev"], "messages": _show(c, user, new, ctx), "read_up_to": _receipt(c, ctx)}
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
    if domain.repeated(repo.recent_texts(c, cid, user["id"], domain.REPEATS), text):
        raise HTTPError(400, S_("Eyni mesajı təkrar-təkrar göndərmək olmaz"))
    _limit(c, "msg_send", user["id"])
    _limit(c, "msg_day", user["id"])
    at = iso(now())
    mid = repo.add_message(c, cid, user["id"], text, json.dumps(mentions) if mentions else None, key, at)
    repo.attach(c, mid, fids)
    repo.set_terms(c, cid, mid, _terms(text))
    repo.sent(c, cid, mid, user["id"], at, ctx["direct"])
    return _one(c, user, mid, ctx), True


def _one(c, user, mid: int, ctx: dict) -> dict:
    return _show(c, user, [repo.message(c, mid)], ctx)[0]


def _mine(c, user, mid: int) -> tuple[dict, dict]:
    """(message, conversation) of a message the user reads; 404 otherwise. The conversation is found from the message and
    the membership checked after (MSA-01); only its author changes it."""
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
        (repo.read_direct if ctx["direct"] else repo.read_channel)(c, cid, user["id"], mark)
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


def members(c, user, cid: int) -> list[dict]:
    """A class conversation's members today (the mention list): its teachers and its students, a name and a role each."""
    ctx = reach(c, user, cid)
    if ctx["direct"]:
        raise HTTPError(404, GONE)
    teachers: dict[int, list] = {}
    for t, groups, sub in classwork.unit_teachers(c, ctx["course"]["id"]):
        teachers.setdefault(t, []).append((groups, sub))
    ids = [t for t, sc in teachers.items() if domain.teacher_covers(sc, ctx["targets"])]
    names = repo.names(c, ids)
    out = [{"id": t, "full_name": names[t]["full_name"], "role": "teacher"} for t in sorted(ids, key=lambda x: names[x]["full_name"] or "")]
    return out + [{"id": s["id"], "full_name": s["full_name"], "role": "student"}
                  for s in classwork.course_students(c, ctx["course"]["id"]) if domain.in_target(s, ctx["targets"])]


# ---------------------------------------------------------------- search (MSG-07)
def search(c, user, q) -> dict:
    """The user's own conversations' visible messages holding every term of ``q`` (a stem: «imtahan» finds «imtahanda»),
    the newest 30 (MSA-51). Another's conversation never: the conversations are the user's, read now."""
    q, problem = domain.query_input(q)
    if problem:
        raise HTTPError(400, problem)
    terms = domain.query_terms([engine.stem(t) for t in engine.tokens(q)])
    cids = repo.direct_ids(c, user["id"]) + [r["id"] for r in _my_channels(c, user)]
    found = repo.search(c, cids, terms, 30)
    ctxs = {cid: {"direct": True} for cid in cids}
    return {"items": [{**_show(c, user, [m], ctxs[m["conversation_id"]])[0], "conversation_id": m["conversation_id"]} for m in found]}


# ---------------------------------------------------------------- files (MSG-06)
def keep_upload(c, user, up: dict) -> dict:
    return classwork.keep_upload(c, user, up, purpose="message")


def file_for(c, user, fid: int) -> dict:
    """A message file: an upload not sent to its owner only; a sent one to the conversation's members today, never once
    its message is deleted, to its author only while a teacher hides it (MSA-15). 404 otherwise."""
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


jobs.periodic("messaging.files", timedelta(hours=1), clean_files)
