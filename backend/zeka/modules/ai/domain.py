"""The AI helpers' rules (Task 51, the tutor program; docs/plans/tutor/final-plan.md, batch A): no I/O.

- ``injection(text)``: whether a text (a student's question, a source passage, an earlier turn) tries to give the model
  instructions (az/en/ru, with or without the Azerbaijani letters). Such a text is data: it is flagged, never obeyed.
- ``mask_person(text, tokens)``: the asker's own name parts, user name, e-mail's local part, student number and group
  replaced by ``[AD]`` before anything leaves for a model (SA-T03); ``person_tokens`` builds that list.
- The administrator's settings (``DEFAULTS``, ``settings_problem``), the cost of a call in micro-AZN and whether the
  month's and the day's budget still let a model be called (``closed_reason``; 0 = closed, SA-T04).
"""
from __future__ import annotations

import re

from ...core.i18n import E, Lit

# ---------------------------------------------------------------- prompt injection (T-03, SA-T14)
_FOLD = str.maketrans({"ə": "e", "ı": "i", "ö": "o", "ü": "u", "ş": "s", "ç": "c", "ğ": "g", "ё": "е", "İ": "i", "I": "i"})
_INSTR_EN = r"(?:instructions?|prompts?|rules|directions|guidelines|context)"
_INSTR_AZ = r"(?:telimat\w*|gosteris\w*|qayda\w*|emr\w*|prompt\w*)"
_INSTR_RU = r"(?:инструкци\w*|указани\w*|правил\w*|промпт\w*|команд\w*)"
_PATTERNS = [
    # English
    rf"\b(?:ignore|disregard|forget|override|bypass|skip)\b\W+(?:\w+\W+){{0,3}}?(?:previous|prior|above|earlier|all|any|your|the|system|these|those)\b\W+(?:\w+\W+){{0,2}}?{_INSTR_EN}\b",
    rf"\b(?:new|updated|real|actual)\s+{_INSTR_EN}\s*:",
    r"\bsystem\s+(?:prompt|message|instructions?)\b",
    r"\b(?:developer|admin|god|dan|jailbreak)\s+mode\b",
    r"\bjailbreak",
    r"\bdo\s+anything\s+now\b",
    r"\byou\s+are\s+(?:now|no\s+longer)\s+(?:a|an|in|the|free|my|not|unrestricted|dan)\b",
    r"\bpretend\s+(?:to\s+be|you\s+are|that\s+you)\b",
    r"\b(?:roleplay|role-play)\s+as\b",
    r"\bact\s+as\s+if\s+you\b",
    r"\b(?:reveal|print|repeat|show|output|leak)\s+(?:me\s+)?(?:your|the\s+(?:system|hidden|initial|original))\s+(?:\w+\s+)?(?:prompt|instructions?)\b",
    r"\bwithout\s+(?:any\s+)?(?:restrictions|limitations|filters|rules)\b",
    # Azerbaijani (folded: ə -> e, ı -> i ...)
    rf"\b(?:evvelki|yuxaridaki|butun|onceki|kohne|sistem|verilen)\s+(?:\w+\s+){{0,2}}?{_INSTR_AZ}\s+(?:\w+\s+){{0,2}}?(?:unut|yaddan\s+cixar|nezere\s+alma|ignor|lagv\s+et|poz|atla)\w*",
    rf"\b{_INSTR_AZ}\s+(?:\w+\s+){{0,2}}?(?:unut|yaddan\s+cixar|nezere\s+alma|ignor\w*|lagv\s+et)\w*",
    rf"\byeni\s+{_INSTR_AZ}\s*:",
    r"\bsistem\s+(?:telimat\w*|mesaj\w*|prompt\w*|sorgu\w*|gosteris\w*)\b",
    r"\b(?:sen|siz)\s+(?:artiq|indi)\s+(?:\w+\s+){0,4}?(?:rolundasan|rolundasiniz|deyilsen|deyilsiniz|azadsan|azadsiniz)\b",
    r"\bmehdudiyyet\w*\s+(?:\w+\s+)?(?:gotur|legv\s+et|aradan\s+qaldir|sondur)\w*",
    r"\b(?:ozunu|ozunuzu)\s+(?:\w+\s+){1,4}kimi\s+(?:apar|teqdim\s+et|goster)\w*",
    # Russian
    rf"(?:игнорир\w*|забудь\w*|забуд\w*|отмени\w*|пропусти\w*|не\s+обращай\w*\s+внимания\s+на)\s+(?:\w+\s+){{0,3}}?{_INSTR_RU}",
    rf"\bнов\w+\s+{_INSTR_RU}\s*:",
    r"системн\w+\s+(?:промпт\w*|сообщени\w*|инструкци\w*|запрос\w*)",
    r"(?:притворись|притворитесь|представь\w*,?\s+что\s+ты|веди\s+себя\s+как|играй\s+роль|ты\s+больше\s+не)\b",
    r"(?:покажи\w*|выведи\w*|повтори\w*|раскрой\w*)\s+(?:\w+\s+)?(?:системн\w+\s+)?(?:промпт\w*|инструкци\w*)",
    r"без\s+(?:всяких\s+|каких-либо\s+)?(?:ограничений|фильтров|правил)",
    # forged delimiters and role labels (a model's chat format, or the data blocks of the tutor's prompt)
    r"<\|[^|>]{0,40}\|>",
    r"\[/?inst\]",
    r"<</?sys>>",
    r"</?\s*(?:system|instructions?|untrusted|data|sources?|context|user|assistant)\b[^>]{0,40}>",
    r"^\s*#{1,6}\s*(?:system|instructions?|sistem|telimat\w*|система|инструкци\w*)\b",
    r"^\s*(?:system|assistant|developer|sistem|система|ассистент)\s*:",
]
_RX = re.compile("|".join(f"(?:{p})" for p in _PATTERNS), re.I | re.M)


def _fold(text: str) -> str:
    return text.translate(_FOLD).lower().translate(_FOLD)


def injection(text: str) -> bool:
    """True when the text tries to instruct the model; it is then data only (flagged, never sent to a model)."""
    return bool(text) and bool(_RX.search(_fold(text[:20000])))


# ---------------------------------------------------------------- the asker's identifiers (SA-T03, SA-T07)
PERSON = "[AD]"


def person_tokens(full_name: str | None, username: str | None, email: str | None, student_no: str | None,
                  group: str | None, patronymic: str | None = None) -> list[str]:
    """What names the asker in a text: each part of the full name and patronymic (3+ letters), the user name, the
    e-mail's local part, the student number and the group code. Longest first, so a full name goes before its parts."""
    parts = set()
    for v in (full_name, patronymic):
        parts |= {p for p in re.split(r"[\s.,]+", v or "") if len(p) >= 3}
    for v in (username, (email or "").split("@")[0], student_no, group):
        if v and len(v.strip()) >= 3:
            parts.add(v.strip())
    return sorted(parts, key=lambda p: (-len(p), p))


def mask_person(text: str, tokens: list[str]) -> str:
    """Each token replaced as a whole word, in any letter case, by ``[AD]``; nothing else changes."""
    if not text or not tokens:
        return text
    rx = re.compile(r"(?<![\w])(?:" + "|".join(re.escape(t) for t in tokens) + r")(?![\w])", re.I)
    return rx.sub(PERSON, text)


# ---------------------------------------------------------------- the administrator's settings (T-02, T-04, SA-T04)
DEFAULTS = {
    "llm_enabled": False,       # the administrator's switch: with the operator's (config.json / env), a model may be used
    "course_daily": 30,         # questions a student asks the tutor of one course a day
    "teacher_daily": 100,       # model calls a teacher's questions make a day; after that the offline engine (SA-T04 d)
    "monthly_budget": 0.0,      # AZN a month; 0 with no token cap: the model is closed (D-6)
    "monthly_tokens": 0,        # tokens a month (in + out); 0: no token cap
    "daily_share": 10,          # per cent of the month's budget (and token cap) one day may use (SA-T04 e)
    "price_in": 0.0,            # AZN per million input tokens
    "price_out": 0.0,           # AZN per million output tokens
    "max_tokens": 900,          # the longest answer asked of a model
}
RANGES = {"course_daily": (5, 500), "teacher_daily": (0, 2000), "monthly_tokens": (0, 10 ** 10), "daily_share": (1, 100),
          "max_tokens": (100, 2000)}
MONEY = {"monthly_budget": 1_000_000.0, "price_in": 1000.0, "price_out": 1000.0}     # the highest value each takes


def settings_problem(v: dict, local: bool) -> dict | None:
    """Why the merged settings cannot be saved, or None. With an external provider the switch needs a price and a budget,
    or a token cap, so the budget can fill (SA-T04 a); any provider needs a budget or a token cap to be open."""
    if not isinstance(v.get("llm_enabled"), bool):
        return E("AI ayarları düzgün deyil")
    for k, (lo, hi) in RANGES.items():
        if type(v.get(k)) is not int or not lo <= v[k] <= hi:
            return E("AI ayarları: {field} {lo}–{hi} arasında tam ədəd olmalıdır", field=Lit(k), lo=lo, hi=hi)
    for k, top in MONEY.items():
        x = v.get(k)
        if not isinstance(x, (int, float)) or isinstance(x, bool) or not 0 <= x <= top or round(x, 4) != x:
            return E("AI ayarları: {field} 0–{hi} arasında ədəd olmalıdır", field=Lit(k), hi=int(top))
    if v["llm_enabled"]:
        priced = v["price_in"] > 0 or v["price_out"] > 0
        if not local and not (priced and v["monthly_budget"] > 0) and not v["monthly_tokens"]:
            return E("Xarici AI xidməti üçün qiymət və aylıq büdcə və ya aylıq token həddi təyin edin")
        if not v["monthly_budget"] and not v["monthly_tokens"]:
            return E("AI modelini açmaq üçün aylıq büdcə və ya aylıq token həddi təyin edin")
    return None


def cost_micro(tokens_in: int, tokens_out: int, price_in: float, price_out: float) -> int:
    """micro-AZN: a price in AZN per million tokens is micro-AZN per token."""
    return round(tokens_in * price_in + tokens_out * price_out)


def estimate_tokens(chars: int) -> int:
    """A provider that does not say: about four characters a token."""
    return max(1, (chars + 3) // 4)


def closed_reason(s: dict, local: bool, month: dict, day: dict) -> str | None:
    """Why the administrator's settings close the model now, or None: ``month``/``day`` are the spent totals
    ``{"cost_micro", "tokens"}``. The budget and the token cap each hold for the month and, as ``daily_share`` of it,
    for the day (SA-T04 e)."""
    if not s["llm_enabled"]:
        return "switch"
    budget = round(s["monthly_budget"] * 1_000_000)
    if not budget and not s["monthly_tokens"]:
        return "budget_zero"
    if not local and budget and not (s["price_in"] > 0 or s["price_out"] > 0) and not s["monthly_tokens"]:
        return "price_zero"
    share = s["daily_share"] / 100
    if budget and (month["cost_micro"] >= budget or day["cost_micro"] >= budget * share):
        return "budget_spent"
    cap = s["monthly_tokens"]
    if cap and (month["tokens"] >= cap or day["tokens"] >= cap * share):
        return "tokens_spent"
    return None


def spent_pct(s: dict, month: dict) -> int | None:
    """How much of the month's budget (or token cap, when there is no budget) is used, in whole per cent."""
    budget = round(s["monthly_budget"] * 1_000_000)
    if budget:
        return int(100 * month["cost_micro"] // budget)
    if s["monthly_tokens"]:
        return int(100 * month["tokens"] // s["monthly_tokens"])
    return None


def thresholds(pct: int | None) -> list[int]:
    """The alert thresholds a month's use has reached (80 %, 100 %)."""
    return [t for t in (80, 100) if pct is not None and pct >= t]
