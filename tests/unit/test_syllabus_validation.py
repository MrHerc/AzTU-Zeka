"""The structured syllabus (tasks/todo.md, Task 23): what is refused, what the first draft holds, Forma №3 hours."""
import copy
import json
import re

import pytest

from zeka.modules.syllabus import domain

RULES = {"grading": {"components": [{"name": "Davamiyyət", "max": 10, "attendance": True}, {"name": "Kollokvium", "max": 40}],
                     "exam": {"name": "İmtahan", "max": 50, "min": 0}},
         "attendance": {"limit_percent": 25}}

GOOD = {
    "description": "Elektrik dövrələrinin əsasları.",
    "outcomes": [{"id": "N1", "text": "Om qanununu izah edir və tətbiq edir", "bloom": "apply"},
                 {"id": "N2", "text": "Kirxhof qaydaları ilə dövrəni təhlil edir", "bloom": "analyze"}],
    "plan": [{"week": 2, "topic": "Kirxhof qaydaları", "outcomes": ["N2"], "activity": "Məsələ həlli"},
             {"week": 1, "topic": "Om qanunu", "outcomes": ["N1"], "activity": ""}],
    "assessment": [{"name": "Davamiyyət", "kind": "attendance", "weight": 10}, {"name": "Kollokvium", "kind": "component", "weight": 40},
                   {"name": "İmtahan", "kind": "exam", "weight": 50}],
    "rules": {"attendance_limit": 20, "late_policy": "Gecikmə qəbul olunmur.", "ai_policy": "limited", "ai_note": "İzah üçün olar."},
    "prerequisites": ["Fizika I"],
    "literature": [{"title": "Elektrotexnikanın əsasları", "kind": "main"}],
    "workload": {"lecture": 30, "seminar": 15, "lab": 15, "independent": 90},
    "unknown": "dropped",
}


def changed(path, value):
    d = copy.deepcopy(GOOD)
    cur = d
    for k in path[:-1]:
        cur = cur[k]
    cur[path[-1]] = value
    return d


def test_a_good_syllabus_is_kept_clean_and_ordered():
    clean, problem = domain.validate(GOOD, RULES)
    assert problem is None and "unknown" not in clean
    assert [p["week"] for p in clean["plan"]] == [1, 2] and clean["rules"]["attendance_limit"] == 20.0


@pytest.mark.parametrize("path,value", [
    (("assessment", 1, "weight"), 35),                                   # 95 in all
    (("assessment", 2, "weight"), 45),                                   # the exam must weigh the university's 50
    (("assessment",), [{"name": "Kollokvium", "kind": "component", "weight": 50}, {"name": "İmtahan", "kind": "component", "weight": 50}]),
    (("rules", "attendance_limit"), 30),                                 # above the university's 25%
    (("rules", "ai_policy"), "maybe"),
    (("outcomes", 1, "id"), "N1"),
    (("outcomes", 0, "bloom"), "memorize"),
    (("outcomes", 0, "text"), "qısa"),
    (("plan", 0, "outcomes"), ["N9"]),
    (("plan", 1, "week"), 2),
    (("literature", 0, "kind"), "other"),
    (("workload", "lecture"), -1),
    (("workload", "lecture"), float("nan")),
])
def test_a_syllabus_against_the_rules_is_refused(path, value):
    assert domain.validate(changed(path, value), RULES)[1] is not None


def test_the_limit_may_be_lowered_and_equal_to_the_university_s():
    assert domain.validate(changed(("rules", "attendance_limit"), 25), RULES)[1] is None
    assert domain.validate(changed(("rules", "attendance_limit"), 10), RULES)[1] is None


def test_forma3_hours_take_the_largest_unit_of_a_kind_and_differences_are_listed():
    units = [{"kind": "lecture", "hours": 30}, {"kind": "seminar", "hours": 15}, {"kind": "seminar", "hours": 15}, {"kind": "lab", "hours": None}]
    imported = domain.workload_from_units(units)
    assert imported == {"lecture": 30.0, "seminar": 15.0}
    assert domain.workload_diff({"lecture": 30, "seminar": 15, "lab": 15}, imported) == []
    assert domain.workload_diff({"lecture": 24, "seminar": 15}, imported) == [{"kind": "lecture", "imported": 30.0, "syllabus": 24}]


def test_the_first_draft_follows_the_scheme_and_forma3_and_validates_once_outcomes_are_there():
    gen = {"description": "Təsvir", "outcomes": ["Om qanununu izah edir və tətbiq edir", "x"],
           "plan": [{"week": 1, "topic": "Om qanunu", "activity": "Mühazirə"}], "materials": ["Mühazirə 1", "[Əsas dərslik]"],
           "workload": {"total": 150, "contact": 60}}
    d = domain.initial(gen, RULES, {"lecture": 30.0, "seminar": 15.0}, ["Fizika I"])
    assert [o["id"] for o in d["outcomes"]] == ["N1"], "too short an outcome is left out"
    assert [a["weight"] for a in d["assessment"]] == [10.0, 40.0, 50.0] and d["assessment"][-1]["kind"] == "exam"
    assert d["workload"] == {"lecture": 30.0, "seminar": 15.0, "lab": 0.0, "independent": 105.0}
    assert d["literature"] == [{"title": "Mühazirə 1", "kind": "extra"}] and d["rules"]["attendance_limit"] == 25.0
    assert domain.validate(d, RULES)[1] is None


def test_the_description_keeps_its_paragraphs_and_a_too_long_one_is_refused():
    # Checkpoint D (PY-5): a 4 001-character description was saved empty with 200, and line breaks were lost
    clean, problem = domain.validate(changed(["description"], "Birinci  abzas.\n\n\n\nİkinci   abzas.\nDavamı."), RULES)
    assert problem is None and clean["description"] == "Birinci abzas.\n\nİkinci abzas.\nDavamı."
    assert domain.validate(changed(["description"], "x" * 4001), RULES)[1] is not None
    assert domain.validate(changed(["description"], ["x"]), RULES)[1] is not None
    assert domain.validate(changed(["description"], "x" * 4000), RULES)[1] is None


def test_the_diff_orders_plan_weeks_as_numbers_and_tutor_modes_are_constants():
    a = changed(["plan"], [{"week": w, "topic": f"Mövzu {w}", "outcomes": ["N1"], "activity": ""} for w in (2, 10)])
    b = changed(["plan"], [{"week": w, "topic": f"Yeni {w}", "outcomes": ["N1"], "activity": ""} for w in (2, 10)])
    assert [x["key"] for x in domain.diff(domain.validate(a, RULES)[0], domain.validate(b, RULES)[0]) if x["section"] == "plan"] == ["2", "10"]
    modes, locked = domain.tutor_modes("forbidden")
    assert modes == ("socratic",) and locked == 1 and isinstance(modes, tuple)


def test_the_diff_survives_keys_of_superscript_digits():
    # audit SYL-D1: '²³⁴'.isdigit() is True but int('²³⁴') raises, so one title broke the whole approval queue
    a = changed(["literature"], [{"title": "²³⁴", "kind": "main"}, {"title": "125", "kind": "main"}])
    b = changed(["literature"], [{"title": "²³⁴", "kind": "extra"}, {"title": "125", "kind": "extra"}, {"title": "300", "kind": "main"}])
    keys = [x["key"] for x in domain.diff(domain.validate(a, RULES)[0], domain.validate(b, RULES)[0]) if x["section"] == "literature"]
    assert keys == ["125", "300", "²³⁴"]


def test_a_title_twice_in_the_literature_is_refused():
    # audit SYL-D2: the diff keys sources by title, so a second «Kitab» showed as a change of the first, not as added
    lit = [{"title": "Kitab", "kind": "main"}, {"title": "Kitab ", "kind": "extra"}]
    assert domain.validate(changed(["literature"], lit), RULES)[1]["az"] == "Ədəbiyyat siyahısında eyni adlı iki mənbə ola bilməz"


def test_a_component_keeps_the_outcomes_it_assesses():
    d = changed(["assessment", 1, "outcomes"], ["N2", "N1", "N2"])
    clean, problem = domain.validate(d, RULES)
    assert problem is None and clean["assessment"][1]["outcomes"] == ["N2", "N1"] and clean["assessment"][0]["outcomes"] == []
    assert domain.validate(changed(["assessment", 1, "outcomes"], ["N9"]), RULES)[1] is not None
    assert domain.validate(changed(["assessment", 1, "outcomes"], "N1"), RULES)[1] is not None


def test_the_checks_name_outcomes_never_taught_or_assessed_and_a_bloom_tag_of_another_level():
    d = changed(["assessment", 1, "outcomes"], ["N1"])
    d["plan"][0]["outcomes"] = []                                        # week 2 served N2; now nothing teaches it
    d["outcomes"].append({"id": "N3", "text": "Dövrəni layihələndirir və yoxlayır", "bloom": "create"})
    clean = domain.validate(d, RULES)[0]
    tags = {"N1": [{"key": "bloom", "code": "evaluate"}, {"key": "nice", "code": "K0001"}], "N3": [{"key": "bloom", "code": "create"}]}
    got = domain.checks(clean, tags)
    assert [n["az"] for n in got.pop("notes")] == ["«Kollokvium»: həftəni müəllim seçir"]       # its week is in no topic
    assert got.pop("blocked") is True and {x["id"] for x in got.pop("items")} >= {"untaught", "unassessed", "bloom_tag", "note"}
    assert got == {"untaught": ["N2", "N3"], "unassessed": ["N2", "N3"],
                                          "bloom": [{"outcome": "N1", "level": "apply", "tags": ["evaluate"]}]}


@pytest.mark.parametrize("value", [5, {"N1": 1}, None])
def test_a_components_outcomes_that_are_not_a_list_are_refused_not_raised(value):
    # SYL-T7 (mutant M06): without the list check a number raised TypeError (a generic 400 and a server error in the
    # log) and a dict of outcome codes was taken as its keys
    assert domain.validate(changed(["assessment", 1, "outcomes"], value), RULES)[1] is not None


def test_the_first_draft_links_every_outcome_to_a_week_and_to_the_exam():
    # F7: the draft linked nothing, so every fresh draft warned that no outcome was taught or assessed
    gen = {"description": "Təsvir", "outcomes": [f"Nəticə {i}: dövrəni izah edir" for i in range(1, 6)],
           "plan": [{"week": w, "topic": f"Mövzu {w}", "activity": ""} for w in (3, 1, 2)], "workload": {"total": 150}}
    d = domain.initial(gen, RULES, {}, [])
    assert [(p["week"], p["outcomes"]) for p in d["plan"]] == [(1, ["N1", "N2"]), (2, ["N3", "N4"]), (3, ["N5"])]
    assert d["assessment"][-1]["outcomes"] == ["N1", "N2", "N3", "N4", "N5"] and d["assessment"][0].get("outcomes", []) == []
    clean, problem = domain.validate(d, RULES)
    got = domain.checks(clean, {})
    assert problem is None and {k: got[k] for k in ("untaught", "unassessed", "bloom")} == {"untaught": [], "unassessed": [], "bloom": []}
    assert got["blocked"] is False


def test_initial_keeps_a_dict_outcome_with_its_bloom_and_lecture():
    from zeka.core import tenant
    from zeka.modules.syllabus import domain
    rules = tenant.load_defaults() if hasattr(tenant, "load_defaults") else {"grading": tenant.DEFAULTS["grading"],
                                                                               "attendance": tenant.DEFAULTS["attendance"]}
    gen = {"outcomes": [{"text": "Om qanunu üzrə məsələləri həll edir", "bloom": "apply", "lec": 0},
                        {"text": "Kirxhof qanunlarını izah edir", "bloom": "nonsense", "lec": 1}, "Köhnə sətir nəticə mətni"],
           "plan": [{"week": 1, "topic": "Om qanunu", "lec": 0}, {"week": 2, "topic": "Kirxhof qanunları", "lec": 1},
                    {"week": 3, "topic": "Təkrar", "lec": None}]}
    d = domain.initial(gen, rules, {}, [])
    assert [o["bloom"] for o in d["outcomes"]] == ["apply", "understand", "apply"]
    assert d["plan"][0]["outcomes"][0] == "N1" and "N2" in d["plan"][1]["outcomes"] and d["plan"][2]["outcomes"] == []
    assert all("lec" not in p for p in d["plan"])


# ---------------------------------------------------------------- the syllabus program, batch 1: S3, S8, SA-12
# Every finding of ``domain.checks`` has a level from one table; a clean syllabus has none, and each row of the table
# has a case that finds it and one that does not. ``where`` is a path (section, position, field), never a value.
WHERE = r"^[a-z_]+(\.(\d+|[a-z_]+)){0,2}$"
CHECK_RULES = {**RULES, "syllabus": {"hours_per_credit": 30, "min_outcomes": 1, "min_literature": 0}, "timetable": {"weeks_expected": 2}}
CLEAN = {**copy.deepcopy(GOOD),
         "outcomes": [{"id": "N1", "text": "Om qanunu ilə dövrənin cərəyanını hesablayır", "bloom": "apply"},
                      {"id": "N2", "text": "Kirxhof qaydaları ilə dövrəni təhlil edir", "bloom": "analyze"}],
         "assessment": [{"name": "Davamiyyət", "kind": "attendance", "weight": 10},
                        {"name": "Layihə işi", "kind": "component", "weight": 40, "outcomes": ["N1", "N2"]},
                        {"name": "İmtahan", "kind": "exam", "weight": 50, "outcomes": ["N1", "N2"]}]}
FORMA3 = {"lecture": 30.0, "seminar": 15.0, "lab": 15.0}


def found(change=None, tags=None, credits=5, rules=CHECK_RULES, imported=FORMA3):
    d = copy.deepcopy(CLEAN)
    if change:
        change(d)
    clean, problem = domain.validate(d, rules)
    assert problem is None, problem
    got = domain.checks(clean, tags or {}, credits, rules, imported)
    for x in got["items"]:
        assert x["level"] == domain.CHECK_LEVELS[x["id"]] and re.fullmatch(WHERE, x["where"]), x
    assert got["blocked"] == any(x["level"] == "block" for x in got["items"])
    return [(x["id"], x["where"]) for x in got["items"]]


def test_a_clean_syllabus_has_no_finding_and_every_level_is_in_the_table():
    assert found() == []
    assert {k for k, v in domain.CHECK_LEVELS.items() if v == "block"} == {"untaught", "unassessed", "placeholder", "rule"}
    assert set(domain.CHECK_LEVELS.values()) == {"block", "warn"}


@pytest.mark.parametrize("change,tags,credits,rules,imported,want", [
    (lambda d: d["plan"][0].update(outcomes=["N1"]), None, 5, CHECK_RULES, FORMA3, [("untaught", "outcomes.1")]),
    (lambda d: [a.update(outcomes=["N1"]) for a in d["assessment"][1:]], None, 5, CHECK_RULES, FORMA3, [("unassessed", "outcomes.1")]),
    # the stored plan is in week order: week 2 is plan.1 (the checks read a saved version, as the editor shows it)
    (lambda d: d["plan"][0].update(topic=domain.NO_TOPIC), None, 5, CHECK_RULES, FORMA3, [("placeholder", "plan.1.topic")]),
    (None, None, 4, CHECK_RULES, FORMA3, [("hours_credit", "workload")]),                       # 150 hours, 4 credits: 120
    (None, None, 5, {**CHECK_RULES, "timetable": {"weeks_expected": 3}}, FORMA3, [("weeks_cover", "plan")]),     # no week 3
    (None, None, 5, {**CHECK_RULES, "timetable": {"weeks_expected": 1}}, FORMA3, [("weeks_cover", "plan")]),     # week 2 too many
    (lambda d: d["outcomes"][0].update(text="Om qanununu və onun tətbiqini BİLİR"), None, 5, CHECK_RULES, FORMA3,
     [("verb_unmeasurable", "outcomes.0.text")]),
    (lambda d: d["outcomes"][1].update(text="Kirxhof qaydaları ilə dövrəni təhlil edir və qiymətləndirir"), None, 5, CHECK_RULES, FORMA3,
     [("verb_double", "outcomes.1.text")]),
    (lambda d: d["outcomes"][0].update(text="Om qanununu misallarla izah edir"), None, 5, CHECK_RULES, FORMA3,
     [("verb_level", "outcomes.0.bloom")]),
    (None, {"N2": [{"key": "bloom", "code": "evaluate"}]}, 5, CHECK_RULES, FORMA3, [("bloom_tag", "outcomes.1.bloom")]),
    (lambda d: d["literature"][0].update(kind="extra"), None, 5, CHECK_RULES, FORMA3, [("no_main_book", "literature")]),
    (None, None, 5, CHECK_RULES, {**FORMA3, "lecture": 45.0}, [("forma3", "workload.lecture")]),
    (lambda d: d["assessment"][1].update(outcomes=[]), None, 5, CHECK_RULES, FORMA3, [("note", "assessment.1.outcomes")]),
])
def test_each_row_of_the_table_is_found_where_it_is(change, tags, credits, rules, imported, want):
    assert found(change, tags, credits, rules, imported) == want


@pytest.mark.parametrize("change,tags,credits,rules,imported", [
    (lambda d: d["plan"][0].update(outcomes=["N1", "N2"]), None, 5, CHECK_RULES, FORMA3),          # taught twice: fine
    (lambda d: d["assessment"][1].update(outcomes=["N2"]), None, 5, CHECK_RULES, FORMA3),            # the exam assesses N1
    (lambda d: d["plan"][1].update(topic="Mövzu yoxdur deyə yazılmış başqa mətn"), None, 5, CHECK_RULES, FORMA3),
    (None, None, None, CHECK_RULES, FORMA3),                                                         # credits unknown
    (None, None, 5, {**CHECK_RULES, "timetable": {}}, FORMA3),                                       # no weeks expected
    (lambda d: d["outcomes"][0].update(text="Om qanunu ilə dövrənin cərəyanını hesablaya bilir"), None, 5, CHECK_RULES, FORMA3),
    (lambda d: d["outcomes"][1].update(text="Kirxhof qaydaları ilə dövrəni təhlil edir, təhlili sənədləşdirir"), None, 5, CHECK_RULES, FORMA3),
    (lambda d: d["outcomes"][0].update(text="Om qanununu misallarla izah edir", bloom="understand"), None, 5, CHECK_RULES, FORMA3),
    (None, {"N2": [{"key": "bloom", "code": "analyze"}, {"key": "nice", "code": "K0001"}]}, 5, CHECK_RULES, FORMA3),
    (None, None, 5, CHECK_RULES, {}),                                                                # no Forma №3
])
def test_each_row_of_the_table_is_not_found_where_it_is_not(change, tags, credits, rules, imported):
    assert found(change, tags, credits, rules, imported) == []


@pytest.mark.parametrize("path,value,where", [
    (("assessment", 1, "weight"), 35, "assessment"),
    (("assessment", 2, "weight"), 45, "assessment.2.weight"),
    (("rules", "attendance_limit"), 30, "rules.attendance_limit"),
    (("rules", "ai_policy"), "maybe", "rules.ai_policy"),
    (("rules", "late_policy"), "x" * 1001, "rules.late_policy"),
    (("outcomes", 1, "id"), "N1", "outcomes.1.id"),
    (("outcomes", 0, "bloom"), "memorize", "outcomes.0.bloom"),
    (("outcomes", 0, "text"), "qısa", "outcomes.0.text"),
    (("plan", 0, "outcomes"), ["N9"], "plan.0.outcomes"),
    (("plan", 0, "topic"), "x", "plan.0.topic"),
    (("plan", 1, "week"), 2, "plan.1.week"),
    (("assessment", 1, "name"), "Davamiyyət", "assessment.1.name"),
    (("literature", 0, "kind"), "other", "literature.0.kind"),
    (("prerequisites",), [{"code": ""}], "prerequisites.0.code"),
    (("workload", "lab"), -1, "workload.lab"),
    (("aim",), "x" * 1001, "aim"),
    (("description",), 5, "description"),
])
def test_a_refusal_names_the_field_by_its_path_never_by_its_value(path, value, where):
    clean, problem, got = domain.validate_where(changed(path, value), RULES)
    assert clean == {} and problem is not None and got == where
    assert re.fullmatch(WHERE, got)


def test_the_university_s_fewest_outcomes_and_sources_are_its_settings():
    one = changed(["outcomes"], [GOOD["outcomes"][0]])
    one["plan"] = [{"week": 1, "topic": "Om qanunu", "outcomes": ["N1"], "activity": ""}]
    assert domain.validate_where(one, RULES)[1] is None, "without the section: 1 outcome and no source"
    strict = {**RULES, "syllabus": {"hours_per_credit": 30, "min_outcomes": 2, "min_literature": 2}}
    assert domain.validate_where(one, strict)[2] == "outcomes"
    assert domain.validate_where(GOOD, strict)[2] == "literature"
    assert domain.validate_where(changed(["literature"], []), {**RULES, "syllabus": {"min_outcomes": 1, "min_literature": 0}})[1] is None


def test_the_aim_is_kept_optional_and_shows_in_the_difference():
    clean, problem = domain.validate(GOOD, RULES)
    assert problem is None and clean["aim"] == ""
    assert domain.validate(changed(["aim"], "x" * 1000), RULES)[0]["aim"] == "x" * 1000
    old = {k: v for k, v in clean.items() if k != "aim"}                 # a version saved before the aim field
    assert domain.diff(old, clean) == [] and domain.diff(clean, old) == []
    new = domain.validate(changed(["aim"], "Dövrə analizinin əsaslarını vermək"), RULES)[0]
    got = domain.diff(old, new)
    assert [(x["section"], x["before"], x["after"]) for x in got] == [("aim", "", "Dövrə analizinin əsaslarını vermək")]
    assert domain.diff(new, domain.validate(changed(["description"], "Yeni təsvir"), RULES)[0])[0]["section"] == "aim", "the aim first"


def test_a_published_syllabus_with_a_new_draft_is_in_force_and_revising():
    assert domain.overview_state(None) == "none" and domain.overview_state("draft") == "draft"
    assert domain.overview_state("returned") == "draft" and domain.overview_state("returned", 2) == "revising"
    assert domain.overview_state("draft", 1) == "revising" and domain.overview_state("submitted", 1) == "submitted"
    assert set(domain.OVERVIEW) == {"none", "content", "draft", "submitted", "approved", "published", "revising"}
    # Q-1: a course whose head was told it needs content, nothing new since, waits; any version wins over the wait
    assert domain.overview_state(None, None, True) == "content" and domain.overview_state("draft", None, True) == "draft"


def test_a_publication_asks_the_score_permission_only_for_a_changed_scheme_or_limit():
    """SA-13, SYL-W1: the queue's ``override`` and the publish gate read one rule; a stored version without an exam or
    rules (written past the editor) asks rather than failing the queue page."""
    from zeka.modules.syllabus import service
    clean, problem = domain.validate(GOOD, RULES)
    assert problem is None
    co = {"grading": json.dumps(domain.course_grading(clean, RULES["grading"])), "attendance_limit": 20}
    assert service._rescheme(co, clean, RULES) is False
    assert service._rescheme(co | {"attendance_limit": 25}, clean, RULES) is True
    assert service._rescheme(co | {"grading": None}, clean, RULES) is True
    assert service._rescheme(co, {"assessment": []}, RULES) is True and service._rescheme(co, {}, RULES) is True
