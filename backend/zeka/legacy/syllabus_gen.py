"""The syllabus assistant's first draft (2026-12-04): Azerbaijani syllabus content built from the course's own data,
not UI text (the generated sentences are data the teacher edits, like a lecture's text)."""
from __future__ import annotations

import re

from . import engine
from ..core import tenant
from .store import iso, now, row, rows, setting


# ---------------------------------------------------------------- syllabus assistant
# Offline, from the course's own data only (lecture materials, the registry, Forma №3, the timetable, the university's
# settings); a field with no source stays empty for the teacher. Sources: Anderson & Krathwohl (eds), A Taxonomy for
# Learning, Teaching, and Assessing (Longman, 2001), pp. 67-68 (one measurable verb per outcome, by level); Biggs & Tang,
# Teaching for Quality Learning at University (constructive alignment: every outcome taught and assessed); ABET Criteria
# 3 and 5 and ENAEE EUR-ACE (measurable outcomes mapped to topics and assessment); EQF, Council Recommendation 2017/C
# 189/03; Cabinet of Ministers resolution no. 348 of 24.12.2013 (credit system: the attendance limit, hours per credit and
# the 15-week term are tenant settings, not constants, since the clause was not verified).
_FOLD = str.maketrans("əöüşçğı", "eouscgi", "\u0307")
PREFIX = re.compile(r"^\s*(Mühazirə|Mövzu|Dərs|Lecture|Topic|Lesson|Unit|Лекция|Тема)\s*\d+\s*[.:—–-]?\s*", re.I)

# chunk headings that are a lecture's scaffolding, not a week's topic (matched folded, by start)
NOT_TOPICS = ("giriş", "əsas anlayışlar", "key vocabulary", "xülasə", "summary", "lecture summary", "nəticə", "yoxlama sualları",
              "özünüyoxlama", "tipik səhvlər", "nümunə", "məsələ nümunəsi", "misal", "məsələlər", "tapşırıqlar", "exercises", "example",
              "ədəbiyyat", "mündəricat", "təkrar", "tətbiq sahələri", "tətbiqlər", "ümumi məlumat", "təriflər", "terminlər", "təsvir")

# Bloom level -> verbs (3rd person, present); remember never makes an outcome of its own
VERBS = {"understand": ("izah edir", "şərh edir", "təsnif edir", "müqayisə edir", "xülasə edir", "əlaqələndirir"),
         "apply": ("tətbiq edir", "həll edir", "hesablayır", "istifadə edir", "ölçür", "modelləşdirir", "proqramlaşdırır"),
         "analyze": ("təhlil edir", "ayırd edir", "araşdırır", "diaqnostika edir", "strukturlaşdırır"),
         "evaluate": ("yoxlayır", "qiymətləndirir", "əsaslandırır", "seçir"),
         "create": ("layihələndirir", "tərtib edir", "işləyib hazırlayır", "qurur", "yaradır")}
LEVELS = ("understand", "apply", "analyze", "evaluate", "create")
# a verb's sentence from the lecture's own data only: {t} its title, {g} its terms ("A və B"), {g2} two terms ("A ilə B"),
# {f} its next unused formula, {c} (empty) needs program code; a frame whose datum the lecture lacks is skipped for the next verb of the level
FRAMES = {
    "izah edir": ("{g} terminlərinin mənasını izah edir", "{t} mövzusunu izah edir"),
    "şərh edir": ("{g} terminlərinin mənasını şərh edir", "{t} mövzusunu şərh edir"),
    "müqayisə edir": ("{g2} terminlərini müqayisə edir",),
    "təsnif edir": ("{g} terminlərini təsnif edir",),
    "xülasə edir": ("{t} mövzusunu xülasə edir",), "əlaqələndirir": ("{g} terminlərini bir-biri ilə əlaqələndirir",),
    "tətbiq edir": ("{f} düsturunu {t} üzrə məsələlərdə tətbiq edir",),
    "həll edir": ("{f} düsturundan istifadə edərək {t} üzrə məsələləri həll edir",),
    "hesablayır": ("{t} üzrə kəmiyyətləri {f} düsturu ilə hesablayır",),
    "istifadə edir": ("{f} düsturundan {t} üzrə hesablamalarda istifadə edir", "{g} terminlərindən texniki mətndə düzgün istifadə edir"),
    "ölçür": ("{g} kəmiyyətlərini laboratoriyada ölçür",),
    "proqramlaşdırır": ("{t} üzrə tapşırıqları proqramlaşdırır{c}",),
    "modelləşdirir": ("{t} üzrə məsələni proqram kodu ilə modelləşdirir{c}",),
    "təhlil edir": ("{f} düsturundakı kəmiyyətlərin asılılığını təhlil edir",),
    "ayırd edir": ("{g2} terminlərini bir-birindən ayırd edir",),
    "araşdırır": ("{f} düsturunda bir kəmiyyətin dəyişməsinin nəticəyə təsirini araşdırır",),
    "diaqnostika edir": ("{f} düsturunun tətbiqində buraxılan səhvləri diaqnostika edir",
                         "{t} üzrə proqram kodundakı səhvləri diaqnostika edir{c}"),
    "strukturlaşdırır": (),
    "qiymətləndirir": ("{f} düsturu ilə alınan nəticənin dəqiqliyini qiymətləndirir",),
    "əsaslandırır": ("{t} üzrə məsələ üçün {f} düsturunun seçimini əsaslandırır",),
    "yoxlayır": ("{t} üzrə alınan nəticələri {f} düsturu ilə yoxlayır",
                 "{g} terminlərinin düzgün işlədilməsini yoxlayır"),
    "seçir": ("{t} üzrə məsələ üçün {f} və digər düsturlardan uyğun olanını seçir",)}
FORMULA = {"hesablayır", "həll edir"}        # apply verbs that need a formula
PRACTICE = "məsələ həlli"
REVIEW = "Yekun təkrar"
UNIT_OF = {"Mühazirə": "lecture", "Məşğələ": "seminar", "Seminar": "seminar", "Laboratoriya": "lab"}


def fold(s: str) -> str:
    return engine.az_lower(s).translate(_FOLD)


_NOT = tuple(fold(x) for x in NOT_TOPICS)


def _title(s: str) -> str:
    """A lecture or heading title without its "Mühazirə N." prefix, its "(2)" chunk counter or a bilingual (…) part."""
    s = PREFIX.sub("", s or "")
    return " ".join(re.sub(r"\s*\([^)]*\)", "", s).split()).strip(" .:—–-")


def _case(s: str, text: str, title: bool = False) -> str:
    """The phrase inside a sentence: its first letter lowered unless it is an acronym (RC) or a proper name, which the
    lecture writes capitalised after a lowercase word (Om, Kirxhof)."""
    if not s or s[:2].isupper() or not s[0].isupper():
        return s
    w = s.split()[0]
    if re.search(r"[a-zəöüşçğı,] " + re.escape(w) + r"\b", text):
        return s
    low = engine.az_lower(s[:1]) + s[1:]
    if title and re.search(r"(?<!\w)" + re.escape(w) + r"[a-zəöüşçğı]{1,4}(?!\w)", text):
        return s                            # inflected with its capital kept: a name (Kirxhofun)
    return low


def _and(xs: list[str]) -> str:
    return ", ".join(xs[:-1]) + " və " + xs[-1] if len(xs) > 1 else (xs[0] if xs else "")


def _ord(n: int) -> str:
    """The Azerbaijani ordinal suffix of a number (5-ci, 3-cü, 6-cı, 9-cu)."""
    last = n % 10 or (n % 100) // 10 * 10
    return {1: "ci", 2: "ci", 3: "cü", 4: "cü", 5: "ci", 6: "cı", 7: "ci", 8: "ci", 9: "cu", 10: "cu", 20: "ci", 30: "cu",
            40: "cı", 50: "ci", 60: "cı", 70: "ci", 80: "ci", 90: "cı"}.get(last, "ci")


def _lectures(c, mats) -> list[dict]:
    out = []
    for m in mats:
        title = _title(m["title"])
        chunks = rows(c, "SELECT heading, text FROM chunks WHERE material_id=? ORDER BY seq", (m["id"],))
        subs: list[dict] = []
        for ch in chunks:
            h = _title(re.sub(r"\s*\(\d+\)$", "", ch["heading"] or ""))
            if not h or fold(h).startswith(_NOT) or fold(h) == fold(title):
                continue
            if subs and subs[-1]["h"] == h:
                subs[-1]["text"] += "\n" + ch["text"]
            else:
                subs.append({"h": h, "text": ch["text"] or ""})
        out.append({"title": title or m["title"], "text": m["text"], "terms": [t for t, _ in engine.glossary(m["text"])],
                    "formulas": engine.formulas(m["text"]), "code": bool(engine.code_blocks(m["text"])), "subs": subs, "chunks": len(chunks)})
    return out


def _sentence(verb: str, title: str, terms: list[str], formula: str, code: bool = False) -> str | None:
    """The verb's first frame whose data the lecture has, else None."""
    for fr in FRAMES[verb]:
        if ("{g}" in fr and not terms) or ("{g2}" in fr and len(terms) < 2) or ("{f}" in fr and not formula) or ("{c}" in fr and not code):
            continue
        if len(terms) == 1:                 # one term: singular
            fr = fr.replace("terminlərini", "terminini").replace("terminlərinin", "termininin").replace("terminlərindən", "terminindən")
        return " ".join(fr.format(t=title, g=_and(terms), g2=" ilə ".join(terms[:2]), f=formula, c="").split())
    return None


def _phrases(desc: str) -> list[str]:
    return [p.strip(" .") for p in re.split(r"[,.;]", desc or "") if len(p.strip(" .")) >= 3]


def _outcomes(co, lecs: list[dict], labs: bool, english: bool) -> list[dict]:
    """5-6 outcomes, one verb each, rising through Bloom's levels, each built from one lecture's title, terms and formulas
    (``lec``: the lecture's index), and a closing outcome over the course's lectures (``lec`` None). No lectures: the
    registry description's phrases at the understand and apply levels (``lec``: the phrase's week); nothing is invented."""
    if not lecs:
        out: list[dict] = []
        for k, p in enumerate(_phrases(co.get("description") or "")[:4]):
            level = "understand" if k < 2 else "apply"
            line = "{} mövzusunu {}".format(_case(p, ""), ("izah edir", "şərh edir", "tətbiq edir", "istifadə edir")[k])
            out.append({"text": line[:1].upper() + line[1:], "bloom": level, "lec": k})
        return out
    n = len(lecs)
    pick = sorted({round(i * (n - 1) / 3) for i in range(4)}) if n > 4 else list(range(n))
    plan: list[tuple[str, int]] = []
    if not lecs[0]["code"] and (lecs[0]["formulas"] or n == 1 or pick[0] == n - 1) and lecs[0]["terms"]:
        plan.append(("understand", 0))       # the first lecture's definitions, when its own outcome is a higher level
    for k, i in enumerate(pick):
        if i == n - 1 and n > 1:
            level = "evaluate"
        elif k == 0:
            level = "apply" if lecs[i]["code"] or lecs[i]["formulas"] else "understand"
        else:
            level = "analyze" if k >= len(pick) - 2 else "apply"
        plan.append((level, i))
    have = {lv for lv, _ in plan}
    if "apply" not in have:
        plan.append(("apply", pick[min(1, len(pick) - 1)]))
    if "analyze" not in have and n > 1:
        plan.append(("analyze", pick[-2] if len(pick) > 1 else 0))
    count: dict[str, int] = {}
    res: list[dict] = []
    verbs_used: set[str] = set()
    used_terms: set[str] = set()
    used_f: set[str] = set()
    for level, li in plan:
        lec = lecs[li]
        if count.get(level, 0) >= 2:
            continue
        verbs = VERBS[level]
        if level == "apply" and lec["code"] and not english:
            verbs = ("proqramlaşdırır", "modelləşdirir")
        title = _case(lec["title"].split(":")[0].strip(), lec["text"], True)     # "Kinematika: yerdəyişmə, ..." -> its head
        # an English course's glossary terms are bare English words: no Azerbaijani sentence is built on them
        terms = [_case(t, lec["text"]) for t in lec["terms"] if fold(t) not in fold(lec["title"]) and fold(t) not in used_terms][:2]
        if english:      # an English course's terms are English words: quoted as cited words, never bare Azerbaijani nouns
            terms = ["«" + t + "»" for t in terms]
        # each outcome takes the lecture's next formula not yet named by another outcome, never one formula twice
        formula = next((f for f in lec["formulas"] if f not in used_f), "") if not lec["code"] and not english else ""
        text: str | None = None
        for v in verbs[count.get(level, 0):] + verbs:
            if v in verbs_used or (v == "ölçür" and not labs) or (v in FORMULA and not formula):
                continue
            text = _sentence(v, title, terms, formula, lec["code"] and not english)
            if text:
                verbs_used.add(v)
                break
        if not text:
            continue
        used_terms.update(fold(t.strip("«»")) for t in terms if t in text)
        if formula in text:
            used_f.add(formula)
        count[level] = count.get(level, 0) + 1
        # a sentence that opens with a formula keeps the formula's own case (lim, i(t))
        res.append({"text": text if formula and text.startswith(formula) else text[:1].upper() + text[1:], "bloom": level, "lec": li})
    # the closing outcome over the course: its lectures' titles (first, middle, last), never one lecture's frame again
    if n > 1 and labs:
        res.append({"text": "Laboratoriya işlərinin nəticələrini hesabat şəklində tərtib edir", "bloom": "create", "lec": None})
    order = {lv: k for k, lv in enumerate(LEVELS)}
    return sorted(res, key=lambda o: order[o["bloom"]])[:6] if len(res) <= 6 else _cap(res, order)


def _cap(res: list[dict], order: dict) -> list[dict]:
    """At most six outcomes: the closing one kept, then one per level before a second of any level."""
    seen: set[str] = set()
    first = [o for o in res if o["lec"] is None or not (o["bloom"] in seen or seen.add(o["bloom"]))]  # type: ignore[func-returns-value]
    rest = [o for o in res if o not in first]
    return sorted((first + rest)[:6], key=lambda o: order[o["bloom"]])


def _weeks(lecs: list[dict], teach: int, practice: bool) -> list[tuple[int | None, list[str], list[str]]]:
    """(lecture, sub-topics, chunk texts) for each teaching week, in the lectures' order, each topic once: a lecture's
    sub-topic headings split it over weeks; too many merge two to a week; too few weeks give the lecture with the most
    chunks a problem-solving week (with seminar or lab hours) and leave the rest empty for the teacher."""
    units: list[list[tuple[int | None, list[str], list[str]]]] = [[(i, [s["h"]], [s["text"]]) for s in L["subs"]] or [(i, [], [L["text"]])] for i, L in enumerate(lecs)]
    flat = [u for us in units for u in us]
    while len(flat) > teach:
        # merge the neighbouring pair of one lecture with the fewest sub-topics in total
        best = min((k for k in range(len(flat) - 1) if flat[k][0] == flat[k + 1][0]), default=None,
                   key=lambda k: (len(flat[k][1]) + len(flat[k + 1][1]), k))
        if best is None:
            break
        a, b = flat[best], flat[best + 1]
        flat[best:best + 2] = [(a[0], a[1] + b[1], a[2] + b[2])]
    extra = teach - len(flat)
    if extra > 0 and practice:
        # a problem-solving week only for a lecture with formulas or code: a session of its own, not a lecture
        for i in sorted((i for i in range(len(lecs)) if lecs[i]["formulas"] or lecs[i]["code"]), key=lambda i: (-lecs[i]["chunks"], i))[:extra]:
            last = max(k for k, u in enumerate(flat) if u[0] == i)
            flat.insert(last + 1, (i, [PRACTICE], []))
    flat += [(None, [], [])] * (teach - len(flat))
    return flat[:teach] if len(flat) > teach else flat


def build_syllabus(c, co, weeks=None):
    from ..modules.syllabus import service as syllabus      # Forma №3 hours (Task 16) through the module's service
    rules = tenant.load(c)                    # Task 17: the university's scheme and attendance limit
    grading = rules["grading"]
    tt = rules.get("timetable") or {}
    weeks = int(weeks or tt.get("weeks_expected") or 15)
    per_credit = float(rules.get("hours_per_credit") or 30)
    teacher = row(c, "SELECT full_name, title FROM users WHERE id=?", (co["teacher_id"],))
    weekly = rows(c, "SELECT kind, COUNT(*) n FROM timetable WHERE course_id=? GROUP BY kind", (co["id"],))
    hours = syllabus.imported(c, co["id"])
    if not hours:
        pair = float(tt.get("pair_hours") or 2)
        for w in weekly:
            k = UNIT_OF.get(w["kind"])
            if k:
                hours[k] = hours.get(k, 0.0) + w["n"] * pair * weeks
    hours = {k: v for k, v in hours.items() if v > 0}
    contact = sum(hours.values())
    total = (co["credits"] or 0) * per_credit
    labs, practice = bool(hours.get("lab")), bool(hours.get("lab") or hours.get("seminar"))
    english = co["code"].startswith(("İNG", "ING"))
    mats = rows(c, "SELECT id, title, text FROM materials m WHERE course_id=? AND NOT EXISTS (SELECT 1 FROM materials n "
                   "WHERE n.replaces_id=m.id) ORDER BY id", (co["id"],))      # the current versions (Task 22)
    lecs = _lectures(c, mats)
    outcomes = _outcomes(co, lecs, labs, english)

    # colloquia: the scheme's own components only, k-th of n at round(k * weeks / (n + 1)), never the last week
    colloq = [x["name"] for x in grading["components"] if re.search("kollokvium|colloq", fold(x["name"]))]
    at: dict[int, str] = {}
    for k, name in enumerate(colloq, start=1):
        w = min(max(round(k * weeks / (len(colloq) + 1)), 2), weeks - 1)
        while w in at and w < weeks - 1:
            w += 1
        at.setdefault(w, name)
    teach_weeks = [w for w in range(1, weeks) if w not in at]
    slots = _weeks(lecs, len(teach_weeks), practice) if lecs else []
    if not lecs:   # no materials: the registry description's phrases, else empty topics for the teacher
        phrases = _phrases(co.get("description") or "")
        slots = [(i, [phrases[i][:1].upper() + phrases[i][1:]], []) if i < len(phrases) else (None, [], []) for i in range(len(teach_weeks))]
    plan, labs_placed, prev = [], 0, 0
    sessions = min(len(teach_weeks), round(hours.get("lab", 0) / float(tt.get("pair_hours") or 2))) if labs else 0
    for w in range(1, weeks + 1):
        if w in at:
            a, b = prev + 1, w - 1
            span = f"{a}–{b}-{_ord(b)} həftələrdə keçilmiş mövzular" if a < b else f"{b}-{_ord(b)} həftədə keçilmiş mövzu"
            plan.append({"week": w, "topic": at[w], "activity": "Bilik yoxlaması: " + span, "lec": None,
                         "colloq": at[w]})
            prev = w
            continue
        if w == weeks:
            plan.append({"week": w, "topic": REVIEW, "activity": "Konsultasiya və imtahana hazırlıq", "lec": None})
            continue
        ti = teach_weeks.index(w)
        lec_i, subs, texts = slots[ti] if ti < len(slots) else (None, [], [])
        L = lecs[lec_i] if lecs and lec_i is not None else None
        practice_week = subs == [PRACTICE]
        if L is None:
            topic = subs[0] if subs else ""
        else:
            whole = all(s[0] != lec_i for k, s in enumerate(slots) if k != ti)
            first = next(k for k, s in enumerate(slots) if s[0] == lec_i) == ti
            # the lecture's title once, in its first week; its later weeks name their own sub-topics
            # a sub-topic the title already names is not repeated after it ("Om qanunu" under "... və Om qanunu")
            own = [x for x in subs if fold(x) not in fold(L["title"])]
            topic = L["title"] if whole or not subs or (first and not own) else f"{L['title']}: {'; '.join(own)}" if first else "; ".join(subs)
            if practice_week:
                topic = f"{L['title']}: {PRACTICE}"
        acts = []
        lf = [" ".join(x.split()) for x in (L["formulas"] if L else [])][:3]
        if practice_week:
            acts.append(("Seminar" if hours.get("seminar") else "Məşğələ") + ": " + PRACTICE + (" (" + ", ".join(lf) + ")" if lf else ""))
        elif hours.get("lecture") and topic:
            acts.append("Mühazirə")
        terms = [t for x in texts for t, _ in engine.glossary(x)][:2]      # the week's own text only
        if hours.get("seminar") and not practice_week and (terms or (L and subs)):
            what = _and([_case(t, L['text'] if L else '') for t in terms]) if terms else subs[-1]
            kind = "məsələlər" if not english and [x for t in texts for x in engine.formulas(t)] else "tapşırıqlar"
            if fold(what) in fold(topic):     # the seminar does not repeat the topic in the cell next to it
                acts.append("Seminar: " + (PRACTICE if kind == "məsələlər" else "tapşırıqlar"))
            else:
                acts.append("Seminar: " + what + ("" if english else " üzrə " + kind))
        if sessions and (ti + 1) * sessions // len(teach_weeks) > ti * sessions // len(teach_weeks) and topic:
            labs_placed += 1
            acts.append("Laboratoriya işi № " + str(labs_placed))
        plan.append({"week": w, "topic": topic, "activity": ". ".join(acts), "lec": lec_i})
    tl = [r["name"] for r in rows(c, "SELECT t.name FROM course_tools ct JOIN tools t ON t.key=ct.tool_key WHERE ct.course_id=? ORDER BY t.name",
                                  (co["id"],))]
    desc = (co.get("description") or "").strip()
    if desc and not desc.endswith("."):
        desc += "."
    facts = "Fənnin həcmi {:g} kredit, auditoriya yükü {:g} saatdır.".format(co["credits"], contact) if co.get("credits") and contact else ""
    return {
        "course": {"name": co["name"], "code": co["code"], "credits": co["credits"], "teacher": teacher["full_name"] if teacher else "",
                   "teacher_title": teacher["title"] if teacher else "", "semester": setting(c, "university")["semester"],
                   "prereq": co.get("prereq") or "", "language": "İngilis dili" if english else "Azərbaycan dili"},
        "description": " ".join(x for x in (desc, facts) if x),   # the topics are the plan's, not repeated here
        "workload": {"total": total, "contact": contact, "independent": max(total - contact, 0), "weeks": weeks,
                     "pairs": sum(w["n"] for w in weekly), "hours": hours} if co.get("credits") else {},
        "outcomes": outcomes,
        "plan": plan,
        "assessment": [[x["name"], x["max"]] for x in grading["components"]] + [[grading["exam"]["name"], grading["exam"]["max"]]],
        "materials": [],    # lecture titles are not a bibliography: the literature stays empty for the teacher
        "tools": tl,
        "policies": [],
        "generated_at": iso(now()),
    }
