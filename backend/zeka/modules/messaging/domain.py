"""Messaging (Task 52): the rules of conversations and messages. No I/O.

A direct conversation joins two people: a student and a teacher who teaches them today, or two members of staff whose
work meets (``staff_pair``); never two students (decision 3). A channel is a class conversation a teacher opens for the
classes they teach (``target_covered``): its members are computed at every request. Who may write is decided at every
write (``WHY``): reading a direct conversation needs only membership, writing needs the relation today.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta

from ...core.i18n import S_, E

TEXT_MAX = 4000
MAX_FILES = 5                                    # files of one message (decision 8)
MAX_MENTIONS = 5                                 # MSA-23
MAX_TARGETS = 20
WAIT_REPLY = 5                                   # a student's messages in a row without an answer (decision 20)
REPEATS = 3                                      # the same text in a row (decision 20)
MAX_EDITS = 10                                   # edits of one message: each earlier text is kept (SEC-MSG-1)
SEP = "\x1e"                                     # between the earlier texts: a Cc character no text may hold (MSA-31)
PAGE = 30
POLL_MAX = 100
QUERY_MAX, QUERY_TERMS, TERM_MIN = 100, 5, 2     # MSA-51
TEACHING = ("teacher", "dept_head")
STAFF_PAIR_ROLES = (*TEACHING, "office")
KEY = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
# Cc except newline and tab, and the characters that turn a line around or hide text (MSA-31)
_HIDDEN = {chr(x) for x in (*range(0x202A, 0x202F), *range(0x2066, 0x206A), *range(0x200B, 0x2010))}

# why a person may not write (403 with this code; the page shows the text in place of the input, final plan §2.3)
WHY = {
    "not_taught": S_("Bu yazışmada artıq yaza bilməzsiniz: tədris əlaqəniz yoxdur"),
    "no_scope": S_("Bu şəxslə yazışma hüququnuz yoxdur"),
    "inactive": S_("Bu hesab aktiv deyil"),
    "dm_off": S_("Universitet tələbələrin yeni yazışma başlatmasını söndürüb: müəllim yazdıqda cavab verə bilərsiniz"),
    "paused": S_("Sinif söhbətində hazırda yalnız müəllim yazır"),
    "archived": S_("Bu söhbət arxivdədir: yalnız oxunur"),
    "silenced": S_("Bu söhbətdə yazmaq hüququnuz müvəqqəti məhdudlaşdırılıb"),
    "wait_reply": S_("Cavab gözlənilir: ardıcıl 5 mesaj yazmısınız"),
    "edit_window": S_("Mesajı yalnız göndərildikdən sonrakı qısa müddətdə redaktə etmək olar"),
    "edit_limit": S_("Bir mesajı ən çox 10 dəfə redaktə etmək mümkündür"),
    "not_author": S_("Yalnız öz mesajınızı dəyişə bilərsiniz"),
    "gone": S_("Mesaj silinib"),
    "restricted": S_("Mesaj yazmaq hüququnuz müvəqqəti məhdudlaşdırılıb"),
    "exam": S_("İmtahan gedərkən mesajlaşma bağlıdır"),
}


def why(code: str) -> str:
    return WHY[code]


# ---------------------------------------------------------------- text
def text_input(raw, files: int = 0) -> tuple[str, dict | None]:
    """A message's text as stored: newlines kept, CRLF made LF, the ends trimmed. Empty only with a file; at most TEXT_MAX
    characters; no control character but newline and tab, no direction or invisible character (MSA-31)."""
    if raw is None:
        raw = ""
    if not isinstance(raw, str):
        return "", E("Yanlış dəyər: {field}", field="text")
    text = raw.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text and not files:
        return "", E("Mesajın mətnini yazın")
    if len(text) > TEXT_MAX:
        return "", E("Mesaj ən çox {n} simvol ola bilər", n=TEXT_MAX)
    if any((unicodedata.category(ch) == "Cc" and ch not in "\n\t") or ch in _HIDDEN for ch in text):
        return "", E("Mesajda icazə verilməyən simvol var")
    return text, None


def key_input(raw) -> tuple[str | None, dict | None]:
    """The client's key of a message (MSA-08): a retry with it gives the message already written."""
    if raw in (None, ""):
        return None, None
    if not isinstance(raw, str) or not KEY.fullmatch(raw):
        return None, E("Yanlış dəyər: {field}", field="key")
    return raw, None


def ids_input(raw, field: str, most: int) -> tuple[list[int], dict | None]:
    """A list of distinct positive ids of at most ``most``."""
    if raw in (None, []):
        return [], None
    if not isinstance(raw, list) or not all(isinstance(x, int) and not isinstance(x, bool) and 0 < x < 2 ** 63 for x in raw):
        return [], E("Yanlış dəyər: {field}", field=field)
    if len(set(raw)) != len(raw):
        return [], E("Yanlış dəyər: {field}", field=field)
    if len(raw) > most:
        return [], E("Ən çox {n} seçmək olar", n=most)
    return list(raw), None


def wait_reply(recent_authors: list[int], me: int) -> bool:
    """Whether a student has written WAIT_REPLY messages in a row (``recent_authors``: newest first) with no answer."""
    run = 0
    for a in recent_authors:
        if a != me:
            break
        run += 1
    return run >= WAIT_REPLY


def repeated(recent: list[tuple[int, str]], author: int, text: str) -> bool:
    """Whether the conversation's last REPEATS messages are all the author's and all say ``text``: the same text in a row
    (MSG-08), not a thanks after each answer."""
    return bool(text) and len(recent) >= REPEATS and all(r == (author, text) for r in recent[:REPEATS])


def earlier(first_text: str | None) -> list[str]:
    """The texts a message had before its edits, the oldest first (SEC-MSG-1)."""
    return first_text.split(SEP) if first_text else []


def edit_open(created_at: str, at: datetime, minutes: int) -> bool:
    return at < datetime.fromisoformat(created_at) + timedelta(minutes=minutes)


# ---------------------------------------------------------------- search (MSA-51)
def query_input(raw) -> tuple[str, dict | None]:
    q = raw.strip() if isinstance(raw, str) else ""
    if len(q) < TERM_MIN or len(q) > QUERY_MAX:
        return "", E("Axtarış sözü {lo}–{hi} simvol olmalıdır", lo=TERM_MIN, hi=QUERY_MAX)
    return q, None


def query_terms(stems: list[str]) -> list[str]:
    """The distinct terms of a query a search looks up: at least TERM_MIN characters, at most QUERY_TERMS of them."""
    out: list[str] = []
    for t in stems:
        if len(t) >= TERM_MIN and t not in out:
            out.append(t)
    return out[:QUERY_TERMS]


# ---------------------------------------------------------------- who meets whom
def pair(a: int, b: int) -> tuple[int, int]:
    return (a, b) if a < b else (b, a)


def facts(person: dict, grants: list[dict], faculty: int | None, faculty_departments: dict[int, list[int]], courses: set[int],
          session_role: str | None = None) -> dict:
    """What ``staff_pair`` reads of a member of staff: their roles (the session's only, for the one who writes: MSA-03;
    their primary role and grants, for the other), department, faculty, the faculties a dean's office serves, the
    departments and courses a department head covers (a head without a grant: their own department, as the journal) and
    the courses they teach. A student is never staff."""
    roles = {session_role} if session_role else {person["role"], *(g["role"] for g in grants)}
    roles &= set(STAFF_PAIR_ROLES)
    if person["role"] == "student":
        roles = set()
    use = [g for g in grants if not session_role or g["role"] == session_role]
    heads = [g for g in use if g["role"] == "dept_head"]
    head_deps = {g["scope_id"] for g in heads if g["scope_type"] == "department"}
    for g in heads:
        if g["scope_type"] == "faculty":
            head_deps |= set(faculty_departments.get(g["scope_id"], []))
    if not heads and "dept_head" in roles and person.get("department_id"):
        head_deps.add(person["department_id"])
    return {"id": person["id"], "roles": roles, "department": person.get("department_id"), "faculty": faculty,
            "office_faculties": {g["scope_id"] for g in use if g["role"] == "office" and g["scope_type"] == "faculty"},
            "head_departments": head_deps, "head_courses": {g["scope_id"] for g in heads if g["scope_type"] == "course"},
            "courses": set(courses)}


def _meets(ra: str, a: dict, rb: str, b: dict) -> bool:
    if ra in TEACHING and rb in TEACHING and a["courses"] & b["courses"]:
        return True                                            # two teachers of one course
    if ra == "office" and rb in TEACHING and b["faculty"] is not None and b["faculty"] in a["office_faculties"]:
        return True                                            # a dean's office and its faculty's teachers and heads
    return ra == "dept_head" and rb == "teacher" and (
        (b["department"] is not None and b["department"] in a["head_departments"]) or bool(a["head_courses"] & b["courses"]))


def staff_pair(w: dict, t: dict) -> bool:
    """Whether two members of staff may write to each other (decision 4, final plan §1.13): two teachers of one course, a
    dean's office and the teachers and department heads of its faculty, a department head and the teachers of what they
    cover. ``w``: the writer (the session's role), ``t``: the other (every role they hold). The administrator, the
    leadership, the academic office and a student are none of these."""
    if w["id"] == t["id"]:
        return False
    return any(_meets(rw, w, rt, t) or _meets(rt, t, rw, w) for rw in w["roles"] for rt in t["roles"])


# ---------------------------------------------------------------- class conversations
def target_covered(target: tuple[int, int | None], scope: list[tuple[list[int], int | None]]) -> bool:
    """Whether a class (group, subgroup; group 0: the whole course) is inside one element of a teacher's scope (MSA-04): a
    seminar teacher of one subgroup opens that subgroup's conversation only, the whole course needs every group."""
    group, sub = target
    for groups, own_sub in scope:
        if group == 0:
            if not groups and own_sub is None and sub is None:
                return True
        elif (not groups or group in groups) and (own_sub is None or sub == own_sub):
            return True
    return False


def in_target(student: dict, targets: list[dict]) -> bool:
    """Whether a student (``group_id``: the effective group, ``subgroup``) is in one of a channel's classes."""
    return any((t["group_id"] == 0 or t["group_id"] == student["group_id"]) and (t["subgroup"] is None or t["subgroup"] == student["subgroup"])
               for t in targets)


def teacher_covers(scope: list[tuple[list[int], int | None]] | None, targets: list[dict]) -> bool:
    """Whether a teacher of the course is one of a channel's teachers: their scope holds one of its classes."""
    return bool(scope) and any(target_covered((t["group_id"], t["subgroup"]), scope or []) for t in targets)


def targets_input(raw) -> tuple[list[tuple[int, int | None]], dict | None]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_TARGETS:
        return [], E("Ən azı bir sinif seçin (ən çox {n})", n=MAX_TARGETS)
    out: list[tuple[int, int | None]] = []
    for t in raw:
        g = t.get("group_id") if isinstance(t, dict) else None
        s = t.get("subgroup") if isinstance(t, dict) else None
        if not (isinstance(g, int) and not isinstance(g, bool) and 0 <= g < 2 ** 63) or not (
                s is None or (isinstance(s, int) and not isinstance(s, bool) and 1 <= s <= 9)) or (g == 0 and s is not None):
            return [], E("Yanlış dəyər: {field}", field="targets")
        if (g, s) in out:
            return [], E("Yanlış dəyər: {field}", field="targets")
        out.append((g, s))
    if (0, None) in out and len(out) > 1:
        return [], E("Bütün fənn üçün söhbət başqa sinifləri də əhatə edir: yalnız onu seçin")
    return out, None


STATES = ("open", "paused", "archived")
MOVES = {("open", "paused"), ("paused", "open"), ("open", "archived"), ("paused", "archived")}


def channel_why(state: str, ended: bool, teacher: bool, guarded: bool, silenced: bool) -> str | None:
    """Why a member may not write in a channel, or None: archived (or its term over) for everyone; paused, without a
    teacher who covers it (MSA-05) or silenced for a student."""
    if state == "archived" or ended:
        return "archived"
    if teacher:
        return None
    if state == "paused" or not guarded:
        return "paused"
    return "silenced" if silenced else None


# ---------------------------------------------------------------- notifications (MSG-10, MSA-21..23)
def channel_tell(me: int, notices: list[dict], read: dict | None) -> tuple[bool, bool, int]:
    """Whether a class conversation's member is told of these new messages now: (tell, mentioned, the newest message it
    is about). Not of their own messages, not of what they read already, once until they read (a notice not read yet
    holds the next ones, MSA-22). A muted conversation tells only a teacher's mention (MSA-23: a student's mention of a
    classmate who muted it does not reach them)."""
    others = [n for n in notices if n["author_id"] != me]
    if not others:
        return False, False, 0
    top = max(n["message_id"] for n in others)
    last, told, muted = (read["last_read_id"] or 0, read["notified_id"] or 0, bool(read["muted"])) if read else (0, 0, False)
    mentioned = [n for n in others if me in (n["mentions"] or [])]
    if last >= top or told > last:
        return False, False, top
    if muted and not any(n["teacher"] for n in mentioned):
        return False, False, top
    return True, bool(mentioned), top


# ---------------------------------------------------------------- reports (MSG-12..14)
REASONS = {"abuse": S_("Təhqir"), "spam": S_("Spam"), "threat": S_("Təhdid"), "inappropriate": S_("Uyğunsuz məzmun"), "other": S_("Digər")}
OUTCOMES = ("unfounded", "warning", "restrict")          # «incident» has a route of its own (the second factor)
RESTRICT_DAYS = (7, 30)                                   # MSA-18: at most 30 days
SILENCE_DAYS = (0, 7)                                     # a teacher's silence in their class conversation (decision 19)
NOTE_MAX = 500
OPEN_REASON = (10, 500)                                   # decision 21: the reason a moderator opens the copy for
AROUND = 5                                                # the messages before and after the reported one in its copy
KEEP_GONE = timedelta(days=30)                            # a deleted message's text, the text before an edit (§1.6, MSA-10)
KEEP_COPY = timedelta(days=30)                            # a closed report's copy after its decision
HOLD = timedelta(days=365)                                # an incident's hold of its conversation (MSA-16)


def note_input(raw, lo: int, hi: int, field: str) -> tuple[str | None, dict | None]:
    """A typed note of ``lo``..``hi`` characters (``lo`` 0: optional), newlines kept, no hidden character (MSA-31)."""
    if raw in (None, "") and not lo:
        return None, None
    if not isinstance(raw, str):
        return None, E("Yanlış dəyər: {field}", field=field)
    text = raw.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not lo <= len(text) <= hi:
        return None, E("«{field}» {lo}–{hi} simvol olmalıdır", field=field, lo=lo, hi=hi)
    if any((unicodedata.category(ch) == "Cc" and ch not in "\n\t") or ch in _HIDDEN for ch in text):
        return None, E("Mesajda icazə verilməyən simvol var")
    return text or None, None


def snapshot(msgs: list[dict], mid: int, reporter: int, author: int, direct: bool, files: list[dict]) -> list[dict]:
    """The frozen copy of a report (MSA-14): the reported message and the AROUND before and after it, as they are now,
    with the text before an edit (MSA-10) and a deleted one's text, of the two parties. In a class conversation every
    other member is «Üzv N» (numbered by their first message here), their deleted messages and earlier texts left out; no
    id of a person is kept, and only the reported message's files are named."""
    others: dict[int, int] = {}
    out = []
    for m in msgs:
        a = m["author_id"]
        party = direct or a in (reporter, author)
        if party:
            who = {"who": "reporter" if a == reporter else "author" if a == author else "party", "name": m["author"]}
        else:
            who = {"who": "member", "n": others.setdefault(a, len(others) + 1)}
        gone = bool(m["deleted_at"])
        out.append({**who, "reported": m["id"] == mid, "at": m["created_at"], "edited": bool(m["edited_at"]), "deleted": gone,
                    "hidden": bool(m["hidden_at"]), "text": m["text"] if party or not gone else None,
                    "before_edit": (earlier(m["first_text"]) or None) if party else None, "files": files if m["id"] == mid else []})
    return out


def parties(reporter: int, author: int, members: list[int], copy_authors: list[int]) -> list[int]:
    """Who may never review a report (MSA-11): its reporter and author, a direct conversation's members or a class
    conversation's teachers, and every author in its copy."""
    return sorted({reporter, author, *members, *copy_authors})


def moderator_sees(report: dict, me: int, universal: bool, faculties: set[int]) -> bool:
    """Whether an academic office reviews this report: never one of its parties; a university-wide office every other
    one, an office of some faculties those where one of the student parties is of theirs (final plan §1.14; a report
    between members of staff goes to the university-wide office only)."""
    if me in report["parties"]:
        return False
    return universal or bool(set(report["faculties"]) & faculties)
