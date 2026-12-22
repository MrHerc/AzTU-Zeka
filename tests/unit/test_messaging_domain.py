"""Messaging (Task 52): the pure rules of domain.py: the text a message may hold (MSA-31), the staff pairs (decision 4,
MSA-03), a teacher's classes (MSA-04), who may write in a class conversation (MSA-05) and the anti-abuse rules (decision 20)."""
from datetime import datetime, timedelta

import pytest

from zeka.modules.messaging import domain


@pytest.mark.parametrize("raw", ["", "   ", None, "\n\n"])
def test_an_empty_text_is_refused_unless_a_file_goes_with_it(raw):
    assert domain.text_input(raw)[1] is not None
    assert domain.text_input(raw, files=1) == ("", None)


@pytest.mark.parametrize("bad", ["a\u202eb", "x\u2066y", "zero\u200bwidth", "bell\x07", "nul\x00", "esc\x1b[31m", 5, ["x"]])
def test_control_direction_and_invisible_characters_are_refused(bad):
    assert domain.text_input(bad)[1] is not None


def test_newlines_and_tabs_stay_and_the_length_is_bounded():
    assert domain.text_input(" a\r\nb\tc \r") == ("a\nb\tc", None)
    assert domain.text_input("x" * domain.TEXT_MAX)[1] is None
    assert domain.text_input("x" * (domain.TEXT_MAX + 1))[1] is not None


def test_raw_markup_is_kept_as_text_never_rendered_here():
    text = '"><img src=x onerror=alert(1)> [x](javascript:alert(1)) https://a.az@evil.example'
    assert domain.text_input(text) == (text, None)


@pytest.mark.parametrize("raw,ok", [(None, True), ("", True), ("abc-123_X", True), ("x" * 40, True), ("x" * 41, False),
                                    ("a b", False), ("ə", False), (12, False)])
def test_the_client_key(raw, ok):
    assert (domain.key_input(raw)[1] is None) is ok


@pytest.mark.parametrize("raw,ok", [([], True), ([1, 2, 3, 4, 5], True), ([1, 2, 3, 4, 5, 6], False), ([1, 1], False),
                                    ([0], False), ([True], False), (["1"], False), ("1", False), ([2 ** 63], False)])
def test_id_lists(raw, ok):
    assert (domain.ids_input(raw, "file_ids", 5)[1] is None) is ok


def test_a_student_waits_for_a_reply_after_five_in_a_row():
    assert not domain.wait_reply([1, 1, 1, 1], 1)
    assert domain.wait_reply([1, 1, 1, 1, 1], 1)
    assert not domain.wait_reply([1, 1, 2, 1, 1, 1], 1)        # the teacher answered in between
    assert not domain.wait_reply([], 1)


def test_the_fourth_identical_text_in_a_row_is_one_too_many():
    assert not domain.repeated([(1, "salam"), (1, "salam")], 1, "salam")
    assert domain.repeated([(1, "salam"), (1, "salam"), (1, "salam")], 1, "salam")
    assert not domain.repeated([(1, "salam"), (1, "sağ ol"), (1, "salam")], 1, "salam")
    assert not domain.repeated([(1, ""), (1, ""), (1, "")], 1, "")      # a file-only message is not a repeated text
    assert not domain.repeated([(1, "salam"), (2, "salam"), (1, "salam")], 1, "salam")   # MSG-R5: in a row only


def test_the_edit_window():
    t = datetime(2026, 11, 19, 10, 0)
    assert domain.edit_open(t.isoformat(), t + timedelta(minutes=14, seconds=59), 15)
    assert not domain.edit_open(t.isoformat(), t + timedelta(minutes=15), 15)
    assert not domain.edit_open(t.isoformat(), t, 0)


def test_search_input_and_terms():
    assert domain.query_input("a")[1] is not None and domain.query_input("x" * 101)[1] is not None
    assert domain.query_input("  imtahan ")[0] == "imtahan"
    assert domain.query_terms(["imtah", "a", "imtah", "b1", "c2", "d3", "e4", "f5"]) == ["imtah", "b1", "c2", "d3", "e4"]


# ---------------------------------------------------------------- staff pairs
def staff(pid, role, department=None, faculty=None, courses=(), grants=(), session=None):
    return domain.facts({"id": pid, "role": role, "department_id": department}, list(grants), faculty, {1: [1, 2], 2: [3]},
                        set(courses), session)


def test_two_teachers_of_one_course_meet_and_of_different_courses_do_not():
    a, b, c = staff(1, "teacher", courses=[10]), staff(2, "teacher", courses=[10, 11]), staff(3, "teacher", courses=[12])
    assert domain.staff_pair(a, b) and domain.staff_pair(b, a)
    assert not domain.staff_pair(a, c)
    assert not domain.staff_pair(a, staff(1, "teacher", courses=[10]))          # not oneself


def test_a_dean_s_office_meets_its_faculty_s_teachers_and_heads_only():
    office = staff(9, "office", grants=[{"role": "office", "scope_type": "faculty", "scope_id": 1}])
    assert domain.staff_pair(office, staff(1, "teacher", department=1, faculty=1))
    assert domain.staff_pair(staff(1, "teacher", department=1, faculty=1, session="teacher"), staff(9, "office",
                             grants=[{"role": "office", "scope_type": "faculty", "scope_id": 1}]))
    assert domain.staff_pair(office, staff(5, "dept_head", department=2, faculty=1))
    assert not domain.staff_pair(office, staff(2, "teacher", department=3, faculty=2))
    assert not domain.staff_pair(office, staff(8, "office", grants=[{"role": "office", "scope_type": "faculty", "scope_id": 1}]))


def test_a_department_head_meets_the_teachers_of_what_they_cover():
    head = staff(5, "dept_head", department=1, grants=[{"role": "dept_head", "scope_type": "faculty", "scope_id": 2}])
    assert domain.staff_pair(head, staff(1, "teacher", department=3))           # a department of the granted faculty
    assert not domain.staff_pair(head, staff(2, "teacher", department=1))       # the grant decides, not the own department
    own = staff(6, "dept_head", department=1)                                    # no grant: their own department
    assert domain.staff_pair(own, staff(2, "teacher", department=1)) and not domain.staff_pair(own, staff(3, "teacher", department=2))
    course = staff(7, "dept_head", grants=[{"role": "dept_head", "scope_type": "course", "scope_id": 44}])
    assert domain.staff_pair(course, staff(4, "teacher", department=9, courses=[44]))


def test_the_writer_acts_in_the_session_s_role_only_and_a_student_is_never_staff():
    grants = [{"role": "office", "scope_type": "faculty", "scope_id": 1}]
    other = staff(2, "teacher", department=3, faculty=1, courses=[99])
    as_teacher = staff(1, "teacher", department=1, faculty=1, courses=[10], grants=grants, session="teacher")
    as_office = staff(1, "teacher", department=1, faculty=1, courses=[10], grants=grants, session="office")
    assert not domain.staff_pair(as_teacher, other) and domain.staff_pair(as_office, other)      # MSA-03
    assert staff(3, "student", courses=[99])["roles"] == set()
    assert not domain.staff_pair(staff(3, "student", courses=[99], session="teacher"), other)
    for role in ("admin", "leader", "academic_office", "proctor"):
        assert not domain.staff_pair(staff(4, role, department=3, faculty=1, courses=[99]), other)


# ---------------------------------------------------------------- class conversations
def test_a_teacher_opens_only_classes_inside_their_scope():
    seminar = [([7], 1)]                    # subgroup 1 of group 7
    assert domain.target_covered((7, 1), seminar)
    assert not domain.target_covered((7, None), seminar) and not domain.target_covered((7, 2), seminar)
    assert not domain.target_covered((0, None), seminar) and not domain.target_covered((8, 1), seminar)
    lecture = [([7, 8], None)]
    assert domain.target_covered((7, None), lecture) and domain.target_covered((8, 2), lecture)
    assert not domain.target_covered((0, None), lecture)
    lead = [([], None)]
    assert domain.target_covered((0, None), lead) and domain.target_covered((9, None), lead)


def test_targets_input():
    assert domain.targets_input([{"group_id": 3}, {"group_id": 3, "subgroup": 1}]) == ([(3, None), (3, 1)], None)
    for bad in ([], [{"group_id": 3}] * 2, [{"group_id": "3"}], [{"group_id": 0, "subgroup": 1}], [{"group_id": 3, "subgroup": 10}],
                [{"group_id": 0}, {"group_id": 3}], "x", [None]):
        assert domain.targets_input(bad)[1] is not None, bad


def test_a_student_is_in_a_class_by_group_and_subgroup():
    tg = [{"group_id": 7, "subgroup": 1}]
    assert domain.in_target({"group_id": 7, "subgroup": 1}, tg)
    assert not domain.in_target({"group_id": 7, "subgroup": 2}, tg) and not domain.in_target({"group_id": 8, "subgroup": 1}, tg)
    assert domain.in_target({"group_id": 8, "subgroup": None}, [{"group_id": 0, "subgroup": None}])


def test_who_writes_in_a_class_conversation():
    assert domain.channel_why("open", False, False, True, False) is None
    assert domain.channel_why("paused", False, False, True, False) == "paused"
    assert domain.channel_why("paused", False, True, True, False) is None                  # the teacher writes while paused
    assert domain.channel_why("archived", False, True, True, False) == "archived"
    assert domain.channel_why("open", True, True, True, False) == "archived"                # the term is over
    assert domain.channel_why("open", False, False, False, False) == "paused"               # MSA-05: no teacher left
    assert domain.channel_why("open", False, False, True, True) == "silenced"
    assert ("archived", "open") not in domain.MOVES and ("paused", "open") in domain.MOVES


def test_every_reason_has_its_text():
    assert set(domain.WHY) >= {"not_taught", "no_scope", "inactive", "dm_off", "paused", "archived", "silenced", "wait_reply",
                               "edit_window", "not_author", "gone"}


# ---------------------------------------------------------------- B2: notices, copies, moderators
def notice(mid, author, mentions=(), teacher=False):
    return {"message_id": mid, "author_id": author, "mentions": list(mentions), "teacher": teacher}


def test_a_member_is_told_once_until_they_read_and_never_of_their_own():
    found = [notice(10, 1), notice(11, 2)]
    assert domain.channel_tell(3, found, None) == (True, False, 11)
    assert domain.channel_tell(1, [notice(10, 1)], None) == (False, False, 0)                 # their own only
    assert domain.channel_tell(3, found, {"last_read_id": 5, "notified_id": 8, "muted": 0})[0] is False     # told, not read
    assert domain.channel_tell(3, found, {"last_read_id": 8, "notified_id": 8, "muted": 0})[0] is True      # read since
    assert domain.channel_tell(3, found, {"last_read_id": 11, "notified_id": 0, "muted": 0})[0] is False    # read already


def test_a_muted_member_hears_only_a_teacher_s_mention():
    muted = {"last_read_id": 0, "notified_id": 0, "muted": 1}
    assert domain.channel_tell(3, [notice(10, 1)], muted)[0] is False
    assert domain.channel_tell(3, [notice(10, 1, [3])], muted)[0] is False                 # a classmate's mention
    assert domain.channel_tell(3, [notice(10, 1, [3], teacher=True)], muted) == (True, True, 10)


def msg(mid, author, name, text="t", first=None, deleted=None):
    return {"id": mid, "author_id": author, "author": name, "text": text, "first_text": first, "created_at": "2026-11-19T10:00:00",
            "edited_at": "x" if first else None, "deleted_at": deleted, "hidden_at": None}


def test_a_class_copy_numbers_the_third_members_and_keeps_no_id():
    msgs = [msg(1, 7, "Üçüncü", "salam", deleted="d"), msg(2, 5, "Müəllif", "pis", first="daha pis"), msg(3, 8, "Başqası"), msg(4, 7, "Üçüncü")]
    copy = domain.snapshot(msgs, 2, 6, 5, False, [{"id": 9, "filename": "a.pdf", "size": 1}])
    assert [x["who"] for x in copy] == ["member", "author", "member", "member"] and [x.get("n") for x in copy] == [1, None, 2, 1]
    assert copy[0]["text"] is None and copy[1]["before_edit"] == ["daha pis"] and copy[1]["files"] and not copy[2]["files"]
    assert not [x for x in copy if {"id", "author_id", "name"} & set(x) and x["who"] == "member"]
    two = domain.snapshot([msg(1, 5, "Müəllif", "yaxşı", first=f"yaxşı{domain.SEP}pis")], 1, 6, 5, True, [])
    assert two[0]["before_edit"] == ["yaxşı", "pis"]                         # SEC-MSG-1: every earlier text
    direct = domain.snapshot([msg(1, 6, "Şikayətçi", deleted="d"), msg(2, 5, "Müəllif")], 2, 6, 5, True, [])
    assert [x["who"] for x in direct] == ["reporter", "author"] and direct[0]["text"] == "t"


def test_a_moderator_never_reviews_their_own_and_a_faculty_s_office_its_own_students_only():
    r = {"parties": [1, 2, 3], "faculties": [4]}
    assert not domain.moderator_sees(r, 2, True, set())
    assert domain.moderator_sees(r, 9, True, set()) and domain.moderator_sees(r, 9, False, {4})
    assert not domain.moderator_sees(r, 9, False, {5}) and not domain.moderator_sees({**r, "faculties": []}, 9, False, {4})


@pytest.mark.parametrize("raw,lo,ok", [(None, 0, True), ("", 0, True), ("qısa", 10, False), ("x" * 501, 0, False), ("a\u202eb", 0, False),
                                       (5, 0, False), ("Kifayət qədər uzun səbəb", 10, True)])
def test_a_typed_note_is_bounded_and_plain(raw, lo, ok):
    _, problem = domain.note_input(raw, lo, 500, "note")
    assert (problem is None) is ok
