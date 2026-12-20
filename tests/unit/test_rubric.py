"""Task 50 (CW-40, decision 19; SA-42): a rubric's shape and limits, its sum against the maximum, the score its levels
give and the reason a different score needs."""
from zeka.modules.classwork import domain

RUBRIC = {"criteria": [{"title": "Həll", "levels": [{"title": "Tam", "points": 2}, {"title": "Qismən", "points": 1}, {"title": "Yox", "points": 0}]},
                       {"title": "Təqdimat", "text": "Səliqə və izah", "levels": [{"title": "Aydın", "points": 1}, {"title": "Qarışıq", "points": 0.5}]}]}


def test_a_rubric_whose_highest_levels_add_up_to_the_maximum_is_taken():
    r, problem = domain.rubric_input(RUBRIC, 3)
    assert problem is None and len(r["criteria"]) == 2 and r["criteria"][1]["text"] == "Səliqə və izah"
    assert r["criteria"][0]["levels"][0] == {"title": "Tam", "points": 2.0}


def test_a_rubric_whose_sum_is_not_the_maximum_is_refused():
    assert domain.rubric_input(RUBRIC, 4)[1] is not None
    assert domain.rubric_input(RUBRIC, 2.5)[1] is not None


def test_a_rubric_beyond_its_limits_or_of_a_wrong_shape_is_refused():
    level = [{"title": "L", "points": 0}]
    many = {"criteria": [{"title": f"M{i}", "levels": [{"title": "x", "points": 1}]} for i in range(21)]}
    wide = {"criteria": [{"title": "M", "levels": [{"title": f"L{i}", "points": i * 0.1} for i in range(7)]}]}
    big = {"criteria": [{"title": "M", "text": "x" * 1000, "levels": [{"title": "L", "points": 1, "text": "y" * 1000}] * 6}] * 6}
    for raw, mx in [(many, 21), (wide, 0.6), (big, 6), ({"criteria": []}, 1), ({"criteria": "x"}, 1), ([], 1), ({"criteria": [{"title": "", "levels": level}]}, 0.1),
                    ({"criteria": [{"title": "M", "levels": []}]}, 1), ({"criteria": [{"title": "M", "levels": [{"title": "L", "points": True}]}]}, 1),
                    ({"criteria": [{"title": "M", "levels": [{"title": "L", "points": float("nan")}]}]}, 1),
                    ({"criteria": [{"title": "M", "levels": [{"title": "L", "points": -1}]}]}, 1), ({"criteria": [{"title": 5, "levels": level}]}, 0),
                    ({"criteria": [{"title": "M" * 201, "levels": level}]}, 0), ({"criteria": [{"title": "M", "levels": [{"title": "L", "points": "1"}]}]}, 1)]:
        assert domain.rubric_input(raw, mx)[1] is not None, raw
    assert domain.rubric_input(None, 3) == (None, None), "no rubric"


def test_a_title_loses_its_control_and_direction_characters():
    r, _ = domain.rubric_input({"criteria": [{"title": "Həl\u202el", "levels": [{"title": "A\x00", "points": 1}]}]}, 1)
    assert r["criteria"][0]["title"] == "Həll" and r["criteria"][0]["levels"][0]["title"] == "A"


def test_the_levels_chosen_give_the_score_and_another_score_needs_a_reason():
    r, _ = domain.rubric_input(RUBRIC, 3)
    assert domain.rubric_score({"rubric_marks": [1, 0]}, r, 3) == ((2.0, [1, 0], None), None)
    assert domain.rubric_score({"rubric_marks": [1, 0], "score": 2}, r, 3) == ((2.0, [1, 0], None), None), "the same score needs no reason"
    assert domain.rubric_score({"rubric_marks": [1, 0], "score": 2.5}, r, 3)[1] is not None, "an override without a reason"
    assert domain.rubric_score({"rubric_marks": [1, 0], "score": 2.5, "score_reason": "Əlavə həll"}, r, 3) == ((2.5, [1, 0], "Əlavə həll"), None)
    assert domain.rubric_score({"score": 2}, r, 3)[1] is not None, "a score without levels is an override"
    assert domain.rubric_score({"score": 2, "score_reason": "Kağızda"}, r, 3) == ((2.0, None, "Kağızda"), None)
    for bad in ([1], [1, 0, 0], [3, 0], [0, 2], [-1, 0], [True, 0], ["1", 0], "1,0"):
        assert domain.rubric_score({"rubric_marks": bad}, r, 3)[1] is not None, bad
    assert domain.rubric_score({"rubric_marks": [0, 0], "score": 4}, r, 3)[1] is not None, "never above the maximum"


def test_without_a_rubric_a_score_is_just_a_score():
    assert domain.rubric_score({"score": 2, "score_reason": "x"}, None, 3) == ((2.0, None, None), None)
    assert domain.rubric_score({"rubric_marks": [0]}, None, 3)[1] is not None


def test_a_returned_score_shows_its_levels_and_an_unreturned_one_does_not():
    sub = {"id": 1, "submitted_at": "2026-11-19T10:00:00", "score": 2.0, "feedback": "f", "rubric_marks": "[1,0]", "score_reason": "r",
           "graded_at": "2026-11-19T11:00:00", "graded_by": 5, "returned_at": None, "revision_at": None}
    hidden = domain.student_view(sub, "2026-11-20T10:00", "2026-11-19T12:00:00")
    assert not set(domain.RETURNED_ONLY) & set(hidden)
    shown = domain.student_view({**sub, "returned_at": "2026-11-19T12:00:00"}, "2026-11-20T10:00", "2026-11-19T12:00:00")
    assert shown["rubric_marks"] == [1, 0] and shown["score_reason"] == "r"


def test_a_rubric_is_frozen_once_a_score_is_given():
    old = {"due_at": "2026-12-01T10:00", "max_score": 3, "component": "C", "late_rule": "mark", "rubric": '{"criteria":[]}'}
    assert domain.edit_problem(old, {**old, "rubric": None}, True, True, "2026-11-19T10:00:00") is not None
    assert domain.edit_problem(old, {**old}, True, True, "2026-11-19T10:00:00") is None
    assert domain.edit_problem(old, {**old, "rubric": None}, True, False, "2026-11-19T10:00:00") is None
