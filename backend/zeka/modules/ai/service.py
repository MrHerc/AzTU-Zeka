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

import json
import re
from datetime import date, timedelta

from ...core import config as zconfig
from ...core.i18n import E, S_, T3, Lit
from ...core.web import HTTPError
from ...legacy import engine
from ...legacy.store import audit, iso, notify, now, setting, set_setting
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
    day = _day()
    out: dict = {"used": repo.asked(c, day, user["id"]), "limit": daily_limit(c)}
    if course_id:
        out["course"] = {"used": repo.asked_course(c, day, user["id"], course_id), "limit": settings(c)["course_daily"]}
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
    out: dict = {"used": used + 1, "limit": lim}
    if course_id:
        out["course"] = {"used": cused + 1, "limit": clim}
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
    return {"mode": "demo", "label": S_("Demo AI mühərriki (oflayn)")}  # translated in responses


def gate(c, user: dict) -> tuple[bool, dict | None]:
    """(a model may answer, the note the answer carries when it may not and the person should know why)."""
    cfg = config()
    if not cfg["enabled"]:
        return False, None
    reason = closed(c, cfg["local"])
    if reason in ("budget_spent", "tokens_spent"):
        return False, T3("Bu ayın AI limiti dolduğu üçün demo mühərrik istifadə edildi.")
    if reason:
        return False, None                        # the administrator's decision: the engine label already says demo
    if user["role"] != "student" and repo.model_calls(c, _day(), user["id"]) >= settings(c)["teacher_daily"]:
        return False, T3("Gündəlik AI limitiniz dolduğu üçün demo mühərrik istifadə edildi.")
    if not cfg["local"]:
        from ..identity import privacy                # here: privacy reads this module's config
        if not privacy.allowed(c, user["id"], "external_ai"):     # anyone's questions: only with a consent to the current text (Task 40)
            return False, T3("Xarici AI xidmətinə razılıq verilmədiyi üçün demo mühərrik istifadə edildi.")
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


def events_of(c, uid: int) -> list[dict]:
    return repo.events_of(c, uid)


def forget(c, uid: int) -> dict:
    """Consent withdrawn: the person's events go, their counts stay without them (F19)."""
    return {"ai_events": repo.delete_events(c, uid), "ai_usage": repo.anonymise(c, uid)}


def purge(c, before: str, batched: bool = True) -> int:
    return repo.purge_events(c, before, batched)


def backfill(c) -> int:
    return repo.backfill(c)


def roll_job(c) -> str:
    """Job ``ai.usage_roll`` (daily): counts older than the chats' retention lose their person; the budget alerts."""
    from ..identity import privacy                    # here: privacy reads this module's config
    before = (now() - timedelta(days=privacy.retention(c)["chats_days"])).date().isoformat()
    rolled = repo.roll(c, before)
    c.commit()
    month, _, _ = _month_bounds(_day())
    told = alerts(c, settings(c), month)
    return f"anonymised {rolled} · alerts {told}"


def tutor_days(c, first: str) -> list[dict]:
    return repo.tutor_days(c, first)


# ---------------------------------------------------------------- operations
def problems() -> list[dict]:
    """For ops.check: the operator said "local" but the model's address is not on the university's network (SA-T02)."""
    if provider.local_flag():
        cfg = config()
        if cfg.get("model") and not cfg["local"]:
            return [{"key": "ai_local", "ok": False}]
    return []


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


def test_llm(c, user: dict) -> dict:
    """«Bağlantını yoxla»: one short call through the adapter, counted like any other (channel ``test``); a failure
    names its kind only (SA-T06)."""
    cfg = config()
    if not cfg["enabled"]:
        return {"ok": False, "message": T3("LLM konfiqurasiya edilməyib (config.json). Demo mühərrik işləyir.")}
    from ...core.security import LIMITS
    if not LIMITS["ai_test"].hit(f"u{user['id']}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    try:
        out = sender(c, user, None, "test")("Qısa cavab ver.", [{"role": "user", "content": "Salam! Bir sözlə cavab ver: hazırsan?"}], 20)
    except provider.ProviderError as ex:
        return {"ok": False, "message": T3("Bağlantı alınmadı: {err}", err=Lit(ex.kind))}
    return {"ok": True, "message": T3("Bağlantı uğurludur: {out}", out=Lit(out[:80]))}
