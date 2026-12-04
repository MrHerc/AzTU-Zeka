"""The structured syllabus (tasks/todo.md, Task 23). No I/O.

A syllabus is data, not prose: learning outcomes with their Bloom level, the weekly plan that names the outcomes it
serves, the assessment with its weights, the rules (attendance limit, late work, use of AI), prerequisites, literature
and the workload. ``validate`` keeps only the known fields, coerced to their types, and refuses a syllabus that breaks
the university's rules: the weights add up to 100, the exam weighs what the university's scheme says, and the
attendance limit may only be lowered (``core/tenant.py``). Every save is a new version; the service never edits one.
"""
from __future__ import annotations

import copy
import math
import re

from ...core.i18n import E, Lit

BLOOM = ("remember", "understand", "apply", "analyze", "evaluate", "create")
KINDS = ("attendance", "component", "exam")
AI_POLICIES = ("allowed", "limited", "forbidden")
LITERATURE = ("main", "extra")
WORKLOAD = ("lecture", "seminar", "lab", "independent")
UNIT_WORKLOAD = {"lecture": "lecture", "seminar": "seminar", "lab": "lab"}      # teaching unit kind -> workload field
OUTCOME_ID = re.compile(r"^N[1-9][0-9]?$", re.ASCII)
AZ_UPPER = str.maketrans({"i": "İ", "ı": "I"})           # Python raises i to I


def _text(v, lo: int, hi: int) -> str | None:
    s = " ".join(str(v).split()) if isinstance(v, str) else None
    return s if s is not None and lo <= len(s) <= hi else None


def _number(v, lo: float, hi: float) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        return None
    return float(v)


def _int(v, lo: int, hi: int) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi else None


def validate(data, rules: dict) -> tuple[dict, dict | None]:
    """(the clean syllabus, None) or ({}, the reason). ``rules``: the university's settings (tenant.load)."""
    if not isinstance(data, dict):
        return {}, E("Sillabus məlumatı düzgün deyil")
    description = data.get("description")
    if description is not None and not isinstance(description, str):
        return {}, E("Fənnin təsviri mətn olmalıdır")
    # paragraphs stay (Checkpoint D, PY-5): spaces are tidied per line, more than one blank line becomes one
    lines = [" ".join(line.split()) for line in (description or "").splitlines()]
    desc = "\n".join(lines).strip()
    while "\n\n\n" in desc:
        desc = desc.replace("\n\n\n", "\n\n")
    if len(desc) > 4000:
        return {}, E("Fənnin təsviri ən çox 4000 simvoldur")
    out: dict = {"description": desc}

    outcomes = data.get("outcomes")
    if not isinstance(outcomes, list) or not 1 <= len(outcomes) <= 20:
        return {}, E("Təlim nəticələrinin sayı 1 ilə 20 arasında olmalıdır")
    out["outcomes"] = []
    for o in outcomes:
        oid = o.get("id") if isinstance(o, dict) else None
        text = _text(o.get("text"), 10, 500) if isinstance(o, dict) else None
        bloom = o.get("bloom") if isinstance(o, dict) else None
        if not (isinstance(oid, str) and OUTCOME_ID.fullmatch(oid)) or text is None or bloom not in BLOOM:
            return {}, E("Hər nəticənin kodu (N1, N2 …), 10–500 simvolluq mətni və Bloom səviyyəsi olmalıdır")
        out["outcomes"].append({"id": oid, "text": text, "bloom": bloom})
    ids = [o["id"] for o in out["outcomes"]]
    if len(set(ids)) != len(ids):
        return {}, E("Nəticə kodları təkrarlanmamalıdır")

    plan = data.get("plan")
    if not isinstance(plan, list) or not 1 <= len(plan) <= 30:
        return {}, E("Həftəlik plan 1 ilə 30 həftə arasında olmalıdır")
    out["plan"] = []
    for p in plan:
        week = _int(p.get("week"), 1, 30) if isinstance(p, dict) else None
        topic = _text(p.get("topic"), 3, 300) if isinstance(p, dict) else None
        serves = p.get("outcomes", []) if isinstance(p, dict) else None
        activity = _text(p.get("activity") or "", 0, 500) if isinstance(p, dict) else None
        if week is None or topic is None or activity is None or not isinstance(serves, list):
            return {}, E("Hər həftənin nömrəsi (1–30) və 3–300 simvolluq mövzusu olmalıdır")
        if any(x not in ids for x in serves):
            return {}, E("Həftə {n} sillabusda olmayan nəticəyə istinad edir", n=week)
        out["plan"].append({"week": week, "topic": topic, "outcomes": list(dict.fromkeys(serves)), "activity": activity})
    weeks = [p["week"] for p in out["plan"]]
    if len(set(weeks)) != len(weeks):
        return {}, E("Həftə nömrələri təkrarlanmamalıdır")
    out["plan"].sort(key=lambda p: p["week"])

    grading = rules["grading"]
    items = data.get("assessment")
    if not isinstance(items, list) or not 2 <= len(items) <= 15:
        return {}, E("Qiymətləndirmədə 2 ilə 15 arasında komponent olmalıdır")
    out["assessment"] = []
    for a in items:
        name = _text(a.get("name"), 2, 100) if isinstance(a, dict) else None
        kind = a.get("kind") if isinstance(a, dict) else None
        weight = _number(a.get("weight"), 0.5, 100) if isinstance(a, dict) else None
        assesses = a.get("outcomes", []) if isinstance(a, dict) else None
        if name is None or kind not in KINDS or weight is None or not isinstance(assesses, list):
            return {}, E("Hər komponentin adı, növü və 0,5–100 arasında çəkisi olmalıdır")
        if any(x not in ids for x in assesses):
            return {}, E("«{name}» komponenti sillabusda olmayan nəticəyə istinad edir", name=Lit(name))
        out["assessment"].append({"name": name, "kind": kind, "weight": round(weight, 2), "outcomes": list(dict.fromkeys(assesses))})
    names = [a["name"] for a in out["assessment"]]
    if len(set(names)) != len(names):
        return {}, E("Komponent adları təkrarlanmamalıdır")
    exams = [a for a in out["assessment"] if a["kind"] == "exam"]
    if len(exams) != 1 or sum(1 for a in out["assessment"] if a["kind"] == "attendance") > 1:
        return {}, E("Qiymətləndirmədə bir imtahan və ən çox bir davamiyyət komponenti olur")
    if exams[0]["weight"] != float(grading["exam"]["max"]):
        return {}, E("İmtahanın çəkisi universitetin qaydasına görə {n} olmalıdır", n=grading["exam"]["max"])
    total = round(sum(a["weight"] for a in out["assessment"]), 2)
    if total != 100:
        return {}, E("Çəkilərin cəmi 100 olmalıdır, indi {n}", n=f"{total:g}")

    raw = data.get("rules")
    r: dict = raw if isinstance(raw, dict) else {}
    ceiling = float(rules["attendance"]["limit_percent"])
    limit = _number(r.get("attendance_limit"), 1, 100)
    if limit is None:
        return {}, E("Davamiyyət həddini faizlə yazın")
    if limit > ceiling:
        return {}, E("Sillabusun davamiyyət həddi universitetin həddindən ({n}%) yuxarı ola bilməz", n=f"{ceiling:g}")
    ai = r.get("ai_policy")
    if ai not in AI_POLICIES:
        return {}, E("AI siyasətini seçin")
    late, note = _text(r.get("late_policy") or "", 0, 1000), _text(r.get("ai_note") or "", 0, 1000)
    if late is None or note is None:
        return {}, E("Qayda mətni 1000 simvoldan uzun olmamalıdır")
    out["rules"] = {"attendance_limit": limit, "late_policy": late, "ai_policy": ai, "ai_note": note}

    # a prerequisite is a course of the registry, kept by its code ({"code": ...}; the service checks that it exists);
    # the free text of a version saved before the registry link stays readable and may stay in a new one
    pre = data.get("prerequisites") or []
    if not isinstance(pre, list) or len(pre) > 20 or any(_text(x, 1, 200) is None for x in pre if not isinstance(x, dict)):
        return {}, E("Ən çox 20 prerekvizit göstərilə bilər, hər biri 200 simvola qədər")
    out["prerequisites"] = []
    for x in pre:
        code = _text(x.get("code"), 1, 40) if isinstance(x, dict) else None
        if isinstance(x, dict) and code is None:
            return {}, E("Prerekvizit fənnin kodu düzgün deyil")
        item = {"code": code} if code else _text(x, 1, 200)
        if item not in out["prerequisites"]:
            out["prerequisites"].append(item)

    lit = data.get("literature") or []
    if not isinstance(lit, list) or len(lit) > 50:
        return {}, E("Ədəbiyyat siyahısında ən çox 50 mənbə ola bilər")
    out["literature"] = []
    for x in lit:
        title = _text(x.get("title"), 3, 500) if isinstance(x, dict) else None
        if title is None or x.get("kind") not in LITERATURE:
            return {}, E("Hər mənbənin 3–500 simvolluq adı və növü (əsas və ya əlavə) olmalıdır")
        out["literature"].append({"title": title, "kind": x["kind"]})
    titles = [x["title"] for x in out["literature"]]
    if len(set(titles)) != len(titles):                  # the diff keys sources by title (audit SYL-D2)
        return {}, E("Ədəbiyyat siyahısında eyni adlı iki mənbə ola bilməz")

    raw = data.get("workload")
    w: dict = raw if isinstance(raw, dict) else {}
    out["workload"] = {}
    for k in WORKLOAD:
        v = _number(w.get(k, 0), 0, 2000)
        if v is None:
            return {}, E("İş yükü saatları 0 ilə 2000 arasında olmalıdır")
        out["workload"][k] = round(v, 2)
    return out, None


def prefixes(q: str) -> list[str]:
    """The forms a typed start of a course's code or name is looked up in: as typed, with a capital first and in capitals
    (a code), each the Azerbaijani way (i -> İ, RİY-1101) and the English way (INF-101). Fewer than 2 letters: none."""
    q = " ".join(q.split())[:100]
    if len(q) < 2:
        return []
    az = q.translate(AZ_UPPER)
    return list(dict.fromkeys((q, az[0].upper() + q[1:], q[0].upper() + q[1:], az.upper(), q.upper())))


def prereq_codes(data: dict) -> list[str]:
    """The registry codes among a syllabus's prerequisites."""
    return [x["code"] for x in data.get("prerequisites", []) if isinstance(x, dict)]


def copied(data: dict, imported: dict[str, float], ceiling: float) -> dict:
    """A first draft from another course's published syllabus: its outcomes, plan, assessment, rules, prerequisites and
    literature; the contact hours are this course's Forma №3 hours when it has them, and an attendance limit above the
    university's limit of today comes down to it (the copy is checked like any save)."""
    out = copy.deepcopy(data)
    if imported:
        out["workload"] = {**out.get("workload", {}), **{k: float(imported.get(k, 0)) for k in UNIT_WORKLOAD.values()}}
    out.setdefault("rules", {})["attendance_limit"] = min(float(out["rules"].get("attendance_limit") or ceiling), ceiling)
    return out


def exam_defaults(data: dict) -> dict:
    """What a published syllabus sets for a new exam of its course (plan A12, Task 25): the exam component's name as the
    title, its weight (the course's grading already takes it) and the outcomes it assesses. The duration, the form and a
    question count per outcome are not in a syllabus, and exam questions carry no outcome: the teacher sets those."""
    exam = next((a for a in data.get("assessment", []) if a.get("kind") == "exam"), None)
    if not exam:
        return {}
    outcomes = {o["id"]: o for o in data.get("outcomes", [])}
    return {"title": exam["name"], "weight": exam["weight"],
            "outcomes": [outcomes[i] for i in exam.get("outcomes", []) if i in outcomes]}


# the overview of a term (the academic office, the dean's office, leadership): a course's state is its latest version's
OVERVIEW = ("none", "draft", "submitted", "approved", "published")


def overview_state(latest_status: str | None) -> str:
    """A course with no version has none; a returned version is back with its author, as a draft is."""
    return "none" if not latest_status else "draft" if latest_status == "returned" else latest_status


def workload_from_units(units: list[dict]) -> dict[str, float]:
    """Contact hours of a term by kind from the course's teaching units (Forma №3, Task 16). A student sits in one
    lecture stream and one group, so a kind's hours are those of its largest unit, not the sum over groups."""
    out: dict[str, float] = {}
    for u in units:
        k = UNIT_WORKLOAD.get(u.get("kind") or "")
        if k and u.get("hours"):
            out[k] = max(out.get(k, 0.0), round(float(u["hours"]), 2))
    return out


def workload_diff(workload: dict, imported: dict) -> list[dict]:
    """The kinds whose hours differ from Forma №3: shown to the department head on approval (Task 23, Task 25)."""
    return [{"kind": k, "imported": imported[k], "syllabus": workload.get(k, 0)} for k in WORKLOAD
            if k in imported and round(float(workload.get(k, 0)), 2) != round(float(imported[k]), 2)]


_FOLD = str.maketrans("əöüşçğıİI", "eouscgiii", "̇")


def _fold(s: str) -> str:
    return str(s).translate(_FOLD).lower()


NO_TOPIC = "Mühazirə materiallarında bu həftənin mövzusu yoxdur"


def _links(outcomes: list[dict], plan: list[dict], lec_of: dict[str, int | None], teach: list[int]) -> None:
    """Rule of constructive alignment (Biggs & Tang): an outcome is taught in its lecture's weeks (the closing one in the
    last lecture's), never in a colloquium or review week; every teaching week serves at least one outcome."""
    week_lec = {p["week"]: p.get("lec") for p in plan if p["week"] in teach}
    lecs = [x for x in week_lec.values() if isinstance(x, int)]
    last = max(lecs) if lecs else None
    by_week = {p["week"]: p for p in plan}
    for o in outcomes:
        lec = lec_of.get(o["id"])
        lec = last if lec is None else lec
        weeks = [w for w, x in week_lec.items() if lec is not None and x == lec] or ([max(w for w, x in week_lec.items() if isinstance(x, int) and lec is not None
                                                                       and x <= lec)] if any(isinstance(x, int) and lec is not None and x <= lec
                                                                                             for x in week_lec.values()) else [])
        if not weeks and teach:
            weeks = [teach[min(outcomes.index(o) * len(teach) // len(outcomes), len(teach) - 1)]]   # no lecture data: spread
        for w in weeks:
            by_week[w]["outcomes"].append(o["id"])
    for w in teach:                      # a week whose lecture has no outcome serves the nearest earlier one; an empty week none
        if not by_week[w]["outcomes"] and by_week[w]["topic"].strip():
            earlier = [x for x in teach if x < w and by_week[x]["outcomes"]]
            later = [x for x in teach if x > w and by_week[x]["outcomes"]]
            src = earlier[-1] if earlier else later[0] if later else None
            if src is not None:
                by_week[w]["outcomes"].append(by_week[src]["outcomes"][-1])


def _assess(grading: dict, outcomes: list[dict], plan: list[dict], labs: bool) -> list[dict]:
    """Each component of the university's scheme as it is, with the outcomes it assesses by its kind; every outcome is
    assessed by a component other than the exam (the nearest colloquium by week, else the first component)."""
    ids = [o["id"] for o in outcomes]
    level = {o["id"]: o["bloom"] for o in outcomes}
    taught = {i: [p["week"] for p in plan if i in p["outcomes"]] for i in ids}
    first = {i: min(taught[i], default=99) for i in ids}
    cweek = {p["colloq"]: p["week"] for p in plan if p.get("colloq")}
    out, prev = [], 0
    # the independent works split the outcomes in the order they are taught, k-th work the k-th share, not all the last ones
    works = [x["name"] for x in grading["components"] if re.search("serbest|project|layihe", _fold(x["name"]))]
    by_first = sorted(ids, key=lambda i: (first[i], ids.index(i)))
    for x in grading["components"]:
        name, f = x["name"], _fold(x["name"])
        week = cweek.get(name)
        if x.get("attendance") or "davamiyyet" in f or "attendance" in f:
            got = []
        elif week:
            got = [i for i in ids if any(prev < w < week for w in taught[i])]     # every week it is taught in
            prev = week
        elif "laborator" in f or "mesgele" in f:
            got = [i for i in ids if level[i] in ("apply", "analyze", "evaluate", "create")] if labs else []
        elif "serbest" in f or "project" in f or "layihe" in f:
            k, n = works.index(name), len(works)
            got = by_first[k * len(ids) // n:(k + 1) * len(ids) // n] or ids[-1:]
        else:
            got = [i for i in ids if level[i] in ("remember", "understand", "apply")]
        out.append({"name": name, "kind": "attendance" if x.get("attendance") else "component", "weight": float(x["max"]), "outcomes": got,
                    **({"week": week} if week else {})})
    for i in ids:
        if not any(i in a["outcomes"] for a in out):
            cands = [a for a in out if a["kind"] != "attendance"]
            if cands:
                best = min(cands, key=lambda a: abs(a.get("week", 99) - first[i]))
                best["outcomes"].append(i)
    for a in out:
        a["outcomes"] = [i for i in ids if i in a["outcomes"]]
        a.pop("week", None)
    return out + [{"name": grading["exam"]["name"], "kind": "exam", "weight": float(grading["exam"]["max"]), "outcomes": ids}]


def initial(generated: dict, rules: dict, imported: dict, prerequisites: list) -> dict:
    """A first draft from the syllabus assistant's output (``r_academy.build_syllabus``, or a syllabus saved before
    Task 23 in the same shape): outcomes get codes (a dict keeps the assistant's Bloom level and its lecture), each
    outcome is linked to its lecture's weeks and to the components that assess it, the workload is Forma №3's hours
    (else the assistant's from the timetable). The teacher edits it before the first save."""
    grading = rules["grading"]
    outcomes: list[dict] = []
    lec_of: dict[str, int | None] = {}
    for x in generated.get("outcomes", []):
        if isinstance(x, dict):
            text, bloom = x.get("text"), x.get("bloom")
            if not isinstance(text, str) or len(text.strip()) < 8:
                continue
            bloom = bloom if bloom in BLOOM else "understand"
        elif isinstance(x, str) and len(x.strip()) >= 10:
            text, bloom = x, "understand" if not outcomes else "apply"
        else:
            continue
        oid = f"N{len(outcomes) + 1}"
        outcomes.append({"id": oid, "text": text[:500], "bloom": bloom})
        lec_of[oid] = x.get("lec") if isinstance(x, dict) and isinstance(x.get("lec"), int) else None
        if len(outcomes) == 20:
            break
    plan: list[dict] = [{"week": int(p["week"]), "topic": str(p.get("topic") or "")[:300], "outcomes": [], "activity": str(p.get("activity") or "")[:500],
                         "lec": p.get("lec"), "colloq": p.get("colloq")}
                        for p in generated.get("plan", []) if isinstance(p, dict) and isinstance(p.get("week"), int) and 1 <= p["week"] <= 30][:30]
    plan.sort(key=lambda p: p["week"])
    last = plan[-1]["week"] if plan else 0
    teach = [p["week"] for p in plan if not p.get("colloq") and p["week"] != last and not _fold(p["topic"]).startswith("kollokvium")]
    if not any("lec" in p for p in generated.get("plan", []) if isinstance(p, dict)):
        teach = [p["week"] for p in plan]       # a syllabus saved before Task 23: its outcomes spread over its weeks
    _links(outcomes, plan, lec_of, teach)
    hours = (generated.get("workload") or {}).get("hours") or {}
    # a "Laboratoriya / məşğələ" component assesses practice: lab or seminar hours, not only labs
    labs = bool(any((imported or {}).get(k) or hours.get(k) for k in ("lab", "seminar")))
    assessment = _assess(grading, outcomes, plan, labs)
    for p in plan:
        p.pop("lec", None)
        p.pop("colloq", None)
    for p in plan:       # a week with no topic in the data is kept and says so, never a hole in the 15 weeks
        if len(p["topic"].strip()) < 3:
            p["topic"], p["outcomes"] = NO_TOPIC, []
    literature =[{"title": str(m)[:500], "kind": "extra"} for m in generated.get("materials", [])
                  if len(str(m)) >= 3 and not str(m).startswith("[")][:50]
    w = generated.get("workload") or {}
    contact = dict(imported) if imported else {k: float(v) for k, v in hours.items() if k in UNIT_WORKLOAD.values()}
    total, given = float(w.get("total") or 0), sum(contact.values())
    return {"description": str(generated.get("description") or "")[:4000], "outcomes": outcomes, "plan": plan, "assessment": assessment,
            "rules": {"attendance_limit": float(rules["attendance"]["limit_percent"]),
                      "ai_policy": rules.get("ai_policy") if rules.get("ai_policy") in AI_POLICIES else "limited", "late_policy": "", "ai_note": ""},
            "prerequisites": [p if isinstance(p, dict) else p[:200] for p in prerequisites if p][:20], "literature": literature,
            "workload": {**{k: 0.0 for k in WORKLOAD}, **contact, "independent": max(total - given, 0.0)}}


# ---------------------------------------------------------------- approval and publication (Task 25)
# action: (the status it starts from, the status it leads to, the role that takes it). Only the next role moves a
# version on; a return goes back to the teacher with a comment and the teacher saves a new version.
STEPS = {
    "submit": (("draft",), "submitted", "teacher"),
    "approve": (("submitted",), "approved", "dept_head"),
    "publish": (("approved",), "published", "academic_office"),
    "return": (("submitted", "approved"), "returned", None),          # dept_head from submitted, academic_office from approved
}
RETURNS_BY = {"submitted": "dept_head", "approved": "academic_office"}
TUTOR = {"allowed": (("socratic", "explain", "practice"), 0), "limited": (("socratic", "practice"), 0), "forbidden": (("socratic",), 1)}


def step(status: str, action: str, role: str) -> str | None:
    """The status ``action`` by ``role`` leads to from ``status``, or None when it is not that role's step."""
    found = STEPS.get(action)
    if not found or status not in found[0]:
        return None
    who = RETURNS_BY.get(status) if action == "return" else found[2]
    return found[1] if who == role else None


def course_grading(data: dict, grading: dict) -> dict:
    """The course's grading scheme from a syllabus, in the university's format (``tenant.grading``): its components and
    exam; the pass mark, the letter scale and the exam minimum stay the university's."""
    comps = [{"name": a["name"], "max": a["weight"], **({"attendance": True} if a["kind"] == "attendance" else {})}
             for a in data["assessment"] if a["kind"] != "exam"]
    exam = next(a for a in data["assessment"] if a["kind"] == "exam")
    return {"components": comps, "exam": {"name": exam["name"], "max": exam["weight"], "min": grading["exam"]["min"]}}


def answered_return(decided: list[dict], version: int) -> dict | None:
    """The latest returned version before ``version``: what a resubmission answers. A return that an approval or a
    publication has answered since is not (F3). ``decided``: the course's returned, approved and published versions."""
    floor = max((d["version"] for d in decided if d["version"] < version and d["status"] in ("approved", "published")), default=0)
    back = [d for d in decided if d["status"] == "returned" and floor < d["version"] < version]
    return max(back, key=lambda d: d["version"]) if back else None


def tutor_modes(ai_policy: str) -> tuple[tuple[str, ...], int]:
    """The tutor's modes and lock from the syllabus's AI policy: forbidden leaves only the Socratic mode, which never
    gives a final answer, and locks it; limited drops the explaining mode."""
    return TUTOR.get(ai_policy, TUTOR["limited"])


def diff(a: dict, b: dict) -> list[dict]:
    """What changed from version ``a`` to version ``b``, section by section: [{section, change, key, before, after}]."""
    out: list[dict] = []

    def keyed(section, key):
        xs = {str(x[key]): x for x in a.get(section, [])}
        ys = {str(y[key]): y for y in b.get(section, [])}
        for k in xs.keys() | ys.keys():
            if xs.get(k) != ys.get(k):
                out.append({"section": section, "change": "added" if k not in xs else "removed" if k not in ys else "changed",
                            "key": k, "before": xs.get(k), "after": ys.get(k)})
    keyed("outcomes", "id")
    keyed("plan", "week")
    keyed("assessment", "name")
    keyed("literature", "title")
    for section in ("description", "rules", "prerequisites", "workload"):
        if a.get(section) != b.get(section):
            out.append({"section": section, "change": "changed", "key": section, "before": a.get(section), "after": b.get(section)})
    order = {s: i for i, s in enumerate(("description", "outcomes", "plan", "assessment", "rules", "prerequisites", "literature", "workload"))}
    # week 2 before 10; isdecimal, not isdigit: int() refuses superscript digits such as «²³⁴» (audit SYL-D1)
    return sorted(out, key=lambda x: (order[x["section"]], (0, int(x["key"]), "") if str(x["key"]).isdecimal() else (1, 0, str(x["key"]))))


def checks(data: dict, tags: dict[str, list[dict]]) -> dict:
    """Warnings for the approver, never a refusal: the outcomes no week of the plan teaches, those no component assesses,
    and the outcomes whose Bloom level differs from a Bloom tag on them. ``tags``: {outcome: [{key, code}, ...]}."""
    ids = [o["id"] for o in data.get("outcomes", [])]
    taught = {x for p in data.get("plan", []) for x in p.get("outcomes", [])}
    assessed = {x for a in data.get("assessment", []) for x in a.get("outcomes", [])}
    bloom = [{"outcome": o["id"], "level": o["bloom"], "tags": codes} for o in data.get("outcomes", [])
             if (codes := [t["code"] for t in tags.get(o["id"], []) if t.get("key") == "bloom" and t.get("code") != o["bloom"]])]
    level = {o["id"]: o["bloom"] for o in data.get("outcomes", [])}
    notes = [E("«{name}» komponenti heç bir nəticəni qiymətləndirmir", name=Lit(a["name"])) for a in data.get("assessment", [])
             if a.get("kind") == "component" and not a.get("outcomes")]
    quiz = [a for a in data.get("assessment", []) if re.search("test|quiz|sinaq|viktorina", _fold(a.get("name", "")))]
    notes += [E("{id}: yaratma səviyyəli nəticə yalnız testlə qiymətləndirilir", id=i) for i in ids if level[i] == "create"
              and (by := [a for a in data.get("assessment", []) if i in a.get("outcomes", []) and a.get("kind") != "exam"])
              and all(a in quiz for a in by)]
    if not any(x.get("kind") == "main" for x in data.get("literature", [])):
        notes.append(E("Əsas dərslik göstərilməyib"))
    topics = " ".join(_fold(p.get("topic", "")) for p in data.get("plan", []))
    notes += [E("«{name}»: həftəni müəllim seçir", name=Lit(a["name"])) for a in data.get("assessment", [])
              if re.search("kollokvium|colloq", _fold(a["name"])) and _fold(a["name"]) not in topics]
    return {"untaught": [i for i in ids if i not in taught], "unassessed": [i for i in ids if i not in assessed], "bloom": bloom, "notes": notes}
