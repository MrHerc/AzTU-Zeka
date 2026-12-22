"""The AI module's service (Task 51, the tutor program, batch A; docs/plans/tutor/final-plan.md, security-amendments.md).

- ``config()``: the operator's provider settings (``provider.config``); ``engine.llm_config`` is this.
- ``reserve()``: a question is counted before anything else is done, in its own transaction, against the student's
  daily limit and the course's daily limit (SA-T05: parallel requests cannot pass a limit; «Yeni söhbət» does not
  reset it, F3). ``usage()`` reads the same counters.
- ``gate()``: whether a model may answer this person now: the operator's switch, the administrator's switch and
  budget (``domain.closed_reason``), a teacher's daily model calls (SA-T04 d) and the consent (the external AI's, or the
  AI study aids' alone for the university's own model, SA-T02).
- ``sender()``: one question's chat function: the whole outgoing body masked (contacts and the asker's own names,
  SA-T03), the provider called, the call's tokens and cost written at once in their own transaction whatever happens
  next, a failed call too (SA-T04 b, c); the 80 % and 100 % budget alerts once a month (SA-T32).
- ``event()``: a student's tutor event for the course's anonymous insights (SA-T07: stems of the masked text only).
- ``forget()`` / ``purge()`` / ``roll_job()``: consent withdrawn, retention, old counts made anonymous (SA-T08).
- ``admin_view()`` / ``admin_update()`` / ``test_llm()``: the administrator's page (SA-T06: never the key or the
  address, only the host; no person's row).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

from ...core import config as zconfig
from ...core.i18n import E, S_, T3, Lit
from ...core.web import HTTPError
from ...legacy import engine
from ...legacy.store import audit, begin, iso, notify, now, setting, set_setting
from . import domain, provider, repo

SYSTEM_MAX = 9000                    # characters of a system text: the instructions and at most 4 sources × 1500
TURN_MAX = 1000                      # characters of an earlier turn (SA-T04)
QUESTION_MAX = 2000
TURNS = 6
LAST_MAX = QUESTION_MAX + 4 * 1600 + 600     # the last message: the question and the tutor's data blocks (≤4 sources × 1500, T-24)
BLOCK_REASONS = ("exam_open", "quiz_open")
REASONS = {
    "not_configured": S_("Operator AI modelini qoşmayıb (config.json və ya AZTU_LLM_*)"),
    "operator_off": S_("Xarici AI xidməti operator tərəfindən bağlıdır (ZEKA_EXTERNAL_LLM)"),
    "local_address": S_("ZEKA_LLM_LOCAL=1, amma modelin ünvanı universitetin şəbəkəsində deyil: model çağırılmır"),
    "key_place": S_("AI xidmətinin açarı olan config.json məlumat qovluğundadır (ZEKA_DATA): ehtiyat nüsxəyə düşür"),
    "key_mode": S_("AI xidmətinin açarı olan config.json başqa istifadəçilərə açıqdır: icazəni 600 edin"),
    "switch": S_("Administrator AI modelini bağlayıb"),
    "budget_zero": S_("Aylıq büdcə və ya token həddi təyin edilməyib"),
    "price_zero": S_("Xarici xidmətin qiyməti təyin edilməyib: büdcə dola bilməz"),
    "budget_spent": S_("Bu ayın və ya bu günün AI büdcəsi bitib: tutor oflayn mühərriklə davam edir"),
    "tokens_spent": S_("Bu ayın və ya bu günün token həddi bitib: tutor oflayn mühərriklə davam edir"),
}


def config() -> dict:
    return provider.config(engine.ROOT / "config.json")


def settings(c) -> dict:
    """The administrator's AI settings over the defaults; a stored set that no longer passes the checks is the defaults."""
    stored = setting(c, "ai", {}) or {}
    merged = {**domain.DEFAULTS, **{k: stored[k] for k in domain.DEFAULTS if k in stored}}
    return merged if domain.settings_problem(merged, True) is None else dict(domain.DEFAULTS)


def daily_limit(c) -> int:
    return (setting(c, "limits", {}) or {}).get("daily_messages", 50)


def _day() -> str:
    return now().date().isoformat()


def _month_bounds(day: str) -> tuple[str, str, str]:
    d = date.fromisoformat(day)
    first = d.replace(day=1)
    after = (first + timedelta(days=32)).replace(day=1)
    return first.isoformat()[:7], first.isoformat(), after.isoformat()


# ---------------------------------------------------------------- limits
def usage(c, user: dict, course_id: int | None = None) -> dict:
    """The day's questions and, for a student, the limits; staff are never refused, so no limit is shown (WALK-T6)."""
    day = _day()
    student = user["role"] == "student"
    out: dict = {"used": repo.asked(c, day, user["id"]), "limit": daily_limit(c) if student else None}
    if course_id:
        out["course"] = {"used": repo.asked_course(c, day, user["id"], course_id), "limit": settings(c)["course_daily"] if student else None}
    return out


def reserve(c, user: dict, course_id: int | None, channel: str) -> dict:
    """Count one question before it is answered (its own committed transaction); a student over the day's limit or the
    course's gets 429. Staff are counted, never refused (their model calls have a cap of their own, ``gate``)."""
    day, uid, lim = _day(), user["id"], daily_limit(c)
    clim = settings(c)["course_daily"]
    student = user["role"] == "student"
    refused = None
    with repo.own() as k:
        used = repo.asked(k, day, uid)
        cused = repo.asked_course(k, day, uid, course_id) if course_id else 0
        if student and used >= lim:
            refused = E("Gündəlik sual limitinə çatdınız ({n}). Sabah yenidən cəhd edin.", n=lim)
        elif student and course_id and cused >= clim:
            refused = E("Bu fənn üzrə gündəlik sual limitinə çatdınız ({n}). Sabah yenidən cəhd edin.", n=clim)
        else:
            repo.add(k, day, uid, course_id or 0, channel, "", questions=1)
    if refused:
        raise HTTPError(429, refused)
    out: dict = {"used": used + 1, "limit": lim if student else None}
    if course_id:
        out["course"] = {"used": cused + 1, "limit": clim if student else None}
    return out


# ---------------------------------------------------------------- the model
def closed(c, local: bool) -> str | None:
    month, _, _ = _month_bounds(_day())
    return domain.closed_reason(settings(c), local, repo.total(c, month), repo.total(c, _day()))


def operator_reason(cfg: dict) -> str | None:
    """Why the operator's settings keep the model closed, or None."""
    if not (cfg.get("model") and (cfg.get("api_key") or provider.local_flag())):
        return "not_configured"
    if provider.local_flag() and not cfg["local"]:
        return "local_address"
    if not cfg["enabled"]:
        return "operator_off"
    return None


def engine_info(c=None) -> dict:
    """The engine the AI helpers answer with: the model's name only while it may be used (with a database: the
    administrator's switch and budget too)."""
    cfg = config()
    if cfg["enabled"] and (c is None or closed(c, cfg["local"]) is None):
        return {"mode": "llm", "label": f"{cfg.get('provider') or 'openai'} · {cfg['model']}"}
    return {"mode": "demo", "label": S_("Oflayn mühərrik")}  # translated in responses


def gate(c, user: dict) -> tuple[bool, dict | None]:
    """(a model may answer, the note the answer carries when it may not and the person should know why)."""
    cfg = config()
    if not cfg["enabled"]:
        return False, None
    reason = closed(c, cfg["local"])
    if reason in ("budget_spent", "tokens_spent"):
        return False, T3("Bu ayın AI limiti dolduğu üçün oflayn mühərrik istifadə edildi.")
    if reason:
        return False, None                        # the administrator's decision: the engine label already says demo
    if user["role"] != "student" and repo.model_calls(c, _day(), user["id"]) >= settings(c)["teacher_daily"]:
        return False, T3("Gündəlik AI limitiniz dolduğu üçün oflayn mühərrik istifadə edildi.")
    if not cfg["local"]:
        from ..identity import privacy                # here: privacy reads this module's config
        if not privacy.allowed(c, user["id"], "external_ai"):     # anyone's questions: only with a consent to the current text (Task 40)
            return False, T3("Xarici AI xidmətinə razılıq verilmədiyi üçün oflayn mühərrik istifadə edildi.")
    return True, None


def tokens_of(c, uid: int) -> list[str]:
    p = repo.person(c, uid)
    if not p:
        return []
    return domain.person_tokens(p["full_name"], p["username"], p["email"], p["student_no"], p["grp"], p["patronymic"])


def mask(text: str, tokens: list[str]) -> str:
    """Contacts (``engine.mask_pii``, whatever the offline masking setting) and the asker's own names."""
    return domain.mask_person(engine.mask_pii(text or "")[0], tokens)


def sender(c, user: dict, course_id: int | None, channel: str):
    """The chat function of one question: ``send(system, messages, max_tokens=None) -> text``; raises
    provider.ProviderError. Every call is counted (tokens, cost) in its own transaction as soon as the provider is done."""
    s, cfg, tokens = settings(c), config(), tokens_of(c, user["id"])
    name = cfg.get("provider") or "openai"

    def send(system: str, messages: list[dict], max_tokens: int | None = None) -> str:
        msgs = [{"role": m["role"], "content": mask(m["content"], tokens)[:TURN_MAX]} for m in messages[:-1][-TURNS:]]
        if messages:
            msgs.append({"role": messages[-1]["role"], "content": mask(messages[-1]["content"], tokens)[:LAST_MAX]})
        body_system = mask(system, tokens)[:SYSTEM_MAX]
        limit = min(max_tokens or s["max_tokens"], s["max_tokens"])
        try:
            out = provider.chat(cfg, body_system, msgs, limit)
        except provider.ProviderError:
            # the provider may bill a call that failed on our side: the input is counted as sent (SA-T04 c)
            _record(user["id"], course_id, channel, name, domain.estimate_tokens(len(body_system) + sum(len(m["content"]) for m in msgs)), 0, s)
            raise
        _record(user["id"], course_id, channel, name, out["tokens_in"], out["tokens_out"], s)
        return out["text"]

    return send


def _record(uid: int, course_id: int | None, channel: str, name: str, tokens_in: int, tokens_out: int, s: dict):
    cost = domain.cost_micro(tokens_in, tokens_out, s["price_in"], s["price_out"])
    day = _day()
    month, _, _ = _month_bounds(day)
    with repo.own() as k:
        repo.add(k, day, uid, course_id or 0, channel, name, 1, tokens_in, tokens_out, cost)
        repo.add(k, day, 0, 0, "*", name, 1, tokens_in, tokens_out, cost)
        repo.add(k, month, 0, 0, "*", name, 1, tokens_in, tokens_out, cost)
        alerts(k, s, month)


def alerts(c, s: dict, month: str) -> int:
    """The administrators hear once a month when the use reaches 80 % and 100 % of the budget (no course, term or person
    in the text; the push names only the kind, SA-T32)."""
    told = 0
    for t in domain.thresholds(domain.spent_pct(s, repo.total(c, month))):
        if repo.once(c, f"budget{t}:{month}"):
            title = (T3("Bu ayın AI büdcəsi bitdi: tutor oflayn mühərriklə davam edir") if t == 100
                     else T3("Bu ayın AI büdcəsinin {pct}%-i istifadə olunub", pct=t))
            to = repo.admins(c)
            if to:
                notify(c, to, "ops", title, "", "/admin")
                told += 1
    return told


# ---------------------------------------------------------------- events (T-03)
_PLACEHOLDER = re.compile(r"\[[^\]\s]{1,20}\]")


def terms_of(text: str, tokens: list[str]) -> list[str]:
    """At most 8 stems of the masked text: no number, no masked contact, no name of the asker (SA-T07)."""
    masked = _PLACEHOLDER.sub(" ", mask(text, tokens))
    out: list[str] = []
    for t in engine.terms(masked):
        if t not in out and not any(ch.isdigit() for ch in t):
            out.append(t)
        if len(out) == 8:
            break
    return out


def event(c, user: dict, course_id: int, kind: str, *, mode: str | None = None, topic: str | None = None,
          text: str | None = None, ref=None, flag: str | None = None) -> int | None:
    """A student's tutor event (a teacher's own trials and staff are never counted)."""
    if user["role"] != "student":
        return None
    terms = terms_of(text, tokens_of(c, user["id"])) if text else None
    return repo.add_event(c, iso(now()), course_id, user["id"], kind, mode, topic, terms, ref, flag)


def blocked(c, user: dict, course_id: int, reason: str) -> bool:
    """A student's refused question (an open exam, an unfinished test): once an hour per course and reason (SA-T22)."""
    if user["role"] != "student" or reason not in BLOCK_REASONS:
        return False
    return repo.add_blocked(c, iso(now()), course_id, user["id"], reason)


def rate(c, user: dict, course_id: int, message_id: int, rating: int, topic: str | None):
    """A student's rating of a tutor answer: one event per message, 1 / -1, removed with 0 (SA-T28)."""
    if user["role"] == "student":
        repo.set_rating(c, iso(now()), course_id, user["id"], message_id, str(rating) if rating else None, topic)


def injection(text: str) -> bool:
    return domain.injection(text)


def data_block(tag: str, name: str, text: str) -> str:
    """For the student assistant (Task 54, STA-32): a data block of a model's message, in the tutor's form (SA-T14)."""
    return domain.data_block(tag, name, text)


# Task 53 (SA-C19): the teaching documents refuse the same invisible and direction characters a data block drops, and
# keep a formula to the tutor's LaTeX subset (math.js draws only these commands)
HIDDEN = domain._INVISIBLE
LATEX_OK = domain.LATEX_OK


# ---------------------------------------------------------------- a teaching document's section (Task 53, F2, F3)
CONTENT_SOURCE = 1500           # characters of one source passage sent (F4: like the tutor's)
CONTENT_SOURCES = 4
CONTENT_TOKENS = 700            # the longest section a model is asked to write (SA-C30: the server's, never the client's)
CONTENT_CANARY = "zk-" + secrets.token_hex(6)     # in the instructions only: an answer holding it leaked them (like the tutor's)


def content_event(c, user: dict, course_id: int, ref: str, flag: str) -> int:
    """A teacher's model call for a teaching document (F2): kind ``content``, no text and no term; ``ref`` the document
    and the section key, ``flag`` the outcome. The tutor's insights and its digest read other kinds only (SA-C32)."""
    return repo.add_event(c, iso(now()), course_id, user["id"], "content", None, None, None, ref, flag)


def compose(c, user: dict, course_id: int, *, section: str, topic: str, outcomes: list[str], sources: list[dict]) -> dict:
    """One section of a teaching document written by the model (F3, SA-C26, SA-C28): the fixed instructions
    (``domain.draft_text``), then the data as blocks under a code made for this call: the section's template name, the
    syllabus topic and outcomes, at most CONTENT_SOURCES passages ``{name, text}`` of CONTENT_SOURCE characters. The
    parts are measured masked before anything is sent: a passage that does not fit is left out whole (from the end), a
    block is never cut. The call goes through ``sender`` (masked, counted) and its answer through ``check_output``.
    Returns ``{text | None, why | None, sources: n sent, model, sha256}``; raises provider.ProviderError on a failed call.
    The caller must have asked ``gate`` first."""
    tokens = tokens_of(c, user["id"])
    tag, canary = secrets.token_hex(5), CONTENT_CANARY
    system = domain.draft_text(canary)
    head = [f"ID {tag}", domain.data_block(tag, "SECTION", section), domain.data_block(tag, "TOPIC", topic)]
    kept_outcomes: list[str] = []
    for o in outcomes:                                   # whole outcomes only, within a third of the message
        if len(mask("\n".join([*kept_outcomes, o]), tokens)) > LAST_MAX // 3:
            break
        kept_outcomes.append(o)
    head.append(domain.data_block(tag, "OUTCOMES", "\n".join(kept_outcomes) or "-"))
    srcs = [{"name": s["name"], "text": s["text"][:CONTENT_SOURCE]} for s in sources[:CONTENT_SOURCES]]

    def body(items: list[dict]) -> str:
        return "\n\n".join(head + [domain.data_block(tag, f"SOURCE {i + 1}", f"{s['name']}\n{s['text']}") for i, s in enumerate(items)])

    while srcs and len(mask(body(srcs), tokens)) > LAST_MAX:
        srcs.pop()
    if not srcs or len(mask(system, tokens)) > SYSTEM_MAX:
        return {"text": None, "why": "size", "sources": 0, "model": None, "sha256": None}
    cfg = config()
    text = sender(c, user, course_id, "content")(system, [{"role": "user", "content": body(srcs)}], CONTENT_TOKENS)
    source_text = "\n".join(f"{s['name']} {s['text']}" for s in srcs)
    clean, why = domain.check_output(text, len(srcs), keys=engine.concept_keys, source_text=source_text,
                                     question=f"{topic}\n" + "\n".join(kept_outcomes), canary=canary, tag=tag)
    return {"text": clean if why is None else None, "why": why, "sources": len(srcs),
            "model": f"{cfg.get('provider') or 'openai'}:{cfg.get('model') or '-'}",
            "sha256": hashlib.sha256((text or "").encode("utf-8")).hexdigest()}


def external() -> bool:
    """The model the AI helpers would call is not the university's own (SA-C31: a document's material leaves it)."""
    return not config()["local"]


def events_of(c, uid: int) -> list[dict]:
    return repo.events_of(c, uid)


def forget(c, uid: int) -> dict:
    """Consent withdrawn: the person's events go, their counts stay without them (F19). Today's counter stays with the
    person until the daily job (``roll_job``): a withdrawal and a new consent must not reset the day's limits or a
    teacher's model calls (TUT-R1, SA-T05, SA-T04 d); the counter holds no text."""
    return {"ai_events": repo.delete_events(c, uid), "ai_usage": repo.anonymise(c, uid, before=_day())}


def purge(c, before: str, batched: bool = True) -> int:
    return repo.purge_events(c, before, batched)


def backfill(c) -> int:
    return repo.backfill(c)


def roll_job(c) -> str:
    """Job ``ai.usage_roll`` (daily): counts older than the chats' retention lose their person; the budget alerts."""
    from ..identity import privacy                    # here: privacy reads this module's config
    before = (now() - timedelta(days=privacy.retention(c)["chats_days"])).date().isoformat()
    rolled = repo.roll(c, before)
    today, keep = _day(), privacy.consenting(c, "ai")
    # the days before today of anyone without a current AI consent: the counter a withdrawal left for the day (TUT-R1)
    withdrawn = sum(repo.anonymise(c, uid, before=today) for uid in repo.counted_people(c, today) - keep)
    c.commit()
    month, _, _ = _month_bounds(today)
    told = alerts(c, settings(c), month)
    return f"anonymised {rolled} · withdrawn {withdrawn} · alerts {told}"


DIGEST_MIN = 5            # a course's head hears when the week had at least this many no-source questions, more than the week before


def digest_job(c) -> str:
    """Job ``ai.digest`` (weekly, T-52, SA-T32): the head teacher of each course whose students asked the tutor more
    questions no material answers in the last full week (Monday to Sunday) than in the week before, at least
    ``DIGEST_MIN`` of them from at least ``K`` students, hears it once: the course's name and the two counts, never a
    term, a question or a student (the topics are on the insights page). The push names only the kind."""
    today = now().date()
    end = today - timedelta(days=today.weekday())                       # this Monday: the last full week ends before it
    middle, first = end - timedelta(days=7), end - timedelta(days=14)
    told = 0
    for r in repo.no_source_weeks(c, first.isoformat(), middle.isoformat(), end.isoformat()):
        n, prev = r["now_n"] or 0, r["prev_n"] or 0
        if n < DIGEST_MIN or r["now_k"] < K or n <= prev or not r["teacher_id"]:
            continue
        if repo.once(c, f"digest:{r['course_id']}:{middle.isoformat()}"):
            notify(c, r["teacher_id"], "question", T3("{course}: tutorda materiallarda cavabı olmayan suallar artıb", course=r["name"]),
                   T3("Keçən həftə {n} sual, ondan əvvəlki həftə {prev}. Mövzular fənn səhifəsinin «Analitika» bölməsindədir.", n=n, prev=prev),
                   f"/teacher/course/{r['course_id']}?tab=insights")
            told += 1
    return f"week {middle.isoformat()} · told {told}"


def tutor_days(c, first: str) -> list[dict]:
    return repo.tutor_days(c, first)


# ---------------------------------------------------------------- the course's anonymous insights (T-30)
K = 5                     # k-anonymity: a count, a share or a list drawn from students' own text needs 5 of them (D-18, SA-T30)
WEEKS_MAX = 26
TOP = 10
LETTERS = "ABCDEFGH"


def _terms(raw) -> list[str]:
    try:
        v = json.loads(raw) if raw else []
    except ValueError:
        return []
    return [t for t in v if isinstance(t, str)] if isinstance(v, list) else []


def _pct(part: int, whole: int, dec: int = 0):
    return round(100 * part / whole, dec) if whole else None


def _groups(nosrc: list[dict]) -> list[dict]:
    """The stems of the questions no material answered, grouped: a stem asked by at least K students, with up to three
    stems asked together with it by at least K of them (F18: never a single student's words)."""
    who: dict[str, set] = defaultdict(set)
    for e in nosrc:
        for t in e["terms"]:
            who[t].add(e["user_id"])
    out, used = [], set()
    for t in sorted((t for t in who if len(who[t]) >= K), key=lambda t: (-len(who[t]), t)):
        if t in used:
            continue
        evs = [e for e in nosrc if t in e["terms"]]
        near: dict[str, set] = defaultdict(set)
        for e in evs:
            for o in e["terms"]:
                if o != t and o not in used:
                    near[o].add(e["user_id"])
        members = [t, *[o for o in sorted(near, key=lambda o: (-len(near[o]), o)) if len(near[o]) >= K][:3]]
        used.update(members)
        out.append({"terms": [Lit(engine.term_label(m)) for m in members], "students": len(who[t]), "questions": len(evs)})
    return out[:8]


def _misconceptions(c, cid: int, practice: list[dict]) -> list[dict]:
    """Practice questions at least half of the students answering them got wrong, K of them at least, with the wrong
    option chosen most often (T-25's events: flag ``correct``, ``wrong`` or ``wrong:B``)."""
    by: dict[int, dict] = {}
    for e in practice:
        try:
            qid = int(e["ref"])
        except (TypeError, ValueError):
            continue
        d = by.setdefault(qid, {"all": set(), "wrong": set(), "options": Counter()})
        d["all"].add(e["user_id"])
        flag = e["flag"] or ""
        if flag.startswith("wrong"):
            d["wrong"].add(e["user_id"])
            if flag.startswith("wrong:") and flag[6:] in LETTERS:
                d["options"][flag[6:]] += 1
    keep = {q: d for q, d in by.items() if len(d["all"]) >= K and 2 * len(d["wrong"]) >= len(d["all"])}
    out = []
    for q in repo.questions_of(c, cid, sorted(keep)):
        d = keep[q["id"]]
        opts = _terms(q["options"])
        letter = d["options"].most_common(1)[0][0] if d["options"] else None
        idx = LETTERS.index(letter) if letter else -1
        out.append({"question_id": q["id"], "text": Lit((q["text"] or "")[:240]), "topic": Lit(q["topic"] or ""),
                    "students": len(d["all"]), "wrong_pct": _pct(len(d["wrong"]), len(d["all"])),
                    "option": {"letter": letter, "text": Lit(opts[idx][:160])} if 0 <= idx < len(opts) else None})
    return sorted(out, key=lambda x: (-x["wrong_pct"], -x["students"], x["question_id"]))[:TOP]


def _assignments(c, user, cid: int, hints: list[dict]) -> tuple[list[dict], int]:
    """The assignments whose questions the tutor answered with hints only, for the teacher's own students (SA-T24): a
    row only when the assignment has K students in the teacher's scope and K of them asked; the rest in one total."""
    from ..classwork import service as classwork        # here: classwork's service loads after this module
    by: dict[str, list[dict]] = defaultdict(list)
    for e in hints:
        by[e["ref"] or ""].append(e)
    rows_, hidden = [], 0
    for ref, evs in by.items():
        view = classwork.audience_of(c, user, int(ref)) if ref.isdigit() else None
        if not view or view[0]["course_id"] != cid:
            hidden += len(evs)
            continue
        a, ids = view
        mine = [e for e in evs if e["user_id"] in ids]
        students = {e["user_id"] for e in mine}
        if len(ids) >= K and len(students) >= K:
            rows_.append({"id": a["id"], "title": Lit(a["title"]), "questions": len(mine), "students": len(students)})
            hidden += len(evs) - len(mine)
        else:
            hidden += len(evs)
    return sorted(rows_, key=lambda x: (-x["students"], x["id"])), hidden


def window(weeks: int) -> tuple[datetime, datetime]:
    """``weeks`` whole weeks up to the start of today: today's events are not counted (a teacher who compares the page
    before and after one student's question learns nothing, SA-T30)."""
    end = datetime.combine(now().date(), time())
    return end - timedelta(days=7 * weeks), end


def insights(c, user: dict | None, co: dict, weeks: int = 8, full: bool = True) -> dict:
    """A course's tutor use for its teachers and the staff whose scope covers it (T-30): questions per week, topics (the
    material's titles), the stems no material answered and the practice questions most got wrong (K students each),
    the share of helpful ratings, the assignments that limited answers to hints (the teacher's own students only, SA-T24),
    the questions refused during an exam or a test. No name, no id of a student and no question's text; with fewer than
    K students asking in the window, only that (SA-T30). ``user`` None or ``full`` False: the summary of a dashboard."""
    start, end = window(weeks)
    evs = repo.course_events(c, co["id"], iso(start), iso(end))
    for e in evs:
        e["terms"] = _terms(e["terms"])
    asked = [e for e in evs if e["kind"] in ("ask", "no_source")]
    students = {e["user_id"] for e in asked}
    teacher = user is not None and user["role"] == "teacher"
    out: dict = {"weeks": weeks, "from": start.date().isoformat(), "to": (end - timedelta(days=1)).date().isoformat(), "k": K}
    if full and teacher:
        out["forwarded"] = repo.forwarded(c, co["id"])
    if len(students) < K:
        out["few"] = True
        return out
    weekly = [0] * weeks
    for e in asked:
        w = (end - datetime.fromisoformat(e["at"])).days // 7
        if 0 <= w < weeks:
            weekly[weeks - 1 - w] += 1
    topics: dict[str, dict] = {}
    for e in asked:
        if e["kind"] == "ask" and e["topic"]:
            d = topics.setdefault(e["topic"], {"n": 0, "who": set()})
            d["n"] += 1
            d["who"].add(e["user_id"])
    nosrc = [e for e in asked if e["kind"] == "no_source"]
    ratings = [e for e in evs if e["kind"] == "rating"]
    raters = {e["user_id"] for e in ratings}
    no_rate = _pct(len(nosrc), len(asked), 1) or 0.0
    out.update({
        "few": False, "students": len(students), "questions_total": len(asked), "weekly": weekly, "this_week": weekly[-1],
        "top_topics": [{"topic": Lit(k), "n": v["n"], "students": len(v["who"])}
                       for k, v in sorted(topics.items(), key=lambda kv: (-len(kv[1]["who"]), -kv[1]["n"], kv[0]))[:TOP]],
        "no_source_rate": no_rate, "cited_rate": round(100 - no_rate, 1),
        "positive_rate": _pct(sum(e["flag"] == "1" for e in ratings), len(ratings)) if len(raters) >= K else None,
        "ratings": len(ratings) if len(raters) >= K else None,
    })
    if not full:
        return out
    blocked = Counter(e["flag"] for e in evs if e["kind"] == "blocked")
    hints = [e for e in evs if e["kind"] == "assignment_hint"]
    out.update({"no_source": _groups(nosrc),
                "misconceptions": _misconceptions(c, co["id"], [e for e in evs if e["kind"] == "practice"]),
                "blocked": {r: blocked.get(r, 0) for r in BLOCK_REASONS},
                "hints": {"total": len(hints)}})
    if teacher and user:
        out["hints"]["assignments"], out["hints"]["other"] = _assignments(c, user, co["id"], hints)
    srcs = Counter(int(e["ref"]) for e in evs if e["kind"] == "injection" and e["flag"] == "source" and (e["ref"] or "").isdigit())
    out["source_flags"] = [{"material": Lit(r["material"]), "heading": Lit(r["heading"]), "n": srcs[r["id"]]}
                           for r in repo.chunk_titles(c, co["id"], sorted(srcs))]
    return out


def course(c, cid: int):
    return repo.course(c, cid)


def seed_events(c, items: list[tuple]) -> int:
    """The demo's synthetic tutor events (``radar_seed.tutor_events``): the insights page is not empty in the demo."""
    return repo.add_events(c, items)


# ---------------------------------------------------------------- operations
def problems() -> list[dict]:
    """For ops.check: the operator said "local" but the model's address is not on the university's network (SA-T02); a
    config.json holding a key inside the data folder (it would go into every backup) or, in prod, readable by others
    (SA-T43)."""
    out = []
    if provider.local_flag():
        cfg = config()
        if cfg.get("model") and not cfg["local"]:
            out.append({"key": "ai_local", "ok": False})
    path = engine.ROOT / "config.json"
    try:
        held = isinstance(raw := json.loads(path.read_text(encoding="utf-8")), dict) and bool((raw.get("llm") or {}).get("api_key"))
    except (OSError, ValueError, AttributeError):
        held = False
    if held:
        from ...legacy import store
        if store.DATA.resolve() in path.resolve().parents:
            out.append({"key": "ai_key_place", "ok": False})
        if zconfig.prod() and os.name == "posix" and path.stat().st_mode & 0o077:
            out.append({"key": "ai_key_mode", "ok": False})
    return out


def mode_of(cfg: dict) -> str:
    if not cfg["enabled"]:
        return "off"
    return f"{'local' if cfg['local'] else 'external'}:{cfg.get('provider') or 'openai'}:{provider.host_of(cfg) or '-'}"


def audit_mode(c):
    """In prod, the mode the AI starts in is audited when it changes (SA-T02)."""
    if not zconfig.prod():
        return
    mode = mode_of(config())
    if (setting(c, "ai_mode", None) or "") != mode:
        set_setting(c, "ai_mode", mode)
        audit(c, None, "ai_mode", "settings", mode)


# ---------------------------------------------------------------- the administrator's page (T-04)
def admin_view(c) -> dict:
    cfg = config()
    s = settings(c)
    month, first, after = _month_bounds(_day())
    spent = repo.total(c, month)
    op = operator_reason(cfg)
    reason = op or closed(c, cfg["local"])
    configured = op != "not_configured"
    return {
        "provider": {"configured": configured, "name": (cfg.get("provider") or "openai") if configured else None,
                     "model": cfg.get("model") if configured else None, "host": provider.host_of(cfg) if configured else None,
                     "local": bool(cfg["local"]), "local_flag": provider.local_flag(), "operator_open": bool(cfg["enabled"])},
        "settings": s, "effective": reason is None, "reason": reason, "reason_text": T3(REASONS[reason]) if reason else None,
        "usage": {"month": month, "questions": repo.month_questions(c, first, after),
                  "calls": spent["calls"], "tokens": spent["tokens"], "cost": spent["cost_micro"] / 1_000_000,
                  "budget_pct": domain.spent_pct(s, spent),
                  "providers": [{**p, "cost": p.pop("cost_micro") / 1_000_000} for p in repo.month_providers(c, month)],
                  "courses": [{**x, "cost": x.pop("cost_micro") / 1_000_000}
                              for x in repo.month_courses(c, first, after)]},
    }


def admin_update(c, user: dict, body) -> tuple[str, object]:
    """PUT /api/admin/ai: the fields given over the current settings, checked as a whole; audited with the old and the
    new value of each changed field."""
    begin(c)                                    # the settings are one JSON: two fields saved at once are both kept
    old = settings(c)
    new = dict(old)
    for k in domain.DEFAULTS:
        if k in body:
            new[k] = body.get(k)
    problem = domain.settings_problem(new, bool(config()["local"]))
    if problem:
        return "invalid", problem
    changed = {k: [old[k], new[k]] for k in domain.DEFAULTS if old[k] != new[k]}
    if changed:
        set_setting(c, "ai", new)
        audit(c, user["id"], "ai_settings", "settings", json.dumps(changed, sort_keys=True))
    return "ok", admin_view(c)


def failure(ex: Exception) -> str:
    """A failed model call's kind in words, translated by the response (LANG-T3): a kind the map does not name is "network"."""
    return domain.KIND.get(getattr(ex, "kind", ""), domain.KIND["network"])


def test_llm(c, user: dict) -> dict:
    """«Bağlantını yoxla»: one short call through the adapter, counted like any other (channel ``test``); a failure
    names its kind only (SA-T06)."""
    cfg = config()
    if not cfg["enabled"]:
        return {"ok": False, "message": T3("LLM konfiqurasiya edilməyib (config.json). Oflayn mühərrik işləyir.")}
    from ...core.security import LIMITS
    if not LIMITS["ai_test"].hit(f"u{user['id']}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    try:
        out = sender(c, user, None, "test")("Qısa cavab ver.", [{"role": "user", "content": "Salam! Bir sözlə cavab ver: hazırsan?"}], 20)
    except provider.ProviderError as ex:
        return {"ok": False, "message": T3("Bağlantı alınmadı: {err}", err=failure(ex))}
    return {"ok": True, "message": T3("Bağlantı uğurludur: {out}", out=Lit(out[:80]))}
